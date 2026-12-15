r"""Verify that the Tim Gemini config loader accepts a valid file and refuses broken or placeholder ones.

    .\.venv\Scripts\python.exe -u tests/test_gemini_team_config.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gemini_team

GOOD = {
    "orca_worktree": "id:repo::C:\\work",
    "accounts": [
        {"role": "Arsitek", "profile": "default", "account": "a@example.com"},
        {"role": "Eksekutor", "profile": "p2", "profile_label": "Gemini 2", "account": "b@example.com"},
        {"role": "Penguji", "profile": "p3", "account": "c@example.com"},
    ],
}


def _load(tmp: Path, content: str | None):
    path = tmp / "cfg.json"
    path.unlink(missing_ok=True)
    if content is not None:
        path.write_text(content, encoding="utf-8")
    return gemini_team.load_config(path)


def _fails(tmp: Path, content: str | None, needle: str) -> None:
    try:
        _load(tmp, content)
    except ValueError as exc:
        assert needle in str(exc), f"expected {needle!r} in {exc!s}"
        return
    raise AssertionError(f"config was accepted but should fail on {needle!r}")


def main() -> int:
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        worktree, accounts = _load(tmp, json.dumps(GOOD))
        assert worktree == GOOD["orca_worktree"]
        assert [a["role"] for a in accounts] == ["Arsitek", "Eksekutor", "Penguji"], "order must follow the workflow"
        assert accounts[0]["profile_label"] == "default" and accounts[1]["profile_label"] == "Gemini 2"
        assert all(a["label"].startswith(a["role"]) for a in accounts)

        _fails(tmp, None, "belum ada")
        _fails(tmp, "{not json", "tidak bisa dibaca")
        _fails(tmp, "[]", "objek JSON")
        _fails(tmp, json.dumps({**GOOD, "orca_worktree": "id:<repo-id>::<folder proyek>"}), "orca_worktree")
        _fails(tmp, json.dumps({**GOOD, "accounts": GOOD["accounts"][:2]}), "Penguji")
        _fails(tmp, json.dumps({**GOOD, "accounts": [*GOOD["accounts"][:2], {"role": "Penguji", "profile": "<id>", "account": "c@example.com"}]}), "Penguji")
        _fails(tmp, json.dumps({**GOOD, "accounts": [*GOOD["accounts"][:2], {"role": "Penguji", "profile": "p3", "account": "bukan-email"}]}), "Penguji")

    example = ROOT / "gemini_team_config.example.json"
    try:
        gemini_team.load_config(example)
    except ValueError:
        pass
    else:
        raise AssertionError("the example file must not load as a real config (it holds placeholders)")

    print("PASS: gemini_team config loader")
    return 0


if __name__ == "__main__":
    sys.exit(main())
