import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage

from src.agents import experiment, investigation, shoplab_sandbox
from src.agents.model import MAX_MODEL_CALLS
from src.agents.privacy import redact, sanitize
from src.api.api import reproAndFix


class SecurityTests(unittest.TestCase):
    def test_reject_unrecognized_experiment_settings(self):
        with patch.object(experiment, "workflow_defaults", return_value={"checkout": {"max_attempts": 1}}):
            for config in ({"max_attempts": True}, {"max_attempts": 6}, {"other": 1}):
                plan = experiment.ExperimentPlan(config_json=json.dumps(config), expected_failed_checks=[])
                with self.assertRaises(ValueError):
                    plan.overrides("checkout")

    def test_no_host_import_and_relative_paths(self):
        self.assertFalse(any(m.startswith("ShopLab.src") for m in sys.modules))
        paths = investigation.search_repo.invoke({"summary": "checkout"})
        self.assertIn("payments.py", paths)
        self.assertTrue(all(not Path(name).is_absolute() for name in paths))
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / "src"
            source.mkdir()
            outside = root / "outside.py"
            outside.write_text("checkout")
            (source / "link.py").symlink_to(outside)
            with patch.object(investigation, "SOURCE_DIR", source):
                for name in ("../outside.py", str(outside), "link.py"):
                    self.assertNotIn("checkout", investigation.read_source.invoke({"file": name}))
                self.assertEqual(investigation.search_repo.invoke({"summary": "checkout"}), [])

    def test_sensitive_values(self):
        for value in ("test@example.org", "4242 4242 4242 4242", "123-45-6789",
                      "+1 555-555-0100", "192.0.2.10", "sk-testvalue12345678",
                      "/Users/example/project/config", "Bearer testvalue1234"):
            self.assertNotIn(value, redact(value))
        self.assertNotIn("4242", redact("card number: 4242 4242 4242 4242"))
        self.assertNotIn("sensitive", redact("OPENAI_API_KEY=sensitive"))
        self.assertNotIn("sensitive", json.dumps(sanitize({"api_key": "sensitive"})))
        self.assertNotIn("sensitive", redact("password='sensitive data'"))
        self.assertEqual(redact("ORD-101 checkout payment.timeout"), "ORD-101 checkout payment.timeout")

    def test_request_budget_and_storage(self):
        # Exercise the real graph and middleware without a network request.
        prompts = []

        def model(messages, *args, **kwargs):
            prompts.append(str(messages))
            turn = len(prompts)
            if turn <= 3:
                name, args = "search_logs", {"keyword": "charge"}
            elif turn == 4:
                name = "InvestigationResult"
                hypotheses = [
                    dict(hypothesis_id=str(i), workflow="checkout", confidence=confidence,
                         description="test@example.org", supporting_evidence=[],
                         triggering_conditions=[], suggested_experiment="retry",
                         expected_result="password=sensitive")
                    for i, confidence in enumerate(["Low", "High", "Medium", "High", "Low"])
                ]
                args = dict(hypotheses=hypotheses, affected_workflows=["checkout"],
                            status="READY_FOR_EXPERIMENT", missing_evidence=[])
            else:
                name, args = "ExperimentPlan", dict(config_json="{}", expected_failed_checks=[])
            return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=str(turn))])

        with TemporaryDirectory() as tmp, patch.dict(os.environ, OPENAI_API_KEY="offline"):
            directory = Path(tmp) / "results"
            with (patch.object(experiment, "RESULTS_DIR", directory),
                  patch.object(experiment, "workflow_defaults", return_value={"checkout": {}}),
                  patch.object(experiment, "simulate", return_value={"checks": {"completed_checkout": True}}),
                  patch("langchain_openai.ChatOpenAI.invoke", side_effect=model)):
                response = reproAndFix("duplicate charge test@example.org password=sensitive")
            self.assertEqual(len(prompts), MAX_MODEL_CALLS)
            rows = response["experiment_results"]
            self.assertEqual([r["hypothesis_id"] for r in rows], ["1", "3", "2"])
            files = sorted(directory.glob("*/*.json"))
            self.assertEqual([json.loads(p.read_text()) for p in files], rows)
            for value in ("test@example.org", "sensitive"):
                self.assertNotIn(value, "".join(prompts) + json.dumps(rows))
            for path in [directory, files[0].parent, *files]:
                self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS sandbox-exec")
    def test_sandbox_isolation(self):
        self.assertIn("checkout", shoplab_sandbox.describe_workflows())
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src = root / "src"
            src.mkdir()
            (root / "private.txt").write_text("private")
            (src / "__init__.py").touch()
            (src / "__main__.py").write_text("""
def main():
    for filename, mode in [('private.txt', 'r'), ('src/new.txt', 'w')]:
        try:
            open(filename, mode).close()
        except PermissionError:
            continue
        raise AssertionError("unexpected file access")
    print('{}')
""")
            self.assertEqual(shoplab_sandbox._run(root, "describe"), {})
