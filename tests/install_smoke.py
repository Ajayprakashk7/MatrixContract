"""Run the installed CLI from outside the source checkout."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
cli = shutil.which("matrixcontract")
if not cli:
    raise SystemExit("installed console command unavailable")
with tempfile.TemporaryDirectory() as outside:
    p = subprocess.run([cli, "--version"], cwd=outside, capture_output=True, text=True, timeout=15)
    if p.returncode or p.stdout.strip() != "0.1.0":
        raise SystemExit("unexpected installed CLI version")
    for fixture, code, verdict in [("pages-pass.json", 0, "pass"), ("pages-false-green.json", 1, "fail")]:
        p = subprocess.run([cli, "check", "--contract", str(ROOT/"examples/contract.json"),
                            "--pages", str(ROOT/"examples"/fixture),
                            "--repo", "example/workshop", "--run-id", "123", "--attempt", "1",
                            "--head-sha", "a"*40, "--json"], cwd=outside,
                           capture_output=True, text=True, timeout=15)
        if p.returncode != code or json.loads(p.stdout)["verdict"] != verdict:
            raise SystemExit("unexpected installed CLI behavior")
print("Installed CLI smoke: pass and false-green cases verified")
