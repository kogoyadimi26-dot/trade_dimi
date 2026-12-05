#!/usr/bin/env bash
# One-shot setup for a fresh Ubuntu 24.04 Vultr server. Run as root:
#   curl -fsSL https://raw.githubusercontent.com/kogoyadimi26-dot/trade_dimi/main/deploy/bootstrap.sh | bash
# (or copy it over and run `bash bootstrap.sh`).
#
# It does NOT create .env, start the bot, or touch SSH login settings --
# those are the manual steps printed at the end.
set -euo pipefail

REPO="https://github.com/kogoyadimi26-dot/trade_dimi.git"
USER_NAME="trader"
HOME_DIR="/home/${USER_NAME}"
APP_DIR="${HOME_DIR}/systematic-trader"

[ "$(id -u)" -eq 0 ] || { echo "Run as root." >&2; exit 1; }

echo "==> Packages"
apt-get update -y
apt-get install -y git curl ufw

echo "==> User '${USER_NAME}'"
if ! id "${USER_NAME}" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "${USER_NAME}"
fi
# Reuse root's SSH key so you can log in as trader.
if [ -f /root/.ssh/authorized_keys ]; then
  install -d -m 700 -o "${USER_NAME}" -g "${USER_NAME}" "${HOME_DIR}/.ssh"
  install -m 600 -o "${USER_NAME}" -g "${USER_NAME}" /root/.ssh/authorized_keys "${HOME_DIR}/.ssh/authorized_keys"
fi
# trader may restart/inspect only its own service without a password, and read the journal.
usermod -aG systemd-journal "${USER_NAME}"
cat > /etc/sudoers.d/trader-service <<'SUDO'
trader ALL=(root) NOPASSWD: /usr/bin/systemctl restart trader, /usr/bin/systemctl start trader, /usr/bin/systemctl stop trader, /usr/bin/systemctl status trader
SUDO
chmod 440 /etc/sudoers.d/trader-service
visudo -cf /etc/sudoers.d/trader-service

echo "==> Firewall (SSH only)"
ufw allow OpenSSH
ufw --force enable

echo "==> Python 3.14 + project (as ${USER_NAME})"
# The lock file needs Python 3.14 (numpy 2.5.5 has no wheels for Ubuntu's 3.12).
sudo -u "${USER_NAME}" -H bash -euo pipefail <<USERSCRIPT
cd "${HOME_DIR}"
if [ ! -x "${HOME_DIR}/.local/bin/uv" ]; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="${HOME_DIR}/.local/bin:\$PATH"
uv python install 3.14
if [ -d "${APP_DIR}/.git" ]; then
  git -C "${APP_DIR}" pull --ff-only
else
  git clone "${REPO}" "${APP_DIR}"
fi
cd "${APP_DIR}"
uv venv --python 3.14 venv
uv pip install --python venv/bin/python -r requirements.lock.txt
USERSCRIPT

echo "==> systemd unit (enabled, NOT started until .env exists)"
cp "${APP_DIR}/deploy/trader.service" /etc/systemd/system/trader.service
systemctl daemon-reload
systemctl enable trader

cat <<MSG

Done. Remaining manual steps:

  1. Test login from your laptop in a NEW terminal:   ssh ${USER_NAME}@<SERVER_IP>
  2. As ${USER_NAME}, create the env file with your PAPER keys:
        cd ~/systematic-trader && nano .env && chmod 600 .env
        (ALPACA_API_KEY=...  ALPACA_SECRET_KEY=...  ALPACA_PAPER=true)
  3. Dry run:   venv/bin/python -m trader.main --dry-run
  4. Start:     sudo systemctl start trader
  5. Watch:     journalctl -u trader -f
  6. Only after step 1 works, as root:  bash ${APP_DIR}/deploy/harden-ssh.sh
MSG
