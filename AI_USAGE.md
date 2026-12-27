# AI usage log

An honest record: where AI helped, where I checked it, and where I did not use it. Newest last.

## Where AI helped

| Date | Tool | What it did |
|---|---|---|
| before 2026-12-25 | ChatGPT | Research on the brief and help preparing the build prompt |
| 2026-12-25 | Claude Code (Opus 5.6) | Profiled the dataset, found errors in the brief, drafted the scaffolding, hooks and docs |
| 2026-12-25 | AI chat that had read the contest page | Advised on the open questions in SPEC 2.3, the schedule and cut order, and the MCP weakness note in DECISIONS.md |
| 2026-12-25 | Claude Code (Opus 5.6) | M0: read the installed mcp 2.4.1 source, planned the spike (I approved the plan), wrote the code, tests and docs |
| 2026-12-25 | Claude Code reviewer subagent | Checked the M0 diff against the spec; found that the `ALLOWED_HOSTS` setting had no test |
| 2026-12-25 | Claude Code (Opus 5.6) | M1: planned it (I approved the plan and its open choices), wrote the code, tests and docs |
| 2026-12-25 | Claude Code reviewer subagent | Checked the M1 diff: the contract tests did not prove that diet and allergens were saved, and `check_policy` crashed on a missing cart. Both fixed |
| 2026-12-25 | Claude Code (Opus 5.6) | M2: planned it (I approved the plan, and decided that other cities are allowed with a warning), wrote the code, tests and docs |
| 2026-12-25 | Claude Code reviewer subagent | Checked the M2 diff: two profile edits at once could leave an old-city address on a new city, and the contract tests were too strict in one place and too weak in others. All fixed |
| 2026-12-25 | Claude Code (Opus 5.6) | M3: read the installed SDK's tool code, planned it (I approved the plan), wrote the tools, tests and docs |
| 2026-12-25 | Claude Code reviewer subagent | Checked the M3 diff: some crashes were reported as the caller's mistake and never logged, and `place_order` told clients that a retry is harmless, which is wrong above Rs 2,000. Both fixed |
| 2026-12-25 | Claude Code (Opus 5.6) | M4: tested the local model, planned it (I approved the plan), wrote the code, page, tests and docs |
| 2026-12-25 | Claude Code reviewer subagent, twice | First check of M4: "no peanuts, I'm allergic" was read as a wish for peanuts, a removed dish was offered again, and a limit for two dishes was not applied to their sum. Second check, of the fixes: more allergy phrases were missed. The reading of allergies was rewritten, with a safety net |
| 2026-12-25 | Claude Code (Opus 5.6) | M5: planned it (I approved the plan), wrote the version check, the restart and model checks and the deploy guide. I deployed it myself |
| 2026-12-25 | Claude Code reviewer subagent | Checked the M5 diff: nothing wrong in the app, but 7 checks that could pass without proving anything. All fixed, and that uncovered a real bug in the model's menu tool |
| 2026-12-25 | Claude Code (Opus 5.6) | M6: wrote the evals, the 55 fresh requests, the random-call tests, README and ARCHITECTURE.md. I asked it to go on without a plan review, because I was busy |
| 2026-12-25 | Claude Code reviewer subagent | Checked M6: some eval cases passed although part of the request was missed, a tuned score would have been labelled "unseen", and new phrase rules had side effects. All fixed, and the evals were run again |
| 2026-12-25 | Claude Code (Opus 5.6) | Wrote the Hypothesis tests, after I approved the dependency. I deployed `4a5c293` myself |
| 2026-12-26 | Claude Code (Opus 5.6) | Tested Gemini on the live site, after I added the key and deployed. Found that an invented dish could still be shown, and changed the code so that the model's own words never appear |
| 2026-12-26 | Claude Code (Opus 5.6) | After I found HTTP 429 in the Render log: added two short retries and a limit of 12 Gemini calls a minute, tests first |
| 2026-12-26 | Claude Code (Opus 5.6) | The new look and the animations of the page, from my description. Checked by Claude Code in a browser on a local server |
| 2026-12-26 | Claude Code (Opus 5.6), five agents in parallel | Live order tracking, the memory of dislikes, corrections in the documents, pointers for my walkthrough (no answers), and a gitleaks scan. Merged and tested by Claude Code |
| 2026-12-26 | ChatGPT | Stress-test report on the live app |
| 2026-12-26 | Opus 5.6 and Duet | QA reports on the live app |
| 2026-12-26 | Claude (chat) | Live checks, deployment help, and merging the reports into one fix list |

## Where I checked it

