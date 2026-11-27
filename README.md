# Concall Transcript Pipeline

Watches NSE and BSE for earnings call transcripts, summarises them with an LLM and shows
the summaries on a live web page.

## Setup (Python 3.10+)

    pip install -r requirements.txt
    cp .env.example .env      # Windows: copy .env.example .env
    # put your Gemini API key (from Google AI Studio) in .env
    python run.py

Open http://127.0.0.1:8000

## Architecture

    NSE / BSE / replay folder
            |  app/sources.py     poll, keep transcript filings
            v
        SQLite (app/db.py)        de-duplicate, status, retries
            |  app/extract.py     PDF -> clean text -> overlapping chunks
            v
        app/summarize.py          map -> grounding check -> reduce
            |  app/pipeline.py    save JSON + Markdown to outputs/
            v
        app/main.py               REST + WebSocket -> static/index.html

## Design choices

- **Polling:** the exchange websites expose JSON endpoints but no push feed that I used.
- **SQLite:** no server to install; enough for one worker.
- **Two levels of de-duplication:** filing id per exchange, then PDF hash across exchanges.
- **Map-reduce:** long transcripts are split into overlapping chunks.
- **Grounding:** every point needs a verbatim quote containing its numbers, checked in code.
  The reduce step only selects point ids.
- **Failure handling:** each source and each filing fails independently; up to 3 attempts.

## Output

For each call, `outputs/` gets `.json`, `.md` and `.txt` (extracted transcript).
JSON fields: company, scrip_code, nse_symbol, quarter, call_date, filing_date, source,
source_url, tldr, management_tone, management_commentary, guidance, segment_performance,
key_metrics, notable_qa, risks, grounding, processed_at.

Changes to the suggested schema, and why: every item carries a `quote` so a reader (or a
downstream service) can verify it; `management_tone`, `filing_date` and `grounding` are added.

## WebSocket feed

Subscribe to `ws://127.0.0.1:8000/ws`. Messages are JSON:
`{"type": "summary", "summary": {...}}` or `{"type": "log", "message": "..."}`.
Summaries produced before you connected are available at `GET /api/summaries`.

## Companies watched

Set by `WATCHLIST` (default: INFY, HDFCBANK, MARUTI, SUNPHARMA, TATASTEEL, NOCIL).

## Replay mode

Put a PDF in `replay/` named `SYMBOL__Company Name.pdf`. The next cycle processes it
like a live filing.

## Tests

    python -m unittest discover tests

## Companies tested

Real runs on 27 Nov 2026, Q2 FY27. Sample outputs are in `outputs/`.

| Company | Sector | Result |
|---|---|---|
| Infosys | IT | Summarised |
| HDFC Bank | Bank | Summarised |
| Sun Pharma | Pharma | Summarised |
| Tata Steel | Metals | Summarised |
| NOCIL | Chemicals | Summarised |
| Maruti Suzuki | Auto | Skipped: the filing is a one-page letter linking to the company website |

Both NSE and BSE returned filings in the last run, and BSE copies of PDFs already
summarised from NSE were skipped by hash. An earlier BSE all-company query returned 403.

Models used: `gemini-flash-latest` at first, then `gemini-flash-lite-latest` (set with
`GEMINI_MODEL`) after hitting HTTP 429 on the free tier.



## Known limitations

- Exchange endpoints are unofficial and may block requests or change.
- BSE: only the first page of results per company is read, and BSE sometimes returns 403.
- XBRL is not parsed; scrip codes come from the watchlist and call_date from the cover
  letter (null if not found).
- Filings whose headline lacks the word "transcript" are missed.
- Scanned PDFs are skipped (no OCR).
- Link-only filings (Maruti) are not followed to the company website.
- De-duplication compares file bytes, so a re-filed copy with different bytes is
  summarised again (NOCIL was processed twice).
- The grounding check proves a quote and its numbers exist, not that the point interprets
  them correctly. The overview and tone are less strictly checked than the points.
- A quarter label may be wrong if the call mentions another quarter first.
- Free LLM limits restrict how many filings are processed per cycle.
- The grounding check trusts the source. The HDFC Bank transcript says quarterly PAT is
  "Rs 19.5 billion", while news reports give Rs 19,510 crore (about Rs 195 billion).
  The summary repeats the transcript's figure.
- call_date is null for Sun Pharma because the date was not found by the parser.

## What I'd do with more time

- Parse the XBRL attachment for scrip code, event date and quarter.
- OCR for scanned PDFs, and handle two-column layouts.
- Backfill a chosen company on demand.
- Get reliable BSE access, and match companies by ISIN instead of a hand-written list.
- A second model pass to check meaning, not only quotes and numbers.

## AI assistance

Built with help from an AI assistant (Claude).
