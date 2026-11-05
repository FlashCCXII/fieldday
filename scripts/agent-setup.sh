#!/usr/bin/env bash
# One-step setup for a fresh sandbox (Claude) or a new machine.
#
#   bash scripts/agent-setup.sh
#
# 1. Installs the backend's Python dependencies (test extras included).
# 2. If a Data snapshot zip was dropped in snapshot/, unpacks the newest one,
#    copies it to /tmp (much faster than reading a mounted folder) and prints
#    the DATABASE_URL to run studies against it.
# It never touches frontend/node_modules: those were installed for your Mac,
# and reinstalling from Linux would swap in the wrong native binaries.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "== Python dependencies"
if [ -n "${VIRTUAL_ENV:-}" ]; then
  pip install -q -r "$ROOT/backend/requirements-dev.txt"
else
  pip install -q --break-system-packages -r "$ROOT/backend/requirements-dev.txt" 2>/dev/null \
    || pip install -q -r "$ROOT/backend/requirements-dev.txt"
fi

echo "== Stats snapshot"
python3 - "$ROOT/snapshot" <<'PY'
import glob, json, os, shutil, sqlite3, sys, zipfile
folder = sys.argv[1]
os.makedirs(folder, exist_ok=True)
target = os.path.join(folder, "fieldday.sqlite")
zips = sorted(glob.glob(os.path.join(folder, "*.zip")), key=os.path.getmtime)
if zips and (not os.path.exists(target) or os.path.getmtime(zips[-1]) > os.path.getmtime(target)):
    with zipfile.ZipFile(zips[-1]) as z:
        name = next(n for n in z.namelist() if n.endswith(".sqlite"))
        with z.open(name) as src, open(target + ".part", "wb") as dst:
            shutil.copyfileobj(src, dst)
    os.replace(target + ".part", target)
    print(f"unpacked {os.path.basename(zips[-1])}")
if not os.path.exists(target):
    print("none yet - run the Data snapshot workflow and drop its zip in snapshot/")
    sys.exit(0)
tmp = "/tmp/fieldday.sqlite"
shutil.copyfile(target, tmp)
con = sqlite3.connect(tmp)
exported, tables = con.execute("select exported_at, tables from _snapshot_meta").fetchone()
rows = sum(json.loads(tables).values())
print(f"exported {exported}, {rows:,} rows -> {tmp}")
print(f"use:  cd backend && DATABASE_URL=sqlite:///{tmp} python analysis/<study>.py")
PY
