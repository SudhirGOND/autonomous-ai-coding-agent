import argparse
from collections.abc import Callable
import os
import time

from dotenv import load_dotenv
from openai import OpenAI
from rich.console import Console
from rich.panel import Panel

from call_function import available_functions, call_function
from functions.guardrails import check_prompt_injection, redact_secrets
from git_utils import create_repair_branch, get_git_diff
from metrics import RunTelemetry, save_run_report
from prompts import system_prompt

console = Console()


def _build_prompt_from_ci_log(ci_log_path: str, extra_prompt: str | None) -> str:
    with open(ci_log_path, "r", encoding="utf-8", errors="ignore") as f:
        log_content = f.read()
    if len(log_content) > 6000:
        log_content = log_content[-6000:]

    parts = [
        "A CI pipeline test run failed with the following log output. "
        "Reproduce the failure, locate the root cause via AST inspection, apply a minimal patch, "
        "and verify all tests pass in the sandbox.",
        f"\n--- CI FAILURE LOG ({ci_log_path}) ---\n{log_content}",
    ]
    if extra_prompt:
        parts.append(f"\nAdditional context: {extra_prompt}")
    return "\n".join(parts)


def _emit(event_callback: Callable[[dict], None] | None, event_type: str, **data) -> None:
    if event_callback is not None:
        event_callback({"type": event_type, **data})


def _prune_messages(messages: list[dict | object], keep_tail: int = 6) -> list[dict | object]:
    """Keep system + initial user prompt + last `keep_tail` messages; compress older verbose tool outputs."""
    if len(messages) <= 2 + keep_tail:
        return list(messages)

    head = messages[:2]
    middle = messages[2:-keep_tail]
    tail = messages[-keep_tail:]

    pruned_middle: list[dict | object] = []
    for msg in middle:
        if isinstance(msg, dict) and msg.get("role") == "tool":
            content = msg.get("content", "")
            if len(content) > 800:
                stub = f"{content[:250]}\n... [pruned {len(content)} chars to save context]"
                pruned_middle.append({**msg, "content": stub})
                continue
        pruned_middle.append(msg)

    return [*head, *pruned_middle, *tail]


def _classify_failure(output: str) -> str:
    lower = output.lower()
    if "timed out" in lower or "timeout" in lower:
        return "timeout"
    if "syntaxerror" in lower or "indentationerror" in lower:
        return "syntax"
    if any(
        err in lower
        for err in (
            "zerodivisionerror",
            "keyerror",
            "indexerror",
            "typeerror",
            "attributeerror",
            "nameerror",
            "valueerror",
            "importerror",
            "modulenotfounderror",
            "traceback",
        )
    ):
        return "runtime"
    return "logic"


def _is_execution_failure(tool_name: str, output: str) -> bool:
    if tool_name == "run_tests":
        return "Status: FAILED" in output or output.startswith("Error")
    if tool_name == "run_python_file":
        return (
            output.startswith("Process exited with code ")
            or output.startswith("Error:")
            or "timed out" in output.lower()
        )
    return False


def _is_execution_success(tool_name: str, output: str) -> bool:
    if tool_name == "run_tests":
        return "Status: PASSED" in output
    if tool_name == "run_python_file":
        return not _is_execution_failure(tool_name, output)
    return False


def _call_llm_with_retry(
    client: OpenAI,
    models: list[str],
    messages: list[dict | object],
    tools: list[dict] | None,
    retries_per_model: int = 3,
):
    """Call chat completions with exponential backoff and model fallback on transient/429 errors."""
    last_exc: Exception | None = None
    for model_id in models:
        for attempt in range(retries_per_model):
            try:
                kwargs: dict = {
                    "model": model_id,
                    "messages": messages,
                    "temperature": 0,
                }
                if tools is not None:
                    kwargs["tools"] = tools
                return client.chat.completions.create(**kwargs), model_id
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                transient = any(
                    tok in msg for tok in ("429", "rate", "500", "502", "503", "504", "timeout", "connection")
                )
                if not transient or attempt == retries_per_model - 1:
                    break
                time.sleep(0.5 * (2**attempt))
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No models configured for LLM call.")


