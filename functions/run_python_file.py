import os
import sys

from functions.path_utils import resolve_safe_path
from functions.sandbox_runner import run_in_sandbox

MAX_OUTPUT_CHARS = 8000


def run_python_file(
    working_directory: str,
    file_path: str,
    args: list[str] | None = None,
    sandbox_mode: str = "auto",
    timeout: int = 30,
) -> str:
    """Execute a Python file inside the configured sandbox with a 30-second timeout."""
    try:
        working_dir_real = os.path.realpath(working_directory)
        absolute_file_path, err = resolve_safe_path(working_directory, file_path)
        if err:
            return f'Error: Cannot execute "{file_path}" as it is outside the permitted working directory'

        if not os.path.isfile(absolute_file_path):
            return f'Error: "{file_path}" does not exist or is not a regular file'

        if not file_path.endswith(".py"):
            return f'Error: "{file_path}" is not a Python file'

        rel_file = os.path.relpath(absolute_file_path, working_dir_real).replace("\\", "/")
        command = [sys.executable, rel_file]
        if args:
            command.extend(args)

        res = run_in_sandbox(
            working_directory=working_dir_real,
            command=command,
            mode=sandbox_mode,
            timeout=timeout,
        )

        parts: list[str] = []
        if res.returncode != 0:
            parts.append(f"Process exited with code {res.returncode}")

        sandbox_note = f"Sandbox: {res.mode_used}"
        if res.fallback_reason:
            sandbox_note += f" (fallback: {res.fallback_reason})"
        parts.append(sandbox_note)

        if not res.stdout and not res.stderr:
            parts.append("No output produced")
        if res.stdout:
            parts.append(f"STDOUT:\n{res.stdout}")
        if res.stderr:
            parts.append(f"STDERR:\n{res.stderr}")

        output = "\n".join(parts)
        if len(output) > MAX_OUTPUT_CHARS:
            output = (
                output[:4000]
                + "\n... [output truncated] ...\n"
                + output[-3500:]
            )
        return output
    except Exception as e:
        return f"Error: executing Python file: {e}"


schema_run_python_file = {
    "type": "function",
    "function": {
        "name": "run_python_file",
        "description": "Executes a Python file inside the working directory with optional CLI arguments.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "Path to the Python file to execute, relative to the working directory.",
                },
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional arguments to pass to the Python script.",
                },
            },
            "required": ["file_path"],
        },
    },
}
