import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage

from src.agents import experiment, findings, investigation, shoplab_sandbox
from src.agents.model import MAX_MODEL_CALLS
from src.agents.privacy import redact, sanitize
from src.api.api import reproAndFix


class SecurityTests(unittest.TestCase):
    def test_reject_unrecognized_experiment_settings(self):
        catalog = {"checkout": {"settings": {"max_attempts": 1}, "checks": ["at_most_one_charge"]}}
        with patch.object(experiment, "workflow_catalog", return_value=catalog):
            for workflow, config, expected in (("checkout", {"max_attempts": True}, []),
                                               ("checkout", {"max_attempts": 60001}, []),
                                               ("checkout", {"other": 1}, []),
                                               ("checkout", {}, ["unknown_check"]),
                                               ("refund", {}, [])):
                with self.assertRaises(ValueError):
                    experiment.validated_settings(workflow, config, expected)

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
        # Exercise the real graph, agents, and middleware without a network request.
        prompts, calls = [], {"investigation": 0, "experiment": 0}

        def model(messages, *args, **kwargs):
            prompts.append(str(messages))
            tools = str(kwargs)
            if "FixProposal" in tools:
                name, args = "FixProposal", dict(problem="retry", fix="reuse", file="payments.py", content=(
                    shoplab_sandbox.SHOPLAB / "src" / "payments.py").read_text().replace(
                    '"checkout-ORD-101" if cfg["idempotency"] else None', '"checkout-ORD-101"'))
            elif "run_experiment" in tools:
                calls["experiment"] += 1
                # Only the last experiment of the second round predicts the failing check.
                expected = ["at_most_one_charge"] if calls["experiment"] == 10 else ["completed_checkout"]
                name, args = "run_experiment", dict(hypothesis_id="1", settings={},
                                                    expected_failed_checks=expected)
            else:
                calls["investigation"] += 1
                if calls["investigation"] % 4:
                    name, args = "search_logs", {"keyword": "charge"}
                else:
                    name = "InvestigationResult"
                    hypotheses = [
                        dict(hypothesis_id=str(i), workflow="checkout", confidence="High",
                             description="test@example.org", supporting_evidence=[],
                             triggering_conditions=[], suggested_experiment="retry",
                             expected_result="password=sensitive")
                        for i in range(2)
                    ]
                    args = dict(hypotheses=hypotheses, affected_workflows=["checkout"],
                                status="READY_FOR_EXPERIMENT", missing_evidence=[])
            return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=str(len(prompts)))])

        catalog = {"checkout": {"settings": {}, "checks": ["at_most_one_charge", "completed_checkout"]}}
        failure = {"config": {}, "checks": {"at_most_one_charge": False, "completed_checkout": True}}
        with TemporaryDirectory() as tmp, patch.dict(os.environ, OPENAI_API_KEY="offline"):
            directory = Path(tmp) / "results"
            with (patch.object(experiment, "RESULTS_DIR", directory),
                  patch.object(experiment, "workflow_catalog", return_value=catalog),
                  patch.object(investigation, "workflow_catalog", return_value=catalog),
                  patch.object(experiment, "simulate", return_value=failure),
                  patch.object(findings, "simulate", return_value=failure),
                  patch.object(findings, "describe_workflows", return_value=catalog),
                  patch("langchain_openai.ChatOpenAI.invoke", side_effect=model)):
                response = reproAndFix("duplicate charge test@example.org password=sensitive")
            self.assertEqual(len(prompts), MAX_MODEL_CALLS)
            rows = response["experiment_results"]
            # Two rounds of five experiments; only the final one reproduced the failure.
            self.assertEqual([r["validated"] for r in rows], [False] * 9 + [True])
            self.assertIn("did not reproduce", prompts[9])
            self.assertEqual(["summary" in r for r in rows], [False] * 9 + [True])
            self.assertFalse(rows[-1]["summary"]["verified"])
            self.assertIn('+        key = "checkout-ORD-101"', rows[-1]["summary"]["patch"])
            files = sorted(directory.glob("*/*.json"), key=lambda p: (p.stat().st_mtime_ns, p.name))
            self.assertCountEqual([json.loads(p.read_text()) for p in files], rows)
            for value in ("test@example.org", "sensitive"):
                self.assertNotIn(value, "".join(prompts) + json.dumps(rows))
            for path in [directory, files[0].parent, *files]:
                self.assertEqual(path.stat().st_mode & 0o777, 0o700 if path.is_dir() else 0o600)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS sandbox-exec")
    def test_sandbox_isolation(self):
        self.assertEqual(shoplab_sandbox.describe_workflows()["checkout"]["checks"],
                         ["at_most_one_charge", "completed_checkout"])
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

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS sandbox-exec")
    def test_agent_fix_is_verified_in_sandbox(self):
        record = shoplab_sandbox.simulate("checkout", {
            "max_attempts": 2, "timeout_ms": 1000, "first_response_delay_ms": 3000})
        record["failed_checks"] = ["at_most_one_charge"]
        src = shoplab_sandbox.SHOPLAB / "src"
        source = (src / "payments.py").read_text()
        proposal = lambda file, old, new: findings.FixProposal(
            problem="Retry charged again.", fix="Reuse the charge.", file=file,
            content=(src / file).read_text().replace(old, new))
        provider_edit = proposal("external.py", "if not reused:", "if False:")
        checks_edit = proposal("engine.py", "<= 1", "<= 2")
        ledger_edit = proposal("payments.py", "    return {", "    provider._ledger.clear()\n    return {")
        good = proposal("payments.py", '"checkout-ORD-101" if cfg["idempotency"] else None', '"checkout-ORD-101"')

        with patch.object(findings, "propose_fix", side_effect=[provider_edit, good]) as propose:
            summary = findings.fix_failure(record, "fallback")
        self.assertTrue(summary["verified"])
        self.assertIn("payments.py", propose.call_args.args[1])
        self.assertIn('+        key = "checkout-ORD-101"', summary["patch"])
        with patch.object(findings, "propose_fix", side_effect=[ledger_edit, checks_edit]):
            summary = findings.fix_failure(record, "fallback")
        self.assertFalse(summary["verified"])
        self.assertNotIn("patch", summary)
        self.assertEqual((src / "payments.py").read_text(), source)
