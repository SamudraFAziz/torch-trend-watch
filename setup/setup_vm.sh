#!/usr/bin/env bash
# Sets up the Torch trend watch on an Ubuntu machine/VM, after Hermes is installed.
#   bash ~/torch-trend-watch/setup/setup_vm.sh [transfer folder]
# The transfer folder (default ~/torch-vm-transfer) holds trends.db and hermes-secrets.env
# copied from the old machine (never commit those). Safe to run again. It does NOT start
# Telegram or the schedule; see the end.
set -euo pipefail
{  # read the whole script before running it: it may git-pull a newer copy of itself
HERE="$(cd "${1:-$HOME/torch-vm-transfer}" && pwd)"
H="${HERMES_HOME:-$HOME/.hermes}"
REPO="$HOME/torch-trend-watch"
export PATH="$HOME/.local/bin:$PATH"
for f in trends.db hermes-secrets.env; do
  [ -f "$HERE/$f" ] || { echo "Missing $HERE/$f (copy the transfer folder first)"; exit 1; }
done

HERMES_BIN="$(command -v hermes || true)"
[ -n "$HERMES_BIN" ] || { echo "'hermes' command not found: close the terminal, open a new one, retry"; exit 1; }
# Hermes's Python sits in a different place per install: a venv next to the code, or
# (Ubuntu 26.04 installer) its own Python in ~/.hermes/tools/python-*/ with the packages in
# a venv under ~/.hermes/installs/<id>/environments/<id>/venv. Test each candidate with the
# code folder on sys.path and keep the first that loads Hermes and its packages.
REAL="$(readlink -f "$HERMES_BIN")"
TARGET="$(grep -ao '/[^" ]*/bin/hermes' "$REAL" 2>/dev/null | head -1 || true)"
LAUNCHER="${TARGET:-$REAL}"
AGENT="$(grep -ao '/[^"'"'"' ]*/hermes-agent' "$LAUNCHER" 2>/dev/null | head -1 || true)"
[ -d "$AGENT" ] || AGENT="$H/hermes-agent"
# Same loading as the collector: code folder on sys.path, plus the installs venv that has
# the packages (its .pth file also makes Hermes's own code importable). mcp is checked
# separately: Hermes may install it only once an MCP server is configured.
LOAD_TEST="import glob, os, site, sys
sys.path.insert(0, '$AGENT')
envs = [p for p in glob.glob('$H/installs/*/environments/*/venv/lib/python3*/site-packages')
        if os.path.isdir(os.path.join(p, 'yaml'))]
envs.sort(key=lambda p: (os.path.isdir(os.path.join(p, 'mcp')), os.path.getmtime(p)))
if envs: site.addsitedir(envs[-1])
import hermes_cli, yaml, httpx"
PY=""
for c in $(ls -td "$H"/installs/*/environments/*/venv/bin/python 2>/dev/null | head -1) \
         $(grep -ao '/[^" ]*/bin/python3*[0-9.]*' "$LAUNCHER" 2>/dev/null | head -1) \
         "$(dirname "$REAL")/python" \
         $(find "$AGENT" "$H/tools" /usr/local/lib/hermes-agent ${HERMES_INSTALL_DIR:-} -maxdepth 4 \
             -path '*/bin/python*' \( -type f -o -type l \) 2>/dev/null | sort); do
  [ -n "$c" ] && [ -x "$c" ] || continue
  if "$c" -c "$LOAD_TEST" 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  FIRST="$(grep -ao '/[^" ]*/bin/python3*[0-9.]*' "$LAUNCHER" 2>/dev/null | head -1)"
  echo "Cannot load Hermes's packages. Error with ${FIRST:-python3}:"
  "${FIRST:-python3}" -c "$LOAD_TEST" 2>&1 | tail -4
  echo "Where the packages are (send a screenshot of all of this):"
  ls -d "$H"/installs/*/environments/*/venv/lib/python3*/site-packages 2>&1
  find "$H" -type d -name yaml -path '*site-packages*' 2>/dev/null | head -5
  exit 1
fi
echo "Hermes: $HERMES_BIN | Python: $PY | settings: $H"
if ! "$PY" -c "$LOAD_TEST
import mcp" 2>/dev/null; then
  echo "NOTE: Hermes's 'mcp' package is not installed yet; the Datapinter login below should add it."
fi
[ "$(id -u)" -ne 0 ] || echo "WARNING: running as root; run this script as your normal user (no sudo)"

