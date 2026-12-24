"""The command line keeps the convention of the ecosystem (Nogat AGI §3, AGI-3.21).

The checks are Nogat's reference module, ``scripts/nogat_cli.py`` (a byte-for-byte copy,
DEV-15.6), which runs the program as a user does.
"""

import sys

import pytest

from scripts.nogat_cli import CHECKS, OldName, Program, problems

DAY = ("--dataset", "pl.imgw.hydro_daily", "--years", "2024")
POINT = ("--latitude", "52.23", "--longitude", "21.01")
FILES = ("datasets", "files", *DAY)
PROGRAM = Program(
    tool="obserwator",
    argv=(sys.executable, "-m", "obserwator.cli.main"),
    call=FILES,
    single=DAY[:2],
    write=("commands", "guide", "--format", "llms", "--output", "llms.txt"),
    missing_file=("store", "sync", "--plan", "none.json"),
    # The others need a store or a provider: tests/unit/test_old_names.py
    old_names=(
        OldName(("datasets", "files", "-d", *DAY[1:]), "-d", "--dataset"),
        OldName(("pmaxtp", "url", "--lat", "52.23", *POINT[2:]), "--lat", "--latitude"),
        OldName(("store", "scan", "--root", "."), "store scan", "store list"),
    ),
    waits=dict.fromkeys(
        (
            "unknown_command",
            "unknown_option",
            "short_flag",
            "repeated_option",
            "missing_file",
            "general_flags",
            "help",
            "language",
            "colour",
            "log_level",
            "settings",
        ),
        "What the program does at this point changes in 4.0.0 (AGI-3.20)",
    ),
)


@pytest.mark.parametrize("check", CHECKS)
def test_the_program_keeps_the_convention(check):
    if check in PROGRAM.waits:
        pytest.skip(PROGRAM.waits[check])
    assert problems(PROGRAM, check) == []
