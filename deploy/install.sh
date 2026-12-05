#!/usr/bin/env bash
# Set up a fresh Ubuntu 22.04/24.04 server for Saker and start it.
# Run as root from the repository folder:  bash deploy/install.sh
# Safe to run again: it keeps an existing deploy/.env and only rebuilds and restarts.
set -euo pipefail

cd "$(dirname "$0")/.."
REPO_DIR="$(pwd)"
ENV_FILE="$REPO_DIR/deploy/.env"

say() { printf '\n\033[1;33m==> %s\033[0m\n' "$*"; }

if [ "$(id -u)" -ne 0 ]; then
  echo "Run this as root (or with sudo)." >&2
  exit 1
fi

say "Installing Docker"
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

say "Adding swap (helps the first build on 8 GB servers)"
if ! swapon --show | grep -q '/swapfile'; then
  fallocate -l 4G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

say "Opening the firewall for SSH and web traffic"
if command -v ufw >/dev/null 2>&1; then
  ufw allow OpenSSH >/dev/null
  ufw allow 80/tcp >/dev/null
  ufw allow 443/tcp >/dev/null
  ufw --force enable >/dev/null
fi

WORKSPACES_DIR=/srv/saker/workspaces
if [ -f "$ENV_FILE" ]; then
  WORKSPACES_DIR="$(grep -E '^SAKER_WORKSPACES_DIR=' "$ENV_FILE" | cut -d= -f2- || true)"
  WORKSPACES_DIR="${WORKSPACES_DIR:-/srv/saker/workspaces}"
fi
mkdir -p "$WORKSPACES_DIR"

if [ ! -f "$ENV_FILE" ]; then
  say "Creating deploy/.env"
  read -rp "Main site domain (for example saker.llc): " SITE
  read -rp "Saker Code domain [code.$SITE]: " CODE
  CODE="${CODE:-code.$SITE}"
  read -rp "Saker Work domain [work.$SITE]: " WORK
  WORK="${WORK:-work.$SITE}"
  read -rp "Email for HTTPS certificates: " ACME
  read -rsp "Anthropic API key (leave empty to add another provider later): " ANTHROPIC
  echo

  cp deploy/.env.example "$ENV_FILE"
  set_env() {
    local key="$1" value="$2"
    value="${value//\\/\\\\}"
    value="${value//&/\\&}"
    value="${value//|/\\|}"
    sed -i "s|^${key}=.*|${key}=${value}|" "$ENV_FILE"
  }
  set_env SAKER_SITE_DOMAIN "$SITE"
  set_env SAKER_CODE_DOMAIN "$CODE"
  set_env SAKER_WORK_DOMAIN "$WORK"
  set_env ACME_EMAIL "$ACME"
  set_env ANTHROPIC_API_KEY "$ANTHROPIC"
  set_env POSTGRES_PASSWORD "$(openssl rand -hex 32)"
  set_env WORK_SECRET_KEY "$(openssl rand -hex 32)"
  set_env CODE_SECRET_KEY "$(openssl rand -hex 32)"
  set_env SAKER_INTERNAL_TOKEN "$(openssl rand -hex 32)"
  chmod 600 "$ENV_FILE"
  echo "Saved. Add sign-in, email and Paddle settings to deploy/.env later, then run this script again."
fi

say "Checking that the domains point at this server"
SERVER_IP="$(curl -fsS4 https://api.ipify.org || true)"
for key in SAKER_SITE_DOMAIN SAKER_CODE_DOMAIN SAKER_WORK_DOMAIN; do
  domain="$(grep -E "^${key}=" "$ENV_FILE" | cut -d= -f2-)"
  resolved="$(getent ahostsv4 "$domain" | awk 'NR==1{print $1}' || true)"
  if [ -n "$SERVER_IP" ] && [ "$resolved" != "$SERVER_IP" ]; then
    echo "  $domain points at '${resolved:-nothing}', not $SERVER_IP. HTTPS for it will work once its DNS A record is updated."
  else
    echo "  $domain: ok"
  fi
done

say "Building and starting Saker (the first build takes 10-20 minutes)"
docker compose -f deploy/docker-compose.yml --env-file "$ENV_FILE" up -d --build

say "Running services"
docker compose -f deploy/docker-compose.yml --env-file "$ENV_FILE" ps

SITE="$(grep -E '^SAKER_SITE_DOMAIN=' "$ENV_FILE" | cut -d= -f2-)"
WORK="$(grep -E '^SAKER_WORK_DOMAIN=' "$ENV_FILE" | cut -d= -f2-)"
CODE="$(grep -E '^SAKER_CODE_DOMAIN=' "$ENV_FILE" | cut -d= -f2-)"
say "Done. Open https://$SITE, https://$WORK and https://$CODE"
echo "Logs: docker compose -f deploy/docker-compose.yml --env-file deploy/.env logs -f"