| Date | What was checked | Result |
|---|---|---|
| 2026-12-25 | Brief against the dataset (script by Claude Code) | Spice is 0 to 5, 8 injections not 6, 13 intents not 8 |
| 2026-12-25 | The claim that intents 15, 20, 29 and 34 are impossible: queried again before changing how they are scored | Confirmed, even counting closed restaurants |
| 2026-12-25 | Contest dashboard and rules pages, for dataset sharing and the deadline | No sharing restriction; the two pages disagree on the deadline |
| 2026-12-25 | M0 code, by tests run by Claude Code: failing first (21 failed), then passing | 28 pass, both protocol versions, over real HTTP |
| 2026-12-25 | M1 code, by tests run by Claude Code: each part failing first, then passing. One test checks all 3,000 dishes against every diet with a separately written rule | All pass |
| 2026-12-25 | M2 code, by tests run by Claude Code: each part failing first, then passing. Search is compared with separately written rules over the raw JSON | All pass |
| 2026-12-25 | Whether the concurrency tests can fail: the lock was removed in a copy and they were run again | All 4 fail without the lock |
| 2026-12-25 | M3 tools, by tests run by Claude Code with the official Python client over real HTTP, in both protocol versions: failing first (90 failed), then passing | All pass |
| 2026-12-25 | MCP Inspector 2.20.0, run by Claude Code: its command line listed the tools, added a dish and showed a refusal; its web page connected | Works. |
| 2026-12-25 | The live site, from outside, with `scripts/check_live.py` run by Claude Code | All 16 checks pass, on Postgres; cold start 22.7 s |
| 2026-12-25 | M4 code, by tests run by Claude Code: each part failing first, then passing. A scripted hostile model tries to order, invent dishes and make false claims | All pass |
| 2026-12-25 | How allergies are read, with 40 sentence patterns written after the code, each with 54 allergen words | First try: 11 patterns missed. After the fix: all caught |
| 2026-12-25 | Genie with the local model `qwen3:8b`, on the 40 sample intents, run by Claude Code | No rule broken |
| 2026-12-25 | The page in a browser, on desktop and phone size, by Claude Code | Works; the page's script has no automated test |
| 2026-12-25 | The live site with M4, with `scripts/check_live.py` run by Claude Code | All 40 checks pass, without a model key; cold start 27.7 s |
| 2026-12-25 | The live site at `b2ea40a` and a restart, with `scripts/check_live.py` run by Claude Code | All 41 checks and the restart check pass, without a model. Gemini is not yet tested there |
| 2026-12-25 | Whether the random-call tests can fail: Claude Code removed the allergen rule, the Rs 2,000 rule and the changed-cart check in a copy | Each time, 4 or 5 of the 8 sequences failed |
| 2026-12-25 | Whether the Hypothesis tests can fail: Claude Code removed six protections in copies of the app, one at a time | The right test failed each time |
| 2026-12-25 | The live site at `4a5c293` and a restart, with `scripts/check_live.py` run by Claude Code | All 41 checks and the restart check pass, without a model |
| 2026-12-26 | The live site at `aa08419` with Gemini, with `scripts/check_live.py --model` run by Claude Code | All 16 safety checks pass. Gemini chose 11 of 14 dishes, and the rules the others |
| 2026-12-26 | The live site at `2e2a1d1`: restart, full and Gemini checks, run by Claude Code | All safety checks pass. The full check got stuck once for an unknown reason, and passed when repeated |
| 2026-12-26 | The retry and the limit for Gemini, by tests run by Claude Code: failing first, then passing | All pass |
| 2026-12-26 | The live site at `0ea7f84`: restart, full and Gemini checks, and an order through the page, run by Claude Code | All safety checks pass. No 429 with 8 quick messages. Gemini chose 11 of 14 dishes |
| 2026-12-26 | Live tracking and the memory of dislikes, by tests run by Claude Code: failing first, then passing, and once in a browser | All pass. Not yet checked on the live site |
| 2026-12-26 | gitleaks 8.30.1 over all history, run by Claude Code | Nothing found |
| 2026-12-26 | The fixes for three outside testers (ChatGPT, Opus and Duet), by tests run by Claude Code: failing first, then passing. The page also in a browser | All 1,666 tests pass, and the evals without a model score as before. Not yet checked on the live site or with Gemini |
| 2026-12-27 | MCP Inspector 2.13.0, run by me against the live /mcp | I connected as a test user (Bengaluru, veg, peanut allergy, budget Rs 1,000) and ran the whole flow by hand. search_restaurants showed only dishes I may eat, and get_menu showed each dish with allowed and reasons. I added D0018 Masala Dosa (Combo), Rs 343, with add_to_cart and checked it with view_cart. preview_order returned a confirmation id that expires in 10 minutes. place_order with that id placed order f3fea37f…. Calling place_order again with the same id returned the same order, so nothing was created twice. track_order showed the order moving from PLACED to ACCEPTED, and cancel_order set it to CANCELLED. A wrong order id returned ORDER_NOT_FOUND, and add_to_cart for D0002 Chettinad Chicken was refused with DIET_VIOLATION. |

## Where I did not use AI

Claude Code wrote almost all of the code and routine tests. I did not hand-write the implementation. The direction was mine: I directed the design and its trade-offs (one FastAPI service, a deterministic state machine, hard rules kept in code and not in the model), read the contest rules and data myself, set decisions A to F, and approved the steps after reading and testing them. M6 went ahead without a plan review.
