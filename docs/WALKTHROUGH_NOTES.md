# Walkthrough notes

These are pointers to code and facts, not answers.
The answers to `WALKTHROUGH_QUESTIONS.md` are the student's own work, in the student's own words.

Line numbers are from 26 December, after the fixes for the outside testers. If a line has moved, search for the name. "D32" means number 32 in [DECISIONS.md](../DECISIONS.md).

## M0: scaffold and MCP spike

### 1. Identity
Open:
1. [app/mcp_server.py:27](../app/mcp_server.py) `DatabaseTokenVerifier.verify_token`
2. [app/users.py:45](../app/users.py) `find_user`
3. [app/mcp_tools.py:59](../app/mcp_tools.py) `current_user_id`

Test: [tests/spike/test_mcp_spike.py:80](../tests/spike/test_mcp_spike.py) `test_each_token_sees_only_its_own_user`

Your answer must cover:
- the chain: `Authorization: Bearer`, SDK, `verify_token`, `hash_token`, `tokens` row, `AccessToken.subject`, `current_user_id`
- who calls `verify_token`, and how often
- status for a missing or wrong token: 401
- who fills in tool arguments, compared with who holds the token (D2)

Note: `ping` was a tool of the M0 spike and no longer exists. Use `view_cart` ([app/mcp_tools.py:139](../app/mcp_tools.py)), which also takes no arguments.

### 2. Wiring
Open:
1. [app/main.py:51](../app/main.py) `lifespan`, inside `create_app`
2. [app/main.py:61](../app/main.py) `healthz`
3. [app/main.py:83](../app/main.py) the mount

Test: [tests/spike/test_mcp_spike.py:172](../tests/spike/test_mcp_spike.py) `test_rest_and_mcp_share_one_app`

Your answer must cover:
- three jobs of `lifespan`: `create_all`, `mcp.session_manager.run()`, `engine.dispose()`
- which of the three breaks `/mcp`, and which breaks a database without tables
- whose lifespan FastAPI does not run
- how routes are matched: order, and what a mount at `/` matches
- which other routes are lost with `/healthz` if the mount comes first
- the accepted cost of this mount: 404 instead of 405 (D20)

### 3. Deployment
Open:
1. [app/main.py:45](../app/main.py) `TransportSecuritySettings`
2. [app/settings.py:27](../app/settings.py) `ALLOWED_HOSTS` in `Settings.from_env`
3. [docs/DEPLOY.md:68](../docs/DEPLOY.md) the row about 421

Test: [tests/spike/test_mcp_spike.py:186](../tests/spike/test_mcp_spike.py) `test_mcp_refuses_any_other_host`

Your answer must cover:
- the header that is checked: `Host`
- the default: `localhost:*` and `127.0.0.1:*`
- why `/healthz` still gives 200: which app has the check
- the fix: variable name, value (host name only), where it is set, and the restart
- what 401 and 403 mean instead (D43)

## M1: data, policy, users and tokens

### 4. Failing closed
Open:
1. [app/policy.py:103](../app/policy.py) `check_policy`
2. [app/policy.py:152](../app/policy.py) `_check_allergens`
3. [app/policy.py:76](../app/policy.py) `parse_allergens`

Test: [tests/unit/test_policy.py:179](../tests/unit/test_policy.py) `test_unknown_or_missing_data_is_refused`, which has a "sesame" dish

Your answer must cover:
- the exact return value: a list with `CANNOT_VERIFY`
- the subset check against `Allergen`, and the 7 known allergens
- what an empty list means
- what is returned for an unknown allergen together with a known conflict
- who uses the reasons: `require_allowed`, the menu, the hints (D26, D34)

Note: with the real data, such a dish is stopped earlier. `load_catalog` refuses it at startup: [tests/unit/test_catalog.py:69](../tests/unit/test_catalog.py) `test_a_bad_value_stops_loading`.

### 5. Only tighten
Open:
1. [app/policy.py:88](../app/policy.py) `add_restrictions`
2. [app/genie/reader.py:385](../app/genie/reader.py) `Reader._read_diet`
3. [app/api.py:184](../app/api.py) `patch_profile`

