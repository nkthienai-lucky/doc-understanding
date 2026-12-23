"""Mechanical guard for the one-time ``held-out`` run (docs/03 §4 rule 4).

``held-out`` is run once per registered tool (``pipeline_eval`` for retrieval,
``answer_eval`` for answers); each tool has its own marker file. A tool that is asked for the
``held_out`` split must (1) be given ``--confirm-held-out-once``, (2) find the split file
unchanged (sha256 frozen in ``eval/protocol-v1/registered-configs.json``) and (3) find no
earlier run marker for itself (created exclusively, so concurrent calls cannot both pass); it then writes the marker *before* touching any question, so even a
crashed run cannot be repeated silently (a crash is recorded in ``LESSONS.md`` §2).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path


class HeldOutError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def claim_held_out_run(
    marker: Path,
    registered: Path,
    split_file: Path,
    confirmed: bool,
    tool: str,
    git_sha: str,
) -> None:
    """Raise ``HeldOutError`` unless this is the first, confirmed, registered run."""
    if not confirmed:
        raise HeldOutError("pass --confirm-held-out-once to run the held_out split")
    if marker.exists():
        raise HeldOutError(f"held_out was already run ({marker}); it runs once")
    config = json.loads(registered.read_text(encoding="utf-8"))
    if config.get("split_sha256") != sha256_file(split_file):
        raise HeldOutError("split file differs from the registered sha256")
    payload = (
        json.dumps(
            {
                "tool": tool,
                "git_sha": git_sha,
                "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
                "split_sha256": config["split_sha256"],
            },
            indent=2,
        )
        + "\n"
    )
    try:
        with marker.open("x", encoding="utf-8") as handle:  # exclusive: no TOCTOU
            handle.write(payload)
    except FileExistsError:
        raise HeldOutError(
            f"held_out was already run ({marker}); it runs once"
        ) from None


PROTOCOL_DIR = Path("eval/protocol-v1")


def guard_for_cli(split: str, confirmed: bool, tool: str) -> None:
    """Call right after argument parsing: a no-op for ``dev``, the guard for ``held_out``."""
    if split != "held_out":
        return
    sha = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    claim_held_out_run(
        PROTOCOL_DIR / f"held-out-run-{tool}.json",
        PROTOCOL_DIR / "registered-configs.json",
        Path("eval/split.json"),
        confirmed,
        tool,
        sha or "unknown",
    )
