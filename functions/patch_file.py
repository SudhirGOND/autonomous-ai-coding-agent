import ast
import difflib
import os

from functions.path_utils import resolve_safe_path


def _prepare_patch(
    working_directory: str,
    file_path: str,
    target_text: str,
    replacement_text: str,
) -> tuple[str | None, str | None, str, str | None]:
    """Validate and compute a minimal AST-checked patch without writing to disk.

    Returns (target_file_abs, updated_disk_content, summary_with_diff, error_message).
    """
    target_file, err = resolve_safe_path(working_directory, file_path)
    if err:
        return None, None, "", err
    if not os.path.isfile(target_file):
        return None, None, "", f'Error: File not found: "{file_path}"'
    if not target_text:
        return None, None, "", "Error: target_text must not be empty."

    with open(target_file, "r", encoding="utf-8") as f:
        original = f.read()

    eol = "\r\n" if "\r\n" in original else "\n"
    norm_original = original.replace("\r\n", "\n")
    norm_target = target_text.replace("\r\n", "\n")
    norm_replacement = replacement_text.replace("\r\n", "\n")

    count = norm_original.count(norm_target)
    if count == 0:
        return (
            None,
            None,
            "",
            f'Error: target_text was not found in "{file_path}". '
            "Inspect the exact lines with ast_inspect or get_file_content before patching.",
        )
    if count > 1:
        return (
            None,
            None,
            "",
            f'Error: target_text matched {count} times in "{file_path}". '
            "Include more surrounding context lines so the patch target is unique.",
        )

    updated_norm = norm_original.replace(norm_target, norm_replacement, 1)

    if file_path.endswith(".py"):
        try:
            ast.parse(updated_norm, filename=file_path)
        except SyntaxError as e:
            return (
                None,
                None,
                "",
                f"Error: Patch rejected because resulting Python code has a SyntaxError "
                f"at line {e.lineno}: {e.msg}",
            )

    updated_disk = updated_norm.replace("\n", eol) if eol == "\r\n" else updated_norm

    diff_lines = list(
        difflib.unified_diff(
            norm_original.splitlines(),
            updated_norm.splitlines(),
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            lineterm="",
        )
    )
    added = sum(
        1 for line in diff_lines if line.startswith("+") and not line.startswith("+++")
    )
    removed = sum(
        1 for line in diff_lines if line.startswith("-") and not line.startswith("---")
    )
    diff_text = "\n".join(diff_lines) if diff_lines else "(no changes)"
    summary = f"+{added}/-{removed} lines, AST-verified\n{diff_text}"
    return target_file, updated_disk, summary, None


def preview_patch(
    working_directory: str,
    file_path: str,
    target_text: str,
    replacement_text: str,
) -> str:
    """Compute a unified diff preview for a proposed patch without modifying the file."""
    try:
        _, _, summary, err = _prepare_patch(
            working_directory, file_path, target_text, replacement_text
        )
        return err if err else summary
    except Exception as e:
        return f"Error: {e}"


def patch_file(
    working_directory: str,
    file_path: str,
    target_text: str,
    replacement_text: str,
) -> str:
    """Apply a minimal, AST-validated surgical patch to an existing file."""
    try:
        target_file, updated_disk, summary, err = _prepare_patch(
            working_directory, file_path, target_text, replacement_text
        )
        if err or target_file is None or updated_disk is None:
            return err or "Error: Failed to prepare patch."

        with open(target_file, "w", encoding="utf-8", newline="") as f:
            f.write(updated_disk)

        return f'Successfully patched "{file_path}" ({summary})'
    except Exception as e:
        return f"Error: {e}"


schema_patch_file = {
    "type": "function",
    "function": {
        "name": "patch_file",
        "description": (
            "Apply a minimal surgical patch by replacing an exact unique block of text in a file. "
            "Automatically validates Python syntax via AST before saving and returns a unified diff. "
            "Always prefer this over write_file when modifying existing files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the file to patch, relative to the working directory.",
                },
                "target_text": {
                    "type": "string",
                    "description": "Exact existing snippet in the file (must occur uniquely).",
                },
                "replacement_text": {
                    "type": "string",
                    "description": "Exact replacement snippet.",
                },
            },
            "required": ["file_path", "target_text", "replacement_text"],
        },
    },
}