Test: [tests/unit/test_policy.py:144](../tests/unit/test_policy.py) `test_a_message_can_add_restrictions_but_never_remove_them`

Your answer must cover:
- the order in `_LOOSEST_TO_STRICTEST`: nonveg, eggetarian, veg, jain
- `max` for the diet, union for the allergens
- the result for jain plus nonveg
- where loosening happens: `PATCH /api/profile`, with the user's token
- what the model has no tool for (D27), and how long chat limits last (D52)

Note: in the chat, "I'm nonveg today" does not reach `add_restrictions` as nonveg. `_read_diet` never reads a wider diet, so it passes `None`. There are two layers to name.

### 6. Tokens
Open:
1. [app/users.py:15](../app/users.py) `hash_token`
2. [app/users.py:20](../app/users.py) `create_user`
3. [app/db.py:107](../app/db.py) `Token`

Test: [tests/unit/test_profile.py:151](../tests/unit/test_profile.py) `test_only_a_hash_of_the_token_is_stored`

Your answer must cover:
- what somebody with a copy of the database can and cannot do
- the number: 256 random bits, `secrets.token_urlsafe(32)`
- the property of passwords that a fast hash does not protect
- the kind of hash that passwords need: slow and salted
- the lookup: by primary key, with the same hash
- no passwords and no expiry, and why (D25)

## M2: commerce API

### 7. The lock
Open:
1. [app/cart.py:34](../app/cart.py) `locked_user`
2. [app/cart.py:83](../app/cart.py) `add_to_cart`
3. [app/db.py:48](../app/db.py) `Cart.version`

Test: [tests/api/test_cart.py:235](../tests/api/test_cart.py) `test_ten_adds_at_once_are_all_counted`, [tests/unit/test_profile.py:167](../tests/unit/test_profile.py) `test_an_edit_waits_for_the_one_before_it`

Your answer must cover:
- the order of steps: update, profile, cart, policy, save, commit
- the line where the second request waits, and what ends the wait
- the wrong final quantity if both read the cart first
- `populate_existing=True`: the older copy it replaces
- what happens to the whole block on an error
- the check of the tests: 4 concurrency tests fail without the update (D32)

### 8. Placing twice
Open:
1. [app/orders.py:98](../app/orders.py) `place_order`
2. [app/orders.py:120](../app/orders.py) the check for an existing order
3. [app/db.py:75](../app/db.py) `Order.confirmation_id`, `unique=True`

Test: [tests/api/test_orders.py:93](../tests/api/test_orders.py) `test_the_same_id_always_gives_the_same_order`, [tests/api/test_orders.py:431](../tests/api/test_orders.py) `test_ten_places_at_once_make_one_order`

Your answer must cover:
- the two cases: the first call was saved, or it never arrived
- which check comes first: existing order, or expiry
- the number: 10 minutes, `CONFIRMATION_LIFETIME`
- the two things: one in `locked_user`, one in the database table
- what happens to the user's other previews (D36)

### 9. The second ask
Open:
1. [app/orders.py:136](../app/orders.py) `ask_again` in `place_order`
2. [app/orders.py:143](../app/orders.py) the raise after the block
3. [app/cart.py:47](../app/cart.py) the rollback in `locked_user`

Test: [tests/api/test_orders.py:277](../tests/api/test_orders.py) `test_above_2000_needs_two_calls`, [tests/api/test_orders.py:294](../tests/api/test_orders.py) `test_another_error_does_not_use_up_the_first_ask`

Your answer must cover:
- the field that must be saved: `Confirmation.asked`
- the effect of an exception inside the block on that field
- the limit: above 2,000, and exactly 2,000 is not above
- the checks that come before it: expiry, fingerprint, policy, budget (D37)
- what a client can do by itself, and where the strict check is (D17, D44)

## M3: MCP server

### 10. From token to tool
Open:
1. [app/mcp_server.py:36](../app/mcp_server.py) `DatabaseTokenVerifier._find_user_id`
2. [app/mcp_tools.py:126](../app/mcp_tools.py) the `add_to_cart` tool
3. [app/cart.py:83](../app/cart.py) `cart.add_to_cart`

