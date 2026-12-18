# UC1 release and rollback

How a change to UC1 is released, what has to pass first, and how each part is put back if a release goes wrong. Brief §3.12: "Regression: evaluation pipeline run before each release; rollback path". Phase 4 P9; handoff `2026-12-17-phase4-evaluation`.

## What gets released

UC1 has five parts that change on their own. Each one carries a version, and the audit ledger records which version did what.

| Part | Where it lives | Version shown by | Released with |
|---|---|---|---|
| Infrastructure | `infra/main.bicep`, `infra/main.bicepparam` | deployment name `core-<date>-<time>` (02 Environment and Setup Log) | `az deployment group what-if`, then `create` |
| Tools (`func-tools`) | `src/tools/`, `func-tools/` | `TOOL_VERSION` (`src/tools/contracts.py`); `/api/openapi.json`; `tool_version` on every ledger tool row | build-folder publish (`func-tools/README.md`) |
| Intake API (`func-intake`) | `src/intake/`, `func-intake/` | the git commit published | build-folder publish (`func-intake/README.md`) |
| Agents (`uc1-agent`) | `src/agents/`, `prompts/` | agent version (Foundry) and image tag = git commit; prompt ID and version on every model-call row | `infra/agent/deploy_agent.py push`, then `deploy` |
| Officer copilot | Copilot Studio, exported to `powerplatform/` | instructions version (`powerplatform/copilot/instructions.md`) | edited in place in the test pane (D-004) |

Prompts are pinned in the agent code (for example `ASSESS = ("compliance.assess", "1.0.0")` in `src/agents/compliance.py`) and must also be registered in `config.prompt_versions` (D-072). A prompt therefore changes only with an agent release, and the ledger refuses a prompt that isn't registered.

## Before every release: the gate

1. **Offline tests.** `python -m pytest`: 1,130 tests, no Azure. CI runs them on every push (`.github/workflows/tests.yml`) after rebuilding all data from the seed.
2. **Live evaluations the change touches** (each has a cost and a stop point; see `docs/logs/06 Evaluation Log.md` for the commands):

   | Change | Run |
   |---|---|
   | Reading documents | `eval/extraction_eval.py` |
   | Rules search | `eval/retrieval_baseline.py` |
   | A prompt or the agents | `eval/agent_runs.py` (hosted), `eval/consistency_runs.py`, `eval/fairness_runs.py`, `eval/groundedness.py`, `eval/redteam_runs.py` |
   | Speed | `eval/perf_report.py`, and for load `eval/load_test.py` |

   Each run writes a results file to `eval/results/`, and the file is committed with the change.
3. **The regression gate.** `python -m eval.gate` reads the newest results file of each kind and checks it against the brief's targets and the last accepted baseline (`eval/gate-baseline.json`).
   - The gate fails on a value below its target, or on a drop from the baseline beyond a small tolerance. This catches, for example, extraction F1 falling from 1.00 to 0.95 while still above 0.92.
   - CI runs the gate after the tests.
   - The two load-test checks are shown in the output but don't block a release, because the load test is paid and run by hand.
4. **Accept the release.** After deploying and checking it live, run `python -m eval.gate --accept`. This records the new values as the baseline. The gate refuses to accept while any blocking check fails.

The first baseline was accepted on 2026-12-17 (GATE-001): 12 blocking checks pass.

## Release order

The order matters: each step must work with what is already live.

1. **Tools first.** Tool changes stay backward-compatible within a minor version, and the agents send no fields the tools don't know. Publish, then read back `/api/openapi.json` with a token and check that a call without a token gets 401. Example: D-133 published 0.13.2 (the PyMuPDF lock) *before* deploying the setting that runs 16 calls at once.
2. **Infrastructure.** Run what-if, show the summary, deploy after approval, then read back the changed settings (02 Environment and Setup Log).
3. **Agents.** `push`, `deploy` (a new agent version), then one hosted check run (for example A1). Register any new prompt version first (`python -m src.prompts.register … --apply`).
4. **Copilot.** Edit the instructions in place: pasting the whole text loses the tool references. Re-export to `powerplatform/`.
5. **Gate and accept**, then update the records (02, 04, 06).

## Rollback, per part

Each rollback is a forward step to a known-good version. Nothing is deleted, and the ledger keeps the history of what ran.

| Part | Roll back by | Takes | Check |
|---|---|---|---|
| Tools | Check out the last good commit in a separate working copy (`git worktree add ../rb <commit>`), build the folder as in `func-tools/README.md`, publish | about 3 min | `/api/openapi.json` shows the old version; one hosted run |
| Infrastructure | `git revert` the template change, run what-if, then deploy | about 2 min plus approval | Read back the setting (for example `scaleAndConcurrency`) |
| Agents | `python infra/agent/deploy_agent.py deploy --image <registry>/uc1-agent:<last good tag>` (images stay in the registry; tags are in 02) | about 5 min | `status` shows the new version active; one hosted run |
| A prompt | The same as the agents: the old image carries the old pinned prompt version, which is still registered | as agents | `prompt_version` on the next model-call rows |
| Copilot instructions | Paste the previous version's changed lines back in place, from git history of `powerplatform/copilot/instructions.md` | about 5 min | The RED-004b recheck questions |
| Emergency stop | `python infra/agent/deploy_agent.py disable` takes the agent endpoint offline. New cases wait in intake (case ready is off, R-17); officers still see existing cases | seconds | `status` shows disabled; `enable` brings it back |

**Data changes aren't rolled back by code.** Runs already recorded stay in `work.*` and the ledger, which is the point of an audit trail. A wrong outcome from a bad release is corrected by rerunning the case after the rollback. The new run supersedes the old one, and both stay visible.

## Watch after a release

- The ledger: `eval/ledger_check.py` (every run ends once; tools and prompts named) and the error rows of tool calls.
- The dashboard and alerts (P9 monitoring, `infra/`): errors, latency, cost per run, safety-filter hits.

*Exercise content: fictional data.*
