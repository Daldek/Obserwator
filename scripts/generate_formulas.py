"""Generate ``docs/FORMULAS.md`` from the specs of the conventions (Nogat CMP-2.6).

The specs are ``TIER_B`` and ``DELEGATED`` of ``scripts/formula_specs.py``;
``tests/unit/test_cmp.py`` compares the file with this output.

Usage::

    uv run python -m scripts.generate_formulas            # write the file
    uv run python -m scripts.generate_formulas --check    # fail when it is stale
"""

import argparse
import sys
from pathlib import Path

from scripts.formula_specs import DELEGATED, TIER_B
from scripts.nogat_formulas import formulas_markdown

DOCUMENT = Path(__file__).resolve().parent.parent / "docs" / "FORMULAS.md"


def document() -> str:
    """Return the text of ``docs/FORMULAS.md``."""
    return formulas_markdown(
        (), TIER_B, delegated=DELEGATED, title="Formulas of Obserwator"
    )


def main(argv: list[str] | None = None) -> int:
    """Write the file, or with ``--check`` fail when it is stale."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="do not write")
    args = parser.parse_args(argv)
    if args.check:
        if DOCUMENT.is_file() and DOCUMENT.read_text(encoding="utf-8") == document():
            return 0
        print("docs/FORMULAS.md is stale: run python -m scripts.generate_formulas")
        return 1
    DOCUMENT.write_text(document(), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