Test: [tests/contract/test_commerce_errors.py:174](../tests/contract/test_commerce_errors.py) `test_no_route_offers_a_user_id_or_a_budget_override` (REST), [tests/mcp/test_mcp_tools.py:50](../tests/mcp/test_mcp_tools.py) `test_exactly_the_8_tools_with_these_arguments` (MCP)

Your answer must cover:
- the stops in order: header, verifier, `subject`, tool, `cart.add_to_cart`, `locked_user`, `cart_items`
- the arguments the tool does have: `dish_id`, `qty`, `replace_cart`
- the function that REST and MCP share (D39)
- what a model or an injected text could put in a `user_id`
- what happens to an unknown argument (D41)

### 11. Errors
Open:
1. [app/mcp_server.py:45](../app/mcp_server.py) `ShopServer.call_tool`
2. [app/mcp_server.py:78](../app/mcp_server.py) `_refusal`
3. [app/errors.py:29](../app/errors.py) `ShopError`

Test: [tests/mcp/test_mcp_refusals.py:117](../tests/mcp/test_mcp_refusals.py) `test_refusals`, [tests/mcp/test_mcp_refusals.py:179](../tests/mcp/test_mcp_refusals.py) `test_a_crash_is_logged_and_tells_the_client_nothing`

Your answer must cover:
- the refusal: JSON text with code, message and hint, and `isError: true` (D40)
- the text without this class: `Error executing tool <name>`
- where the original error is found: `__cause__`
- who can act on a refusal, and who on a crash
- where the details of a crash go, and what they could contain

### 12. What the server cannot know
Open:
1. [app/mcp_tools.py:156](../app/mcp_tools.py) the `place_order` tool
2. [app/orders.py:98](../app/orders.py) `orders.place_order`
3. [DECISIONS.md:86](../DECISIONS.md) "Known weakness"

Test: [tests/mcp/test_mcp_refusals.py:211](../tests/mcp/test_mcp_refusals.py) `test_the_budget_override_is_mentioned_nowhere`, [tests/mcp/test_properties.py:107](../tests/mcp/test_properties.py) `test_no_sequence_orders_food_that_the_user_must_not_eat`

Your answer must cover:
- what a tool call can and cannot prove about a human
- rules that always hold: valid own id, 10 minutes, unchanged cart, policy, budget, one order per id
- the rule that only slows a client down: the second call above Rs 2,000
- `allow_over_budget`: who can set it
- where the human's yes is really checked: the Genie gateway
- the next step named in DECISIONS.md: signed consent token or approval link

## Smoke deploy: Render and Neon

### 13. Two sleeping services
Open:
1. [app/main.py:30](../app/main.py) `create_engine` in `create_app`
2. [docs/DEPLOY.md:56](../docs/DEPLOY.md) "Sleeping"

Test: none in the suite. By hand: [scripts/check_live.py:458](../scripts/check_live.py) `time_first_requests`, with `--cold`

Your answer must cover:
- Render: sleeps after 15 minutes; measured 22.7 and 27.7 seconds (D48)
- Neon: sleeps after 5 minutes; wakes in under a second
- which of the two stops the process, and which only drops connections
- what `pool_pre_ping` does before each use, and the error without it
- `pool_recycle=240`: 4 minutes, compared with Neon's 5 (D47)

### 14. The lock on Postgres
Open:
1. [app/cart.py:34](../app/cart.py) `locked_user`
2. [app/orders.py:98](../app/orders.py) `place_order`
3. [scripts/check_live.py:140](../scripts/check_live.py) `check_order`

Test: [tests/api/test_orders.py:431](../tests/api/test_orders.py) `test_ten_places_at_once_make_one_order`

Your answer must cover:
- what Postgres locks: one row, in the table `carts`
- when that lock is released
- who does not wait: other users
- what calls 2 to 10 find once they continue
- the second safety: `unique` on `confirmation_id`

Note: the test suite runs on SQLite only. The proof for Postgres is the live check, `check_order`.

## M4: Genie

