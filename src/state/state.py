from pydantic import BaseModel
from typing import Literal, TypedDict


class Hypothesis(BaseModel):
    hypothesis_id: str
    description: str
    workflow: str
    supporting_evidence: list[str]
    triggering_conditions: list[str]
    confidence: Literal["High", "Medium", "Low"]
    suggested_experiment: str
    expected_result: str


class InvestigationResult(BaseModel):
    affected_workflows: list[str]
    hypotheses: list[Hypothesis]
    missing_evidence: list[str]
    status: Literal[
        "READY_FOR_EXPERIMENT",
        "INSUFFICIENT_EVIDENCE"
    ]

class ReproIQState(TypedDict, total=False):
    incident_summary: str
    repository: str
    investigation_result: InvestigationResult
    experiment_results: list[dict]
    failure_reproduced: bool
    iteration_count: int
