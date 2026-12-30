# ReproIQ

ReproIQ takes an incident description, tries to reproduce the failure in [ShopLab](ShopLab/src), and has the model propose a code change. It tests the patch in a temporary copy of ShopLab using the same settings that triggered the failure. The original source stays unchanged.

ShopLab is a local e-commerce simulator with synthetic logs. It models checkout, price updates, and inventory reservations. No real orders or payments are involved.

![alt text](image.png)
## Example — Duplicate payment

Choose **Use example** in the web app or enter the following report, then select **Submit incident**.

> I got a duplicate charge while paying for my items

- **Investigation result:** The partial logs showed a payment timeout. The agent hypothesized that the first payment went through before checkout received confirmation and that the retry created a second charge. The logs alone did not confirm both charges.
- **Experiment result:** A sandbox run reproduced the failure: checkout completed, but two $24.99 charges totaled $49.98.
- **Fix result:** The model proposed a change to [ShopLab/src/payments.py](ShopLab/src/payments.py). With the patch, the same run passed every check. Each workflow also passed with its default settings.

The model writes the patch for each run, so it can vary between runs. In one sample run, the model sent an idempotency key on every payment attempt. The payment provider then returned the first charge instead of charging again:

```diff
-        key = "checkout-ORD-101" if cfg["idempotency"] else None
+        key = "checkout-ORD-101"  # Always use an idempotency key
```

Passing the checks doesn't guarantee a patch is correct, so review each patch before using it.

**Final output:** `POST /api/incidents` returns JSON with `experiment_results`. The investigation result stays internal to the workflow. The UI uses the experiment findings to show **What went wrong**, the **Recommended fix**, and whether the patch passed verification. When a diff is available, select **Download patch** to review it locally.

This example demonstrates one possible cause in the simulator. A real payment integration would also need to handle retries across separate requests.

## Architecture

![ReproIQ architecture showing investigation, shared state, controlled experiments, and a proposed fix](src/systemdesign/img/design_final.png)

The diagram shows the broader design. The [current graph](src/graph.py) uses the bundled ShopLab repository. If no experiment reproduces the failure, the graph sends the results back to investigation for one more round. Custom GitHub repositories and regression-test saving are outside the active workflow.

1. The [investigation agent](src/agents/investigation.py) decides which logs to search and which source files to read. It ranks hypotheses and records missing evidence. ShopLab reports the available workflows and their business checks, so the prompt doesn't describe ShopLab. In a second round, the agent also gets the earlier experiments that didn't reproduce the failure.
2. The [experiment agent](src/agents/experiment.py) chooses which hypothesis to test and which settings to use. It can read ShopLab source and run workflows in the sandbox. A run reproduces a hypothesis when exactly the predicted checks fail. If a run doesn't reproduce it, the agent revises its settings or tries another hypothesis.
3. For the first validated failure, the [fix step](src/agents/findings.py) asks the model to rewrite one ShopLab workflow file. Fixes can't edit [engine.py](ShopLab/src/engine.py), which defines the business checks, or [external.py](ShopLab/src/external.py), which simulates outside services such as the payment provider. They also can't add imports or read those services' internal records. The checks use those records, so a patch can't pass by changing the values the workflow reports.
4. The fix step applies the patch to a temporary copy of ShopLab. It reruns the settings that reproduced the failure and each workflow's default settings. If a check fails, the model gets the reason and one more attempt. The UI reports whether the checks passed.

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

**Experiment agent:** The [experiment node](src/agents/experiment.py#L138) returns dictionaries, not a Pydantic result model. `?` marks fields that are present only when the corresponding step produces them.

```text
Experiment node output
  failure_reproduced: bool
  experiment_results: list[dict]
    hypothesis_id: str
    confidence: "High" | "Medium" | "Low"
    workflow: str
    description: str
    expected_result: str
    expected_failed_checks: list[str]
    config?: dict                  # Sandbox settings
    result?: dict                  # Workflow-specific outcome
    checks?: dict[str, bool]
    events?: list[dict]
    failed_checks?: list[str]
    validated: bool                # Actual and predicted failed checks match
    error?: str
    summary?: dict                 # Added to the first reproduced failure
      problem: str
      fix: str
      verified: bool
      file?: str
      patch?: str
      verification?: str       # Verification result or rejection reason
```

The [API](src/api/api.py#L12) returns only `{"experiment_results": [...]}`, which includes the experiments from every round. Both `investigation_result` and `failure_reproduced` stay in the workflow state.

Each incident uses at most 20 model calls. Each round allows 4 investigation calls and 5 experiment calls, with 2 rounds at most. Fix proposals can use 2 more calls.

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

Use synthetic incident descriptions. ReproIQ masks common sensitive patterns before model calls, but the model provider still receives incident text, selected evidence and ShopLab source code. Keep credentials, personal information, and production data out of reports. Local experiment results are excluded from Git.

Run the security checks and build the frontend from the repository root.

```bash
.venv/bin/python -B -m unittest discover -s tests -v
npm run build --prefix src/web
```