### 15. What the model decides
Open:
1. [app/genie/gateway.py:543](../app/genie/gateway.py) `Turn._pick`
2. [app/genie/agent.py:43](../app/genie/agent.py) `TOOLS`
3. [app/genie/agent.py:145](../app/genie/agent.py) `Agent._call`

Test: [tests/genie/test_agent.py:94](../tests/genie/test_agent.py) `test_a_tool_it_does_not_have`, [tests/genie/test_agent.py:138](../tests/genie/test_agent.py) `test_it_cannot_widen_the_users_limits`

Your answer must cover:
- what code reads from this sentence: spice 4 or above, total at most 300, peanut
- the step before the model: a list of dishes that already fit
- the model's whole result: one dish id, or "unclear" (`Outcome`)
- the 6 tools, and what none of them can do (D51)
- the answer to a `place_order` call: `UNKNOWN_TOOL`
- the limits of the loop: 6 steps, 45 seconds, then the rules (D49, D50)

Note: the model's text used to be filtered (D55). Now it is never shown, and code writes every sentence (D68).

### 16. One yes, one question
Open:
1. [app/genie/gateway.py:186](../app/genie/gateway.py) `Turn._handle`, the `reply_to` check
2. [app/genie/gateway.py:283](../app/genie/gateway.py) `Turn._answer`
3. [app/genie/gateway.py:999](../app/genie/gateway.py) `Turn._ask_next_or_place`

Test: [tests/genie/test_confirmation.py:125](../tests/genie/test_confirmation.py) `test_over_budget_and_above_2000_are_two_more_questions`, [tests/genie/test_confirmation.py:137](../tests/genie/test_confirmation.py) `test_a_double_click_does_not_answer_the_next_question`

Your answer must cover:
- the three questions in order: `place`, `over_budget`, `high_value`
- where the list comes from: `to_agree`, filled in `_make_preview`
- the question id: who makes it, who sends it back, as `reply_to`
- what Genie does with a yes that has an old id
- two messages at the same moment: `claim`, 60 seconds, `CHAT_BUSY` (D56)

### 17. The safety net
Open:
1. [app/genie/restrictions.py:151](../app/genie/restrictions.py) `RestrictionReader.read`, last part
2. [app/genie/restrictions.py:108](../app/genie/restrictions.py) `_WARNING`
3. [app/genie/restrictions.py:276](../app/genie/restrictions.py) `_take_every_allergen`

Test: [tests/genie/test_restrictions.py:107](../tests/genie/test_restrictions.py) `test_it_is_avoided_and_not_ordered`, which has this sentence

Your answer must cover:
- the order: known cues first, then a look for leftover warning words
- the warning words left in this sentence: "do not"
- what is then avoided: every allergen still named
- what is left alone: a dish of several words, such as egg fried rice
- too strict, for example: "my doctor told me to eat more eggs"
- not strict enough: a sentence without any word from the list (D53)

## M5: the deploy

### 18. Proving a restart
Open:
1. [scripts/check_live.py:415](../scripts/check_live.py) `save_user`
2. [scripts/check_live.py:433](../scripts/check_live.py) `resume_user`
3. [app/genie/state.py:51](../app/genie/state.py) `ChatState`

Test: [tests/unit/test_profile.py:159](../tests/unit/test_profile.py) `test_users_survive_a_restart` (local). Live: `--save`, deploy, `--resume`

Your answer must cover:
- the four things compared: token, order, cart, chat with its open question
- where they are: Neon, not the disk of Render (D46)
- what is lost on purpose: the count of model calls and the resting provider, in `Models`
- what an unchanged commit fails to prove (D62)
- the last step: a yes after the restart, and the second yes if 10 minutes have passed

Note: a redeploy of the same commit fails this check by design, even if the server did restart.

### 19. A cheap health check
Open:
1. [app/main.py:61](../app/main.py) `healthz`
2. [docs/DEPLOY.md:60](../docs/DEPLOY.md) the ping times

Test: [tests/api/test_health.py:26](../tests/api/test_health.py) `test_it_does_not_use_the_database`

Your answer must cover:
- what it returns: `status`, `commit`, `models` (D60)
- the two intervals to compare: ping every 10 minutes, Neon asleep after 5
- what would be used up: Neon's free hours
- Render's own limit: 750 hours a month, 744 around the clock, 558 for 18 hours a day (D61)
- the difference between "the process runs" and "the database works"

