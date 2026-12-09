# Autonomous AI Coding Agent with Sandboxing

---

## Abstract

Software maintenance and regression debugging take up a major share of engineering effort across modern delivery pipelines. Although Large Language Models (LLMs) can draft code snippets quickly, using them directly inside real repositories exposes three recurring weaknesses: high token overhead from reading entire files, accidental syntax regressions from full-file rewrites, and serious host security risks when model-generated scripts run without isolation (Hassan et al., 2026).

This project implements an **Autonomous AI Coding Agent with Sandboxing** built around a bounded closed-loop workflow: **Generate / Inspect -> Sandboxed Execute -> Observe -> Minimal AST Repair -> Verify**. Instead of overwriting whole files, the agent uses Python's `ast` module (`functions/ast_inspect.py`) to inspect symbol outlines and applies surgical edits validated by `ast.parse` (`functions/patch_file.py`). Execution is isolated inside a non-root Docker container (`Dockerfile.sandbox`, `functions/sandbox_runner.py`) with `--network=none`, `--cap-drop=ALL`, 512 MB memory, 1.0 CPU, 64 PIDs, and a 30-second timeout. To prevent infinite retry loops and runaway API costs, `main.py` enforces a strict 3-attempt repair budget (`--max-repair-attempts 3`) and generates a **Failure Root Cause Report** if all attempts fail. Users interact via either a Rich terminal CLI or a FastAPI Web Dashboard (`web_app.py`, `static/index.html`) supporting `RW`/`RO` per-file allowlists, Zip-Slip-safe uploads, Human-in-the-Loop (HITL) unified diff approval, prompt-injection and secret-redaction guardrails (`functions/guardrails.py`), and `.patch`/`.zip` export.

---

## System Architecture

![System Architecture](file:///c:/Users/ASUS/Documents/aiagent/docs/figures/system_architecture.png)

### Core Modules & Responsibilities

| Module | Role |
| :--- | :--- |
| [main.py](file:///c:/Users/ASUS/Documents/aiagent/main.py) | Orchestrates the bounded multi-turn OpenRouter loop (`--max-repair-attempts 3`), exponential-backoff retries, `--fallback-models`, `_prune_messages` context compression, Rich CLI panels, and Failure Root Cause Report generation. |
| [web_app.py](file:///c:/Users/ASUS/Documents/aiagent/web_app.py) & [static/index.html](file:///c:/Users/ASUS/Documents/aiagent/static/index.html) | FastAPI dashboard with SSE live telemetry, `Attempt X / 3` status badge, HITL diff approval, `onerror` stream recovery, and `.patch`/`.zip` downloads. |
| [workspace_manager.py](file:///c:/Users/ASUS/Documents/aiagent/workspace_manager.py) | Manages local workspaces, Zip-Slip-protected uploads (max 300 files, 20 MB), 1-hour TTL upload cleanup, and 50-session eviction. |
| [call_function.py](file:///c:/Users/ASUS/Documents/aiagent/call_function.py) | Dispatches 8 registered tools, enforces `RW`/`RO` write allowlists, injects `sandbox_mode`, and triggers HITL approval gates. |
| [functions/ast_inspect.py](file:///c:/Users/ASUS/Documents/aiagent/functions/ast_inspect.py) & [functions/patch_file.py](file:///c:/Users/ASUS/Documents/aiagent/functions/patch_file.py) | Extracts AST symbol outlines/slices and performs pre-write `ast.parse` syntax-checked snippet patching with unified diff output. |
| [functions/sandbox_runner.py](file:///c:/Users/ASUS/Documents/aiagent/functions/sandbox_runner.py) & [Dockerfile.sandbox](file:///c:/Users/ASUS/Documents/aiagent/Dockerfile.sandbox) | Runs `run_tests` and `run_python_file` inside a hardened non-root `python:3.12-slim` container (`--network=none`, `--cap-drop=ALL`, 512 MB RAM, 30s timeout). |
| [functions/path_utils.py](file:///c:/Users/ASUS/Documents/aiagent/functions/path_utils.py) & [functions/guardrails.py](file:///c:/Users/ASUS/Documents/aiagent/functions/guardrails.py) | Symlink-safe `os.path.realpath` + `os.path.commonpath` validation, prompt-injection detection, and secret redaction. |
| [metrics.py](file:///c:/Users/ASUS/Documents/aiagent/metrics.py) & [eval_benchmark.py](file:///c:/Users/ASUS/Documents/aiagent/eval_benchmark.py) | Collision-free run telemetry (`runs/run_*.json`) and 18-task benchmark evaluation across 4 categories. |

---

## Bounded Self-Correction & Security Layers

![Bounded Self-Correction Loop](file:///c:/Users/ASUS/Documents/aiagent/docs/figures/self_correction_loop.png)

![Five-Layer Defense-in-Depth Security](file:///c:/Users/ASUS/Documents/aiagent/docs/figures/security_layers.png)

---

## Web Dashboard & Benchmark Evaluation

![FastAPI Web Dashboard](file:///c:/Users/ASUS/Documents/aiagent/docs/figures/webui_home.png)

- **Unit & Integration Test Suite (`uv run --offline pytest tests/ -v`)**: **25/25** tests passing across path traversal/symlink guards, AST inspection/patching, sandbox delegation, secret redaction, 3-attempt stopping conditions, and Web UI session cleanup.
- **Calculator Target Suite**: **9/9** unit tests passing (`calculator/tests.py`).
- **18-Task Benchmark Harness (`eval_benchmark.py --dry-run --sandbox local`)**: **18/18** dry-run pipeline checks passing across 4 categories (`runtime_errors`, `syntax_import_edge`, `logic_regressions`, `script_generation`). *(Note: Live LLM Pass@1 vs. Pass@3 recovery rates require a valid `OPENROUTER_API_KEY` and active API quota.)*

![18-Task Benchmark Chart](file:///c:/Users/ASUS/Documents/aiagent/docs/benchmark_results.png)

---

## References

1. Wang, L., Ma, C., Feng, X., et al. (2024). *A Survey on Large Language Model Based Autonomous Agents*. Frontiers of Computer Science, Springer / Higher Education Press.
2. Guo, T., Chen, X., Wang, Y., et al. (2024). *Large Language Model Based Multi-Agents: A Survey of Progress and Challenges*. arXiv preprint arXiv:2402.01680v2.
3. Hassan, S. M. J., Jadoon, G., & Talha. (2026). *Autonomous Software Engineering with Large Language Models: Self-Healing Code Generation, Verification, and Continuous Program Repair*. Spectrum of Engineering Sciences, pp. 3539–3552. DOI: `10.5281/zenodo.21424701`.
