"""PreToolUse hook: block access to secrets and gold labels (Appendix B.5, made portable).

- .env / .env.* (except .env.example): blocked for Read, Edit and Write. This backs up the
  deny rules in settings.json.
- gold.json: blocked for Edit and Write only. Reading it is fine for eval and test work.
  Product code must still never read it (root CLAUDE.md).

Exit code 2 blocks the tool call and shows Claude the reason on stderr. Anything else exits 0.
"""

import json
import sys

READ_TOOLS = {"Read"}


def is_env_file(name: str) -> bool:
    return (name == ".env" or name.startswith(".env.")) and name != ".env.example"


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = payload.get("tool_name", "")
        path = payload.get("tool_input", {}).get("file_path", "") or ""
    except (json.JSONDecodeError, AttributeError):
        return 0
    name = path.replace("\\", "/").rstrip("/").split("/")[-1]

    if is_env_file(name):
        reason = "secrets file"
    elif name == "gold.json" and tool not in READ_TOOLS:
        reason = "gold labels; edit them only through the case generator"
    else:
        return 0
    print(f"Blocked: {path} is protected ({reason}).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
