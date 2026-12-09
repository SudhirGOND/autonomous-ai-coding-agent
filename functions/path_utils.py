import os


IGNORED_DIRS = frozenset(
    {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".mypy_cache"}
)


def resolve_safe_path(working_directory: str, relative_path: str) -> tuple[str, str | None]:
    """Resolve relative_path inside working_directory and prevent path/symlink traversal.

    Returns (absolute_target_path, error_message). If error_message is not None,
    the path is invalid or escapes working_directory.
    """
    working_dir_real = os.path.realpath(working_directory)
    target_real = os.path.realpath(os.path.join(working_dir_real, relative_path))

    try:
        inside = os.path.commonpath([working_dir_real, target_real]) == working_dir_real
    except ValueError:
        inside = False

    if not inside:
        return (
            target_real,
            f'Error: Cannot access "{relative_path}" as it is outside the permitted working directory',
        )

    return target_real, None
