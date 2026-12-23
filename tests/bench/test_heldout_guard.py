from __future__ import annotations

import json
from pathlib import Path

import pytest

from bench.heldout_guard import HeldOutError, claim_held_out_run, sha256_file


def setup(
    tmp_path: Path, registered_hash: str | None = None
) -> tuple[Path, Path, Path]:
    split = tmp_path / "split.json"
    split.write_text('{"splits": {}}', encoding="utf-8")
    registered = tmp_path / "registered-configs.json"
    registered.write_text(
        json.dumps({"split_sha256": registered_hash or sha256_file(split)}),
        encoding="utf-8",
    )
    return tmp_path / "held-out-run.json", registered, split


def test_first_confirmed_run_writes_marker_and_second_is_refused(
    tmp_path: Path,
) -> None:
    marker, registered, split = setup(tmp_path)
    claim_held_out_run(marker, registered, split, True, "pipeline_eval", "abc1234")
    assert json.loads(marker.read_text())["git_sha"] == "abc1234"
    with pytest.raises(HeldOutError, match="already run"):
        claim_held_out_run(marker, registered, split, True, "answer_eval", "abc1234")


def test_unconfirmed_or_changed_split_is_refused_and_leaves_no_marker(
    tmp_path: Path,
) -> None:
    marker, registered, split = setup(tmp_path)
    with pytest.raises(HeldOutError, match="confirm"):
        claim_held_out_run(marker, registered, split, False, "t", "s")
    other = tmp_path / "other"
    other.mkdir()
    marker2, registered2, split2 = setup(other, "0" * 64)
    with pytest.raises(HeldOutError, match="differs"):
        claim_held_out_run(marker2, registered2, split2, True, "t", "s")
    assert not marker.exists() and not marker2.exists()


def test_marker_created_exclusively_even_if_exists_check_is_bypassed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker, registered, split = setup(tmp_path)
    marker.write_text("{}", encoding="utf-8")
    # simulate losing the race: the exists() pre-check says "free" but the file is there
    monkeypatch.setattr(Path, "exists", lambda self: False)
    with pytest.raises(HeldOutError, match="already run"):
        claim_held_out_run(marker, registered, split, True, "t", "s")
    assert marker.read_text() == "{}"
