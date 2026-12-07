# make all  -> etl.db (the database), built from nothing but this repo (+ network on first run)
# make test -> unit tests
CONFIG ?= config.yaml

all: etl.db

etl.db: scripts/etl.py src/biobatt/etl.py src/biobatt/pubmed.py src/biobatt/extract.py schema.sql $(CONFIG) $(wildcard data/curated/*.csv)
	uv run --frozen python scripts/etl.py $(CONFIG) $@

test:
	uv run --frozen python -m unittest discover -s tests -v

.PHONY: all test
