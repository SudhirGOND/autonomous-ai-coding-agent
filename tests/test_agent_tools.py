import json
import os
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from benchmarks.cases import BENCHMARK_CASES
from call_function import call_function
from eval_benchmark import evaluate_suite
from functions.ast_inspect import ast_inspect
from functions.patch_file import patch_file
from functions.path_utils import resolve_safe_path
from functions.run_python_file import run_python_file
from functions.run_tests import _build_test_command, run_tests
from functions.sandbox_runner import SandboxResult
from functions.search_code import search_code
from main import _prune_messages, run_agent
from metrics import RunTelemetry, save_run_report


class TestPathSecurity(unittest.TestCase):
    def test_blocks_parent_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, err = resolve_safe_path(tmp, "../secret.py")
            self.assertIsNotNone(err)
            self.assertIn("outside the permitted working directory", err)

    def test_allows_nested_relative_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            abs_path, err = resolve_safe_path(tmp, "pkg/mod.py")
            self.assertIsNone(err)
            self.assertTrue(abs_path.endswith(os.path.join("pkg", "mod.py")))

    def test_blocks_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as workspace, tempfile.TemporaryDirectory() as outside:
            outside_file = os.path.join(outside, "secret.py")
            with open(outside_file, "w", encoding="utf-8") as f:
                f.write("SECRET = '123'\n")
            link_path = os.path.join(workspace, "escape.py")

            try:
                os.symlink(outside_file, link_path)
                _, err = resolve_safe_path(workspace, "escape.py")
            except OSError:
                with open(link_path, "w", encoding="utf-8") as f:
                    f.write("# placeholder\n")
                real_orig = os.path.realpath

                def _fake_realpath(p: str) -> str:
                    if os.path.normpath(p) == os.path.normpath(link_path):
                        return real_orig(outside_file)
                    return real_orig(p)

                with patch("functions.path_utils.os.path.realpath", side_effect=_fake_realpath):
                    _, err = resolve_safe_path(workspace, "escape.py")

            self.assertIsNotNone(err)
            self.assertIn("outside the permitted working directory", err)


class TestSearchAndAst(unittest.TestCase):
    def test_search_code_finds_match(self) -> None:
        out = search_code("./calculator", "def evaluate")
        self.assertIn("pkg/calculator.py:", out)

    def test_ast_inspect_outline_and_symbol(self) -> None:
        outline = ast_inspect("./calculator", "pkg/calculator.py")
        self.assertIn("class Calculator", outline)
        self.assertIn("def evaluate(self, expression)", outline)

        node_src = ast_inspect("./calculator", "pkg/calculator.py", symbol="Calculator.evaluate")
        self.assertIn("AST node \"Calculator.evaluate\"", node_src)
        self.assertIn("self._evaluate_infix(tokens)", node_src)


class TestPatchFile(unittest.TestCase):
    def test_patch_rejects_syntax_error_without_corrupting_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file_path = os.path.join(tmp, "sample.py")
            original = "def add(a, b):\n    return a + b\n"
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(original)

            bad = patch_file(tmp, "sample.py", "return a + b", "return a + )")
            self.assertIn("SyntaxError", bad)
            with open(file_path, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), original)

    def test_patch_applies_minimal_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file_path = os.path.join(tmp, "sample.py")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("def add(a, b):\n    return a - b\n")

            res = patch_file(tmp, "sample.py", "return a - b", "return a + b")
            self.assertIn("Successfully patched", res)
            self.assertIn("AST-verified", res)
            self.assertIn("+    return a + b", res)


class TestSandboxAndDispatch(unittest.TestCase):
    def test_run_tests_on_calculator(self) -> None:
        out = run_tests("./calculator", test_target="tests.py", runner="unittest", sandbox_mode="local")
        self.assertIn("Status: PASSED", out)
        self.assertIn("Sandbox: local", out)

    def test_call_function_hitl_rejection(self) -> None:
        tc = SimpleNamespace(
            id="call_1",
            function=SimpleNamespace(
                name="patch_file",
                arguments=json.dumps(
                    {
                        "file_path": "pkg/calculator.py",
                        "target_text": "x",
                        "replacement_text": "y",
                    }
                ),
            ),
        )
        with patch("builtins.input", return_value="n"):
            msg = call_function(tc, require_approval=True)
        self.assertIn("rejected by user", msg["content"])

    def test_run_python_file_delegates_to_run_in_sandbox_and_truncates(self) -> None:
        long_stdout = "A" * 9000
        mock_res = SandboxResult(mode_used="docker", returncode=0, stdout=long_stdout, stderr="")
        with patch("functions.run_python_file.run_in_sandbox", return_value=mock_res) as mock_sandbox:
            out = run_python_file("./calculator", "main.py", args=["3 + 5"], sandbox_mode="docker")

        mock_sandbox.assert_called_once()
        kwargs = mock_sandbox.call_args.kwargs
        self.assertEqual(kwargs["mode"], "docker")
        self.assertEqual(kwargs["timeout"], 30)
        self.assertEqual(kwargs["command"][1:], ["main.py", "3 + 5"])
        self.assertIn("[output truncated]", out)
        self.assertLessEqual(len(out), 8000)

    def test_call_function_injects_sandbox_mode_into_run_python_file(self) -> None:
        tc = SimpleNamespace(
            id="call_run_py",
            function=SimpleNamespace(
                name="run_python_file",
                arguments=json.dumps({"file_path": "main.py", "args": ["2 + 2"]}),
            ),
        )
        with patch("call_function.function_map", {"run_python_file": lambda **kw: json.dumps(kw)}):
            msg = call_function(tc, working_directory="./calculator", sandbox_mode="docker")
        dispatched = json.loads(msg["content"])
        self.assertEqual(dispatched["sandbox_mode"], "docker")
        self.assertEqual(dispatched["working_directory"], "./calculator")

    def test_build_test_command_uses_pytest_for_docker(self) -> None:
        cmd = _build_test_command("./calculator", "tests.py", "auto", use_docker=True)
        self.assertEqual(cmd[1:4], ["-m", "pytest", "-v"])
        self.assertEqual(cmd[-1], "tests.py")


