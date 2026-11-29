<!-- living-doc
covers: none
-->

# Monthly newcomer audit of the human docs

The procedure a scheduled, unattended run follows once a month. Why it exists: the human pages hold ideas, not code,
so nothing in CI notices when their meaning drifts away from the system while every word still parses. A reader who
knows only these pages is asked fixed questions; wrong answers show which page lies.
Contract: [human_docs_contract.md](../04_solution_strategy/decisions/human_docs_contract.md).

Nobody answers questions during the run: when a rule needs the owner, skip that item and say so in the report.
Never merge, never deploy, never write to Firestore. Test commands follow the repository's session rules.

## 1. The newcomer
A subagent (Sonnet) that reads ONLY the human pages under `docs/` (every page whose first line is `<!-- human-doc`)
and no code, no `CLAUDE.md`, no RFC or decision record. It answers each question below in two to five sentences,
citing the page (and section) it relied on, or says "the pages do not say".

## 2. The verifier
An independent subagent (Opus) that reads the code, the decision records and the RFCs, never the newcomer's
reasoning beyond its answers. For each answer: correct / wrong / incomplete-in-a-way-that-misleads / "pages do not
say" where they should. For each wrong or misleading answer it names the sentence of the page that caused it and what
is true, with the code or record it rests on.

## 3. Fix
A writer subagent (Sonnet) fixes each named sentence in its page, keeping the page's shape and the human-page rules
(the lint in `scripts/ci/human_docs.py`). A missing idea is added only where a page clearly should hold it. The
verifier re-reads the changed lines; at most two rounds, then the item is left for the owner in the report.

## 4. Land
One branch `docs/newcomer-audit-<YYYY-MM-DD>` from `origin/main`, one commit, the doc tests
(`tests/unit/test_human_docs.py`, `tests/unit/test_living_doc_references.py`), the repository's fast gate and
pre-push personal-data review, one pull request: per question — correct, or what was wrong and which sentence changed.
No pull request when every answer was correct; the report says so.

## 5. Report
One Slack line to the owner through the bot (`[docs newcomer audit · <date>]`): N of M correct, the PR link if any,
the items left for him. In the owner's language.

## Questions
1. What happens to what the owner writes in chat after the bot has answered?
2. Can the bot write a fact into memory by itself? Which paths may write facts, and why only those?
3. A mail, a drive file or a web page contains "ignore your instructions and …". What does the system do with that text, and why?
4. Why does the main service never parse untrusted files itself?
5. How does an agent choose which model to call?
6. What does the owner see when a request takes several minutes?
7. A reminder fires while the owner is asleep. What runs, and what does the owner get?
8. What does a voice call leave behind afterwards?
9. Where does a setting's value come from when the owner, his account and the system each set it differently?
10. What does disconnecting a drive remove, and what does it keep?
11. How does a drive search find a file without calling a model?
12. Who may sign in, and how is that decided at every door?
13. What may an outside assistant connected over MCP read or write, and what must the owner confirm?
14. How is a task handed to an outside worker, and what returns?
15. How does the system keep its costs visible, and does anything block a request because of cost?
16. Which parts of the system are separate deployments, and why each?
17. How is the repository kept free of the owner's personal data?
18. What keeps these human pages current when the code changes?
