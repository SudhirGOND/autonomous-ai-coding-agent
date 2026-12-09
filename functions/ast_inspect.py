import ast
import os

from functions.path_utils import resolve_safe_path


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = [a.arg for a in node.args.posonlyargs]
    if node.args.posonlyargs:
        args.append("/")
    args.extend(a.arg for a in node.args.args)
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    elif node.args.kwonlyargs:
        args.append("*")
    args.extend(a.arg for a in node.args.kwonlyargs)
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({', '.join(args)})"


def _collect_outline(tree: ast.Module) -> list[str]:
    lines: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            lines.append(f"L{node.lineno}: {ast.unparse(node)}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            lines.append(f"L{node.lineno}-L{end}: {_format_signature(node)}")
        elif isinstance(node, ast.ClassDef):
            end = getattr(node, "end_lineno", node.lineno)
            lines.append(f"L{node.lineno}-L{end}: class {node.name}")
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    c_end = getattr(child, "end_lineno", child.lineno)
                    lines.append(
                        f"  L{child.lineno}-L{c_end}: {_format_signature(child)}"
                    )
    return lines


def _find_symbol_node(
    tree: ast.Module, symbol: str
) -> ast.AST | None:
    parts = symbol.split(".")
    if len(parts) == 1:
        target = parts[0]
        for node in tree.body:
            if isinstance(
                node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ) and node.name == target:
                return node
        for node in ast.walk(tree):
            if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ) and node.name == target:
                return node
    elif len(parts) == 2:
        cls_name, method_name = parts
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == cls_name:
                for child in node.body:
                    if isinstance(
                        child, (ast.FunctionDef, ast.AsyncFunctionDef)
                    ) and child.name == method_name:
                        return child
    return None


def ast_inspect(
    working_directory: str,
    file_path: str,
    symbol: str | None = None,
) -> str:
    """Inspect a Python file's AST outline or extract a specific symbol's exact source lines.

    Reduces LLM token usage by returning only structural outlines or targeted AST nodes
    instead of dumping entire source files.
    """
    try:
        target_file, err = resolve_safe_path(working_directory, file_path)
        if err:
            return err
        if not os.path.isfile(target_file):
            return f'Error: File not found: "{file_path}"'
        if not file_path.endswith(".py"):
            return f'Error: "{file_path}" is not a Python file'

        with open(target_file, "r", encoding="utf-8") as f:
            source = f.read()

        tree = ast.parse(source, filename=file_path)

        if not symbol:
            outline = _collect_outline(tree)
            if not outline:
                return f'No top-level symbols found in "{file_path}".'
            header = f'AST outline for "{file_path}" ({len(source.splitlines())} lines):'
            return "\n".join([header, *outline])

        node = _find_symbol_node(tree, symbol)
        if node is None:
            return f'Error: Symbol "{symbol}" not found in "{file_path}".'

        start_line = getattr(node, "lineno", 1)
        end_line = getattr(node, "end_lineno", start_line)
        src_lines = source.splitlines()
        numbered = [
            f"{idx}: {src_lines[idx - 1]}"
            for idx in range(start_line, min(end_line, len(src_lines)) + 1)
        ]
        header = f'AST node "{symbol}" in "{file_path}" (L{start_line}-L{end_line}):'
        return "\n".join([header, *numbered])

    except SyntaxError as e:
        return f'SyntaxError in "{file_path}" at line {e.lineno}: {e.msg}'
    except Exception as e:
        return f"Error: {e}"


schema_ast_inspect = {
    "type": "function",
    "function": {
        "name": "ast_inspect",
        "description": (
            "Parse a Python file's Abstract Syntax Tree (AST) to view its symbol outline "
            "(classes, methods, functions with line ranges) or extract the exact source lines "
            "of a single symbol (e.g. 'Calculator.evaluate'). Prefer this over reading full files "
            "to keep context minimal and surgical."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the Python file relative to the working directory.",
                },
                "symbol": {
                    "type": "string",
                    "description": (
                        "Optional symbol name (e.g. 'evaluate' or 'Calculator.evaluate') to "
                        "extract only that AST node's code."
                    ),
                },
            },
            "required": ["file_path"],
        },
    },
}
