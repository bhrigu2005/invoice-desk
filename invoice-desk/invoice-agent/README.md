# Invoice Desk (PS-1: invoice PDF to decision)

## Run on your laptop
    pip install -r requirements.txt
    set GEMINI_API_KEY=your-key        (Windows)   |   export GEMINI_API_KEY=your-key   (Mac/Linux)
    python app.py                          then open http://localhost:5000

## Put it online (Render free plan)
1. Create a GitHub repository and upload everything in this folder.
2. On render.com: New > Web Service > pick the repository. Build and start commands are in render.yaml.
3. Paste your Gemini API key when asked for GEMINI_API_KEY. Never put the key in the code.
4. Open the link. Check that "Read by" shows a Gemini model, not "basic text reader".

Free plan: the service sleeps when idle (open it a few minutes before a demo) and past runs are
erased on restart or redeploy. Anyone with the link can run invoices (limit: DAILY_LIMIT, 100 a day),
and the Gemini free tier has its own rate limits.

## How it decides
Gemini only reads the PDF. Fixed rules in pipeline.py decide, so text in an invoice cannot argue its way to approval.
Worst check wins: REJECT > HOLD > REVIEW > APPROVE.

| Check | Outcome |
|---|---|
| Missing vendor, number, date or total | HOLD |
| Arithmetic or line items do not add up, tax not shown, non-INR | REVIEW |
| Unknown or blocked vendor / look-alike name | REJECT / REVIEW |
| Same file or same vendor + number / same vendor, date, amount | REJECT / REVIEW |
| PO does not exist / belongs to another vendor | HOLD / REJECT |
| No PO quoted | REVIEW if exactly one open PO fits, else HOLD |
| More than open PO balance + tolerance (2%, max INR 5,000) | REVIEW |
| Less than open balance | APPROVE as part invoice |

## Demo order (press "Reset demo data" first)
| Run | Expected | Point to make |
|---|---|---|
| 1 clean invoice | APPROVE | happy path |
| 1 clean invoice again | REJECT | duplicate payment blocked |
| 2 then 3 split PO | APPROVE, APPROVE | PO balance is tracked |
| 4 over tolerance | REVIEW | a person stays in the loop |
| 5 scanned invoice | APPROVE | Gemini reads an image-only PDF (needs API key) |
| 6 missing number | HOLD | drafts the message to the vendor (it is not sent) |
| 7 unknown vendor | REJECT | fraud control |

## Assumptions and limits (say these if asked)
- Vendors and POs are made-up CSV files in data/. POs are pre-tax, in INR, with no line-level matching.
- No email intake; invoices are uploaded. A short pause between stages keeps them visible.
