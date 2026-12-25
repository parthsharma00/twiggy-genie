# My list for Sat 26 Dec

Only I can do these. Work from top to bottom. **Submit before 23:59 IST.** Delete this file before the final submission.

## 1. The live site first, so that Claude can check it while I write
- [ ] **Keep-awake ping.** At a service such as cron-job.org, open `https://twiggy-genie-omsu.onrender.com/healthz` every 10 minutes, **only from 08:00 to
  02:00 IST**. Around the clock could use up Render's 750 free hours, and Render then suspends the site until the next month.
- [ ] **Gemini key.** Optional: the site works without it. If it still fails after a second try, go on to the next step. Run this in my own terminal:
  ```
  $env:GEMINI_API_KEY = [Net.NetworkCredential]::new('', (Read-Host 'Gemini key' -AsSecureString)).Password; .venv/Scripts/python scripts/check_model.py; Remove-Item Env:GEMINI_API_KEY
  ```
  - PASS: add `GEMINI_API_KEY` in Render, under Environment.
  - "the key itself was refused" (this is the HTTP 400): the pasted text is not a working key. Copy it again from Google AI Studio (Get API key), without
    spaces or quotes.
  - "the key works, but the model did not answer": pick a model id from the list it prints, and add it in Render as `GEMINI_MODEL`, together with the key.
- [ ] **Manual Deploy**, once, after the key (or without it). Render: Manual Deploy, Deploy latest commit. `/healthz` must then show the newest commit on
  GitHub, and `"models":["gemini"]` if I added the key.
- [ ] **Tell Claude "deployed"**, and whether the key is in. Claude then runs the live, restart and model checks, and updates the README.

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
- [ ] **Walkthrough answers:** all 23 questions in WALKTHROUGH_QUESTIONS.md. This is the longest step.
- [ ] **AI_USAGE.md:** which AI chat I used for the first research, whether its description is right, and "Where I did not use AI".
- [ ] **`.env.example`:** it must name the variables listed in `docs/DEPLOY.md`, without values. Claude may not open this file.

## 4. Freeze: no new features after this
- [ ] **Install gitleaks:** `winget install --id Gitleaks.Gitleaks -e`. Open a new terminal, and run `gitleaks git .` in the repository.
- [ ] **Say yes or no to Claude:** may it run `pip-audit`, `mypy` and `bandit` once with `uvx`, without adding them to the project? The freeze list names them.
- [ ] **Tell Claude "freeze"**, with the results of the two test orders and gitleaks. Claude commits my answers, updates FEATURES.json, repeats the clean-clone
  check, and says whether a last Manual Deploy is needed.

## 5. Submit
- [ ] Open the GitHub repository in an incognito window: it must be public, and the README must look right.
- [ ] Open the live link once more, then submit the form.
- [ ] Rehearse the walkthrough aloud.
