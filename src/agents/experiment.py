import json
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from langchain.tools import tool
from openai import RateLimitError
from pydantic import BaseModel

from src.agents.findings import summarize_failure
from src.agents.model import MAX_EXPERIMENTS, llm
from src.agents.privacy import sanitize
from src.agents.shoplab_sandbox import ROOT, describe_workflows, simulate
from src.state.state import Hypothesis, ReproIQState


class ExperimentPlan(BaseModel):
    config_json: str
    expected_failed_checks: list[str]

    def overrides(self, workflow: str) -> dict:
        defaults = workflow_defaults()[workflow]
        config = json.loads(self.config_json)
        if not isinstance(config, dict) or not set(self.expected_failed_checks) <= set(CHECKS[workflow]):
            raise ValueError("Invalid experiment plan")
        for name, value in config.items():
            if name not in defaults or type(value) is not type(defaults[name]):
                raise ValueError("Unknown setting or invalid type")
            if type(value) is int and not 0 <= value <= 60000:
                raise ValueError("Invalid numeric setting")
        if not 1 <= config.get("max_attempts", 1) <= 5:
            raise ValueError("Invalid attempt limit")
        return config


@tool
def run_experiment(workflow: str, overrides: dict) -> dict:
    """Run a ShopLab workflow with JSON overrides in a fresh sandbox."""
    return simulate(workflow, overrides)


@tool
def validate_result(checks: dict[str, bool], expected_failed_checks: list[str]) -> dict:
    """Check whether exactly the predicted business rules failed."""
    failed = sorted(name for name, passed in checks.items() if not passed)
    return {"failed_checks": failed,
            "validated": bool(checks) and failed == sorted(set(expected_failed_checks))}


@tool
def save_regression_test(result: dict) -> str:
    """Save a unittest from an experiment result with a validated failure."""
    workflow = result.get("workflow")
    if workflow not in CHECKS or not result.get("validated") or not result.get("failed_checks"):
        return "No validated failure to save."

    directory = ROOT / "ShopLab" / "tests"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"test_{workflow}_{uuid4().hex}.py"
    path.write_text(f"""import unittest

from src.agents.shoplab_sandbox import simulate


class RegressionTest(unittest.TestCase):
    def test_{workflow}(self):
        checks = simulate({workflow!r}, {result["config"]!r})["checks"]
        for name in {CHECKS[workflow]!r}:
            self.assertTrue(checks[name], name)
""", encoding="utf-8")
    return path.relative_to(ROOT).as_posix()


PRIORITY = {"High": 0, "Medium": 1, "Low": 2}
CHECKS = {
    "checkout": ["at_most_one_charge", "completed_checkout"],
    "price_update": ["price_consistent"],
    "place_order": ["stock_consistent"],
}
RESULTS_DIR = ROOT / "experiment_results"


def private_directory(directory: Path):
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Expected a private experiment directory")
    directory.chmod(0o700)


def save_result(path: Path, record: dict):
    # NamedTemporaryFile creates a private file before any data is written.
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        json.dump(sanitize(record), tmp, indent=2)
    Path(tmp.name).replace(path)


@lru_cache(maxsize=1)
def workflow_defaults() -> dict:
    defaults = describe_workflows()
    if not isinstance(defaults, dict) or set(defaults) != set(CHECKS):
        raise ValueError("Unexpected ShopLab workflow description")
    for settings in defaults.values():
        if not isinstance(settings, dict) or any(type(v) not in (bool, int) for v in settings.values()):
            raise ValueError("Invalid ShopLab defaults")
    return defaults


def plan_experiment(hypothesis: Hypothesis) -> ExperimentPlan:
    workflow = hypothesis.workflow
    if workflow not in CHECKS:
        raise ValueError(f"Unsupported workflow: {workflow}")
    defaults = sanitize(workflow_defaults()[workflow])
    details = json.dumps(sanitize(hypothesis.model_dump()))
    return llm.with_structured_output(ExperimentPlan, method="function_calling").invoke(
        "Reproduce the hypothesized failure in ShopLab. Choose settings that trigger "
        "the symptom, not settings that prevent it. Return JSON overrides "
        "as config_json using only the provided settings and types. Predict exactly "
        "which checks should fail for the expected result, or [] if all should pass. "
        "Only checkout supports retries (1-5 attempts). A timeout requires first_response_delay_ms > timeout_ms. "
        "Retry requires multiple attempts. Idempotency reuses an existing charge on retry. "
        "For other workflows, use only the boolean flags listed in their defaults. "
        f"Defaults: {defaults}. Checks: {CHECKS[workflow]}. "
        f"Hypothesis: {details}"
    )


def experiment_node(state: ReproIQState) -> dict:
    """Run each hypothesis in confidence order and retain its validation."""
    investigation = state["investigation_result"]
    if state["repository"] != "ShopLab" or investigation.status != "READY_FOR_EXPERIMENT":
        return {"experiment_results": [], "failure_reproduced": False}

    results = []
    directory = RESULTS_DIR / uuid4().hex
    private_directory(RESULTS_DIR)
    private_directory(directory)
    ranked = sorted(investigation.hypotheses, key=lambda h: PRIORITY[h.confidence])
    for h in ranked[:MAX_EXPERIMENTS]:
        path = directory / f"{len(results) + 1:03}.json"
        record = {"hypothesis_id": h.hypothesis_id, "confidence": h.confidence,
                  "workflow": h.workflow, "expected_result": h.expected_result}
        try:
            plan = plan_experiment(h)
            record["expected_failed_checks"] = plan.expected_failed_checks
            record.update(run_experiment.invoke({
                "workflow": h.workflow, "overrides": plan.overrides(h.workflow)
            }))
            save_result(path, record)
            record.update(validate_result.invoke({
                "checks": record["checks"], "expected_failed_checks": plan.expected_failed_checks
            }))
        except RateLimitError:
            raise
        except Exception as exc:
            record.update(validated=False, error=type(exc).__name__)
        if record["validated"] and record["failed_checks"]:
            record["summary"] = summarize_failure(record)
        results.append(sanitize(record))
        save_result(path, record)

    reproduced = any(r["validated"] and r["failed_checks"] for r in results)
    return {"experiment_results": results, "failure_reproduced": reproduced}
