import os

from functions.path_utils import resolve_safe_path

MAX_CHARS = 10000


def get_file_content(
    working_directory: str,
    file_path: str,
    start_line: int | None = None,
    end_line: int | None = None,
) -> str:
    """Read a file (or specific line range) safely inside the working directory."""
    try:
        target_file, err = resolve_safe_path(working_directory, file_path)
        if err:
            return f'Error: Cannot read "{file_path}" as it is outside the permitted working directory'

        if not os.path.isfile(target_file):
            return f'Error: File not found or is not a regular file: "{file_path}"'

        with open(target_file, "r", encoding="utf-8", errors="replace") as f:
            if start_line is not None or end_line is not None:
                lines = f.read().splitlines()
                start_idx = max((start_line or 1) - 1, 0)
                end_idx = min(end_line or len(lines), len(lines))
                sliced = [f"{i + 1}: {lines[i]}" for i in range(start_idx, end_idx)]
                content = "\n".join(sliced)
                return content[:MAX_CHARS]

            content = f.read(MAX_CHARS)
            if f.read(1):
                content += f'[...File "{file_path}" truncated at {MAX_CHARS} characters]'
            return content
    except Exception as e:
        return f"Error: {e}"


schema_get_file_content = {
    "type": "function",
    "function": {
        "name": "get_file_content",
        "description": "Reads the contents of a file (or an optional line range) relative to the working directory.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "The path to the file to read, relative to the working directory.",
                },
                "start_line": {
                    "type": "integer",
                    "description": "Optional 1-based start line to read from.",
                },
                "end_line": {
                    "type": "integer",
                    "description": "Optional 1-based inclusive end line to stop at.",
                },
            },
            "required": ["file_path"],
        },
    },
}
