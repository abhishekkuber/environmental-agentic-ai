# 01 Runbook

How to do each routine job. Run commands from the repo root, signed in with `az login` as the admin.

On a Mac, set this once per terminal, or the database driver can't load:

```bash
export DYLD_LIBRARY_PATH=/opt/homebrew/opt/openssl@3/lib
```

## Start a session

The database pauses after an hour without use. The first call after that can fail, so wake it before anything else.

1. Wake the database. Run this again after a minute if it fails. It should print `(1,)`.

   ```bash
   .venv/bin/python -c "from eval.ledger_check import connect; print(connect(False).execute('SELECT 1').fetchone())"
   ```

   If it's refused because of your address, run `make sql-allow-my-ip`.
2. Check the agent. It should say `enabled`, with the newest version `active`.

   ```bash
   .venv/bin/python infra/agent/deploy_agent.py status
   ```

3. Open the dashboard and look for errors ([02 Monitoring and Alerts](02%20Monitoring%20and%20Alerts.md)).
4. Only if officers will work on cases: count the review queue **before** turning on **Case ready**.

   ```sql
   SELECT COUNT(*) FROM work.v_review_queue;
   ```

   Every case counted gets a Dataverse row and a Teams message. The count was 73 on 2026-12-18, nearly all old test cases.
5. Turn the flow on: make.powerautomate.com → environment `permits-dev-trial` → **Solutions** → **PermitsUC1** → **Case ready** → **Turn on**.

## End a session

1. Turn **Case ready** off, then reload the page and check that it says **Off**. Left on, it keeps the database awake and uses the month's free time in about two days. The database then stays paused until the 1st of the next month (R-17).
2. Leave **Send to approval** and **Review and approval** on. They run only when an officer submits a review.

## Run the agent on a case

Receiving a pack doesn't start the agent. Start it with the case number:

```bash
.venv/bin/python -c "from eval.agent_runs import invoke_hosted; print(invoke_hosted('UC1-PT1-000013', {}))"
```

- A normal run takes about a minute and costs about $0.10. A 30-page pack costs about $0.31.
- Each run uses up to one of the month's 1,000 free search-ranking queries.
- Use the same command to run a case again. The newest run replaces the earlier one for the officer, and both stay in the ledger.
- Don't rerun a case that is already decided or waiting for approval.

| Status returned | Meaning | What happens next |
|---|---|---|
| `awaiting_review` | Decision pack drafted | An officer reviews it |
| `rfi_drafted` | Items are missing; a letter asking for them is drafted | An officer reviews it |
| `routed_to_officer` | The agent made no recommendation | An officer decides what to do |
| `failed_to_queue` | The run stopped on an error | See [Handle the work queue](#handle-the-work-queue) |

## Handle the work queue

Runs that need a person leave an item in `work.work_queue`, with the reason and the details.

```bash
.venv/bin/python -m eval.work_queue list                 # open items, oldest first
.venv/bin/python -m eval.work_queue show 22              # one item, with the message for the officer
.venv/bin/python -m eval.work_queue assign 22 reviewer.gw@<domain>
.venv/bin/python -m eval.work_queue resolve 22 handled --note "Reader back; case rerun"
```

Closing writes a ledger row in your name, with the note kept as a fingerprint only. An item is closed automatically as `superseded` when the case is run again (decision D-136).

| Reason | Do this |
|---|---|
| `dependency_failure` | Read `failed_tool` in `context`, check that service, then run the case again |
| `injection_suspected` | Don't rerun. An officer reads the named document and decides |
| `activity_not_covered` | Don't rerun. No rule clearly covers the activity, so an officer decides |
| `validation_failure` | Run again once. If it repeats, treat it as a bug |
| `step_budget_exceeded` | Read the case trail for repeated steps before running again |
| `other` | Read `context`. A 401 from the model service has cleared on a rerun before (R-16) |

Close an item as `handled` when the case was dealt with, or `dismissed` when there was nothing to do, such as a test case.

## Find out what happened to a case

```bash
.venv/bin/python eval/case_trail.py UC1-PT1-000013
```

This prints every recorded step in order: who or what acted, when, and with which tool and prompt version. The last line should report 0 problems. The platform owner can run it too.

The trail doesn't show an approval that timed out (BF-V32). For that, look at the case's status in Dataverse and at the run history of **Review and approval**.

## Prove the ledger hasn't been changed

```bash
.venv/bin/python eval/ledger_digest.py save
.venv/bin/python eval/ledger_digest.py verify eval/results/ledger-digest-2026-12-10.json
```

`save` stores a fingerprint of the ledger in the repo. `verify` recomputes the ledger against a saved fingerprint and fails if any earlier row has changed. Save a new one after each working day. The only saved Azure fingerprint is from 2026-12-10.

## Deal with an approval nobody answered

The reviewer has 10 minutes, then the section head has 10 minutes. These times are short for the demo. After both, the case becomes `escalation_overdue`, the admin gets a Teams message and nothing is sent to the applicant.

1. Find out why nobody answered.
2. Ask the officer to submit the case again: in the copilot, "Review and submit" with the case number. The copilot's submit tool allows this, but we haven't tested it on an overdue case.

## Stop the agent

Use this if the agent is producing wrong drafts or costs are running away.

```bash
.venv/bin/python infra/agent/deploy_agent.py disable
```

New runs are refused within seconds. Packs can still be received, and officers can still work on existing drafts. Nothing is deleted. To start again, use `enable`, then `status`.

To stop letters going out as well, turn off **Send to approval** and **Review and approval** in Power Automate.

## Release, roll back or change a rule

- **Release or rollback:** follow [UC1 Release and Rollback](../UC1%20Release%20and%20Rollback.md).
- **Azure settings:** change the Bicep template, never the portal ([infra/README](../../infra/README.md)).
- **A rule document:** the policy owner publishes it in SharePoint, but the agent won't use it until the search index is rebuilt by hand (Q-15). The rebuild needs two temporary roles, described in [infra/README](../../infra/README.md).

*Exercise content: fictional data.*
