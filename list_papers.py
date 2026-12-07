import duckdb

db = duckdb.connect("etl.db", read_only=True)
out = []

out.append("=== PAPERS (most viability numbers in abstract first) ===")
rows = db.execute("""
    SELECT a.pmid, a.year, a.title, count(m.mention_id) AS viability_numbers
    FROM article a
    LEFT JOIN abstract_mention m ON m.pmid = a.pmid AND m.kind = 'viability'
    GROUP BY a.pmid, a.year, a.title
    ORDER BY viability_numbers DESC, a.year DESC
""").fetchall()
for pmid, year, title, n in rows:
    out.append(f"{pmid} | {year} | {n} viability numbers | {title}")

out.append("")
out.append("=== NUMBERS FOUND IN ABSTRACTS ===")
for pmid, kind, q, value, unit, sentence in db.execute(
    "SELECT pmid, kind, qualifier, value, unit, sentence FROM abstract_mention ORDER BY mention_id"
).fetchall():
    out.append(f"{pmid} | {kind} {q}{value} {unit} | {sentence}")

with open("papers.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
print(f"Wrote papers.txt ({len(rows)} papers). Open it with: notepad papers.txt")