"""Install, remove or inspect a weekly launchd job that runs ``zotmaint routine`` (macOS)."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "org.zotero-maintenance.routine"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOGDIR = Path.home() / "Library" / "Logs" / "zotero-maintenance"


def _launchctl(*cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *cmd], capture_output=True, text=True)


def run(_zot, args) -> int:
    domain = f"gui/{os.getuid()}"
    if args.action == "status":
        r = _launchctl("print", f"{domain}/{LABEL}")
        print(f"{'installed and loaded' if r.returncode == 0 else 'not loaded'}: {PLIST}")
        print(f"logs: {LOGDIR}")
        return 0
    if args.action == "remove":
        _launchctl("bootout", f"{domain}/{LABEL}")
        PLIST.unlink(missing_ok=True)
        print("Removed the scheduled job.")
        return 0

    project = Path(__file__).resolve().parents[3]
    uv = subprocess.run(["which", "uv"], capture_output=True, text=True).stdout.strip()
    if not uv or not (project / "pyproject.toml").exists():
        print("Needs uv on the path and an editable install of the repository.")
        return 2
    LOGDIR.mkdir(parents=True, exist_ok=True)
    out_dir = args.out_dir.resolve()
    plist = {
        "Label": LABEL,
        "ProgramArguments": [
            uv,
            "run",
            "--project",
            str(project),
            "zotmaint",
            "routine",
            "--out-dir",
            str(out_dir),
        ],  # fmt: skip
        "StartCalendarInterval": {"Weekday": args.weekday, "Hour": args.hour, "Minute": 0},
        "StandardOutPath": str(LOGDIR / "routine.out.log"),
        "StandardErrorPath": str(LOGDIR / "routine.err.log"),
        "EnvironmentVariables": {"PATH": f"{Path(uv).parent}:/usr/bin:/bin"},
        "RunAtLoad": False,
    }
    names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    print(f"Weekly, {names[args.weekday % 7]} at {args.hour:02d}:00; outputs in {out_dir}")
    if args.dry_run:
        print(f"Dry run: would write {PLIST}")
        return 0
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(plist))
    _launchctl("bootout", f"{domain}/{LABEL}")
    r = _launchctl("bootstrap", domain, str(PLIST))
    if r.returncode:
        print(f"launchctl bootstrap failed: {r.stderr.strip()}", file=sys.stderr)
        return 1
    print(f"Installed {PLIST}. Check it with: zotmaint schedule status")
    return 0
