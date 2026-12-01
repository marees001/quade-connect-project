#!/usr/bin/env bash
# ==============================================================================
# QUADE CONNECT — Daily PostgreSQL Backup to AWS S3 (30-Day Retention)
# ==============================================================================
set -euo pipefail

TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/quade}"
S3_BUCKET="${BACKUP_S3_BUCKET:-quade-backups}"
S3_PREFIX="s3://${S3_BUCKET}/postgres"
RETENTION_DAYS="${RETENTION_DAYS:-30}"

POSTGRES_CONTAINER="${POSTGRES_CONTAINER:-quade_postgres_prod}"
POSTGRES_USER="${POSTGRES_USER:-quade_user}"
POSTGRES_DB="${POSTGRES_DB:-quade_db}"

BACKUP_FILE="${BACKUP_DIR}/${POSTGRES_DB}_${TIMESTAMP}.sql.gz"
mkdir -p "${BACKUP_DIR}"

echo "[$(date -u +%FT%TZ)] Starting PostgreSQL backup for ${POSTGRES_DB}..."

if docker ps --format '{{.Names}}' | grep -q "^${POSTGRES_CONTAINER}$"; then
    docker exec -t "${POSTGRES_CONTAINER}" \
        pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --clean --if-exists --no-owner \
        | gzip -9 > "${BACKUP_FILE}"
else
    PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump \
        -h "${POSTGRES_SERVER:-localhost}" \
        -p "${POSTGRES_PORT:-5432}" \
        -U "${POSTGRES_USER}" \
        -d "${POSTGRES_DB}" \
        --clean --if-exists --no-owner \
        | gzip -9 > "${BACKUP_FILE}"
fi

# Verify archive integrity before uploading
gzip -t "${BACKUP_FILE}"
SIZE_BYTES=$(wc -c < "${BACKUP_FILE}")
if [ "${SIZE_BYTES}" -lt 64 ]; then
    echo "ERROR: Backup file is unexpectedly small (${SIZE_BYTES} bytes)." >&2
    exit 1
fi

echo "[$(date -u +%FT%TZ)] Uploading ${BACKUP_FILE} (${SIZE_BYTES} bytes) to ${S3_PREFIX}/"
aws s3 cp "${BACKUP_FILE}" "${S3_PREFIX}/$(basename "${BACKUP_FILE}")" --sse AES256

# Local 30-day retention cleanup
find "${BACKUP_DIR}" -type f -name "${POSTGRES_DB}_*.sql.gz" -mtime +"${RETENTION_DAYS}" -delete

# Remote S3 30-day retention cleanup
CUTOFF_DATE="$(date -u -d "${RETENTION_DAYS} days ago" +%Y-%m-%d 2>/dev/null || date -u -v-"${RETENTION_DAYS}"d +%Y-%m-%d)"
aws s3 ls "${S3_PREFIX}/" | while read -r line; do
    FILE_DATE=$(echo "${line}" | awk '{print $1}')
    FILE_NAME=$(echo "${line}" | awk '{print $4}')
    if [[ -n "${FILE_NAME}" && "${FILE_DATE}" < "${CUTOFF_DATE}" ]]; then
        echo "Pruning expired S3 backup: ${FILE_NAME} (${FILE_DATE})"
        aws s3 rm "${S3_PREFIX}/${FILE_NAME}"
    fi
done

echo "[$(date -u +%FT%TZ)] Backup complete: ${S3_PREFIX}/$(basename "${BACKUP_FILE}")"
