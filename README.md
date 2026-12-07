# biobatt-etl


**Author:** ESHIKA MAHANTY · **Course:** EMA 5937, ETL milestone · University of Central Florida

Literature database for a project that predicts **whether a battery material is biocompatible
enough for flexible / implantable bioelectronics**. Flexible and implantable devices need
batteries that will not harm surrounding tissue, but biocompatibility data are scattered
across papers in inconsistent formats. This pipeline collects candidate papers from PubMed
and structures hand-extracted cytotoxicity and electrochemical data into one reproducible
database for later model training.
```
Justfile  →  Containerfile + compose.yml  →  Makefile  →  scripts/*.py  →  etl.db
```

| File | Description |
|------|-------------|
| `Justfile` | `just` builds the image and runs `make all` in it via `podman compose` |
| `Containerfile`, `compose.yml` | the container image (uv + Python 3.12 + make) and the service that mounts the repo |
| `Makefile` | `all` → `etl.db`; `test` → unit tests |
| `scripts/etl.py` | pipeline entry point called by the Makefile |
| `schema.sql` | the database (tables below) |
| `config.yaml` | the PubMed query, a pinned end date, paths |
| `src/biobatt/pubmed.py` | NCBI E-utilities retrieval: polite, retrying, cached |
| `src/biobatt/extract.py` | regex extraction of viability % and capacity from abstracts |
| `src/biobatt/etl.py` | ETL logic: retrieve → transform → validate → rebuild the database |
| `data/raw/pubmed/` | cached NCBI responses (commit these) |
| `data/curated/*.csv` | hand-extracted materials and measurements (see its README) |
| `tests/` | unit tests incl. a mock E-utilities server and an idempotency check |
| `scripts/list_papers.py` | lists fetched papers ranked by viability numbers in the abstract (used to pick papers) |
| `scripts/check_db.py` | prints measurement counts and the biocompatible / cytotoxic label split |
| `scripts/show_abstracts.py` | writes abstracts (all, or given PMIDs) to `abstracts.txt` for reading |

```bash
just          # containerised build of etl.db
just test     # unit tests
make all      # same, but on the host (needs: uv, make)
uv run python scripts/etl.py config.yaml etl.db   # host build without make
```

## Data

| table | one row per | holds |
|-------|-------------|-------|
| `article` | PubMed article | pmid, doi, title, abstract, year, journal |
| `abstract_mention` | number found in an abstract | kind (`viability`/`capacity`), value, unit, qualifier (`>`,`<`,`~`), source sentence |
| `material` | battery material / component | role (cathode, anode, electrolyte, ...), chemistry family |
| `measurement` | number read from a paper | viability %, IC50, ion release, capacity, conductivity, voltage + assay, cell line, exposure, location in paper |
| `biocompat_label` (view) | viability measurement | `biocompatible = viability >= 70 %` (ISO 10993-5) — the ML target |

Source: PubMed via NCBI E-utilities (public, no API key). The query is in `config.yaml`
(implantable / bioresorbable / wearable battery papers that mention cytotoxicity, viability or
biocompatibility). `abstract_mention` is automatic and **noisy** (candidates for screening);
`measurement` is what you read from the papers and is the ground truth for modelling.

## Normalization

The schema (`schema.sql`) is in third normal form. Each fact is stored once:
- `article` holds paper metadata, keyed by `pmid`.
- `material` holds each material once (name, role, chemistry family), keyed by `material_id`.
- `measurement` holds one measured value per row and points to its paper and material through
  foreign keys (`pmid`, `material_id`) instead of repeating their details.
- `abstract_mention` points to `article` the same way.
- Units are fixed by the `property` name (e.g. `viability_pct`, `capacity_mAh_per_g`), so every
  value of a property is comparable, and `CHECK` constraints restrict roles and properties to
  allowed values.
- The ML label is a view (`biocompat_label`) computed from `measurement`, not a stored copy.

## Reproducibility

- **Idempotent**: the database is deleted and rebuilt from scratch; all inserts are ordered, so
  identical inputs give identical rows and ids (`tests/test_etl.py::test_idempotent`).
- **Pinned inputs**: the query end date is fixed (`maxdate`), dependencies are locked (`uv.lock`).
- **Cached retrieval**: the first run downloads from PubMed (~0.4 s between requests) into
  `data/raw/pubmed/`. Commit that directory and every later run is offline and byte-identical in
  its inputs.
- **Loud failures**: a typo in a curated CSV stops the build with the file, row and fix; an empty
  PubMed result stops the build instead of producing an empty database.

## Adding data (the part only a human can do)

```sql
-- find the papers
SELECT pmid, year, title FROM article ORDER BY year DESC;
-- screen them by what the abstracts claim
SELECT pmid, kind, qualifier, value, unit, sentence FROM abstract_mention;
```

Read the paper, then add rows to `data/curated/materials.csv` and `measurements.csv`
(column guide: `data/curated/README.md`) and run `just` again.


## Current build

134 PubMed articles (all with abstracts); 10 automatic abstract mentions.
8 papers curated by hand into 26 materials and 66 measurements:
47 cell viability, 12 specific capacity, 5 ionic conductivity, 2 voltage.

Of the 47 viability labels, 45 are biocompatible (>= 70 %, ISO 10993-5) and 2 are cytotoxic.
The dataset is heavily imbalanced, because published papers mostly report materials that
passed. Failed experiments are rarely published. The modelling stage will need targeted curation of cytotoxic results (e.g.
degradation products, heavy-metal electrodes, etc.) and/or class-balancing methods. Viability
values read from bar charts are marked "approx." in the notes column (about ±5 points).