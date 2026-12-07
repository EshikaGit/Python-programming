"""Shared test helpers: a tiny local server that imitates NCBI E-utilities using the fixture."""
import json
import threading
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIXTURE = Path(__file__).parent / "fixtures" / "pubmed_sample.xml"
ALL_PMIDS = ["90000001", "90000002", "90000003"]


class MockEutils(BaseHTTPRequestHandler):
    calls: list = []

    def log_message(self, *a):  # keep test output quiet
        pass

    def _send(self, body: bytes, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        MockEutils.calls.append(("GET", u.path, parse_qs(u.query)))
        if u.path.endswith("esearch.fcgi"):
            body = {"esearchresult": {"count": str(len(ALL_PMIDS)), "idlist": ALL_PMIDS[::-1]}}
            self._send(json.dumps(body).encode(), "application/json")
        else:
            self.send_error(404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        q = parse_qs(self.rfile.read(n).decode())
        MockEutils.calls.append(("POST", self.path, q))
        want = set(q["id"][0].split(","))
        root = ET.parse(FIXTURE).getroot()
        for art in list(root):
            if art.findtext("MedlineCitation/PMID") not in want:
                root.remove(art)
        self._send(ET.tostring(root), "text/xml")


def start_mock():
    MockEutils.calls = []
    srv = HTTPServer(("127.0.0.1", 0), MockEutils)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"
