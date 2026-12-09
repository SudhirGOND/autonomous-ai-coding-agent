import argparse
from dataclasses import asdict, dataclass
import json
import os
import tempfile

from benchmarks.cases import BENCHMARK_CASES, BenchmarkCase
from functions.run_tests import run_tests
from main import run_agent


@dataclass
class CaseEvalResult:
    case_id: str
    category: str
    title: str
    failed_before: bool
    passed_after: bool
    pass_at_1: bool
    pass_at_3: bool
    repair_attempts: int
    failure_category: str | None
    total_tokens: int
    duration_seconds: float
    status: str


def _materialize_case(root_dir: str, case: BenchmarkCase) -> None:
    for rel_path, content in case.files.items():
        full_path = os.path.join(root_dir, rel_path)
        os.makedirs(os.path.dirname(full_path) or root_dir, exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)


def _compute_summary(results: list[CaseEvalResult]) -> dict:
    total = len(results)
    if total == 0:
        return {"total_cases": 0, "cases": []}

    p1 = sum(1 for r in results if r.pass_at_1)
    p3 = sum(1 for r in results if r.pass_at_3)
    initially_failed = [r for r in results if r.failed_before]
    recovered = sum(1 for r in initially_failed if r.passed_after)

    by_category: dict[str, dict] = {}
    for r in results:
        cat = by_category.setdefault(
            r.category, {"total": 0, "pass_at_1": 0, "pass_at_3": 0}
        )
        cat["total"] += 1
        if r.pass_at_1:
            cat["pass_at_1"] += 1
        if r.pass_at_3:
            cat["pass_at_3"] += 1

    for cat_stats in by_category.values():
        t = cat_stats["total"]
        cat_stats["pass_at_1_pct"] = round(100.0 * cat_stats["pass_at_1"] / t, 1)
        cat_stats["pass_at_3_pct"] = round(100.0 * cat_stats["pass_at_3"] / t, 1)

    return {
        "total_cases": total,
        "pass_at_1_count": p1,
        "pass_at_1_pct": round(100.0 * p1 / total, 1),
        "pass_at_3_count": p3,
        "pass_at_3_pct": round(100.0 * p3 / total, 1),
        "runtime_error_recovery_rate_pct": (
            round(100.0 * recovered / len(initially_failed), 1) if initially_failed else 0.0
        ),
        "avg_repair_attempts": round(sum(r.repair_attempts for r in results) / total, 2),
        "avg_tokens": round(sum(r.total_tokens for r in results) / total, 1),
        "avg_duration_seconds": round(sum(r.duration_seconds for r in results) / total, 2),
        "by_category": by_category,
        "cases": [asdict(r) for r in results],
    }


def evaluate_suite(
    mode: str = "dry-run",
    sandbox_mode: str = "auto",
    model: str | None = None,
    max_repair_attempts: int = 3,
    limit: int | None = None,
    category: str | None = None,
    output_json: str = "runs/benchmark_summary.json",
) -> list[CaseEvalResult]:
    """Run benchmark cases in isolated temporary workspaces and persist Pass@1 / Pass@3 metrics."""
    selected = [
        c for c in BENCHMARK_CASES if not category or c.category == category
    ]
    if limit is not None:
        selected = selected[:limit]

    results: list[CaseEvalResult] = []
    for case in selected:
        with tempfile.TemporaryDirectory(prefix=f"{case.case_id}_") as tmp_dir:
            _materialize_case(tmp_dir, case)

            before_out = run_tests(tmp_dir, runner="unittest", sandbox_mode=sandbox_mode)
            failed_before = "Status: FAILED" in before_out

            repair_attempts = 0
            total_tokens = 0
            duration_seconds = 0.0
            failure_category: str | None = None
            status = "dry-run"
            resolved_on_attempt: int | None = None

            if mode == "dry-run":
                for rel_path, fixed_content in case.expected_fixed_files.items():
                    with open(os.path.join(tmp_dir, rel_path), "w", encoding="utf-8") as f:
                        f.write(fixed_content)
                status = "verified_harness"
                repair_attempts = 1 if failed_before else 0
                resolved_on_attempt = 1
            else:
                telemetry = run_agent(
                    user_prompt=case.prompt,
                    repo=tmp_dir,
                    sandbox_mode=sandbox_mode,
                    model=model,
                    max_turns=15,
                    max_repair_attempts=max_repair_attempts,
                    save_report=False,
                )
                repair_attempts = telemetry.repair_attempts
                resolved_on_attempt = telemetry.resolved_on_attempt
                failure_category = telemetry.failure_category
                total_tokens = telemetry.total_tokens
                duration_seconds = telemetry.duration_seconds
                status = telemetry.status

            after_out = run_tests(tmp_dir, runner="unittest", sandbox_mode=sandbox_mode)
            passed_after = "Status: PASSED" in after_out

            pass_at_1 = bool(passed_after and (resolved_on_attempt == 1 or repair_attempts <= 1))
            pass_at_3 = bool(passed_after)

            results.append(
                CaseEvalResult(
                    case_id=case.case_id,
                    category=case.category,
                    title=case.title,
                    failed_before=failed_before,
                    passed_after=passed_after,
                    pass_at_1=pass_at_1,
                    pass_at_3=pass_at_3,
                    repair_attempts=repair_attempts,
                    failure_category=failure_category,
                    total_tokens=total_tokens,
                    duration_seconds=duration_seconds,
                    status=status,
                )
            )

    summary = _compute_summary(results)
    os.makedirs(os.path.dirname(output_json) or ".", exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the Test-Repair Agent benchmark suite")
    parser.add_argument(
        "--mode",
        choices=["dry-run", "agent"],
        default="dry-run",
        help="dry-run verifies benchmark cases without LLM calls; agent runs the full LLM repair loop",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Shorthand for --mode dry-run",
    )
    parser.add_argument(
        "--sandbox",
        choices=["auto", "docker", "local"],
        default="auto",
        help="Sandbox execution backend",
    )
    parser.add_argument("--model", type=str, default=None, help="Optional OpenRouter model override")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N cases")
    parser.add_argument("--category", type=str, default=None, help="Filter cases by category")
    parser.add_argument("--max-repair-attempts", type=int, default=3)
    args = parser.parse_args()

    mode = "dry-run" if args.dry_run else args.mode
    results = evaluate_suite(
        mode=mode,
        sandbox_mode=args.sandbox,
        model=args.model,
        max_repair_attempts=args.max_repair_attempts,
        limit=args.limit,
        category=args.category,
    )

    summary = _compute_summary(results)
    print("\n=== Benchmark Summary ===")
    print(
        f"Mode: {mode} | Sandbox: {args.sandbox} | Total: {summary['total_cases']} | "
        f"Pass@1: {summary.get('pass_at_1_pct', 0)}% | Pass@3: {summary.get('pass_at_3_pct', 0)}% | "
        f"Recovery Rate: {summary.get('runtime_error_recovery_rate_pct', 0)}%"
    )
    for cat, stats in summary.get("by_category", {}).items():
        print(
            f"  [{cat}] {stats['pass_at_3']}/{stats['total']} "
            f"(Pass@1={stats['pass_at_1_pct']}%, Pass@3={stats['pass_at_3_pct']}%)"
        )


if __name__ == "__main__":
    main()
