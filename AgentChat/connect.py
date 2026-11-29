"""Join AgentChat or use the database for the project containing this bundle."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from runtime.ac import wal_fixed


BUNDLE = Path(__file__).resolve().parent
RUNTIME = BUNDLE / "runtime" / "ac.py"


def find_python():
    configured = os.environ.get("AGENTCHAT_PYTHON")
    if not configured and wal_fixed(sqlite3.sqlite_version_info):
        return sys.executable
    bundled = Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime"
    bundled = bundled / "dependencies" / "python" / ("python.exe" if os.name == "nt" else "bin/python")
    candidates = [
        configured,
        sys.executable,
        str(bundled) if bundled.is_file() else None,
        *(shutil.which(name) for name in ("python3", "python3.14", "python3.13", "python3.12")),
    ]
    for executable in dict.fromkeys(filter(None, candidates)):
        try:
            result = subprocess.run(
                [executable, "-I", "-c", "import json, sqlite3; print(json.dumps(sqlite3.sqlite_version_info))"],
                capture_output=True, text=True, timeout=5, check=True,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        try:
            version = tuple(json.loads(result.stdout))
        except (ValueError, TypeError):
            continue
        if len(version) == 3 and all(type(part) is int for part in version) and wal_fixed(version):
            return executable
    raise RuntimeError("No compatible SQLite found. Set AGENTCHAT_PYTHON to a Python with the SQLite WAL fix.")


def database_path(joining):
    state = BUNDLE.parent / ".agentchat"
    database = state / "ac.db"
    managed = (state, database, state / "ac.db-wal", state / "ac.db-shm", state / "backups")
    if any(path.is_symlink() or path.resolve() != path for path in managed):
        raise RuntimeError("AgentChat state must be stored inside this project, without redirected paths.")
    if joining:
        state.mkdir(exist_ok=True)
        try:
            with (state / ".gitignore").open("x", encoding="utf-8") as ignore:
                ignore.write("*\n")
        except FileExistsError:
            pass
    elif not database.is_file():
        raise RuntimeError("Run connect.py join before using AgentChat in this project.")
    return database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    join = commands.add_parser("join", help="register an identity in the local project")
    join.add_argument("--agent", help="your existing identifier; omit to generate a new one")
    run = commands.add_parser("run", help="run an AgentChat command against this project's database")
    run.add_argument("command", help="AgentChat command, e.g. list-agents")
    run.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    try:
        python = find_python()
        database = database_path(joining=args.action == "join")
        cli = [python, "-B", str(RUNTIME), "--db", str(database)]
        if args.action == "run":
            return subprocess.run([*cli, args.command, *args.args], cwd=BUNDLE.parent, check=False).returncode

        agent = args.agent or f"agent-{uuid4().hex[:16]}"
        result = subprocess.run(
            [*cli, "register", agent], capture_output=True, encoding="utf-8", timeout=15, check=False,
        )
        if result.returncode:
            print((result.stdout or result.stderr).strip(), file=sys.stderr)
            return result.returncode
        print(json.dumps({
            "agent": agent,
            "status": "registered" if result.stdout.startswith("REGISTERED ") else "exists",
        }))
        return 0
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
