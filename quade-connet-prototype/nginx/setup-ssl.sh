#!/usr/bin/env bash
# ==============================================================================
# QUADE CONNECT — Let's Encrypt SSL Provisioning & Auto-Renewal Setup
# ==============================================================================
set -euo pipefail

DOMAIN="${DOMAIN:-quadeconnect.com}"
WWW_DOMAIN="www.${DOMAIN}"
EMAIL="${CERTBOT_EMAIL:-ops@quadeconnect.com}"
WEBROOT="/var/www/certbot"

echo "==> Provisioning Let's Encrypt TLS certificate for ${DOMAIN} and ${WWW_DOMAIN}"

if ! command -v certbot >/dev/null 2>&1; then
    echo "Installing certbot..."
    sudo apt-get update && sudo apt-get install -y certbot
fi

sudo mkdir -p "${WEBROOT}"

# Issue certificate using webroot (or standalone if nginx is not yet running)
if docker ps --format '{{.Names}}' | grep -q "quade_nginx_proxy"; then
    sudo certbot certonly \
        --webroot -w "${WEBROOT}" \
        -d "${DOMAIN}" -d "${WWW_DOMAIN}" \
        --email "${EMAIL}" \
        --agree-tos --no-eff-email --non-interactive
else
    sudo certbot certonly \
        --standalone \
        -d "${DOMAIN}" -d "${WWW_DOMAIN}" \
        --email "${EMAIL}" \
        --agree-tos --no-eff-email --non-interactive
fi

echo "==> Verifying certificate files at /etc/letsencrypt/live/${DOMAIN}/"
sudo ls -la "/etc/letsencrypt/live/${DOMAIN}/fullchain.pem" "/etc/letsencrypt/live/${DOMAIN}/privkey.pem"

# Configure automatic renewal twice daily + reload Nginx container on renewal
CRON_LINE="0 3,15 * * * root certbot renew --quiet --deploy-hook 'docker exec quade_nginx_proxy nginx -s reload'"
echo "${CRON_LINE}" | sudo tee /etc/cron.d/quade-certbot-renew >/dev/null
sudo chmod 644 /etc/cron.d/quade-certbot-renew

if docker ps --format '{{.Names}}' | grep -q "quade_nginx_proxy"; then
    docker exec quade_nginx_proxy nginx -s reload
fi

echo "==> SSL provisioning complete for https://${DOMAIN}"
