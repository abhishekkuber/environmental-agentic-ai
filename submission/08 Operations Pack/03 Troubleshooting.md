# 03 Troubleshooting

Find the symptom, then follow the fix. Every entry has happened on this system. The BF- number leads to the full story in [08 Build Findings](../../docs/logs/08%20Build%20Findings.md).

Try these two first, because they explain the most failures:

1. **Is the database asleep?** It pauses after an hour. Wake it ([runbook](01%20Runbook.md#start-a-session)) and retry.
2. **Has your address changed?** Run `make sql-allow-my-ip`.

## Running a case

| Symptom | Cause | Fix |
|---|---|---|
| "hosted agent answered 500 internal_error" | Usually the database was asleep (BF-V08) | Wake it, then run the case again |
| A run stops with 401 "Principal does not have access" from the model service | The service briefly refused a newly started agent (BF-E03, R-16) | Run again. If it repeats, check the agent identity's roles in [07](../../docs/logs/07%20Identity%20and%20Access%20Record.md) |
| A run stays `running` for over 15 minutes | Its container stopped, seen when 20 runs started together (BF-V27) | Run the case again, or any other case: each new run first ends runs silent for 15 minutes and queues their cases (reason `other`, error `run_stalled`, D-138) |
| The call times out, but the case looks finished | The run ended and its answer was lost on the way back (BF-V27, BF-V35) | The runner now waits for the run in the database and scores it from there. Elsewhere, check the case's newest run in `work.case_runs` before running again |
| "The tool's answer wasn't JSON" after 60 seconds | The tools app was starting up under a burst (BF-V26) | Nothing if the retry worked. Start runs a few at a time |
| `dependency_failure` on `extract_document` | Document Intelligence or Content Safety didn't answer, or refused the request | Read `context` in the work queue. Rerun once; if it fails the same way, it's the request and not the service (BF-V24) |
| Everything in SQL fails, all day | The month's free database time may be used up (R-17) | Check the database's free amount in the portal. It returns on the 1st |

## Officer copilot

| Symptom | Cause | Fix |
|---|---|---|
| "The case database didn't answer" (503) | The database was asleep (BF-G13) | Wait a minute and ask again |
| The officer is told they have no access to the case | The case belongs to the other department | Nothing to fix. This is the access rule working |
| The officer can't create a connection ("ReadAccess") | The connector isn't shared with them (BF-G10) | Custom connectors → **Permits copilot tools** → share it with the officer |
| "I can't help with that request…" | The platform's content filter stopped the question | Reword it. No tool was called |
| It can't say why a case has no recommendation | The case summary tool lost its `work_queue_message` output, for example after being saved from an old tab (BF-V37) | Read the item's `context` in the work queue |
| A change to the copilot doesn't show | The test pane is still on the old version (BF-G23) | Reload the page and start a new test session |
| Every officer's sign-in to the tools fails | The connector's secret has expired (R-21) | Create a new one: [powerplatform/README](../../powerplatform/README.md), rebuild step 7 |

## Approval and letters

| Symptom | Cause | Fix |
|---|---|---|
| No "case ready" message arrives | **Case ready** is off, which is normal | Turn it on for the session |
| **Case ready** sends far more messages than expected | Old test cases are still in the review queue (BF-V29) | Turn it off and count the queue first |
| A case stays `under_approval` and no approval is open | The approval run failed before it finished | Open the run history of **Review and approval** and read the failed step |
| An unanswered approval never becomes overdue | The `Overdue` step must run after `Escalate` has timed out **or failed** (BF-V31) | Check its "Run after" setting. The live flow and the repo's copy (exported 2026-12-18, checked 2026-12-25) both have it |
| A retry fails because the Word file is locked | The failed run left the archived file open (BF-F06) | Delete the partly archived files, then retry |
| A letter may have gone to the wrong case | Two approvals finished within seconds and shared one working file (R-19) | Compare the sent letter with the case. Answer approvals one at a time |

## On your machine

| Symptom | Cause | Fix |
|---|---|---|
| "SSL Provider" or "OpenSSL library could not be loaded" | The driver can't find OpenSSL, or `timeout` or `caffeinate` removed the setting (BF-B05, BF-V16) | Set `DYLD_LIBRARY_PATH` as in the runbook. Don't wrap the command |
| The new agent version says "Container image not found" | The image was never pushed, often because Docker wasn't running (BF-V14) | Start Docker, then `push` and `deploy` again |
| `infra/outputs-dev.json` is empty or the wrong shape | Outputs saved from a failed deploy or with the wrong command (BF-P04, BF-V23) | Restore it from git. Use the command in [infra/README](../../infra/README.md) |

## Still stuck

1. Print the case trail and note the last step.
2. Open Application Insights in `rg-permits-dev` → **Failures**, at that time.
3. Search [08 Build Findings](../../docs/logs/08%20Build%20Findings.md) for the error text.
4. If it's new, add a row there with the symptom, the cause and the fix.

*Exercise content: fictional data.*
