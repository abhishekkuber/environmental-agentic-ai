---
tags: [projects/tm-assessment, learning, guide]
aliases: [Learning notes writing guide, Writing guide]
created: 2026-12-01
---

# Writing Guide for Learning Notes

> **TL;DR:** How to write the notes in `docs/learning/`: beginner-first but technically correct, one note per area of the system, anchored in our real build, short and structured. Follow this whenever you write or update a learning note.

## Before writing
- Read `00 Learning Path.md` and the existing notes, to match their style.
- Read `docs/logs/` (00 index, 01 decisions, 02 setup, 07 access) and any finished handoffs, for the facts.

## Who the reader is
- Abhishek: an ML engineer (strong in Python, RAG, LLMs, evaluation) who is a **beginner on the Microsoft stack**. He learns it by building this project, and needs to explain and defend it in interviews.
- He gets lost when basics and advanced detail are mixed. Questions he actually asked show the level:
  - "is the object ID only for users?"
  - "is an app registration like a Hugging Face model card?"
  - "two Function Apps = two tools?"
  - "what does breaking inheritance mean?"
  - "does the Function App have the permissions built in?"
- Assume **no** prior Azure, M365 or Power Platform knowledge. **Do** assume general software and ML knowledge: don't explain what an API, JSON or a database is.

## What a note should do
- **Mental model first, details second.** Every concept answers three questions in order:
  1. What is it? (plain words)
  2. What does it do in **our** project? (a concrete example with our real names: `rg-permits-dev`, `id-func-tools-dev`, `func-tools`, `rules-dev`, `intake.air`, …)
  3. Why did we choose it? (one line, citing the brief § or the decision D-0nn)
- **Technically correct but beginner-first.** Use the real terms (they're needed for interviews), but introduce each one once in plain words before using it. Never use a term before it's explained.
- **Explain confusing pairs explicitly**, in a small table: client ID vs object ID, control plane vs data plane, system- vs user-assigned, service vs resource, stored vs processed.
- **Say what is built, planned, or not built.** Check the repo and the logs rather than assuming. Example: the Function Apps exist but contain no code yet.
- **Correct likely misconceptions directly.** Examples: officers get no Azure roles; Owner can't read index data; removing a resource from Bicep doesn't delete it.
- **End with "Common confusions":** 4–7 one-line Q → A, taken from real questions where possible.

## What to leave out
This is what made the first version of the notes unusable.
- No full permission or action lists, no "Edge" or interview-trick boxes, no labs, no exhaustive gotcha tables, no long Microsoft quotations.
- No repeating content that lives in another note: link with `[[Note Name]] §n` instead.
- No step-by-step narration of everything that was done; the logs are the evidence. A note gets a short "how it went" list (5–7 steps at most), only where it teaches something (e.g. the STOP that led to D-042, the partial deploy failure).
- Interview Q&A belongs in `docs/Project Q&A.md`, not in learning notes. Add 3–6 short Q&A entries there for each new phase.

## Size and shape
- **One note per area of the system**, not per sub-topic. Target 1,500–3,000 words (a 15–30 minute read). Fewer notes is better: extend an existing note if the topic fits there.
- Obsidian markdown with frontmatter: `tags: [projects/tm-assessment, learning, …]`, `aliases`, `created`, `updated`.
- Under the title: `> **TL;DR:**` in one or two lines, then a prerequisites line linking the earlier notes.
- Numbered sections (`## 1. …`). Short bullet points and tables, not long paragraphs. One idea per bullet.
- At most **one** small Mermaid diagram per note, where a flow or structure is easier seen than read.
- One short code snippet only if it makes something concrete. Fenced code blocks always get a language tag.
- Callouts sparingly: `> [!warning]` for a real gotcha, `> [!example]` for one worked example, `> [!tip]` for practical advice.
- **Analogy:** reuse the serviced-office-building analogy from note 01 (reception and badges = Entra ID, rented equipment = Azure, door readers = permissions). Use it briefly to anchor an idea; don't build whole tables of analogies.
- Plain, direct English. Short sentences. No filler intros or closing summaries. British spelling, as in the existing notes.

## Accuracy
- Facts come from the repo, the logs and the deployed state (`az` commands), not from memory.
- If you state a Microsoft limit or behaviour you haven't verified, check Microsoft Learn or mark it "unverified".
- Use the same names, numbers and decision IDs as the logs.

## After writing
- Update `00 Learning Path.md`: add the note to the reading-order table and the self-check items, and move the matching Microsoft Learn courses next to it.
- Add a line to `docs/logs/04 Change Log.md`.
- Report back in one line per note what it covers, and list anything you couldn't verify.
