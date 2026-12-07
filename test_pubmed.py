import json
import tempfile
import unittest
from pathlib import Path

from biobatt import pubmed
from helpers import ALL_PMIDS, FIXTURE, MockEutils, start_mock

CFG = {"pubmed": {"tool": "t", "email": "t@example.org", "query": "battery[tiab]",
                   "mindate": "2000/01/01", "maxdate": "2026/10/05", "retmax": 500}}


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        pubmed.store_efetch(FIXTURE.read_bytes(), self.tmp / "articles")

    def rec(self, pmid):
        import xml.etree.ElementTree as ET
        return pubmed.parse_article(ET.fromstring((self.tmp / "articles" / f"{pmid}.xml").read_text("utf-8")))

    def test_stores_one_file_per_article(self):
        self.assertEqual(sorted(p.stem for p in (self.tmp / "articles").glob("*.xml")), ALL_PMIDS)

    def test_normal_record(self):
        r = self.rec("90000001")
        self.assertEqual((r["doi"], r["year"], r["journal"]),
                         ("10.0000/synthetic.1", 2021, "Journal of Synthetic Test Data"))
        self.assertIn("exceeded 95%", r["abstract"])
        self.assertIn("< 70%", r["abstract"])  # XML entity &lt; decoded

    def test_missing_abstract_and_medlinedate(self):
        r = self.rec("90000002")
        self.assertIsNone(r["abstract"])
        self.assertIsNone(r["doi"])
        self.assertEqual(r["year"], 2019)

    def test_inline_tags_and_labelled_abstract(self):
        r = self.rec("90000003")
        self.assertEqual(r["title"], "Mg-ion microbattery: in vitro cytotoxicity of MnO2 cathodes.")
        # section without final period gets one, so sentences don't fuse across sections
        self.assertIn("in extracts. The device", r["abstract"])


class LivePathTests(unittest.TestCase):
    """Exercises search + fetch + cache against a local mock of E-utilities."""

    def setUp(self):
        self.srv, url = start_mock()
        pubmed.EUTILS, pubmed.PAUSE = url, 0.0
        self.raw = Path(tempfile.mkdtemp())

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_search_fetch_then_cache(self):
        pmids = pubmed.search(CFG, self.raw)
        self.assertEqual(pmids, ALL_PMIDS)  # sorted even though server returned reversed
        recs = pubmed.fetch_records(pmids, self.raw, "t", "t@example.org")
        self.assertEqual([r["pmid"] for r in recs], ALL_PMIDS)
        n_calls = len(MockEutils.calls)
        self.assertEqual(n_calls, 2)  # one esearch + one efetch batch
        g = MockEutils.calls[0][2]
        self.assertEqual((g["tool"], g["email"], g["datetype"]), (["t"], ["t@example.org"], ["pdat"]))

        # second run: everything from cache, zero network calls
        self.assertEqual(pubmed.search(CFG, self.raw), ALL_PMIDS)
        pubmed.fetch_records(ALL_PMIDS, self.raw, "t", "t@example.org")
        self.assertEqual(len(MockEutils.calls), n_calls)

    def test_changed_query_triggers_new_search(self):
        pubmed.search(CFG, self.raw)
        cfg2 = {"pubmed": {**CFG["pubmed"], "query": "something else"}}
        pubmed.search(cfg2, self.raw)
        self.assertEqual(len(MockEutils.calls), 2)
        self.assertEqual(json.loads((self.raw / "search.json").read_text())["params"]["query"],
                         "something else")

    def test_whitespace_in_query_does_not_bust_cache(self):
        pubmed.search(CFG, self.raw)
        cfg2 = {"pubmed": {**CFG["pubmed"], "query": "battery[tiab]\n  "}}
        pubmed.search(cfg2, self.raw)
        self.assertEqual(len(MockEutils.calls), 1)


if __name__ == "__main__":
    unittest.main()
