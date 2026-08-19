# Task 2 — Duplicate-check automation (n8n)

**Idea picked:** "A flow that receives a new person, checks it against the database, and sends a duplicate alert" (option 1 from the assignment).

## Why this design

n8n doesn't have a native SQLite node that's easy to demo without extra setup, so instead of fighting that, the workflow calls a tiny Flask API (`duplicate_check_api.py`) over plain HTTP. That API runs the *exact same* email/phone normalization used in Task 1's `ingest.py`, so "is this a duplicate" always uses one single source of truth — the merged database.

## Pieces

- `duplicate_check_api.py` — Flask endpoint `POST /api/check-duplicate`. Give it `{name, email, phone}`, it tells you if that person already exists in `consultbae.db`.
- `n8n_workflow.json` — the exported n8n flow. **This is a starting scaffold I hand-wrote to match n8n's export format** — treat it as a first draft, not gospel. Import it, then click through every node once to confirm n8n is happy with it (node parameter shapes drift slightly between n8n versions).

## Flow logic

```
Webhook (POST /check-new-person)
    -> HTTP Request -> calls Flask API /api/check-duplicate
    -> IF is_duplicate == true
         YES -> HTTP Request -> POST alert to ALERT_WEBHOOK_URL -> Respond "duplicate"
         NO  -> Respond "new, safe to add"
```

## Setup (self-hosted n8n via `npx n8n`) — do this once

1. **Node.js** installed (`node -v` to check; `npx n8n` needs it).
2. Build the database if you haven't already: `python task1_merge/ingest.py` from the project root.
3. Start n8n once (`npx n8n` — see the "every time" section below) and open `http://localhost:5678`.
4. **Import from File** → select `n8n_workflow.json`.
5. Open the **"Send Duplicate Alert"** node and point it at somewhere real. Easiest, zero-setup option: a free https://webhook.site URL — paste it into the node's URL field in place of `{{ $env.ALERT_WEBHOOK_URL }}` (or a Slack "Incoming Webhook" URL if you have a workspace).
6. Click **Save** (top right), then toggle the workflow **Active** (top right, next to Save). This gives it a permanent **Production URL** so you don't have to click "Listen for test event" every single time you want to test it.
7. Because n8n is self-hosted on your own machine, it CAN reach `http://127.0.0.1:5001` directly — no tunnel/ngrok needed, since both n8n and the Flask API below run on localhost. (This is the one thing that's different/harder if you ever switch to n8n's cloud trial instead — cloud n8n runs on their servers and can't see your `127.0.0.1` at all.)

n8n saves everything (your imported workflow, the fact it's Active, node settings) to a local folder (`~/.n8n`) automatically — so steps 4-6 above are genuinely one-time. You will NOT need to re-import the workflow every time you restart `npx n8n`.

## Every time you want to test or demo this (repeat routine)

Two terminals, then a request:

**Terminal A — the duplicate-check API:**
```
python task2_automation/duplicate_check_api.py
```
Wait for `Running on http://127.0.0.1:5001`.

**Terminal B — n8n itself:**
```
npx n8n
```
Wait for `Editor is now accessible via: http://localhost:5678/`, then open that URL in your browser. Your workflow should already be there (n8n remembered it) — open it and confirm the **Active** toggle (top right) is still on.

**Send a test request** (from a third terminal, or Postman) at the workflow's **Production URL** (click the Webhook node → copy the Production URL shown there):
```
curl -X POST http://localhost:5678/webhook/check-new-person -H "Content-Type: application/json" \
  -d "{\"name\":\"Isha Chopra\",\"email\":\"isha.chopra95@mailtest.example.org\",\"phone\":\"\"}"
```
- An existing person (like the example above) → should trigger the alert (check your webhook.site tab / Slack).
- A brand-new name/email → should NOT trigger an alert, just a plain "new" response.

When you're done, `Ctrl+C` both terminals — nothing is lost, your workflow/settings are saved for next time.

**Before your final submission:** once you've tested both cases and recorded them, go back into n8n → **Workflow menu → Download**, and overwrite `n8n_workflow.json` in this repo with that real, tested export, then commit it (see main README's commit plan).

## Known limitation

The assignment mentions a webhook/email/drive trigger receiving "a new CSV" (plural rows). To keep this demoable in a short video, this flow checks **one person at a time** via a JSON webhook body rather than parsing a whole uploaded CSV file. A production version would add an n8n "Read Binary File" / "Spreadsheet File" node before this, split the rows with "Split In Batches", and loop this same duplicate-check logic per row.