class TestBoundedRecoveryAndTelemetry(unittest.TestCase):
    def test_prune_messages_compresses_old_tool_outputs(self) -> None:
        msgs: list[dict] = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "task"},
            {"role": "tool", "content": "X" * 1500},
        ]
        for i in range(6):
            msgs.append({"role": "user", "content": f"recent-{i}"})

        pruned = _prune_messages(msgs, keep_tail=6)
        self.assertEqual(len(pruned), len(msgs))
        self.assertIn("[pruned 1500 chars", pruned[2]["content"])

    def test_save_run_report_generates_unique_files_and_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t1 = RunTelemetry(
                task="t1",
                repo=tmp,
                model="m",
                sandbox_mode="local",
                sandbox_backend="local",
                repair_attempts=2,
                resolved_on_attempt=2,
                failure_category="runtime",
            )
            t2 = RunTelemetry(task="t2", repo=tmp, model="m", sandbox_mode="local")
            p1 = save_run_report(t1, output_dir=tmp)
            p2 = save_run_report(t2, output_dir=tmp)
            self.assertNotEqual(p1, p2)
            with open(p1, "r", encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved["repair_attempts"], 2)
            self.assertEqual(saved["resolved_on_attempt"], 2)
            self.assertEqual(saved["failure_category"], "runtime")
            self.assertEqual(saved["sandbox_backend"], "local")

    def test_stops_after_max_repair_attempts_and_generates_failure_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "test_fail.py"), "w", encoding="utf-8") as f:
                f.write(
                    "import unittest\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_f(self): self.assertEqual(1, 2)\n"
                )

            tc = SimpleNamespace(
                id="call_test",
                function=SimpleNamespace(name="run_tests", arguments="{}"),
            )

            class FakeCompletions:
                def create(self, **kwargs):
                    if kwargs.get("tools") is None:
                        return SimpleNamespace(
                            choices=[
                                SimpleNamespace(
                                    message=SimpleNamespace(
                                        tool_calls=None,
                                        content="Failure Root Cause Report: Assertion 1 != 2 persisted.",
                                    )
                                )
                            ],
                            usage=SimpleNamespace(prompt_tokens=5, completion_tokens=5, total_tokens=10),
                        )
                    return SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[tc], content=None))],
                        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=5, total_tokens=10),
                    )

            class FakeOpenAI:
                def __init__(self, **kwargs) -> None:
                    self.chat = SimpleNamespace(completions=FakeCompletions())

            events: list[dict] = []
            with patch("main.OpenAI", FakeOpenAI), patch.dict(
                os.environ, {"OPENROUTER_API_KEY": "test-key"}
            ):
                telemetry = run_agent(
                    user_prompt="Fix test_fail.py",
                    repo=tmp,
                    sandbox_mode="local",
                    max_turns=10,
                    max_repair_attempts=3,
                    save_report=False,
                    event_callback=events.append,
                )

            self.assertEqual(telemetry.status, "failed_max_retries")
            self.assertEqual(telemetry.repair_attempts, 3)
            self.assertIn("Failure Root Cause Report", telemetry.final_response)
            self.assertIn("failure_report", [e["type"] for e in events])


class TestBenchmarkHarness(unittest.TestCase):
    def test_benchmark_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_json = os.path.join(tmp, "summary.json")
            results = evaluate_suite(mode="dry-run", sandbox_mode="local", output_json=out_json)
            self.assertEqual(len(results), len(BENCHMARK_CASES))
            self.assertTrue(all(r.failed_before and r.passed_after for r in results))
            self.assertTrue(os.path.isfile(out_json))


if __name__ == "__main__":
    unittest.main()
