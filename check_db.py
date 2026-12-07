import duckdb
db = duckdb.connect("etl.db", read_only=True)
print("Measurements by property:")
for prop, n in db.execute("SELECT property, count(*) FROM measurement GROUP BY property ORDER BY 2 DESC").fetchall():
    print(f"  {prop}: {n}")
print("Viability labels:")
for label, n in db.execute("SELECT biocompatible, count(*) FROM biocompat_label GROUP BY biocompatible").fetchall():
    print(f"  {'biocompatible' if label else 'cytotoxic (<70%)'}: {n}")
print("Papers with curated data:", db.execute("SELECT count(DISTINCT pmid) FROM measurement").fetchone()[0])
