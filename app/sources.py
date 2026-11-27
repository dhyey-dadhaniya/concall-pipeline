"""Stage 1 (ingest): ask NSE and BSE for announcements and keep only transcripts.

These are the unofficial JSON endpoints used by the exchange websites. They can
change or block a client, so each exchange is handled separately.
"""
import logging
import re
import time
from datetime import datetime, timedelta

import httpx

from . import config

log = logging.getLogger("sources")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
NSE_API = "https://www.nseindia.com/api/corporate-announcements"
NSE_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
BSE_API = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_FILES = "https://www.bseindia.com/xml-data/corpfiling"


def is_transcript(text):
    """True if the announcement headline talks about a call transcript."""
    return bool(re.search(r"transcript", text or "", re.IGNORECASE))


def new_client(referer):
    return httpx.Client(headers={**HEADERS, "Referer": referer},
                        timeout=30, follow_redirects=True)


def watched(filing):
    """Keep only companies on the watchlist (matched by NSE symbol or BSE code)."""
    if filing["exchange"] == "NSE":
        return filing["symbol"] in config.WATCHLIST
    return filing["symbol"] in config.WATCHLIST.values()


def parse_nse(rows):
    out = []
    for r in rows:
        text = f"{r.get('desc', '')} {r.get('attchmntText', '')}"
        url = r.get("attchmntFile") or ""
        if is_transcript(text) and url.lower().endswith(".pdf"):
            out.append({
                "key": f"NSE:{r.get('seq_id') or url}",
                "exchange": "NSE",
                "symbol": r.get("symbol", ""),
                "company": r.get("sm_name") or r.get("symbol", ""),
                "filing_date": (r.get("sort_date") or "")[:10],
                "url": url,
            })
    return out


def parse_bse(rows):
    out = []
    for r in rows:
        text = f"{r.get('NEWSSUB', '')} {r.get('HEADLINE', '')}"
        name = r.get("ATTACHMENTNAME") or ""
        if is_transcript(text) and name:
            out.append({
                "key": f"BSE:{r.get('NEWSID') or name}",
                "exchange": "BSE",
                "symbol": str(r.get("SCRIP_CD", "")),
                "company": r.get("SLONGNAME") or str(r.get("SCRIP_CD", "")),
                "filing_date": (r.get("NEWS_DT") or "")[:10],
                "url": f"{BSE_FILES}/AttachLive/{name}",
            })
    return out


def fetch_nse():
    today = datetime.now()
    start = today - timedelta(days=config.LOOKBACK_DAYS)
    params = {"index": "equities",
              "from_date": start.strftime("%d-%m-%Y"),
              "to_date": today.strftime("%d-%m-%Y")}
    with new_client(NSE_PAGE) as client:
        res = client.get(NSE_API, params=params)
        if res.status_code in (401, 403):
            client.get(NSE_PAGE)  # pick up cookies, then try once more
            time.sleep(2)
            res = client.get(NSE_API, params=params)
        res.raise_for_status()
        return [f for f in parse_nse(res.json()) if watched(f)]


def fetch_bse():
    """Asks BSE about each watched company separately, over the whole lookback period."""
    today = datetime.now()
    start = today - timedelta(days=config.LOOKBACK_DAYS)
    found, total = [], 0
    with new_client("https://www.bseindia.com/") as client:
        client.headers["Origin"] = "https://www.bseindia.com"
        client.get("https://www.bseindia.com/")  # pick up cookies like a browser does
        for code in config.WATCHLIST.values():
            res = client.get(BSE_API, params={
                "pageno": 1, "strCat": "-1", "subcategory": "-1",
                "strPrevDate": start.strftime("%Y%m%d"),
                "strToDate": today.strftime("%Y%m%d"),
                "strScrip": code, "strSearch": "P", "strType": "C"})
            res.raise_for_status()
            rows = res.json().get("Table") or []
            total += len(rows)
            found += [f for f in parse_bse(rows) if watched(f)]
            time.sleep(1)  # be polite to the server
    log.info("BSE returned %d announcements for the watchlist", total)
    return found


def download_pdf(url):
    referer = "https://www.bseindia.com/" if "bseindia" in url else NSE_PAGE
    with new_client(referer) as client:
        res = client.get(url)
        if res.status_code == 404 and "/AttachLive/" in url:
            res = client.get(url.replace("/AttachLive/", "/AttachHis/"))  # older files
        res.raise_for_status()
    if not res.content.startswith(b"%PDF"):
        raise ValueError("Server did not return a PDF (blocked or wrong link)")
    time.sleep(1)
    return res.content
