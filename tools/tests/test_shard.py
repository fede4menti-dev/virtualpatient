"""The CI shard split must never drop a test file, and must balance by time, not by count.

Covers: REQ-108

A sharded suite has one failure mode that matters: a file that lands in no shard is never run,
and the build goes green without it. These hold the property that makes the split safe, rather
than checking that any particular file is in any particular shard.
"""

import json
import pathlib

import pytest

from vp_tools import shard as mod
from vp_tools.shard import DURATIONS, ROOT, discover, main, recorded, shard, split, weigh


def test_there_are_files_to_split() -> None:
    files = discover()
    assert len(files) > 10, f"only {len(files)} test files found; is the path still right?"
    assert all(f.name.startswith("test_") for f in files)


@pytest.mark.parametrize("of", [1, 2, 3, 4, 7])
def test_every_file_lands_in_exactly_one_shard(of: int) -> None:
    files = discover()
    seen: list[pathlib.Path] = []
    for i in range(of):
        seen.extend(shard(files, of, i))
    assert sorted(seen) == sorted(files), "a shard split lost or duplicated a file"
    assert len(seen) == len(set(seen))


@pytest.mark.parametrize("of", [1, 2, 3, 4])
def test_no_shard_is_empty(of: int) -> None:
    """An empty shard is a runner that passes without testing anything."""
    for i in range(of):
        assert shard(discover(), of, i), f"shard {i} of {of} is empty"


def test_the_split_does_not_move_when_nothing_changed() -> None:
    """CI reruns a single shard; it must get the same files as the run that failed."""
    assert split(discover(), 4) == split(discover(), 4)


def test_a_nonsense_split_is_refused_rather_than_guessed() -> None:
    """Both ways in must refuse: a shard count of zero, and an index outside the split."""
    with pytest.raises(ValueError, match="cannot be split"):
        split(discover(), 0)
    with pytest.raises(ValueError, match="does not exist"):
        shard(discover(), 3, 3)
    with pytest.raises(ValueError, match="does not exist"):
        shard(discover(), 0, 0)
    assert main(["--of", "3", "--index", "5"]) == 2


def test_the_command_prints_paths_ci_can_use(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--of", "3", "--index", "0"]) == 0
    printed = capsys.readouterr().out.split()
    assert printed
    for p in printed:
        assert (ROOT / p).is_file(), f"{p} is not a file CI could run"
        assert not p.startswith("/"), "paths must be relative so CI can run them from the root"


def test_the_recorded_durations_are_for_files_that_exist() -> None:
    """A stale table silently mis-balances; an unknown path means it needs re-measuring."""
    table = recorded()
    assert table, f"no durations recorded: run `uv run vp-shard --measure` ({DURATIONS})"
    missing = [p for p in table if not (ROOT / p).is_file()]
    assert not missing, f"durations.json names files that are gone: {missing}"


def test_every_file_has_been_measured() -> None:
    """Unmeasured files get the median, which is a guess; after --measure there are none."""
    unmeasured = [
        str(f.relative_to(ROOT)) for f in discover() if str(f.relative_to(ROOT)) not in recorded()
    ]
    assert not unmeasured, f"not in durations.json: {unmeasured}; run `uv run vp-shard --measure`"


def test_a_new_file_is_weighed_rather_than_ignored() -> None:
    """A file added after the last measurement must still be given a load, not zero."""
    invented = ROOT / "apps/api/tests/test_not_yet_measured.py"
    cost = weigh([*discover(), invented], recorded())
    assert cost[invented] > 0


def test_balancing_by_time_beats_balancing_by_count(monkeypatch: pytest.MonkeyPatch) -> None:
    """The point of the table: one slow file must not be joined by another slow file.

    Round-robin over four shards produced 56 s, 228 s, 367 s and 546 s on the real suite. With
    the measured table the worst shard must come far closer to the average than that.
    """
    files = discover()
    cost = weigh(files, recorded())
    loads = [sum(cost[f] for f in s) for s in split(files, 4)]
    average = sum(loads) / len(loads)
    assert max(loads) < average * 1.35, f"still badly unbalanced: {[round(x) for x in loads]}"

    # And the balance really does come from the table, not from luck in the file order.
    monkeypatch.setattr(mod, "recorded", dict)
    blind = [sum(cost[f] for f in s) for s in split(files, 4)]
    assert max(blind) > max(loads), "the table made no difference; is it being read?"


def test_the_table_parses_and_says_how_to_rebuild_it() -> None:
    loaded = json.loads(DURATIONS.read_text())
    assert "vp-shard --measure" in loaded["note"]
    assert all(v > 0 for v in loaded["seconds"].values())
