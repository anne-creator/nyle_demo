# Ground Truth Sandbox (Stage 0)

Buildable Phase 0 implementation of the controlled ground truth sandbox described in
`merged_product_docs/stage_0_actionable_spec.md`.

## What this is

A closed loop that exercises the planning agent end to end:

```
agent reads visible fake business data
  -> agent generates structured hierarchical plan
  -> simulator produces simulated_actual using hidden ground truth
  -> evaluator scores the plan
  -> batch runner compares agent versions
```

No real Amazon integrations, no real seller execution, no Neo4j, no production
observability. Those belong to later stages.

## Layout

```
ground_truth_sandbox/
  cases/                      authored business scenarios (visible + hidden)
  sandbox/                    fake API, simulator, evaluator, batch runner
  agent/                      agent v0 (orchestrator, tools, plan schema, prompts)
  outputs/runs/<run_id>/      per run artifacts (plan, trace, score, summary)
  config/settings.py          provider switch + run config (reads .env)
  .env.example                example env file
  requirements.txt
```

## Quick start

On macOS, `pip3` and `python3` often belong to **different** Python installs (for
example Apple’s 3.9 vs Homebrew’s current `python`). Use **`python`** (Homebrew)
for creating the venv and running the batch, not **`python3`** (often `/usr/bin`).

Homebrew’s Python is **PEP 668** “externally managed”: `pip install` into that
interpreter is blocked (`externally-managed-environment`). Install dependencies
**inside a virtualenv** instead.

1. Create a venv and install deps (from the repo root):

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

   `python` here should be the one you want (e.g. `which python` shows Homebrew
   under `/opt/homebrew/...`). If needed, call it by full path, e.g.
   `/opt/homebrew/opt/python@3.14/bin/python3.14 -m venv .venv`.

2. Copy the env template and fill the keys you actually have:

   ```bash
   cp .env.example .env
   ```

   Set `LLM_PROVIDER` to one of `anthropic`, `openai`, `gemini`, `mock`. The
   mock provider needs no key and produces a deterministic plan per case so
   the rest of the loop (validate, simulate, score) can run offline.

3. Run the batch (with the venv activated, or using the same `python` as in step 1):

   ```bash
   python -m sandbox.batch_runner \
     --agent-version v0_sonnet46_t0_8tools \
     --cases cases/ \
     --output outputs/runs/
   ```

4. Inspect outputs under `outputs/runs/<run_id>/`. Each case directory holds
   `plan.json`, `trace.jsonl`, `simulated_actual.json`, `score.json`,
   `result.json`. The run root holds `agent_config.json` and `summary.jsonl`.

## Provider switch

`config/settings.py` reads `LLM_PROVIDER` from `.env` and dispatches to one of
four backends (Anthropic, OpenAI, Gemini, mock). The agent v0 orchestrator
calls a common `Provider.run_tool_loop(...)` so the rest of the pipeline does
not care which model produced the plan. Provider, model snapshot, temperature,
and prompt hash are all recorded in `agent_config.json` for reproducibility.

## Determinism

The simulator is fully deterministic (rule based interpreter, no LLM, no
randomness, no clock reads). Two simulator runs on the same plan + same hidden
ground truth must be byte equal. The evaluator's deterministic sub_scores are
reproducible across runs; only the LLM judged sub_scores (diagnosis_score and
the qualitative half of evidence_score) can drift, and they run at temperature 0.

## Definition of done

See Section 2 of `stage_0_actionable_spec.md`. This implementation covers the
full Stage 0 checklist: 3 cases, fake API isolation of hidden truth, agent v0
baseline locked and recorded, hierarchical plan output, plan validator,
deterministic simulator, 7 dimension scoring, tool trace, batch runner with
per case `result.json` and aggregate `summary.jsonl`.
