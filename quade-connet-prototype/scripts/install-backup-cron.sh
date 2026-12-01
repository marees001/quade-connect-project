#!/usr/bin/env bash
# ==============================================================================
# Install nightly 2:00 AM UTC cron job for QUADE CONNECT PostgreSQL S3 backups
# ==============================================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/quade-connect}"
CRON_FILE="/etc/cron.d/quade-postgres-backup"

chmod +x "${APP_DIR}/scripts/backup.sh" "${APP_DIR}/scripts/restore.sh"

cat <<EOF | sudo tee "${CRON_FILE}" >/dev/null
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin
0 2 * * * root set -a && source ${APP_DIR}/.env && set +a && ${APP_DIR}/scripts/backup.sh >> /var/log/quade-backup.log 2>&1
EOF

sudo chmod 644 "${CRON_FILE}"
echo "==> Installed nightly 02:00 AM backup cron at ${CRON_FILE}"
