"""Run with:  python -m unittest discover tests
No internet or API key needed: the LLM is replaced by a fake."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app import config, db, extract, pipeline, sources, summarize

LINE = "Revenue for the quarter grew by 12 percent to Rs. 1,200 crores."


def make_pdf(pages=6):
    doc = pymupdf.open()
    for n in range(1, pages + 1):
        body = [f"Speaker {n}.{i}: general discussion about business" for i in range(40)]
        body.insert(20, LINE)  # real content sits in the middle of a page
        start = ["Moderator: welcome to the call"] if n == 1 else []
        lines = ["Test Ltd Q2 FY27", *start, *body, f"Page {n} of {pages}"]
        doc.new_page().insert_text((40, 40), "\n".join(lines), fontsize=9)
    return doc.tobytes()


def fake_llm(prompt):
    if "TRANSCRIPT PART" in prompt:
        return {"tone": "positive", "management_commentary": [
            {"point": "Revenue grew 12 percent", "quote": LINE},
            {"point": "Revenue grew by 12 percent", "quote": LINE},     # duplicate
            {"point": "Revenue grew 99 percent", "quote": LINE},        # wrong number
            {"point": "A new plant", "quote": "we will open a new plant soon"}],  # fake quote
            "key_metrics": [{"metric": "Revenue", "value": "Rs. 1,200 crores",
                             "context": "quarter", "quote": LINE}]}
    return {"tldr": ["Revenue grew 12 percent.", "Profit rose 50 percent."],
            "management_tone": "Positive", "management_commentary": [0]}


class PipelineTests(unittest.TestCase):
    def test_filters_only_transcripts(self):
        rows = [{"desc": "Analyst Meet", "attchmntText": "Transcript of earnings call",
                 "attchmntFile": "https://x/a.pdf", "seq_id": "1"},
                {"desc": "Board Meeting", "attchmntFile": "https://x/b.pdf"}]
        self.assertEqual([f["key"] for f in sources.parse_nse(rows)], ["NSE:1"])
        bse = [{"NEWSSUB": "Earnings Call Transcript", "ATTACHMENTNAME": "c.pdf", "NEWSID": "9"}]
        self.assertEqual(sources.parse_bse(bse)[0]["key"], "BSE:9")

    def test_cleaning_removes_page_numbers(self):
        text, _ = extract.extract_text(make_pdf())
        self.assertNotIn("Page 2 of", text)
        self.assertNotIn("Test Ltd Q2 FY27", text)  # repeated header removed
        self.assertIn("Revenue for the quarter", text)

    def test_short_pdf_is_rejected(self):
        doc = pymupdf.open()
        doc.new_page().insert_text((40, 40), "Please find the link to the recording")
        with self.assertRaises(extract.NotATranscript):
            extract.extract_text(doc.tobytes())

    def test_chunks_cover_whole_text(self):
        text = "".join(f"line {i}\n" for i in range(10000))
        chunks = extract.chunk_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(text.startswith(chunks[0]) and text.endswith(chunks[-1]))
        self.assertTrue(all(len(c) <= 30000 for c in chunks))

    def test_full_run_grounding_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "replay").mkdir()
            (tmp / "replay" / "TEST__Test Ltd.pdf").write_bytes(make_pdf())
            events = []
            with mock.patch.multiple(config, ROOT=tmp, REPLAY_DIR=tmp / "replay",
                                     OUTPUT_DIR=tmp / "outputs", DB_PATH=tmp / "data" / "t.db",
                                     GEMINI_API_KEY="fake"), \
                 mock.patch.object(summarize.llm, "ask_json", fake_llm), \
                 mock.patch.object(sources, "fetch_nse", side_effect=OSError("blocked")), \
                 mock.patch.object(sources, "fetch_bse", return_value=[]):
                pipeline.run_cycle(events.append)
                pipeline.run_cycle(events.append)  # second run must not repeat work
                results = db.all_summaries()
                files = list((tmp / "outputs").iterdir())
        self.assertEqual(len(results), 1)
        self.assertEqual(sum(e["type"] == "summary" for e in events), 1)
        self.assertEqual(results[0]["quarter"], "Q2 FY27")
        self.assertEqual([p["point"] for p in results[0]["management_commentary"]],
                         ["Revenue grew 12 percent"])
        self.assertEqual(results[0]["key_metrics"][0]["value"], "Rs. 1,200 crores")
        self.assertEqual(results[0]["tldr"], ["Revenue grew 12 percent."])
        self.assertEqual(results[0]["grounding"]["points_rejected"], 2)
        self.assertEqual(sorted(f.suffix for f in files), [".json", ".md", ".txt"])

    def test_call_date_and_watchlist(self):
        self.assertEqual(summarize.find_call_date("call held on November 20, 2026"), "2026-11-20")
        self.assertEqual(summarize.find_call_date("held on 5th October 2026"), "2026-10-05")
        self.assertTrue(sources.watched({"exchange": "NSE", "symbol": "INFY"}))
        self.assertFalse(sources.watched({"exchange": "BSE", "symbol": "999999"}))


if __name__ == "__main__":
    unittest.main()
