import os

from functions.path_utils import resolve_safe_path


def get_files_info(working_directory: str, directory: str = ".") -> str:
    """List files and subdirectories inside a permitted directory with sizes."""
    try:
        target_dir, err = resolve_safe_path(working_directory, directory)
        if err:
            return f'Error: Cannot list "{directory}" as it is outside the permitted working directory'

        if not os.path.isdir(target_dir):
            return f'Error: "{directory}" is not a directory'

        entries: list[str] = []
        for filename in sorted(os.listdir(target_dir)):
            file_path = os.path.join(target_dir, filename)
            file_size = os.path.getsize(file_path)
            is_dir = os.path.isdir(file_path)
            entries.append(f"- {filename}: file_size={file_size} bytes, is_dir={is_dir}")

        return "\n".join(entries) if entries else f'Directory "{directory}" is empty.'
    except Exception as e:
        return f"Error: {e}"


schema_get_files_info = {
    "type": "function",
    "function": {
        "name": "get_files_info",
        "description": (
            "Lists files in a specified directory relative to the working directory, "
            "providing file size and directory status."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "directory": {
                    "type": "string",
                    "description": (
                        "Directory path to list files from, relative to the working "
                        "directory (defaults to the working directory itself)."
                    ),
                },
            },
        },
    },
}