def _generate_failure_report(
    client: OpenAI,
    models: list[str],
    messages: list[dict | object],
    last_error: str,
    max_repair_attempts: int,
) -> tuple[str, int, int, int]:
    """Make one final no-tool LLM call to summarize the persisting failure root cause."""
    report_prompt = (
        f"You have reached the maximum of {max_repair_attempts} failed repair/execution attempts. "
        "Do NOT call any tools. Write a concise Failure Root Cause Report covering:\n"
        "1. Persisting Error\n"
        "2. Fixes Attempted\n"
        "3. Recommended Next Manual Step\n\n"
        f"Last observed execution output:\n{last_error[:2000]}"
    )
    pruned = _prune_messages(messages)
    pruned.append({"role": "user", "content": report_prompt})
    response, _ = _call_llm_with_retry(client, models, pruned, tools=None)
    usage = getattr(response, "usage", None)
    pt = (getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
    ct = (getattr(usage, "completion_tokens", 0) or 0) if usage else 0
    tt = (getattr(usage, "total_tokens", 0) or 0) if usage else 0
    content = response.choices[0].message.content or "Max repair attempts exhausted."
    return content, pt, ct, tt


def run_agent(
    user_prompt: str,
    repo: str = "./calculator",
    sandbox_mode: str = "auto",
    model: str | None = None,
    max_turns: int = 20,
    max_repair_attempts: int = 3,
    fallback_models: list[str] | None = None,
    verbose: bool = False,
    require_approval: bool = False,
    create_branch: bool = False,
    save_report: bool = True,
    allowed_write_files: list[str] | set[str] | None = None,
    approval_callback: Callable[[str, dict], bool] | None = None,
    event_callback: Callable[[dict], None] | None = None,
) -> RunTelemetry:
    """Run the bounded Autonomous Regression & Test-Repair Agent loop."""
    load_dotenv()

    safe_prompt, block_reason = check_prompt_injection(user_prompt)
    if not safe_prompt:
        raise ValueError(f"Guardrail blocked prompt: {block_reason}")

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set in environment or .env")

    primary_model = model or os.environ.get("OPENROUTER_MODEL", "openrouter/free")
    model_chain = [primary_model, *(fallback_models or [])]

    repo_abs = os.path.abspath(repo)
    if not os.path.isdir(repo_abs):
        raise FileNotFoundError(f"Target repository directory does not exist: {repo_abs}")

    console.print(
        Panel(
            f"[bold]Task:[/bold] {user_prompt[:180]}\n"
            f"[bold]Repo:[/bold] {repo_abs}\n"
            f"[bold]Sandbox:[/bold] {sandbox_mode} | [bold]Max Repair Attempts:[/bold] {max_repair_attempts}",
            title="Autonomous Repair Agent",
            border_style="blue",
        )
    )

    if create_branch:
        ok, branch_info = create_repair_branch(repo_abs)
        msg = branch_info if not ok else f"Created branch: {branch_info}"
        console.print(f"[cyan][Git][/cyan] {msg}")
        _emit(event_callback, "git_branch", ok=ok, message=msg)

    effective_prompt = user_prompt + f"\n\n[Repair Budget]: Maximum {max_repair_attempts} failed execution attempts allowed."
    if allowed_write_files is not None:
        allow_list = sorted(allowed_write_files)
        effective_prompt += (
            "\n\n[User Access Scope]: You may inspect any file in the workspace, "
            "but write/patch access is strictly restricted to these user-authorized files: "
            + (", ".join(allow_list) if allow_list else "(none - read-only mode)")
        )

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )

    messages: list[dict | object] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": effective_prompt},
    ]

    telemetry = RunTelemetry(
        task=user_prompt[:200],
        repo=repo_abs,
        model=primary_model,
        sandbox_mode=sandbox_mode,
        sandbox_backend=sandbox_mode,
    )
    start_time = time.perf_counter()

    failed_attempts = 0
    had_prior_failure = False
    last_error_output = ""

    _emit(
        event_callback,
        "run_started",
        repo=repo_abs,
        model=primary_model,
        sandbox_mode=sandbox_mode,
        max_repair_attempts=max_repair_attempts,
        allowed_write_files=sorted(allowed_write_files) if allowed_write_files is not None else None,
    )

    try:
        for turn in range(1, max_turns + 1):
            telemetry.turns = turn
            _emit(event_callback, "turn_start", turn=turn, max_turns=max_turns)

            pruned_messages = _prune_messages(messages)
            response, active_model = _call_llm_with_retry(
                client, model_chain, pruned_messages, tools=available_functions
            )
            telemetry.model = active_model

            usage = getattr(response, "usage", None)
            if usage:
                telemetry.prompt_tokens += getattr(usage, "prompt_tokens", 0) or 0
                telemetry.completion_tokens += getattr(usage, "completion_tokens", 0) or 0
                telemetry.total_tokens += getattr(usage, "total_tokens", 0) or 0

            message = response.choices[0].message
            messages.append(message)

            if message.tool_calls:
                exhausted = False
                for tool_call in message.tool_calls:
                    fn_name = tool_call.function.name
                    telemetry.tool_calls.append(fn_name)
                    if fn_name in ("patch_file", "write_file"):
                        telemetry.patch_attempts += 1

                    _emit(
                        event_callback,
                        "tool_call",
                        turn=turn,
                        tool=fn_name,
                        arguments=tool_call.function.arguments or "{}",
                    )

                    result_message = call_function(
                        tool_call,
                        verbose=verbose,
                        working_directory=repo_abs,
                        sandbox_mode=sandbox_mode,
                        require_approval=require_approval,
                        allowed_write_files=allowed_write_files,
                        approval_callback=approval_callback,
                    )

                    raw_content = result_message.get("content") or "(empty tool output)"
                    clean_content = redact_secrets(raw_content)
                    result_message["content"] = clean_content
                    messages.append(result_message)

                    if "Sandbox: docker" in clean_content:
                        telemetry.sandbox_backend = "docker"
                    elif "Sandbox: local" in clean_content:
                        telemetry.sandbox_backend = "local"

                    _emit(
                        event_callback,
                        "tool_result",
                        turn=turn,
                        tool=fn_name,
                        content=clean_content,
                    )

                    if fn_name in ("patch_file", "write_file") and "Successfully patched" in clean_content:
                        console.print(Panel(clean_content[:1200], title="Minimal Patch Applied", border_style="cyan"))

                    if _is_execution_failure(fn_name, clean_content):
                        failed_attempts += 1
                        had_prior_failure = True
                        last_error_output = clean_content
                        telemetry.repair_attempts = failed_attempts
                        telemetry.failure_category = _classify_failure(clean_content)
                        _emit(
                            event_callback,
                            "attempt_update",
                            attempt=failed_attempts,
                            max_attempts=max_repair_attempts,
                            status="failed",
                            failure_category=telemetry.failure_category,
                        )
                        console.print(
                            Panel(
                                clean_content[:1200],
                                title=f"Attempt {failed_attempts}/{max_repair_attempts} -> Execution Failed ({telemetry.failure_category})",
                                border_style="yellow" if failed_attempts < max_repair_attempts else "red",
                            )
                        )
                        if failed_attempts >= max_repair_attempts:
                            exhausted = True
                            break
                    elif _is_execution_success(fn_name, clean_content):
                        attempt_num = failed_attempts + 1 if had_prior_failure else 1
                        if telemetry.resolved_on_attempt is None:
                            telemetry.resolved_on_attempt = attempt_num
                        if not had_prior_failure:
                            telemetry.failure_category = "none"
                        _emit(
                            event_callback,
                            "attempt_update",
                            attempt=attempt_num,
                            max_attempts=max_repair_attempts,
                            status="passed",
                        )
                        console.print(
                            Panel(
                                clean_content[:1000],
                                title=f"Attempt {attempt_num}/{max_repair_attempts} -> Passed",
                                border_style="green",
                            )
                        )

                    if verbose:
                        print(f"-> {clean_content}")

                if exhausted:
                    report, pt, ct, tt = _generate_failure_report(
                        client, model_chain, messages, last_error_output, max_repair_attempts
                    )
                    telemetry.prompt_tokens += pt
                    telemetry.completion_tokens += ct
                    telemetry.total_tokens += tt
                    telemetry.status = "failed_max_retries"
                    telemetry.final_response = report
                    _emit(event_callback, "failure_report", report=report)
                    console.print(
                        Panel(report, title="Failure Root Cause Report", border_style="red")
                    )
                    break
            else:
                telemetry.status = "resolved"
                telemetry.final_response = message.content or ""
                if telemetry.failure_category is None:
                    telemetry.failure_category = "none"
                console.print(Panel(telemetry.final_response, title="Final Summary", border_style="green"))
                break
        else:
            telemetry.status = "max_turns"
            console.print("[yellow]Agent reached maximum iterations without a final response.[/yellow]")
    except Exception as e:
        telemetry.status = "error"
        _emit(event_callback, "error", message=str(e))
        raise
    finally:
        telemetry.duration_seconds = round(time.perf_counter() - start_time, 2)
        diff = get_git_diff(repo_abs)
        if diff:
            console.print("\n[bold]--- Git Diff Summary ---[/bold]")
            print(diff)
        if save_report:
            report_path = save_run_report(telemetry)
            console.print(f"\n[dim][Telemetry] Saved run report to {report_path}[/dim]")
        _emit(
            event_callback,
            "completed",
            status=telemetry.status,
            turns=telemetry.turns,
            repair_attempts=telemetry.repair_attempts,
            max_repair_attempts=max_repair_attempts,
            resolved_on_attempt=telemetry.resolved_on_attempt,
            failure_category=telemetry.failure_category,
            total_tokens=telemetry.total_tokens,
            duration_seconds=telemetry.duration_seconds,
            patch_attempts=telemetry.patch_attempts,
            final_response=telemetry.final_response,
            tool_calls=telemetry.tool_calls,
        )

    return telemetry


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Autonomous Regression & Test-Repair Agent with Secure Sandboxing"
    )
    parser.add_argument(
        "user_prompt",
        nargs="?",
        type=str,
        default=None,
        help="Task or bug description for the agent (optional when --ci-log is provided)",
    )
    parser.add_argument(
        "--repo",
        type=str,
        default="./calculator",
        help="Path to target repository (default: ./calculator)",
    )
    parser.add_argument(
        "--sandbox",
        choices=["auto", "docker", "local"],
        default="auto",
        help="Execution sandbox for tests (default: auto)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="OpenRouter model ID override",
    )
    parser.add_argument(
        "--fallback-models",
        type=str,
        default=None,
        help="Comma-separated fallback OpenRouter model IDs on rate limit / transient errors",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=20,
        help="Maximum LLM reasoning iterations (default: 20)",
    )
    parser.add_argument(
        "--max-repair-attempts",
        type=int,
        default=3,
        help="Maximum failed execution/repair attempts before generating a Failure Root Cause Report (default: 3)",
    )
    parser.add_argument(
        "--ci-log",
        type=str,
        default=None,
        help="Path to a failing CI log file to diagnose and repair",
    )
    parser.add_argument(
        "--allow-file",
        action="append",
        dest="allowed_files",
        default=None,
        help="Restrict write/patch access to specific relative file(s); repeatable",
    )
    parser.add_argument(
        "--git-branch",
        action="store_true",
        help="Create a new ai-repair/* git branch before making edits",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Require interactive [y/N] Human-in-the-Loop approval before patches/tests",
    )
    parser.add_argument(
        "--no-save-run",
        action="store_true",
        help="Disable writing JSON telemetry under runs/",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print detailed tool arguments and full tool outputs",
    )

    args = parser.parse_args()

    if args.ci_log:
        prompt = _build_prompt_from_ci_log(args.ci_log, args.user_prompt)
    elif args.user_prompt:
        prompt = args.user_prompt
    else:
        parser.error("Provide a user_prompt or --ci-log <path>")
        return

    fallbacks = (
        [m.strip() for m in args.fallback_models.split(",") if m.strip()]
        if args.fallback_models
        else None
    )

    try:
        run_agent(
            user_prompt=prompt,
            repo=args.repo,
            sandbox_mode=args.sandbox,
            model=args.model,
            max_turns=args.max_turns,
            max_repair_attempts=args.max_repair_attempts,
            fallback_models=fallbacks,
            verbose=args.verbose,
            require_approval=args.approve,
            create_branch=args.git_branch,
            save_report=not args.no_save_run,
            allowed_write_files=args.allowed_files,
        )
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")


if __name__ == "__main__":
    main()
