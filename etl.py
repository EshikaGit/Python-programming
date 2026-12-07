"""Build etl.db: PubMed articles + abstract numbers + hand-curated measurements.

    uv run python scripts/etl.py config.yaml etl.db   (called by the Makefile)

    article           <- PubMed (esearch + efetch, cached in data/raw/pubmed)
    abstract_mention  <- regex extraction from those abstracts (extract.py)
    material          <- data/curated/materials.csv     (you, reading the papers)
    measurement       <- data/curated/measurements.csv  (you, reading the papers)
    biocompat_label   <- VIEW: viability >= 70 % (ISO 10993-5)  -> the ML target

Idempotent: the database is deleted and rebuilt from scratch; every insert is ordered, so the
same inputs always give the same rows with the same ids.
"""

import csv
import sys
from pathlib import Path

import duckdb
import yaml

from . import extract, pubmed

MATERIAL_COLS = ["material_id", "name", "role", "chemistry_family", "notes"]
MEASUREMENT_COLS = ["pmid", "material_id", "property", "value", "assay", "cell_line",
                    "exposure_h", "source_location", "notes"]
REQUIRED = {"materials.csv": ["material_id", "name", "role"],
            "measurements.csv": ["pmid", "material_id", "property", "value"]}


class CuratedDataError(ValueError):
    """A hand-edited CSV is inconsistent; the message says file, row, and what to fix."""


def read_csv(path: Path, cols: list[str]) -> list[dict]:
    """Read a curated CSV (Excel-safe: BOM, blank lines, stray spaces) into dicts; '' -> None."""
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.DictReader(line for line in f if line.strip() and not line.startswith("#"))
        missing = [c for c in REQUIRED[path.name] if c not in (rows.fieldnames or [])]
        if missing:
            raise CuratedDataError(f"{path}: missing required column(s) {missing}")
        out = []
        for i, r in enumerate(rows, start=2):  # row 1 is the header
            r = {c: (r.get(c) or "").strip() or None for c in cols}
            for c in REQUIRED[path.name]:
                if r[c] is None:
                    raise CuratedDataError(f"{path} row {i}: '{c}' is empty")
            out.append(r)
    return out


def to_float(path: Path, row_no: int, col: str, s: str | None) -> float | None:
    """Parse a number from a curated CSV cell; a clear error names file, row and column."""
    if s is None:
        return None
    try:
        return float(s)
    except ValueError:
        raise CuratedDataError(f"{path} {col}={s!r} is not a number (row {row_no})") from None


def insert_all(db: duckdb.DuckDBPyConnection, sql: str, rows: list) -> None:
    """executemany, but an empty list is fine (DuckDB itself refuses one)."""
    if rows:
        db.executemany(sql, rows)


def build(cfg: dict, out: str) -> dict:
    p = cfg["pubmed"]
    raw_dir = Path(cfg["paths"]["raw_dir"])
    cur_dir = Path(cfg["paths"]["curated_dir"])

    # --- extract: PubMed --------------------------------------------------------------------
    pmids = pubmed.search(cfg, raw_dir)
    articles = pubmed.fetch_records(pmids, raw_dir, p["tool"], p["email"])
    if not articles:
        raise RuntimeError("PubMed returned no articles: refusing to build an empty database")

    # --- transform: numbers in abstracts ----------------------------------------------------
    mentions = []
    for a in articles:  # articles are sorted by pmid -> deterministic mention_id
        for m in extract.extract_mentions(a["abstract"]):
            mentions.append((a["pmid"], m["kind"], m["value"], m["unit"], m["qualifier"],
                             m["sentence"]))

    # --- transform: hand-curated CSVs (validated against what was retrieved) ----------------
    mat_path, meas_path = cur_dir / "materials.csv", cur_dir / "measurements.csv"
    materials = read_csv(mat_path, MATERIAL_COLS)
    measurements = read_csv(meas_path, MEASUREMENT_COLS)
    have_pmids = {a["pmid"] for a in articles}
    have_mats = {m["material_id"] for m in materials}
    if len(have_mats) != len(materials):
        raise CuratedDataError(f"{mat_path}: duplicate material_id")
    for i, r in enumerate(measurements, start=2):
        r["value"] = to_float(meas_path, i, "value", r["value"])
        r["exposure_h"] = to_float(meas_path, i, "exposure_h", r["exposure_h"])
        if r["pmid"] not in have_pmids:
            raise CuratedDataError(f"{meas_path} row {i}: pmid {r['pmid']} is not in the article "
                                   "table (typo, or outside the query in config.yaml)")
        if r["material_id"] not in have_mats:
            raise CuratedDataError(f"{meas_path} row {i}: material_id {r['material_id']!r} "
                                   f"is not defined in {mat_path.name}")
    measurements.sort(key=lambda r: (r["pmid"], r["material_id"], r["property"],
                                     r["source_location"] or "", r["value"]))

    # --- load: rebuild from scratch ---------------------------------------------------------
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).unlink(missing_ok=True)
    Path(out + ".wal").unlink(missing_ok=True)
    db = duckdb.connect(out)
    try:
        db.execute(Path("schema.sql").read_text(encoding="utf-8"))
        insert_all(db, "INSERT INTO article VALUES (?, ?, ?, ?, ?, ?)",
                       [(a["pmid"], a["doi"], a["title"], a["abstract"], a["year"], a["journal"])
                        for a in articles])
        insert_all(db, "INSERT INTO abstract_mention VALUES (?, ?, ?, ?, ?, ?, ?)",
                       [(i, *m) for i, m in enumerate(mentions, start=1)])
        insert_all(db, "INSERT INTO material VALUES (?, ?, ?, ?, ?)",
                       [tuple(r[c] for c in MATERIAL_COLS)
                        for r in sorted(materials, key=lambda r: r["material_id"])])
        insert_all(
            db, "INSERT INTO measurement VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(i, r["pmid"], r["material_id"], r["property"],
              r["value"], r["assay"], r["cell_line"], r["exposure_h"], r["source_location"],
              r["notes"]) for i, r in enumerate(measurements, start=1)])
        counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                  for t in ("article", "abstract_mention", "material", "measurement")}
        counts["with_abstract"] = db.execute(
            "SELECT count(*) FROM article WHERE abstract IS NOT NULL").fetchone()[0]
        counts["labelled"] = db.execute("SELECT count(*) FROM biocompat_label").fetchone()[0]
    except duckdb.ConstraintException as e:  # unknown role/property, duplicate key, bad reference
        db.close()
        Path(out).unlink(missing_ok=True)
        raise CuratedDataError(f"database rejected the data: {e}\n"
                               "(allowed values for role/property are listed in schema.sql)") from e
    except Exception:
        db.close()
        Path(out).unlink(missing_ok=True)
        raise
    db.close()
    return counts


def main(config: str, out: str) -> None:
    cfg = yaml.safe_load(open(config, encoding="utf-8"))
    c = build(cfg, out)
    print(f"[etl] {c['article']} articles ({c['with_abstract']} with abstracts), "
          f"{c['abstract_mention']} abstract mentions, {c['material']} materials, "
          f"{c['measurement']} measurements ({c['labelled']} viability labels) -> {out}")
    if c["measurement"] == 0:
        print("[etl] note: data/curated/measurements.csv has no rows yet "
              "(add the numbers you read from the papers; see data/curated/README.md)")


if __name__ == "__main__":
    main(*sys.argv[1:])