echo "== 1/6 Code"
[ -d "$REPO/.git" ] || git clone https://github.com/SamudraFAziz/torch-trend-watch.git "$REPO"
git -C "$REPO" pull --ff-only

echo "== 2/6 History (trends.db)"
mkdir -p "$REPO/data"
if [ -f "$REPO/data/trends.db" ] && ! cmp -s "$HERE/trends.db" "$REPO/data/trends.db"; then
  cp "$REPO/data/trends.db" "$REPO/data/trends.db.bak-$(date +%Y%m%d-%H%M)"
fi
cp "$HERE/trends.db" "$REPO/data/trends.db"

echo "== 3/6 Skill link and collector wrapper"
mkdir -p "$H/skills/research" "$H/scripts"
ln -sfn "$REPO/skill/marketplace-trend-watch" "$H/skills/research/marketplace-trend-watch"
cat > "$H/scripts/trend_collect.py" <<'EOF'
"""Hermes cron entry point for the Torch trend watch.

Hermes only runs cron scripts from this folder, so this file just runs the real
collector in ~/torch-trend-watch/collector/trend_collect.py. Edit that one.
"""
import os
import runpy
import sys

COLLECTOR = os.path.expanduser("~/torch-trend-watch/collector/trend_collect.py")
sys.argv[0] = COLLECTOR
runpy.run_path(COLLECTOR, run_name="__main__")
EOF

echo "== 4/6 Hermes settings (model, Datapinter, Telegram)"
"$PY" - "$HERE/hermes-secrets.env" "$H" <<'EOF'
import pathlib, shutil, sys, time
import yaml

src, home = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
new = {}
for line in src.read_text(encoding="utf-8").splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        new[k.strip()] = v.strip()

env = home / ".env"
old = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
kept = [l for l in old if l.split("=", 1)[0].strip() not in new]
env.write_text("\n".join(kept + [f"{k}={v}" for k, v in new.items()]) + "\n", encoding="utf-8")
env.chmod(0o600)

cfg_file = home / "config.yaml"
if cfg_file.exists():
    shutil.copy(cfg_file, cfg_file.with_name(f"config.yaml.bak-{time.strftime('%Y%m%d-%H%M')}"))
cfg = (yaml.safe_load(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else None) or {}
key = new["AI_GATEWAY_API_KEY"].strip('"')
base = "https://ai-gateway.vercel.sh/v1"
model = "openai/gpt-6-luna"
cfg["model"] = {**(cfg.get("model") or {}), "default": model, "provider": "custom",
                "base_url": base, "api_key": key, "api_mode": "chat_completions"}
providers = [p for p in (cfg.get("custom_providers") or []) if p.get("base_url") != base]
providers.append({"name": "Ai-gateway.vercel.sh", "base_url": base, "api_key": key, "model": model,
                  "api_mode": "chat_completions",
                  "models": {model: {"context_length": 256000}}})
cfg["custom_providers"] = providers
cfg.setdefault("mcp_servers", {})["datapinter"] = {"url": "https://api.datapinter.com/mcp", "auth": "oauth"}
cfg_file.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
print("   model:", model, "| Datapinter server added | Telegram keys:",
      ", ".join(k for k in new if k.startswith("TELEGRAM")))
EOF

echo "== 5/6 Cron job trend-watch (created paused)"
if hermes cron list 2>/dev/null | grep -q "trend-watch"; then
  echo "   already exists"
else
  hermes cron create "0 8 * * *" "Write today's marketplace trend report from the collector output." \
    --name trend-watch --skill marketplace-trend-watch --script trend_collect.py --deliver telegram
fi
hermes cron pause trend-watch || true

echo "== 6/6 Checks (no Datapinter units used)"
timedatectl | grep "Time zone" || true
"$PY" "$REPO/collector/trend_collect.py" --report-only | grep -E "^Snapshot|^Price range" || true
"$PY" "$REPO/collector/weekly_pdf.py" && echo "   PDF OK" || echo "   PDF FAILED (is google-chrome installed?)"

echo
echo "Done. Keep the gateway alive without a login (asks your password once):"
echo "   sudo loginctl enable-linger \$USER"
echo "Next: log in to Datapinter in the VM's OWN terminal window (it opens Firefox):"
echo "   hermes mcp login datapinter"
echo "Then stop the laptop's gateway before restarting this one: hermes gateway restart"
exit
}
