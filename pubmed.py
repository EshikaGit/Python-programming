"""PubMed retrieval (NCBI E-utilities) with an on-disk cache.

    esearch  (query -> PMIDs)      cached as   <raw_dir>/search.json
    efetch   (PMIDs -> XML)        cached as   <raw_dir>/articles/<pmid>.xml   (one file per article)

Why a cache?  PubMed changes daily.  Once the raw responses are committed to git, every
later run (yours, the grader's, a reviewer's) reads the same bytes: no network, same database.
Why the pauses?  NCBI allows ~3 requests/s without an API key; we use far less (one slow client).

Set EUTILS_BASE to point at a different server (the tests use a local mock).
"""

import json
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

EUTILS = os.environ.get("EUTILS_BASE", "https://eutils.ncbi.nlm.nih.gov/entrez/eutils")
PAUSE = float(os.environ.get("EUTILS_PAUSE", "0.4"))  # seconds between requests
BATCH = 100  # PMIDs per efetch request


# --- transport -----------------------------------------------------------------

def _http(method: str, endpoint: str, params: dict, tool: str, email: str) -> requests.Response:
    """One E-utilities call, with polite pacing and retries on transient errors."""
    params = {**params, "tool": tool, "email": email}
    kw = {"data": params} if method == "POST" else {"params": params}
    for attempt in range(5):
        time.sleep(PAUSE)
        try:
            r = requests.request(method, f"{EUTILS}/{endpoint}", timeout=60, **kw)
            if r.status_code == 200:
                return r
            if r.status_code not in (429, 500, 502, 503, 504):
                r.raise_for_status()  # a real client error (bad query, etc.): fail loudly
        except (requests.ConnectionError, requests.Timeout):
            pass  # network hiccup: back off and retry
        time.sleep(2**attempt)
    raise RuntimeError(
        f"NCBI E-utilities request failed after 5 tries ({endpoint}). "
        "Check your internet connection; if you already have data/raw/pubmed/ committed, "
        "make sure config.yaml's query/dates match search.json."
    )


# --- search --------------------------------------------------------------------

def search(cfg: dict, raw_dir: Path) -> list[str]:
    """Return the sorted PMIDs matching the configured query (cached)."""
    p = cfg["pubmed"]
    key = {k: p[k] for k in ("query", "mindate", "maxdate", "retmax")}
    key["query"] = " ".join(str(key["query"]).split())  # whitespace-insensitive cache key
    cache = raw_dir / "search.json"
    if cache.exists():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved["params"] == key:
            return saved["pmids"]
        print("[pubmed] config changed since search.json was written: searching again")

    r = _http(
        "GET", "esearch.fcgi",
        {"db": "pubmed", "term": key["query"], "retmode": "json", "retmax": key["retmax"],
         "datetype": "pdat", "mindate": key["mindate"], "maxdate": key["maxdate"]},
        p["tool"], p["email"],
    )
    res = r.json().get("esearchresult", {})
    if "ERROR" in res or "idlist" not in res:
        raise RuntimeError(f"PubMed rejected the query: {res.get('ERROR') or res}")
    pmids = sorted(res["idlist"])
    count = int(res.get("count", len(pmids)))
    if count > len(pmids):
        print(f"[pubmed] WARNING: {count} matches but retmax={key['retmax']}; raise retmax in config.yaml")
    raw_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"params": key, "count": count, "pmids": pmids}, indent=1),
                     encoding="utf-8")
    return pmids


# --- fetch ---------------------------------------------------------------------

def store_efetch(xml_bytes: bytes, art_dir: Path) -> list[str]:
    """Split one efetch response into per-article XML files; return the PMIDs stored."""
    art_dir.mkdir(parents=True, exist_ok=True)
    stored = []
    for art in ET.fromstring(xml_bytes).findall("PubmedArticle"):
        pmid = (art.findtext("MedlineCitation/PMID") or "").strip()
        if pmid:
            (art_dir / f"{pmid}.xml").write_text(ET.tostring(art, encoding="unicode"),
                                                 encoding="utf-8")
            stored.append(pmid)
    return stored


def fetch_records(pmids: list[str], raw_dir: Path, tool: str, email: str) -> list[dict]:
    """Return one parsed record per PMID, downloading only what is not cached yet."""
    art_dir = raw_dir / "articles"
    missing = [p for p in pmids if not (art_dir / f"{p}.xml").exists()]
    for i in range(0, len(missing), BATCH):
        chunk = missing[i : i + BATCH]
        r = _http("POST", "efetch.fcgi",
                  {"db": "pubmed", "id": ",".join(chunk), "rettype": "xml", "retmode": "xml"},
                  tool, email)
        got = store_efetch(r.content, art_dir)
        print(f"[pubmed] fetched {len(got)}/{len(chunk)} records (batch {i // BATCH + 1})")
    records = []
    for p in pmids:
        f = art_dir / f"{p}.xml"
        if f.exists():  # NCBI returns no <PubmedArticle> for a few record types (e.g. books)
            records.append(parse_article(ET.fromstring(f.read_text(encoding="utf-8"))))
    return sorted(records, key=lambda d: d["pmid"])


# --- parsing -------------------------------------------------------------------

def _text(e: ET.Element | None) -> str:
    """All text under an element (including inline <i>/<sub> tags), whitespace-normalised."""
    return " ".join("".join(e.itertext()).split()) if e is not None else ""


def parse_article(a: ET.Element) -> dict:
    """<PubmedArticle> -> {pmid, doi, title, abstract, year, journal}."""
    mc = a.find("MedlineCitation")
    art = mc.find("Article")
    parts = []
    for t in art.findall("Abstract/AbstractText"):
        s = _text(t)
        if s:
            parts.append(s if s[-1] in ".!?" else s + ".")
    pub = art.find("Journal/JournalIssue/PubDate")
    candidates = [_text(pub.find("Year")) if pub is not None else "",
                  _text(pub.find("MedlineDate")) if pub is not None else "",
                  _text(art.find("ArticleDate/Year"))]
    year = next((int(m.group()) for c in candidates if (m := re.search(r"(?:19|20)\d{2}", c))), None)
    doi = next((_text(i) for i in a.findall("PubmedData/ArticleIdList/ArticleId")
                if i.get("IdType") == "doi"), None)
    return {
        "pmid": mc.findtext("PMID").strip(),
        "doi": doi or None,
        "title": _text(art.find("ArticleTitle")),
        "abstract": " ".join(parts) or None,
        "year": year,
        "journal": _text(art.find("Journal/Title")) or None,
    }
