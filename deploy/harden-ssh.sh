#!/usr/bin/env bash
# Disable root and password SSH login. Run as root, ONLY after you have
# confirmed `ssh trader@<SERVER_IP>` works with your key (otherwise you lock yourself out).
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run as root." >&2; exit 1; }
if [ ! -s /home/trader/.ssh/authorized_keys ]; then
  echo "Refusing: /home/trader/.ssh/authorized_keys is missing or empty." >&2
  exit 1
fi
cat > /etc/ssh/sshd_config.d/99-hardening.conf <<'CONF'
PermitRootLogin no
PasswordAuthentication no
CONF
sshd -t
systemctl restart ssh
echo "Done. Root and password login are disabled. Keep your current session open and test a new login."
