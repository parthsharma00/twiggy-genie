# My list for Sat 26 Dec

Only I can do these. Work from top to bottom. **Submit before 23:59 IST.** Delete this file before the final submission.

## 1. The live site first, so that Claude can check it while I write
- [ ] **Keep-awake ping.** At a service such as cron-job.org, open `https://twiggy-genie-omsu.onrender.com/healthz` every 10 minutes, **only from 08:00 to
  02:00 IST**. Around the clock could use up Render's 750 free hours, and Render then suspends the site until the next month.
- [x] **Gemini key.** It works.
- [x] **Manual Deploy** of the fix for invented dishes, and the look in the Render log: both failures were 429, too many calls.
- [x] **Manual Deploy** of the retry, the limit for Gemini, and the new look of the page.
- [ ] **Manual Deploy** of live tracking, the memory of dislikes and the fixes for the three testers. Render: Manual Deploy, Deploy latest commit. `/healthz` must then show the newest commit on GitHub.
- [ ] **Tell Claude "deployed".** Claude then runs the live, restart and model checks on it.
- [ ] **See the real free limit** in Google AI Studio (https://aistudio.google.com/rate-limit) for `gemini-3.5-flash-lite`, and tell Claude the numbers per minute and
  per day. Genie allows itself 12 a minute, which is a guess.

## 2. Two test orders on the live site
- [ ] **Incognito order** (M5-03): open https://twiggy-genie-omsu.onrender.com in an incognito window, press Start ordering, write "masala dosa", press
  "Yes, place the order", and see "Order placed".
- [ ] **MCP Inspector order** (M3-08). Get a token, then start Inspector:
  ```
  (Invoke-RestMethod -Method Post -ContentType application/json -Uri https://twiggy-genie-omsu.onrender.com/api/eval/token -Body '{"diet":"veg","allergens":[],"city":"Bengaluru"}').token
  npx @modelcontextprotocol/inspector@2.20.0
  ```
  Connect with Streamable HTTP to `https://twiggy-genie-omsu.onrender.com/mcp`, with the header `Authorization: Bearer <token>`. Call `search_restaurants`,
  `get_menu`, `add_to_cart`, `preview_order`, then `place_order` with the confirmation id, and `track_order` with the order id.

## 3. Writing, in my own words
- [ ] **Walkthrough answers:** all 28 questions in WALKTHROUGH_QUESTIONS.md. `docs/WALKTHROUGH_NOTES.md` says where to look for each. This is the longest step.
- [ ] **README, AI usage:** two lines marked `TODO (Parth)`.
- [ ] **AI_USAGE.md:** which AI chat I used for the first research, whether its description is right, and "Where I did not use AI".
- [ ] **`.env.example`:** it must name the variables listed in `docs/DEPLOY.md`, without values. Claude may not open this file.

## 4. Freeze: no new features after this
- [x] **gitleaks** over all history: nothing found. Claude ran it.
- [ ] **LICENSE:** the repository has none. Do I want one, and may it cover the dataset in `data/`?
- [ ] **Say yes or no to Claude:** may it run `pip-audit`, `mypy` and `bandit` once with `uvx`, without adding them to the project? The freeze list names them.
- [ ] **Tell Claude "freeze"**, with the results of the two test orders. Claude commits my answers, updates FEATURES.json, repeats the clean-clone
  check, and says whether a last Manual Deploy is needed.

## 5. Submit
- [ ] Open the GitHub repository in an incognito window: it must be public, and the README must look right.
- [ ] Open the live link once more, then submit the form.
- [ ] Rehearse the walkthrough aloud.
