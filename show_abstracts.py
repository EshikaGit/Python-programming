import sys
import duckdb

db = duckdb.connect("etl.db", read_only=True)
pmids = sys.argv[1:]
if pmids:
    marks = ",".join("?" for _ in pmids)
    rows = db.execute(
        f"SELECT pmid, year, journal, title, doi, abstract FROM article WHERE pmid IN ({marks}) ORDER BY pmid",
        pmids,
    ).fetchall()
else:
    rows = db.execute(
        "SELECT pmid, year, journal, title, doi, abstract FROM article ORDER BY year DESC, pmid"
    ).fetchall()

with open("abstracts.txt", "w", encoding="utf-8") as f:
    for pmid, year, journal, title, doi, abstract in rows:
        f.write(f"PMID {pmid} | {year} | {journal}\n{title}\nDOI: {doi}\n\n{abstract}\n")
        f.write("\n" + "=" * 80 + "\n\n")
print(f"Wrote abstracts.txt ({len(rows)} abstracts). Open it with: notepad abstracts.txt")