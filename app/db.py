"""SQLite storage. One row per filing; the row's status shows where it is."""
import json
import sqlite3

from . import config


def connect():
    config.DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS filings (
        key TEXT PRIMARY KEY,      -- exchange + id, so a filing is stored once
        exchange TEXT, symbol TEXT, company TEXT, filing_date TEXT, url TEXT,
        status TEXT DEFAULT 'new', -- new / done / failed / skipped
        attempts INTEGER DEFAULT 0,
        error TEXT, pdf_hash TEXT, summary TEXT)""")
    return conn


def add_filing(f):
    """Returns True only if this filing was not seen before."""
    with connect() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO filings (key, exchange, symbol, company, filing_date, url) "
            "VALUES (:key, :exchange, :symbol, :company, :filing_date, :url)", f)
        return cur.rowcount == 1


def pending(limit):
    """New filings plus failed ones that still have retries left."""
    with connect() as c:
        rows = c.execute(
            "SELECT * FROM filings WHERE status='new' OR (status='failed' AND attempts<?) "
            "ORDER BY attempts, exchange='REPLAY' DESC, filing_date DESC LIMIT ?", (config.MAX_ATTEMPTS, limit))
        return [dict(r) for r in rows]


def already_summarised(pdf_hash):
    """The same PDF is usually filed on both NSE and BSE."""
    with connect() as c:
        return c.execute("SELECT 1 FROM filings WHERE pdf_hash=? AND status='done'",
                         (pdf_hash,)).fetchone() is not None


def mark(key, status, error=None, pdf_hash=None, summary=None):
    with connect() as c:
        c.execute(
            "UPDATE filings SET status=?, error=?, pdf_hash=COALESCE(?, pdf_hash), "
            "summary=COALESCE(?, summary), attempts=attempts+? WHERE key=?",
            (status, error, pdf_hash, json.dumps(summary) if summary else None,
             1 if status == "failed" else 0, key))


def all_summaries():
    with connect() as c:
        rows = c.execute("SELECT summary FROM filings WHERE status='done' "
                         "ORDER BY filing_date DESC")
        return [json.loads(r["summary"]) for r in rows]
