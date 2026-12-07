-- Database for: "Which battery materials are biocompatible enough for flexible bioelectronics?"
-- Built from scratch on every run (see src/biobatt/etl.py): same inputs -> same database.

-- One row per PubMed article retrieved by the query in config.yaml.
CREATE TABLE article (
  pmid     TEXT PRIMARY KEY,
  doi      TEXT,
  title    TEXT,
  abstract TEXT,                -- NULL if PubMed has none
  year     INTEGER,
  journal  TEXT
);

-- Numbers found *automatically* in abstracts by regex (src/biobatt/extract.py).
-- These are CANDIDATES (noisy, abstract-level): use them for screening, not as ground truth.
CREATE TABLE abstract_mention (
  mention_id INTEGER PRIMARY KEY,
  pmid       TEXT NOT NULL REFERENCES article (pmid),
  kind       TEXT NOT NULL CHECK (kind IN ('viability', 'capacity')),
  value      DOUBLE NOT NULL,
  unit       TEXT NOT NULL,     -- '%' | 'mAh/g' | 'mAh/cm2' | 'mAh' | 'uAh/cm2' ...
  qualifier  TEXT NOT NULL,     -- '>' | '<' | '~' | '' (as written, e.g. "above 90%")
  sentence   TEXT NOT NULL      -- the abstract sentence it came from (provenance)
);

-- One row per battery material / component studied (hand-curated: data/curated/materials.csv).
CREATE TABLE material (
  material_id     TEXT PRIMARY KEY,
  name            TEXT NOT NULL,
  role            TEXT NOT NULL CHECK (role IN
                  ('cathode', 'anode', 'electrolyte', 'separator', 'current_collector',
                   'encapsulation', 'full_cell', 'other')),
  chemistry_family TEXT,        -- e.g. Zn-ion, Mg-ion, Li-ion, Na-ion, organic, other
  notes           TEXT
);

-- One row per measured number read from a paper (hand-curated: data/curated/measurements.csv).
-- Units are baked into the property name so every value in a column is comparable.
CREATE TABLE measurement (
  measurement_id  INTEGER PRIMARY KEY,
  pmid            TEXT NOT NULL REFERENCES article (pmid),
  material_id     TEXT NOT NULL REFERENCES material (material_id),
  property        TEXT NOT NULL CHECK (property IN
                  ('viability_pct', 'ic50_ug_per_mL', 'ion_release_ug_per_mL',
                   'capacity_mAh_per_g', 'conductivity_mS_per_cm', 'voltage_V')),
  value           DOUBLE NOT NULL,
  assay           TEXT,         -- MTT | CCK-8 | live/dead | LDH | ... (cell-based properties)
  cell_line       TEXT,         -- L929 | NIH-3T3 | HaCaT | ...
  exposure_h      DOUBLE,       -- hours of cell exposure
  source_location TEXT,         -- 'Table 2' | 'Fig. 4b' : where in the paper the number is
  notes           TEXT
);

-- ML target: ISO 10993-5 calls a material cytotoxic if viability drops below 70 %.
CREATE VIEW biocompat_label AS
SELECT m.measurement_id, m.pmid, m.material_id, mat.name, mat.role, mat.chemistry_family,
       m.assay, m.cell_line, m.exposure_h,
       m.value AS viability_pct,
       m.value >= 70 AS biocompatible
FROM measurement m JOIN material mat USING (material_id)
WHERE m.property = 'viability_pct';
