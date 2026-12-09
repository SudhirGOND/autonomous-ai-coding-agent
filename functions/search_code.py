import os
import re

from functions.path_utils import IGNORED_DIRS, resolve_safe_path

MAX_MATCHES = 50


def search_code(
    working_directory: str,
    query: str,
    directory: str = ".",
    is_regex: bool = False,
) -> str:
    """Search for a text or regex pattern across files inside working_directory."""
    try:
        target_dir, err = resolve_safe_path(working_directory, directory)
        if err:
            return err
        if not os.path.isdir(target_dir):
            return f'Error: "{directory}" is not a directory'

        pattern = re.compile(query) if is_regex else None
        working_dir_abs = os.path.abspath(working_directory)
        matches: list[str] = []

        for root, dirs, files in os.walk(target_dir):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
            for filename in sorted(files):
                full_path = os.path.join(root, filename)
                rel_path = os.path.relpath(full_path, working_dir_abs).replace("\\", "/")

                try:
                    with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                        for line_no, line in enumerate(f, start=1):
                            hit = (
                                bool(pattern.search(line))
                                if pattern is not None
                                else query in line
                            )
                            if hit:
                                matches.append(f"{rel_path}:{line_no}: {line.rstrip()}")
                                if len(matches) >= MAX_MATCHES:
                                    matches.append(
                                        f"... [Truncated at {MAX_MATCHES} matches. Narrow your query or directory.]"
                                    )
                                    return "\n".join(matches)
                except OSError:
                    continue

        if not matches:
            return f'No matches found for "{query}" in "{directory}".'
        return "\n".join(matches)
    except re.error as e:
        return f"Error: Invalid regex pattern: {e}"
    except Exception as e:
        return f"Error: {e}"


schema_search_code = {
    "type": "function",
    "function": {
        "name": "search_code",
        "description": (
            "Search for a substring or regex pattern across source files in the working directory. "
            "Use this before reading full files to locate relevant symbols, error messages, or tests."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Text or regex pattern to search for.",
                },
                "directory": {
                    "type": "string",
                    "description": "Subdirectory relative to working directory (default '.').",
                },
                "is_regex": {
                    "type": "boolean",
                    "description": "Treat query as a Python regular expression if true.",
                },
            },
            "required": ["query"],
        },
    },
}
