"""Split the test files across CI runners, so the suite stays inside its time limit.

Every Monte Carlo run already forks four worker processes, and a GitHub runner has four cores,
so the machine is saturated before pytest sees a second test: measured here, four workers are
four times faster than one (4.61 s against 18.42 s for one simulation), and running two pytest
processes side by side on the same runner bought only 17%. More runners is the only lever left
that costs nothing, and the repository is public, so parallel jobs are free.

Balancing by file count does not work here. The first attempt split round-robin and produced
shards of 56, 228, 367 and 546 seconds: one file can hold a single test that runs 100 seconds
of simulation, so counting files says almost nothing about how long a shard takes. The split
is therefore by measured duration, from ``durations.json``, using longest-processing-time-first:
hand out the slowest file to whichever shard is currently lightest. That is not the optimal
partition, which is NP-hard, but it is within 4/3 of it and it is one short function.

A file with no recorded duration is given the median of the recorded ones, so a new test file
joins a shard the moment it exists rather than being silently left out. What matters is not
that the shards are even but that no file is ever dropped: a shard list that quietly missed a
file would turn a failing test into a passing build, which is the one failure mode a sharded
suite must not have. ``tools/tests/test_shard.py`` holds that property.

Re-measure with ``vp-shard --measure``, which runs the suite once and rewrites the table.
"""

import argparse
import json
import pathlib
import statistics
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
SHARDED = ("apps/api/tests",)
"""Only the API tests are split: they are 90% of the time (910 s against 87 s)."""

BELOW_THRESHOLD = 0.05
"""Seconds recorded for a file pytest reported nothing for.

pytest prints a duration only above ``--durations-min``, 0.005 s a test, so a file of very fast
tests produces no line at all. Recording a nominal floor rather than leaving it out keeps the
table complete, which is what lets a missing file be read as "needs re-measuring" instead of
"too fast to matter". It is an upper bound on what was not reported, and far too small to move
a shard."""

DURATION_LINE_FIELDS = 3
"""pytest prints a duration line as: seconds, phase, nodeid."""

DURATIONS = pathlib.Path(__file__).resolve().parent / "durations.json"
"""Seconds per test file, measured on a four-core machine. A guide to balance, not a budget."""


def discover(root: pathlib.Path = ROOT) -> list[pathlib.Path]:
    """Every test file that gets sharded, in a stable order.

    Not named ``test_files``: pytest would collect a function with that name as a test the
    moment this module was imported from one, and it would pass by doing nothing.
    """
    found: list[pathlib.Path] = []
    for where in SHARDED:
        found.extend(sorted((root / where).glob("test_*.py")))
    return found


def recorded() -> dict[str, float]:
    """The measured seconds per file, empty if the table has not been written yet."""
    if not DURATIONS.is_file():
        return {}
    loaded: dict[str, float] = json.loads(DURATIONS.read_text())["seconds"]
    return loaded


def weigh(files: list[pathlib.Path], table: dict[str, float]) -> dict[pathlib.Path, float]:
    """Seconds per file, with the median standing in for anything not yet measured."""
    known = [v for v in table.values() if v > 0]
    default = statistics.median(known) if known else 1.0
    return {f: table.get(str(f.relative_to(ROOT)), default) for f in files}


def split(files: list[pathlib.Path], of: int) -> list[list[pathlib.Path]]:
    """Every shard at once: slowest file first, each handed to the lightest shard so far."""
    if of < 1:
        raise ValueError(f"a suite cannot be split into {of} shards")
    cost = weigh(files, recorded())
    shards: list[list[pathlib.Path]] = [[] for _ in range(of)]
    load = [0.0] * of
    # Ties broken by name, so the split does not move when two files weigh the same.
    for f in sorted(files, key=lambda p: (-cost[p], p.name)):
        lightest = load.index(min(load))
        shards[lightest].append(f)
        load[lightest] += cost[f]
    return [sorted(s) for s in shards]


def shard(files: list[pathlib.Path], of: int, index: int) -> list[pathlib.Path]:
    """The files for one shard."""
    if not 0 <= index < of:
        raise ValueError(f"shard {index} does not exist in a split of {of}")
    return split(files, of)[index]


def measure(root: pathlib.Path = ROOT) -> dict[str, float]:
    """Run the sharded suite once and total each file's test durations."""
    out = subprocess.run(  # noqa: S603 - fixed command, no shell, no caller input
        ["uv", "run", "pytest", *SHARDED, "--durations=0", "-q"],  # noqa: S607
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    # Seed every file, so one pytest reported nothing for is recorded rather than omitted.
    seconds: dict[str, float] = {str(f.relative_to(root)): BELOW_THRESHOLD for f in discover(root)}
    for line in out.splitlines():
        parts = line.split()
        # e.g. "102.75s call     apps/api/tests/test_clinician_interaction.py::test_two_half..."
        if len(parts) < DURATION_LINE_FIELDS or not parts[0].endswith("s"):
            continue
        if "::" not in parts[2]:
            continue
        try:
            took = float(parts[0][:-1])
        except ValueError:
            continue
        path = parts[2].split("::")[0]
        was = seconds.get(path, 0.0)
        seconds[path] = round((0.0 if was == BELOW_THRESHOLD else was) + took, 2)
    return dict(sorted(seconds.items()))


def _report(of: int) -> None:
    shards = split(discover(), of)
    cost = weigh(discover(), recorded())
    for i, s in enumerate(shards):
        print(f"shard {i}: {sum(cost[f] for f in s):7.1f}s  {len(s)} files", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--of", type=int, help="how many shards in total")
    p.add_argument("--index", type=int, help="which shard, counted from 0")
    p.add_argument("--measure", action="store_true", help="re-run the suite and rewrite the table")
    p.add_argument("--report", action="store_true", help="print the predicted shard loads")
    args = p.parse_args(argv)

    if args.measure:
        seconds = measure()
        if not seconds:
            print("shard: pytest reported no durations; nothing written", file=sys.stderr)
            return 2
        DURATIONS.write_text(
            json.dumps(
                {
                    "note": "Seconds per test file on a four-core machine, for balancing CI"
                    " shards only; a file pytest reported nothing for is recorded at a nominal"
                    f" {BELOW_THRESHOLD}s. Regenerate with: uv run vp-shard --measure",
                    "seconds": seconds,
                },
                indent=2,
            )
            + "\n"
        )
        print(f"shard: wrote {len(seconds)} files to {DURATIONS}", file=sys.stderr)
        return 0

    if args.of is None or (args.index is None and not args.report):
        p.error("--of and --index are required (or --of with --report, or --measure)")

    try:
        if args.report:
            _report(args.of)
            return 0
        chosen = shard(discover(), args.of, args.index)
    except ValueError as e:
        print(f"shard: {e}", file=sys.stderr)
        return 2
    if not chosen:
        print(f"shard: split of {args.of} leaves shard {args.index} empty", file=sys.stderr)
        return 2
    print(" ".join(str(f.relative_to(ROOT)) for f in chosen))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
