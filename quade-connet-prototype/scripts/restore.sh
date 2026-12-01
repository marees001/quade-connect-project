#!/usr/bin/env bash
# ==============================================================================
# QUADE CONNECT — Disaster Recovery Restore from Latest AWS S3 Backup
# Usage:
#   ./scripts/restore.sh                     # restores latest backup from S3
#   ./scripts/restore.sh quade_db_2026...gz  # restores a specific backup file
# ==============================================================================
set -euo pipefail

S3_BUCKET="${BACKUP_S3_BUCKET:-quade-backups}"
S3_PREFIX="s3://${S3_BUCKET}/postgres"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-quade_postgres_prod}"
POSTGRES_USER="${POSTGRES_USER:-quade_user}"
POSTGRES_DB="${POSTGRES_DB:-quade_db}"

TARGET_FILE="${1:-}"
if [ -z "${TARGET_FILE}" ]; then
    echo "==> Locating latest backup in ${S3_PREFIX}/"
    TARGET_FILE="$(aws s3 ls "${S3_PREFIX}/" | sort | tail -n 1 | awk '{print $4}')"
fi

if [ -z "${TARGET_FILE}" ]; then
    echo "ERROR: No backup files found in ${S3_PREFIX}/" >&2
    exit 1
fi

LOCAL_ARCHIVE="${TMP_DIR}/${TARGET_FILE}"
echo "==> Downloading ${S3_PREFIX}/${TARGET_FILE}..."
aws s3 cp "${S3_PREFIX}/${TARGET_FILE}" "${LOCAL_ARCHIVE}"

echo "==> Verifying gzip archive integrity..."
gzip -t "${LOCAL_ARCHIVE}"

echo "==> Restoring database ${POSTGRES_DB}..."
if docker ps --format '{{.Names}}' | grep -q "^${POSTGRES_CONTAINER}$"; then
    gunzip -c "${LOCAL_ARCHIVE}" | docker exec -i "${POSTGRES_CONTAINER}" \
        psql -v ON_ERROR_STOP=1 -U "${POSTGRES_USER}" -d "${POSTGRES_DB}"
    echo "==> Post-restore verification:"
    docker exec -t "${POSTGRES_CONTAINER}" \
        psql -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" \
        -c "SELECT count(*) AS users_count FROM users; SELECT count(*) AS projects_count FROM projects;"
else
    gunzip -c "${LOCAL_ARCHIVE}" | PGPASSWORD="${POSTGRES_PASSWORD:-}" psql \
        -v ON_ERROR_STOP=1 \
        -h "${POSTGRES_SERVER:-localhost}" \
        -p "${POSTGRES_PORT:-5432}" \
        -U "${POSTGRES_USER}" \
        -d "${POSTGRES_DB}"
    PGPASSWORD="${POSTGRES_PASSWORD:-}" psql \
        -h "${POSTGRES_SERVER:-localhost}" \
        -p "${POSTGRES_PORT:-5432}" \
        -U "${POSTGRES_USER}" \
        -d "${POSTGRES_DB}" \
        -c "SELECT count(*) AS users_count FROM users; SELECT count(*) AS projects_count FROM projects;"
fi

echo "==> Disaster recovery restore completed successfully from ${TARGET_FILE}."
