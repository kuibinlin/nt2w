# The backup service (WI-027, ADR-0023): pg_dump and pg_restore from the very
# image the database runs, so that the client tools always match the server.
# Keep this FROM equal to the postgres image in compose.yaml;
# backend/tests/integration/backups/test_backup_compose.py fails when they differ.
FROM postgres:19.0-trixie@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e

# Owned by the image's postgres user, so that a new named volume mounted here
# is too. Readable by that user only: a dump holds every account.
RUN mkdir /backups && chown postgres:postgres /backups && chmod 700 /backups

COPY --chmod=755 backup.sh /usr/local/bin/nt2w-backup
COPY --chmod=755 restore.sh /usr/local/bin/nt2w-restore

USER postgres
# Not the image's entrypoint, which would set up a database server.
ENTRYPOINT []
CMD ["nt2w-backup", "schedule"]