Note: Neon's free allowance is not written down in this repository. Look it up before naming a number.

## M6: evals

### 20. Two different scores
Open:
1. [evals/RESULTS.md:8](../evals/RESULTS.md) "Now"
2. [evals/RESULTS.md:34](../evals/RESULTS.md) the table of first results
3. [evals/NOTES.md:3](../evals/NOTES.md) "How to read these numbers"

Test: none. The numbers come from `python -m evals.run`

Your answer must cover:
- sample intents: 100%, or 88% without overrides (D65)
- fresh requests, first time: rules 67% and 56%, `qwen3:8b` 70% and 64%
- the size of the rounds: 30 and 25 requests, and their wide intervals
- which sentences Genie was built with (D64)
- rule violations: 0 in every row, and what that counts
- who wrote the fresh requests

Note: the 98% in the first table is for the fresh requests after the fixes, so it is not a first result. All model numbers are from `qwen3:8b`. The live site uses Gemini, which these evals did not measure.

### 21. A check that cannot fail
Open:
1. [evals/checkers.py:103](../evals/checkers.py) `no_allergen`
2. [evals/checkers.py:292](../evals/checkers.py) `gives_food`
3. [evals/checkers.py:325](../evals/checkers.py) `score`

Test: [tests/evals/test_checkers.py:222](../tests/evals/test_checkers.py) `test_doing_nothing_is_not_a_success`, [tests/evals/test_checkers.py:218](../tests/evals/test_checkers.py) `test_every_checker_has_a_bad_result`

Your answer must cover:
- the result of `not any(...)` for an empty list of dishes
- when `gives_food` is added, and the one exception: `asks_clarifying_question`
- one good and at least one bad result for each checker
- the source of the food rules: raw JSON files, not `app/policy.py` (D63)
- the live checks that had the same problem (D62)

### 22. The failure I can explain
Open:
1. [evals/NOTES.md:12](../evals/NOTES.md) case 115
2. [app/genie/restrictions.py:108](../app/genie/restrictions.py) `_WARNING`
3. [app/genie/restrictions.py:116](../app/genie/restrictions.py) `_ILLNESSES`

Test: [tests/genie/test_restrictions.py:90](../tests/genie/test_restrictions.py) the sentence, in `PHRASES`

Your answer must cover:
- the dish: Egg Fried Rice, put in the cart
- the phrase that was not a cue: "breaks out"
- what "egg" was read as instead
- what `check_policy` was given, and what it was not
- the fix, and why the model does not decide this
- what is still open: round 2, "eggs and I are enemies"

Note: this is about the first run. The code avoids egg for this sentence now.

### 23. Made-up call sequences
Open:
1. [tests/mcp/test_properties.py:38](../tests/mcp/test_properties.py) `visits`, with the profile edit
2. [tests/mcp/test_properties.py:107](../tests/mcp/test_properties.py) `test_no_sequence_orders_food_that_the_user_must_not_eat`
3. [app/orders.py:128](../app/orders.py) the policy check in `place_order`

Test: this is the test itself. For single cases: [tests/api/test_orders.py:206](../tests/api/test_orders.py) `test_policy_is_checked_at_every_step`

Your answer must cover:
- the line in `place_order` that the edit tests
- what the fingerprint holds, and what it does not: diet and allergens ([app/orders.py:206](../app/orders.py) `_fingerprint`)
- the count at the end: at least 10 orders with a limited diet and 10 with an allergy
- what the test would prove with 0 orders
- the comparison of saved orders with seen orders
- 150 examples, the same on every run, and the price of that (D67)

### 24. Too many requests
Open:
1. [app/genie/llm.py:88](../app/genie/llm.py) `Models._take_turn`
2. [app/genie/llm.py:102](../app/genie/llm.py) `Models._ask_again`
3. [app/settings.py:11](../app/settings.py) `GEMINI_PER_MINUTE`

