"""PostToolUse hook: format the file Claude just edited (Appendix B.5, made portable).

Python, not a jq one-liner, so it runs the same in Git Bash on Windows and on Linux. Only
src/ and tests/ are formatted, the same scope as CI and pre-commit, so the vendored
.claude/skills scripts are never rewritten. Formatting never blocks: this always exits 0.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY_SCOPE = ("src", "tests")


def find_ruff() -> list[str] | None:
    """Prefer the project's .venv ruff (pinned in pyproject), then PATH, then uv."""
    for exe in (ROOT / ".venv" / "Scripts" / "ruff.exe", ROOT / ".venv" / "bin" / "ruff"):
        if exe.is_file():
            return [str(exe)]
    if found := shutil.which("ruff"):
        return [found]
    if uv := shutil.which("uv"):
        return [uv, "run", "--no-sync", "ruff"]
    return None


def relative(path: str) -> Path | None:
    if os.name == "nt" and (m := re.match(r"^/([a-zA-Z])/(.*)", path)):
        path = f"{m[1]}:/{m[2]}"  # Git Bash style /c/Users/... -> C:/Users/...
    try:
        return Path(path).resolve().relative_to(ROOT)
    except (OSError, ValueError):
        return None  # outside the repository: not ours to format


def main() -> None:
    try:
        path = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
    except (json.JSONDecodeError, AttributeError):
        return
    rel = relative(path) if path else None
    if rel is None or not rel.parts:
        return

    if rel.suffix == ".py" and rel.parts[0] in PY_SCOPE:
        ruff = find_ruff()
        if ruff:
            # cwd=ROOT so pyproject.toml applies, including the schemas.py format exclude.
            # --force-exclude: honour excludes even though the path is passed explicitly.
            # F401 unfixable: an import added in one edit must survive until the next edit uses it.
            run = {"cwd": ROOT, "check": False, "capture_output": True}
            subprocess.run([*ruff, "format", "--force-exclude", str(rel)], **run)
            subprocess.run(
                [*ruff, "check", "--fix", "--unfixable", "F401", "--force-exclude", str(rel)],
                **run,
            )
    elif (
        rel.parts[0] == "frontend"
        and rel.suffix in (".ts", ".tsx", ".js", ".css", ".json", ".md")
        and (ROOT / "frontend" / "package.json").is_file()
        and (npx := shutil.which("npx"))
    ):
        subprocess.run(
            [npx, "prettier", "--write", "--ignore-unknown", str(rel)],
            cwd=ROOT,
            check=False,
            capture_output=True,
        )


if __name__ == "__main__":
    main()
    sys.exit(0)
