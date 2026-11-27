"""Connects the stages: ingest -> extract -> summarize -> save -> notify."""
import hashlib
import json
import logging
import re

from . import config, db, extract, sources, summarize

log = logging.getLogger("pipeline")


def scan_replay_folder():
    """PDFs dropped in replay/ go through the same pipeline.
    File name: SYMBOL__Company Name.pdf  (useful for demos and when an exchange blocks)."""
    out = []
    for path in sorted(config.REPLAY_DIR.glob("*.pdf")):
        symbol, _, name = path.stem.partition("__")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        out.append({"key": f"REPLAY:{digest}", "exchange": "REPLAY", "symbol": symbol,
                    "company": name or symbol, "filing_date": "", "url": f"replay/{path.name}"})
    return out


def discover(emit):
    """Ask every source. If one fails, the others still run."""
    found = 0
    for name, fetch in (("REPLAY", scan_replay_folder), ("NSE", sources.fetch_nse),
                        ("BSE", sources.fetch_bse)):
        try:
            filings = fetch()
            added = sum(db.add_filing(f) for f in filings)
            found += added
            emit({"type": "log", "message": f"{name}: {len(filings)} transcripts, {added} new"})
        except Exception as e:  # network errors, blocking, changed response shape
            log.warning("%s failed: %s", name, e)
            emit({"type": "log", "message": f"{name} unavailable: {type(e).__name__}: {e}"[:200]})
    return found


def load_pdf(filing):
    if filing["exchange"] == "REPLAY":
        return (config.ROOT / filing["url"]).read_bytes()
    cache = config.DB_PATH.parent / "cache"
    path = cache / (hashlib.sha256(filing["url"].encode()).hexdigest() + ".pdf")
    if path.exists():  # a retry does not hit the exchange again
        return path.read_bytes()
    pdf = sources.download_pdf(filing["url"])
    cache.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf)
    return pdf


def save_files(summary, key, transcript):
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9]+", "_",
                  f"{summary['nse_symbol'] or summary['scrip_code']}_{summary['quarter']}_{summary['source']}")
    name += "_" + hashlib.sha256(key.encode()).hexdigest()[:6]  # never overwrite
    (config.OUTPUT_DIR / f"{name}.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (config.OUTPUT_DIR / f"{name}.txt").write_text(transcript, encoding="utf-8")
    (config.OUTPUT_DIR / f"{name}.md").write_text(
        summarize.to_markdown(summary), encoding="utf-8")


def process(filing, emit):
    label = f"{filing['company']} ({filing['exchange']})"

    def progress(msg):
        emit({"type": "log", "message": f"{label}: {msg}"})

    try:
        progress("downloading")
        pdf = load_pdf(filing)
        digest = hashlib.sha256(pdf).hexdigest()
        if db.already_summarised(digest):
            db.mark(filing["key"], "skipped", error="duplicate PDF", pdf_hash=digest)
            progress("skipped, same PDF already summarised")
            return
        progress("extracting text")
        text, first_pages = extract.extract_text(pdf)
        summary = summarize.summarize(text, filing, first_pages, progress)
        save_files(summary, filing["key"], text)
        db.mark(filing["key"], "done", pdf_hash=digest, summary=summary)
        emit({"type": "summary", "summary": summary})
    except extract.NotATranscript as e:
        db.mark(filing["key"], "skipped", error=str(e))
        progress(f"skipped, {e}")
    except Exception as e:
        log.exception("Failed: %s", label)
        db.mark(filing["key"], "failed", error=str(e)[:500])
        progress(f"failed (will retry up to {config.MAX_ATTEMPTS} times): {e}"[:250])


def run_cycle(emit):
    discover(emit)
    if not config.GEMINI_API_KEY:
        emit({"type": "log", "message": "Add GEMINI_API_KEY to .env and restart"})
        return
    for filing in db.pending(config.MAX_PER_CYCLE):
        process(filing, emit)