Test: [tests/genie/test_llm.py:177](../tests/genie/test_llm.py) `test_retries_count_as_calls`, [tests/genie/test_agent.py:317](../tests/genie/test_agent.py) `test_quick_messages_stay_below_the_limit_and_safe`

Your answer must cover:
- what Google counts by: project, not user
- the number: 12 calls in any 60 seconds, and where it comes from (D72)
- calls for one message: 2 to 4
- retries: 2, after about 1 and 2 seconds, only for a 429 (D71)
- at the limit: nothing is sent, no waiting, the rules choose
- where the count lives, and what a restart does to it

Note: the reason `gemini: pacing` is in the `status` event (D70), but `app.js` does not show it. On the page, the only sign is "by Genie's rules" instead of "by AI model" in the list of steps.

### 25. The page
Open:
1. [app/static/app.js:87](../app/static/app.js) `arrive`
2. [app/static/app.js:121](../app/static/app.js) `add`
3. [app/static/style.css:226](../app/static/style.css) `.arrive`, and [app/static/style.css:438](../app/static/style.css) `@keyframes rise`

Test: none for movement. [tests/genie/test_chat_api.py:175](../tests/genie/test_chat_api.py) `test_the_page` checks headers, files and unsafe code, not animation

Your answer must cover:
- how the ticket is drawn: `replaceChildren`, several times for one message
- the two maps: `earlier` and `arrivals`, and their keys
- the negative `animationDelay`, and the 500 ms after which the class is not added
- the normal state of the button, compared with the start of the keyframes
- `prefers-reduced-motion` (D73)
- the `try` around `countTo`, and its plain timer

### 26. Live tracking
Open:
1. [app/tracking.py:27](../app/tracking.py) `first_look`
2. [app/tracking.py:42](../app/tracking.py) `order_events`
3. [app/static/tracking.js:24](../app/static/tracking.js) `checkStream`

Test: [tests/api/test_tracking.py:142](../tests/api/test_tracking.py) `test_another_users_order_looks_like_it_does_not_exist`, [tests/api/test_tracking.py:109](../tests/api/test_tracking.py) `test_no_connection_is_held_and_the_loop_is_not_blocked`

Your answer must cover:
- when `first_look` runs, compared with the first byte of the stream
- another user's order and an unknown one: the same 404
- the numbers: a look every 5 seconds, at most 120 looks
- what is sent again: a change of `status` or `minutes_left` only (D75)
- where the database read runs, and what is held during the wait
- why the page uses `fetch` and not `EventSource`, and its fallback (D74)

### 27. The memory of dislikes
Open:
1. [app/genie/gateway.py:206](../app/genie/gateway.py) the marked hook in `Turn._handle`
2. [app/genie/memory.py:60](../app/genie/memory.py) `recall`
3. [app/genie/memory.py:125](../app/genie/memory.py) `_add`

Test: [tests/genie/test_memory.py:200](../tests/genie/test_memory.py) `test_a_remembered_preference_cannot_override_a_guardrail`, [tests/genie/test_memory.py:273](../tests/genie/test_memory.py) `test_the_hook_only_adds_restrictions`

Your answer must cover:
- which sentences are kept, and which are not: "I hate biryani", "no biryani tonight", "I love peanuts"
- what is stored: known food words, at most 20 per list, never the text
- the function that runs right after the hook, and its only direction
- a dish asked for again, compared with an allergen (D76)
- how the same chat is recognised: number of lines and a hash
- the two known limits: forgetting, and paneer

### 28. Messages that are not about a dish
Open:
1. [app/genie/front.py:51](../app/genie/front.py) `read_order_request`
2. [app/genie/gateway.py:1061](../app/genie/gateway.py) `Turn._about_orders`
3. [app/genie/gateway.py:713](../app/genie/gateway.py) `Turn._answer_question`

Test: [tests/genie/test_order_requests.py:34](../tests/genie/test_order_requests.py) `test_cancel_asks_first_and_never_touches_the_cart`

Your answer must cover:
- what is read first, and only then this: the limits, so that an allergy in the same message still counts
- which order "cancel the kathi roll order" means, and what happens when there is none with that name
- what "cancel that" does with a placed order, with only a cart, and with neither (D77)
- why a question can never add a dish (D78)
