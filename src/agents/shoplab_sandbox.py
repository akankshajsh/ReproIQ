"""Run ShopLab commands with a deny-by-default macOS sandbox."""

from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SHOPLAB = ROOT / "ShopLab"
PROFILE = """
(version 1)
(deny default)
(allow process-exec (literal (param "EXE")))
(allow sysctl-read)
(allow file-read*
    (literal "/") (literal "/dev/null") (literal "/dev/urandom")
    (subpath "/System/Library") (subpath "/usr/lib")
    (subpath (param "PYTHON"))
    (literal (param "REPO")) (subpath (param "SRC")))
"""


def _run(repo: Path, *args: str) -> dict:
    if repo.resolve() != repo or (repo / "src").is_symlink():
        raise ValueError("ShopLab must use a real source directory")
    executable = str(Path(sys.executable).resolve())
    command = [
        "/usr/bin/sandbox-exec", "-D", f"PYTHON={Path(sys.base_prefix).resolve()}",
        "-D", f"EXE={executable}", "-D", f"REPO={repo}", "-D", f"SRC={repo / 'src'}",
        "-p", PROFILE, executable, "-I", "-B", "-S", "-c",
        "import sys; sys.path.insert(0, '.'); from src.__main__ import main; sys.exit(main())",
        *args,
    ]
    proc = subprocess.run(command, cwd=repo, env={}, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=10)
    if proc.returncode == 2:
        raise ValueError("ShopLab rejected the command or configuration")
    if proc.returncode:
        raise RuntimeError("ShopLab sandbox failed")
    return json.loads(proc.stdout)


def describe_workflows() -> dict:
    return _run(SHOPLAB, "describe")


@lru_cache(maxsize=1)
def workflow_catalog() -> dict:
    """Return each workflow's default settings and business checks, as reported by ShopLab."""
    catalog = describe_workflows()
    if not isinstance(catalog, dict):
        raise ValueError("Unexpected ShopLab workflow description")
    for entry in catalog.values():
        if (not isinstance(entry, dict) or not isinstance(entry.get("settings"), dict)
                or any(type(v) not in (bool, int) for v in entry["settings"].values())
                or not isinstance(entry.get("checks"), list)
                or not all(isinstance(c, str) for c in entry["checks"])):
            raise ValueError("Invalid ShopLab workflow description")
    return catalog


def simulate(workflow: str, config: dict, *, repo: Path = SHOPLAB) -> dict:
    return _run(repo, "run", workflow, "--config", json.dumps(config))
