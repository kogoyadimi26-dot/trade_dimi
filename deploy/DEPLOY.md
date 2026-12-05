# Deploying systematic-trader on a Vultr server

Target: Vultr High Frequency or High Performance ($6 plan), New Jersey,
Ubuntu 24.04. The bot is **paper-only** (`config.py` refuses `ALPACA_PAPER=false`).

Run steps 2-3 as root (or with sudo), the rest as noted.

## Quick path (recommended)

The GitHub repo is **private**, so the server clones it with a read-only deploy key.

1. In the Vultr dashboard create the server (step 1 below) with your SSH key.
2. From your laptop, copy the script over and run it:
   ```bash
   scp deploy/bootstrap.sh root@SERVER_IP:
   ssh root@SERVER_IP bash bootstrap.sh
   ```
3. The first run stops after printing a **public key**. In GitHub open
   `trade_dimi` -> Settings -> Deploy keys -> Add deploy key, paste it, leave
   "Allow write access" **off**. Then run `ssh root@SERVER_IP bash bootstrap.sh` again.
   It is safe to re-run. It then installs Python 3.14, the venv with the pinned
   dependencies, and the systemd unit (enabled, not started).
4. In a **new** terminal confirm `ssh trader@SERVER_IP` works, create `.env`, run the
   dry run, then `sudo systemctl start trader` (steps 5-7 below).
5. Lock down SSH as root: `bash /home/trader/systematic-trader/deploy/harden-ssh.sh`.

The manual steps below do the same thing one command at a time. If you go manual,
clone with `git@github.com:kogoyadimi26-dot/trade_dimi.git` after adding the deploy key.

## 1. Create the server (Vultr dashboard)

- Plan: High Frequency or High Performance, $6/month.
- Location: New Jersey. OS: Ubuntu 24.04.
- Auto backups: **off**.
- SSH keys: add your public key.

## 2. Create the `trader` user and lock down SSH

```bash
adduser trader                         # set a password, skip the other prompts
mkdir -p /home/trader/.ssh
cp ~/.ssh/authorized_keys /home/trader/.ssh/authorized_keys
chown -R trader:trader /home/trader/.ssh && chmod 700 /home/trader/.ssh && chmod 600 /home/trader/.ssh/authorized_keys
usermod -aG sudo trader                # needed for systemctl later
```

**Before going further**, open a second terminal and confirm `ssh trader@SERVER_IP` works.
Only then disable root and password login:

```bash
cat > /etc/ssh/sshd_config.d/99-hardening.conf <<'CONF'
PermitRootLogin no
PasswordAuthentication no
CONF
systemctl restart ssh
ufw allow OpenSSH && ufw enable
```

## 3. Install Python

The pinned `requirements.lock.txt` was frozen on **Python 3.14** (e.g. `numpy==2.5.5`
has no wheels for Ubuntu 24.04's default Python 3.12 and will fail to install).
Use `uv` to get the same Python:

```bash
apt update && apt install -y git curl
su - trader
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env
uv python install 3.14
```

## 4. Get the project and install dependencies (as `trader`)

```bash
cd ~
# the repo is private: set up a deploy key first (see Quick path step 3)
git clone git@github.com:kogoyadimi26-dot/trade_dimi.git systematic-trader
cd systematic-trader
uv venv --python 3.14 venv
uv pip install --python venv/bin/python -r requirements.lock.txt
```

(The folder must be `/home/trader/systematic-trader`, as `deploy/trader.service` expects.)

## 5. Create `.env` on the server

Never copy it through git. Create it directly:

```bash
nano .env        # ALPACA_API_KEY=...  ALPACA_SECRET_KEY=...  ALPACA_PAPER=true
chmod 600 .env
```

Use freshly generated **paper** keys.

## 6. Dry run

```bash
venv/bin/python -m trader.main --dry-run
```

Expect the portfolio line and signals for all symbols, and `[dry-run]` lines instead of
orders. A `RuntimeError` about keys means `.env` is wrong.

## 7. Start the service

```bash
sudo cp deploy/trader.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now trader
```

## Daily commands

```bash
systemctl status trader
journalctl -u trader -f
tail -f logs/trader.log          # from /home/trader/systematic-trader
```

## Updating

```bash
cd ~/systematic-trader && git pull && sudo systemctl restart trader
```

If `requirements.lock.txt` changed, also run the `uv pip install` line from step 4 first.

## Notes

- The service restarts after a crash with a 30 s delay. If it keeps restarting right
  away, check `journalctl -u trader -n 50` (bad keys fail at startup).
- Orders only happen when Alpaca's clock says the market is open; outside hours each
  cycle just logs "Market is closed".
