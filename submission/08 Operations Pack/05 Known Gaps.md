# 05 Known Gaps

What isn't finished, what it means for whoever runs the system, and what we'd do about it. State as of 2026-12-23. "Proposed" means nobody has approved the work yet.

## Fix first

| Gap | Effect | Next step |
|---|---|---|
| Trials end from 2026-12-26 (R-20, R-22) | The system stops, then the flows and copilot are deleted | Upgrade or extend before then. The Power Platform solution was exported on 2026-12-19, so the repo can rebuild the flows and copilot |
| Nothing starts the agent when a pack arrives | Received packs wait until someone runs them, and no alert says so | Put a queue between intake and the agent |
| Runs can freeze when about 20 start together (BF-V27) | 5 of 20 froze in the second load test; none did in the first. The next agent run to start ends them and queues their cases (D-138), so a frozen run waits until then | Find the cause. On a paid database plan, also run the check every 5 minutes |

## Safety and audit

| Gap | Effect | Next step |
|---|---|---|
| Reworded hostile text is mostly missed: 1 of 10 new examples was detected (BF-V17, R-23) | A planted instruction may reach the model. After a fix, all 26 planted-text retests held even with detection switched off. A person still approves every case | Better detection, tested on new examples |
| An unanswered approval leaves no row in the audit ledger (BF-V32) | Dataverse is the only record that a case went overdue | Proposed: write a row when it happens |
| When the officer's outcome differs from the agent's, nothing checks that the letter was edited (BF-G03) | The letter is drafted before the review and states the agent's outcome. The review goes through with a warning to edit the Word letter; if nobody does, the applicant gets a letter that contradicts the recorded decision. Covered by unit tests only; not walked through live | Redraft the letter from the officer's outcome after submission, or have the flow check the letter's outcome before sending |
| Two approvals finishing within seconds could swap letters (R-19) | The wrong applicant could get a letter | Answer one at a time now; handle letters one by one in the flow |
| SQL, AI Search and the other services have public addresses (Q-12) | Access is limited by identity and, for SQL, a firewall. The brief asks for private endpoints | Add private endpoints for production |
| The language models may process data outside India (decision D-042) | An exception to the rule of keeping data in India | Move when regional capacity is granted |

## Operations

| Gap | Effect | Next step |
|---|---|---|
| No screen for the work queue | Items are listed and closed with a script (`eval/work_queue.py`), not by officers in an app | A work-queue view for officers |
| Old test cases fill the review queue (BF-V29) | **Case ready** sends about 70 messages when turned on | Proposed: clear out the evaluation cases |
| The dashboard lacks queue ageing and dollar cost | Override rate, RFI rate, retrieval hit rate, groundedness and per-case pages, searches and tokens are on it since 2026-12-18 (D-135); queue ageing is by script (`python -m eval.work_queue list`) and dollars come from the cost model | Add an ageing tile now that items close (D-136); a page-cost alert |
| The flows have no alert | A failed approval shows only in the flow's run history | Alert on failed flow runs |
| New rules need a manual index rebuild (Q-15) | The agent keeps using the old rules until then | Rebuild the index when a rule is published |
| The admin account owns the flows | They stop if that account is disabled | Use a service account in production |

## Performance

| Target (§3.11) | Result |
|---|---|
| Completeness within 90 seconds, 95th percentile, 30 pages | Met one at a time (40 seconds). Missed with 20 at once (171 seconds) |
| Full decision pack within 5 minutes | Met in both cases (75 seconds alone, 202 seconds at most with 20 at once) |
| 20 at once without errors | First test: all 20 outcomes right, after 22 retried calls. Second test: 15 finished, 5 froze |

The tools app starts too slowly for a burst (BF-V26). At ten times the load, the free Content Safety and AI Search tiers would also be too small (R-24).

## Not tested

- Restoring the database from a backup.
- Rebuilding the whole system from the repo in an empty subscription.
- Submitting a case again after its approval went overdue.

*Exercise content: fictional data.*
