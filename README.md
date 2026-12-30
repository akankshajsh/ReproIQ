# ReproIQ

ReproIQ takes an incident description, tries to reproduce the failure in [ShopLab](ShopLab/src), and shows a proposed code change. It tests the patch in a temporary copy of ShopLab using the same settings that triggered the failure. The original source stays unchanged.

ShopLab is a local e-commerce simulator with synthetic logs. It models checkout, price updates, and inventory reservations. No real orders or payments are involved.

![alt text](image.png)
## Example — Duplicate payment

Choose **Use example** in the web app or enter the following report, then select **Submit incident**.

> I got a duplicate charge while paying for my items

- **Investigation result:** The partial logs showed a payment timeout. The agent hypothesized that the first payment went through before checkout received confirmation and that the retry created a second charge. The logs alone did not confirm both charges.
- **Experiment result:** A sandbox run reproduced the failure: checkout completed, but two $24.99 charges totaled $49.98. With the proposed patch, the same run completed with one $24.99 charge.

The proposed change in [ShopLab/src/payments.py](ShopLab/src/payments.py) reuses the first charge on subsequent attempts within the same checkout.

```diff
-        reused = cfg["idempotency"] and bool(charges)
+        reused = bool(charges)
```

| Sandbox outcome | Original | Patched copy |
| --- | ---: | ---: |
| Charges | 2 | 1 |
| Total charged | $49.98 | $24.99 |
| Checkout completed | Yes | Yes |

**Final output:** `POST /api/incidents` returns JSON with `experiment_results`. The investigation result stays internal to the workflow. The UI uses the experiment findings to show **What went wrong**, the **Recommended fix**, and whether the patch passed verification. When a diff is available, select **Download patch** to review it locally.

This example demonstrates one possible cause in the simulator. A real payment integration would also need to handle retries across separate requests.

## Architecture

![ReproIQ architecture showing investigation, shared state, controlled experiments, and a proposed fix](src/systemdesign/img/design_final.png)

The diagram shows the broader design. The [current graph](src/graph.py) runs one investigation stage followed by one experiment stage, using the bundled ShopLab repository. Custom GitHub repositories, automatic reinvestigation, and regression-test saving are outside the active workflow.

1. The [investigation agent](src/agents/investigation.py) searches partial synthetic logs and reads relevant source files. It ranks hypotheses and records missing evidence.
2. The [experiment agent](src/agents/experiment.py) tests up to three hypotheses in confidence order. It compares the predicted failures with ShopLab’s business checks.
3. For a validated failure, [patch verification](src/agents/findings.py) applies a predefined ShopLab edit to a temporary copy and reruns the workflow. The UI reports whether the checks passed.

### Agent output models

**Investigation agent:** Writes the Pydantic [`InvestigationResult`](src/state/state.py#L16) to `investigation_result` in the workflow state.

```text
InvestigationResult
  affected_workflows: list[str]
  hypotheses: list[Hypothesis]
    hypothesis_id: str
    description: str
    workflow: str
    supporting_evidence: list[str]
    triggering_conditions: list[str]
    confidence: "High" | "Medium" | "Low"
    suggested_experiment: str
    expected_result: str
  missing_evidence: list[str]
  status: "READY_FOR_EXPERIMENT" | "INSUFFICIENT_EVIDENCE"
```

**Experiment agent:** The [experiment node](src/agents/experiment.py#L128) returns dictionaries, not a Pydantic result model. `?` marks fields that are present only when the corresponding step produces them.

```text
Experiment node output
  failure_reproduced: bool
  experiment_results: list[dict]
    hypothesis_id: str
    confidence: "High" | "Medium" | "Low"
    workflow: str
    expected_result: str
    expected_failed_checks?: list[str]
    config?: dict                  # Sandbox settings
    result?: dict                  # Workflow-specific outcome
    checks?: dict[str, bool]
    events?: list[dict]
    failed_checks?: list[str]
    validated: bool                # Actual and predicted failed checks match
    error?: str
    summary?: dict                 # Added when the predicted failure is reproduced
      problem: str
      fix: str
      verified: bool
      file?: str
      patch?: str
      verification?: str
```

The [API](src/api/api.py#L12) returns only `{"experiment_results": [...]}`. Both `investigation_result` and `failure_reproduced` stay in the workflow state.

## Tech stack

| Layer | Technology |
| --- | --- |
| Web UI | React, TypeScript, Vite |
| API | Python 3.12, WSGI, JSON over HTTP |
| Agent orchestration | LangChain, LangGraph, Pydantic |
| Model | GPT-4o through OpenAI or OpenRouter |
| Simulation and storage | Python, macOS `sandbox-exec`, JSONL logs, JSON experiment results |

## Run locally

Use macOS with `/usr/bin/sandbox-exec`, Python 3.12, `uv`, Node.js 22.12 or newer, and npm. Run the setup commands from the repository root.

```bash
uv venv --python 3.12
uv pip sync --require-hashes requirements.lock
npm ci --prefix src/web
```

Set either `OPENAI_API_KEY` or `OPENROUTER_API_KEY` in your shell or a local, untracked `.env` file at the project root. OpenAI takes precedence if both keys are set. Live investigations use model credits.

**Terminal 1 — Start the API**

```bash
.venv/bin/python -m src.api.api
```

**Terminal 2 — Start the web app**

```bash
npm run dev --prefix src/web -- --host 127.0.0.1
```

Open [ReproIQ](http://127.0.0.1:5173) or use the local URL printed by Vite. The frontend forwards API requests to port 8000.

## Privacy and testing

Use synthetic incident descriptions. ReproIQ masks common sensitive patterns before model calls, but the model provider still receives incident text and selected evidence. Keep credentials, personal information, and production data out of reports. Local experiment results are excluded from Git.

Run the security checks and build the frontend from the repository root.

```bash
.venv/bin/python -B -m unittest discover -s tests -v
npm run build --prefix src/web
```
