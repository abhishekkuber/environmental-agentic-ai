# Video script: one application, from submission to the applicant's letter

About 10–12 minutes of video. One fresh, low-risk case, not escalated: submitted live through the intake API, read by the agent, reviewed by the officer in the copilot, approved in Teams, and the letter in the applicant's inbox. The Power Automate flows run behind the scenes and are not shown. The demo script (`submission/09 Demo Script.md`) and the call notes (`docs/Call Walkthrough (draft).md`) are unchanged.

**Before:** the database is billing beyond the free amount for this session (`core-20261225-1303`, BF-V38). Tell Claude when you're done, so it can be set back to `AutoPause`.

## 0. Set-up (not filmed, 5 min)

1. Terminal in the repo:

   ```bash
   export DYLD_LIBRARY_PATH=/opt/homebrew/opt/openssl@3/lib
   python -m eval.work_queue list        # wakes the database; any answer is fine
   ```

   Don't wrap commands in `caffeinate` or `timeout` (BF-V16).
2. Windows, each signed in:
   - **reviewer.air:** Copilot Studio → Permits officer copilot → Test, a new session;
   - **reviewer.air:** Teams (chat and Approvals);
   - **applicant.inbox:** Outlook.
3. Make the terminal font large.

## 1. The application arrives (film, 2–3 min)

**Type:**

```bash
python -m eval.acceptance --prepare --round 6 --tag LIVE --scenarios A1
```

About a minute, about $0.10, 1 semantic query.

| It prints | Say |
|---|---|
| `A1 intake 201 UC1-PT1-0000xx` | "The portal's call reached the intake API. It checked the envelope, gave the case a number, filed the five PDFs in the department's SharePoint folder and wrote the first ledger row. It doesn't start the agent: the next call does." |
| `awaiting_review PASS … s $0.09…` | "The agent read every document, checked completeness, checked each requirement against the rule in force, scored the risk and drafted the letter, in about a minute, for about ten cents." |

**Then type**, with the new case ID:

```bash
python -m eval.case_trail UC1-PT1-0000xx
```

Scroll slowly. Say: "Every step is a row in an append-only ledger, with who did it.
- **Intake:** list the files, read each one, check completeness. No AI, just rules.
- **Records:** the applicant's history.
- **Compliance:** for each requirement, fetch the clause in force on the application date, and ask the model one question.
- **Drafting:** the summary and the letter.
- **Run ended:** awaiting review."

## 2. Hand-over to the reviewer (not filmed, about 5 min)

Power Automate → `permits-dev-trial` → Solutions → `PermitsUC1` → **Case ready** → **Turn on**. Wait for one run to finish (details → 28-day run history, about 5 minutes), then **Turn off**. This creates the case's Dataverse row, which the approval needs, and messages the reviewer.

**If you're short of time:** skip it and use **UC1-PT1-000090** in steps 3–5. That case already has its row. It's high risk, so the approval goes to **head.air**, not reviewer.air: sign in head.air's Teams for step 4.

## 3. The officer reviews in the copilot (film, 3–4 min)

1. **reviewer.air, Teams chat (optional):** the "case ready for review" message with its links.
2. **reviewer.air, copilot:**
   1. `Case UC1-PT1-0000xx. Summarise this case.`
      - **Sees:** complete, low risk, the agent's recommendation (approve), labelled as the agent's, not a decision; the findings, each with a clause.
      - **Say:** "The copilot only reads what the agent stored, as this officer. It can't see other departments' cases."
   2. `Case UC1-PT1-0000xx. Show me the evidence for the buffer distance finding.`
      - **Sees:** the distance against 500 m, RD-01 Art.6 **v2**, the quote word for word, in force on the application date.
      - **Say:** "The version filter is inside the search tool, so a superseded rule can't be cited."
   3. `I want to review case UC1-PT1-0000xx.`
      - **Second scenario in the same run:** on the first finding choose **Reject** and leave the reason empty.
        - **Sees:** "Edit and Reject need a reason." and the same card again.
        - **Say:** "Every override needs a reason."
      - Then **Accept** each finding → outcome **Approve**, reason `All requirements met.` → `Yes`.
      - **Sees:** "Submitted. Approval sent to reviewer.air".
      - **Say:** "The officer recommends. Nothing is sent until a named approver decides."

## 4. The approval in Teams (film, 1–2 min, within 10 minutes of step 3)

- **reviewer.air, Teams → Approvals:** open the request. It shows the case, the officer's outcome and reason, and the links. **Approve.**
- **Say:** "The approver comes from the risk tier and the department's Entra groups. If nobody answers in 10 minutes it escalates to the section head, then the admin. That isn't shown here."

## 5. The applicant's inbox (film, 1 min)

- **applicant.inbox, Outlook:** the decision letter arrives within about a minute: "Approved on … by …".
- **Say:** "The only path to the applicant goes through a recorded approval. The AI drafted this letter; a person decided it."

## 6. Close (film, 30 s, optional)

Run `python -m eval.case_trail UC1-PT1-0000xx` again. The new last rows are the officer's `copilot.review_submitted` and the approval flow's row.

**Say:** "From submission to letter, every step is in the record: what the AI read, what it found, who reviewed, who approved."

## If something goes wrong

| Problem | Do |
|---|---|
| Intake returns 503 | Run the same command again: same submission ID, same case (BF-V36) |
| The agent call drops at about 60 s | The script waits for the run in the database and prints the result anyway |
| "Submitted" but no approval appears | The case has no Dataverse row (step 2 skipped): use UC1-PT1-000090 |
| The copilot says the database didn't answer | Wait a minute and ask again |

## After recording

1. Make sure **Case ready** is **off**.
2. Tell Claude. It deploys `AutoPause` back, so the database pauses until 1 Jan and bills nothing more.

*Exercise content: fictional data.*
