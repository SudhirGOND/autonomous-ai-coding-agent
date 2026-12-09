from collections.abc import Callable
import json
import os

from functions.ast_inspect import ast_inspect, schema_ast_inspect
from functions.get_file_content import get_file_content, schema_get_file_content
from functions.get_files_info import get_files_info, schema_get_files_info
from functions.patch_file import patch_file, preview_patch, schema_patch_file
from functions.path_utils import resolve_safe_path
from functions.run_python_file import run_python_file, schema_run_python_file
from functions.run_tests import run_tests, schema_run_tests
from functions.search_code import search_code, schema_search_code
from functions.write_file import schema_write_file, write_file


available_functions = [
    schema_run_tests,
    schema_search_code,
    schema_ast_inspect,
    schema_get_files_info,
    schema_get_file_content,
    schema_patch_file,
    schema_write_file,
    schema_run_python_file,
]


function_map: dict[str, Callable[..., str]] = {
    "run_tests": run_tests,
    "search_code": search_code,
    "ast_inspect": ast_inspect,
    "get_files_info": get_files_info,
    "get_file_content": get_file_content,
    "patch_file": patch_file,
    "write_file": write_file,
    "run_python_file": run_python_file,
}

APPROVAL_REQUIRED_TOOLS = frozenset(
    {"patch_file", "write_file", "run_python_file", "run_tests"}
)
WRITE_TOOLS = frozenset({"patch_file", "write_file"})


def _normalize_rel(working_directory: str, file_path: str) -> str | None:
    target_abs, err = resolve_safe_path(working_directory, file_path)
    if err:
        return None
    working_dir_abs = os.path.abspath(working_directory)
    return os.path.relpath(target_abs, working_dir_abs).replace("\\", "/")


def _confirm_action(function_name: str, function_args: dict) -> bool:
    print(f"\n[HITL Approval Required] Tool: {function_name}")
    for key, val in function_args.items():
        if key == "working_directory":
            continue
        preview = str(val)
        if len(preview) > 500:
            preview = preview[:500] + "... [truncated]"
        print(f"  {key}: {preview}")
    answer = input("Approve execution? [y/N]: ").strip().lower()
    return answer in ("y", "yes")


def call_function(
    tool_call,
    verbose: bool = False,
    working_directory: str = "./calculator",
    sandbox_mode: str = "auto",
    require_approval: bool = False,
    allowed_write_files: set[str] | list[str] | None = None,
    approval_callback: Callable[[str, dict], bool] | None = None,
) -> dict:
    function_name = tool_call.function.name

    try:
        function_args = json.loads(tool_call.function.arguments or "{}")
    except json.JSONDecodeError as e:
        return {
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": f"Error: Invalid JSON arguments for {function_name}: {e}",
        }

    if verbose:
        print(f" - Calling function: {function_name}({function_args})")
    else:
        print(f" - Calling function: {function_name}")

    if function_name not in function_map:
        return {
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": f"Error: Unknown function: {function_name}",
        }

    # Enforce user-granted file write scope when configured
    if allowed_write_files is not None and function_name in WRITE_TOOLS:
        normalized_allowlist = {
            norm
            for item in allowed_write_files
            if (norm := _normalize_rel(working_directory, item)) is not None
        }
        requested_path = function_args.get("file_path", "")
        requested_norm = _normalize_rel(working_directory, requested_path)
        if requested_norm is None or requested_norm not in normalized_allowlist:
            allowed_str = ", ".join(sorted(normalized_allowlist)) or "(none)"
            return {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": (
                    f'Error: Write access denied for "{requested_path}". '
                    f"User only authorized edits to: {allowed_str}"
                ),
            }

    if require_approval and function_name in APPROVAL_REQUIRED_TOOLS:
        preview_args = dict(function_args)
        if function_name == "patch_file":
            preview_args["diff_preview"] = preview_patch(
                working_directory,
                function_args.get("file_path", ""),
                function_args.get("target_text", ""),
                function_args.get("replacement_text", ""),
            )
        approved = (
            approval_callback(function_name, preview_args)
            if approval_callback is not None
            else _confirm_action(function_name, preview_args)
        )
        if not approved:
            return {
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": f"Action rejected by user during HITL review for {function_name}.",
            }

    function_args["working_directory"] = working_directory
    if function_name in ("run_tests", "run_python_file"):
        function_args["sandbox_mode"] = sandbox_mode

    try:
        result = function_map[function_name](**function_args)
    except TypeError as e:
        result = f"Error: Invalid arguments for {function_name}: {e}"

    return {
        "role": "tool",
        "tool_call_id": tool_call.id,
        "content": result,
    }
