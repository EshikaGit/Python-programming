import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path

import duckdb
import yaml

from biobatt import etl, pubmed
from helpers import ALL_PMIDS, FIXTURE

ROOT = Path(__file__).resolve().parent.parent
MATERIALS = "material_id,name,role,chemistry_family,notes\nzn_foil,Zinc foil,anode,Zn-ion,\nhydrogel,PVA hydrogel,electrolyte,Zn-ion,\n"
MEASUREMENTS = (
    "pmid,material_id,property,value,assay,cell_line,exposure_h,source_location,notes\n"
    "90000003,zn_foil,viability_pct,92.5,MTT,HaCaT,24,Abstract,\n"
    "90000001,zn_foil,viability_pct,55,MTT,L929,72,Table 1,unprotected zinc extract\n"
    "90000001,hydrogel,viability_pct,95,MTT,L929,72,Table 1,\n"
    "90000001,hydrogel,capacity_mAh_per_g,1250,,,,Table 2,\n")


def make_project(measurements=MEASUREMENTS, materials=MATERIALS, bom=False):
    """A throw-away project dir with cached raw data (so no network) and curated CSVs."""
    d = Path(tempfile.mkdtemp())
    raw, cur = d / "raw", d / "curated"
    cur.mkdir()
    pubmed.store_efetch(FIXTURE.read_bytes(), raw / "articles")
    cfg = {"pubmed": {"tool": "t", "email": "t@example.org", "query": "battery[tiab]",
                      "mindate": "2000/01/01", "maxdate": "2026/10/05", "retmax": 500},
           "paths": {"raw_dir": str(raw), "curated_dir": str(cur)}}
    import json
    params = {k: cfg["pubmed"][k] for k in ("query", "mindate", "maxdate", "retmax")}
    (raw / "search.json").write_text(json.dumps({"params": params, "count": 3, "pmids": ALL_PMIDS}))
    enc = "utf-8-sig" if bom else "utf-8"
    (cur / "materials.csv").write_text(materials, encoding=enc)
    (cur / "measurements.csv").write_text(measurements, encoding=enc)
    return d, cfg


def dump(path):
    """Content fingerprint of every table, independent of DuckDB's file layout."""
    db = duckdb.connect(str(path), read_only=True)
    h = hashlib.sha256()
    for t in ("article", "abstract_mention", "material", "measurement"):
        h.update(repr(db.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall()).encode())
    db.close()
    return h.hexdigest()


class BuildTests(unittest.TestCase):
    def setUp(self):
        import os
        self.root = os.getcwd()
        os.chdir(ROOT)  # etl reads ./schema.sql, like `make` does

    def tearDown(self):
        import os
        os.chdir(self.root)

    def build(self, cfg, name="db.duckdb"):
        out = Path(tempfile.mkdtemp()) / name
        return etl.build(cfg, str(out)), out

    def test_counts_and_view(self):
        _, cfg = make_project()
        c, out = self.build(cfg)
        self.assertEqual((c["article"], c["with_abstract"], c["material"], c["measurement"]), (3, 2, 2, 4))
        db = duckdb.connect(str(out), read_only=True)
        lab = dict(db.execute("SELECT viability_pct, biocompatible FROM biocompat_label").fetchall())
        self.assertEqual(lab, {92.5: True, 55.0: False, 95.0: True})
        kinds = db.execute("SELECT kind, value, unit, qualifier FROM abstract_mention WHERE pmid='90000001' ORDER BY mention_id").fetchall()
        self.assertEqual(kinds, [("viability", 95.0, "%", ">"), ("capacity", 1250.0, "mAh/g", ""),
                                 ("capacity", 2.1, "mAh/cm2", ""), ("viability", 85.0, "%", "~"),
                                 ("viability", 70.0, "%", "<")])

    def test_idempotent(self):
        _, cfg = make_project()
        _, a = self.build(cfg, "a.duckdb")
        _, b = self.build(cfg, "b.duckdb")
        self.assertEqual(dump(a), dump(b))
        # rebuilding ON TOP of an existing file gives the same result too
        etl.build(cfg, str(a))
        self.assertEqual(dump(a), dump(b))

    def test_row_order_in_csv_does_not_matter(self):
        _, cfg1 = make_project()
        lines = MEASUREMENTS.strip().split("\n")
        shuffled = "\n".join([lines[0]] + lines[1:][::-1]) + "\n"
        _, cfg2 = make_project(measurements=shuffled)
        self.assertEqual(dump(self.build(cfg1)[1]), dump(self.build(cfg2)[1]))

    def test_excel_bom_ok(self):
        _, cfg = make_project(bom=True)
        self.assertEqual(self.build(cfg)[0]["measurement"], 4)

    def test_header_only_curated_files_still_build(self):
        _, cfg = make_project(measurements=MEASUREMENTS.split("\n")[0] + "\n",
                              materials=MATERIALS.split("\n")[0] + "\n")
        c, _ = self.build(cfg)
        self.assertEqual((c["article"], c["measurement"], c["labelled"]), (3, 0, 0))

    def test_bad_pmid_is_a_clear_error(self):
        bad = MEASUREMENTS + "99999999,zn_foil,viability_pct,80,MTT,L929,24,Fig 1,\n"
        _, cfg = make_project(measurements=bad)
        with self.assertRaisesRegex(etl.CuratedDataError, r"row 6: pmid 99999999"):
            self.build(cfg)

    def test_unknown_material_is_a_clear_error(self):
        bad = MEASUREMENTS + "90000001,nope,viability_pct,80,MTT,L929,24,Fig 1,\n"
        _, cfg = make_project(measurements=bad)
        with self.assertRaisesRegex(etl.CuratedDataError, "material_id 'nope'"):
            self.build(cfg)

    def test_bad_number_cites_original_csv_row(self):
        bad = MEASUREMENTS.replace("92.5", "92,5")  # decimal comma typo, row 2
        _, cfg = make_project(measurements=bad.replace('92,5', '"9x"'))
        with self.assertRaisesRegex(etl.CuratedDataError, r"row 2"):
            self.build(cfg)

    def test_bad_property_is_rejected_and_no_half_built_db(self):
        bad = MEASUREMENTS + "90000001,zn_foil,toxicity_score,3,,,,Fig 1,\n"
        _, cfg = make_project(measurements=bad)
        out = Path(tempfile.mkdtemp()) / "x.duckdb"
        with self.assertRaisesRegex(etl.CuratedDataError, "schema.sql"):
            etl.build(cfg, str(out))
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
