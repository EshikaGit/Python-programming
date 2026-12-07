# Pipeline: just -> Containerfile + compose.yml -> Makefile -> scripts/*.py -> etl.db

# build etl.db inside the container
default:
    podman compose build
    podman compose run --rm etl make all

# run the unit tests inside the container
test:
    podman compose build
    podman compose run --rm etl make test

# delete the built database
clean:
    rm -f etl.db etl.db.wal
