# Deploying on Proxmox (Debian LXC + systemd)

## 1. Create the container

On the Proxmox host (adjust storage/IDs to taste):

```sh
pveam update
pveam available | grep debian-12          # find the template name
pveam download local debian-12-standard_12.7-1_amd64.tar.zst

pct create 210 local:vztmpl/debian-12-standard_12.7-1_amd64.tar.zst \
  --hostname stockwall --cores 1 --memory 512 --swap 256 \
  --rootfs local-lvm:4 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp \
  --unprivileged 1 --features nesting=1 --onboot 1
pct start 210
pct enter 210
```

512 MB RAM is enough; pandas peaks around 300 MB during a fetch.

## 2. Install the app (inside the container)

> **Do not skip to step 3.** Every line below exists because the systemd unit
> depends on it: the service user, the Python location, and the ownership of
> `.venv`. Installing the unit against a half-prepared directory fails with
> cryptic numeric exit codes - see [Troubleshooting](#troubleshooting).

```sh
apt update && apt install -y curl git fonts-dejavu-core
curl -LsSf https://astral.sh/uv/install.sh | sh    # installs uv to ~/.local/bin
source ~/.local/bin/env
adduser --system --group --home /opt/stockpricewall stockwall

# copy the project to /opt/stockpricewall (git clone, scp, rsync - your pick)
# then:
cd /opt/stockpricewall
# keep uv's managed Python outside /root so the service user can run it
# (the systemd unit sets ProtectHome=true):
export UV_PYTHON_INSTALL_DIR=/opt/uv-python
uv sync --frozen        # installs Python + exact locked deps into .venv

# config.toml is gitignored, so recreate it here (or skip for defaults):
cat > config.toml <<'EOF'
extra_tickers = ["SPCX", "ASML", "NOK"]
split_sectors = ["Information Technology"]
EOF

# chown LAST: uv sync runs as root and creates .venv owned by root.
chown -R stockwall:stockwall /opt/stockpricewall

# smoke test (Ctrl-C to stop):
sudo -u stockwall .venv/bin/python -m app.main
```

uv downloads its own Python, so no system python3 is needed. `--frozen`
installs exactly the versions in `uv.lock` (the ones tested on the dev
machine). `fonts-dejavu-core` provides the TrueType font the PNG renderer
uses. The systemd unit points at `.venv/bin/python`, which `uv sync`
creates, so no unit changes are needed.

`UV_PYTHON_INSTALL_DIR` is not optional. Without it uv puts its managed
interpreter under `/root/.local/share/uv/`, which `ProtectHome=true` hides
from the service - `ExecStart` then fails with `203/EXEC` even though the
binary is plainly visible from a root shell.

`data/` ships in the repo as an empty tracked directory because
`ReadWritePaths` requires it to exist before the service starts. Don't delete
it.

## 3. Enable the service

```sh
cp deploy/stockwall.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now stockwall
systemctl status stockwall
journalctl -u stockwall -f       # watch the first fetch complete
```

The very first fetch downloads ~500 market caps and takes a few minutes;
until it finishes, endpoints return 503 and `/healthz` says `no-snapshot`.
Every later restart serves the cached snapshot instantly.

`cp` makes a *copy* - `/etc/systemd/system/stockwall.service` and the one in
this repo then drift independently. After pulling changes to the unit, copy it
again and `systemctl daemon-reload`; any hand edits you made to the installed
copy are overwritten, so make them here instead.

The unit sets `STOCKWALL_PORT=8001` because this container already runs the
homelab webapp on 8000. On a container of its own, drop that line to use the
default 8000.

## 4. Check it from another machine

```sh
curl http://<container-ip>:8001/healthz
curl -o map.png "http://<container-ip>:8001/map.png?w=800&h=640&palette=acep7"
```

Browser view: `http://<container-ip>:8001/`

## 5. Updating after new commits

```sh
./deploy/update.sh
```

Pulls, runs `uv sync --frozen`, restores ownership to the service user, and
restarts. It stops before restarting if the pull fails, so a bad pull leaves
the old version serving rather than taking the display down.

## Troubleshooting

systemd reports setup failures as numeric exit codes before your code ever
runs, so the app log stays empty. The four you are most likely to hit:

| Code | Message in `journalctl` | Cause |
|---|---|---|
| `217/USER` | `Failed to determine user credentials` | The `stockwall` user doesn't exist - step 2's `adduser` was skipped |
| `226/NAMESPACE` | `Failed to set up mount namespacing: .../data` | `data/` missing. `ReadWritePaths` needs it *before* startup, so the app cannot create it itself |
| `203/EXEC` | (no detail) | `.venv/bin/python` missing (`uv sync` not run), or it symlinks into `/root` and `ProtectHome=true` hides it |
| `209/STDOUT`, permission errors | varies | `.venv` still owned by root - re-run `chown -R stockwall:stockwall /opt/stockpricewall` after `uv sync` |

Useful once it starts but misbehaves:

```sh
systemctl cat stockwall              # the unit as systemd actually sees it
systemd-analyze verify stockwall.service
journalctl -u stockwall -n 50 --no-pager
ss -tlnp | grep :8001                # is it actually listening?
```

If yfinance logs `Failed to create TzCache` / `CookieCache`, its cache
directory isn't writable. The unit sets `XDG_CACHE_HOME` inside `data/` to
avoid this; the service still runs without it, but re-fetches timezone
metadata and re-negotiates the Yahoo cookie on every cycle, which invites rate
limiting.

## Configuration

Environment variables (add `Environment=...` lines to the unit file) or a
`config.toml` in the project root. Useful ones:

| Setting | Default | Meaning |
|---|---|---|
| `STOCKWALL_PORT` | 8000 | HTTP port |
| `STOCKWALL_REFRESH_MINUTES_MARKET` | 15 | refresh cadence during NYSE hours |
| `STOCKWALL_REFRESH_MINUTES_OFFHOURS` | 60 | cadence nights/weekends |
| `STOCKWALL_EXTRA_TICKERS` | (empty) | e.g. `SPCX,ASML,NOK` - extra tickers not in the S&P 500 (US-listed ADRs work); placed in their real sector via Yahoo lookup (fallback: a "Watchlist" group) |
| `STOCKWALL_SPLIT_SECTORS` | `Information Technology` | comma-separated sectors shown as their GICS sub-industries (Semiconductors, Software Infra, ...); set empty to disable |
| `STOCKWALL_DEFAULT_WIDTH/HEIGHT` | 800/640 | default `/map.png` size |

## E-paper client (later)

The whole contract is one URL:

```
GET http://<container-ip>:8001/map.png?w=800&h=640&palette=acep7
```

The image already uses only the 7 ACeP colors (black, white, green, blue,
red, yellow, orange) as flat fills - a Raspberry Pi / ESP32 client just
fetches it, maps RGB values to the panel's color indices, and pushes the
buffer. Color-change buckets are tuned in `app/colors.py` (`BUCKETS`).
