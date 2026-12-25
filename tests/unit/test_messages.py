"""Message catalog: both languages of every entry, every call site, no stray Polish."""

import ast
import copy
import pickle
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

import obserwator
from obserwator.exceptions import ObserwatorError
from obserwator.messages import (
    DEFAULT_LANG,
    LANGS,
    Message,
    Text,
    catalogs,
    localize,
    message,
    placeholders,
    reason,
    valid_key,
)

SRC = Path(obserwator.__file__).parent
# The page of the GUI names the entries of the area `gui` without the area (ADR-013):
# t("shell.view_stations") is `gui.shell.view_stations`.
WEB_SRC = SRC / "gui" / "web" / "src"
# A key as a quoted JavaScript literal, which also names the plural forms of tn()
# (`<key>.one` … `.other`); a template's prefix ending in a dot before its first
# placeholder (a key chosen at run time, e.g. `sections.notice.${code}`).
_JS_KEY = re.compile(r"""["'`]([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+)["'`]""")
_JS_PREFIX = re.compile(r"`([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*\.)\$\{")
_PLURAL_FORMS = ("one", "few", "many", "other")
# Polish diacritics or words that no English text uses (also for Polish text that
# has no diacritics, such as "Nieczytelny znacznik").
POLISH = re.compile(
    "[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]"
    r"|\b(?:nie|brak|albo|lub|oraz|jest|dla|musi|dozwolone|gdy|jesli|tylko|przez|moze"
    r"|bez|przy|czy|plik\w*|katalog\w*|magazyn\w*|stacj(?:i|e|ach|ami|om)|zbior\w*"
    r"|dane|danych"
    r"|wersj\w+|zapis\w*|opcj\w+|wymag\w+|zmienn\w+|wartosc\w*|nieznan\w+"
    r"|niepoprawn\w+|nieprawidlow\w+|nieczytel\w+|powtorzon\w+|pominieto|pobier\w+"
    r"|pobrano|odczyt\w*|podaj|uzyj|blad\w*)\b",
    re.IGNORECASE,
)
SCOPES = ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
# Areas whose texts are one wording in every language (names and legal formulas that
# files persist); any other entry needs a translation.
_SAME_AREAS = ("legal.",)
# Entries whose word is the same in English and Polish (a column title, not a name).
_SAME_WORDS = frozenset(
    {
        "agent_guide.header_status",
        "gui.sections.word.distribution.gev",
        "gui.sections.word.distribution.pearson3",
        "gui.sections.word.distribution.weibull",
    }
)
# Last segment of a file name such as ``series.json``, which is not a message key.
_FILE_SUFFIXES = frozenset({"json", "geojson", "parquet", "csv", "zip", "toml"})
# Polish keys and values of the data IMGW-PIB answers with (JSON keys, the station
# name of the catalog's example calls), and PIG-PIB's (a point's type „źródło”, its
# activity „Nie”, the address of its terms, the value field of its logger table):
# foreign data, not our text.
_FOREIGN_KEYS = frozenset(
    {
        "województwo",
        "stopień",
        "Raba Górna",
        "źródło",
        "Nie",
        "https://www.pgi.gov.pl/rejestry-i-bazy-danych-geologicznych/"
        "zasady-korzystania-z-isp.html",
        "wartosc_pomiaru",
    }
)


def _same_by_design(key: str, text: Text) -> bool:
    """Whether both languages may read the same: a legal wording, a word they share or a bare composition."""
    words = re.sub(r"\{[^}]*\}", " ", text.en)
    return (
        key.startswith(_SAME_AREAS)
        or key in _SAME_WORDS
        or re.search(r"[^\W\d_]", words) is None
    )


def sources() -> Iterator[tuple[str, ast.Module]]:
    """Every module of the package outside the catalogs, parsed."""
    for path in sorted(SRC.rglob("*.py")):
        name = path.relative_to(SRC).as_posix()
        if not name.startswith("messages/"):
            yield name, ast.parse(path.read_text(encoding="utf-8"))


def entries() -> list[tuple[str, Text]]:
    return [
        (f"{area}.{name}", text)
        for area, catalog in catalogs().items()
        for name, text in catalog.items()
    ]


def string_values(tree: ast.AST) -> Iterator[ast.Constant]:
    """String constants that are not docstrings."""
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, SCOPES) and node.body and isinstance(node.body[0], ast.Expr)
    }
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            yield node


def message_calls() -> Iterator[tuple[str, ast.Call]]:
    for name, tree in sources():
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "message"
            ):
                yield name, node


def page_uses() -> tuple[set[str], tuple[str, ...]]:
    """The `gui` entries the page's JavaScript names: keys, and prefixes of run-time keys."""
    keys: set[str] = set()
    prefixes: set[str] = set()
    for path in sorted(WEB_SRC.rglob("*.js")):
        text = path.read_text(encoding="utf-8")
        for key in _JS_KEY.findall(text):
            keys.add(f"gui.{key}")
            keys.update(f"gui.{key}.{form}" for form in _PLURAL_FORMS)
        prefixes.update(f"gui.{prefix}" for prefix in _JS_PREFIX.findall(text))
    return keys, tuple(sorted(prefixes))


# --------------------------------------------------------------------------
# The catalogs
# --------------------------------------------------------------------------


def test_every_entry_has_both_languages_with_the_same_placeholders():
    problems = []
    for key, text in entries():
        if not valid_key(key):
            problems.append(f"{key}: not <area>.<name> in snake_case")
        for lang in LANGS:
            if not getattr(text, lang).strip():
                problems.append(f"{key}: empty {lang} text")
        try:
            english, polish = placeholders(text.en), placeholders(text.pl)
        except ValueError as exc:
            problems.append(f"{key}: {exc}")
            continue
        if english != polish:
            problems.append(
                f"{key}: placeholders {sorted(english)} != {sorted(polish)}"
            )
        if "lang" in english:
            problems.append(f"{key}: a placeholder is called lang")
        if text.en == text.pl and not _same_by_design(key, text):
            problems.append(f"{key}: the Polish text is the English one")
    assert not problems, "\n".join(problems)


def test_every_call_names_an_entry_and_gives_exactly_its_placeholders():
    known = dict(entries())
    problems = []
    for name, call in message_calls():
        where = f"{name}:{call.lineno}"
        first = call.args[0] if call.args else None
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue  # a key chosen at run time, e.g. from a table
        if len(call.args) > 1:
            problems.append(f"{where}: positional arguments after the key")
        if first.value not in known:
            problems.append(f"{where}: unknown key {first.value!r}")
            continue
        if any(keyword.arg is None for keyword in call.keywords):
            continue
        given = {keyword.arg for keyword in call.keywords} - {"lang"}
        wanted = placeholders(known[first.value].en)
        if given != wanted:
            problems.append(f"{where}: {first.value} wants {sorted(wanted)}")
    assert not problems, "\n".join(problems)


def test_no_entry_is_unused_and_no_key_like_literal_is_misspelled():
    literals = {
        node.value
        for _, tree in sources()
        for node in string_values(tree)
        if valid_key(node.value)
    }
    known = {key for key, _ in entries()}
    areas = set(catalogs())
    keys, prefixes = page_uses()
    unused = sorted(
        key for key in known - literals - keys if not key.startswith(prefixes)
    )
    misspelled = sorted(
        value
        for value in literals - known
        if value.split(".")[0] in areas
        and value.rsplit(".", 1)[-1] not in _FILE_SUFFIXES
    )
    assert not unused, f"entries nobody uses: {unused}"
    assert not misspelled, f"literals that look like keys of a catalog: {misspelled}"


def test_polish_literals_stay_only_in_the_catalog():
    found = sorted(
        name
        for name, tree in sources()
        if any(
            POLISH.search(node.value) and node.value not in _FOREIGN_KEYS
            for node in string_values(tree)
        )
    )
    assert found == [], "a Polish text belongs in obserwator.messages"


def test_no_text_calls_pmaxtp_the_probable_maximum_precipitation():
    # PMAXTP gives quantiles of maximum
    # precipitation of a duration and a probability of exceedance; the probable maximum
    # precipitation (PMP, WMO-No. 1045) is an upper bound without a probability
    pmp = re.compile(
        r"probable maximum precipitation|opad\w* maksymaln\w* prawdopodobn", re.I
    )
    texts = [(key, value) for key, text in entries() for value in (text.en, text.pl)]
    texts += [
        (
            f"{form} guide ({lang})",
            "".join(obserwator.agent_guide(format=form, lang=lang)),
        )
        for form in ("agents", "llms")
        for lang in LANGS
    ]
    assert [key for key, value in texts if pmp.search(value)] == []


# Hydrolog 0.9.0.dev5's vocabulary of the rating curve (spec rating_curve_fit version 2,
# Hydrolog ADR-0071): a period's `reason` and the `details.constraint` of a refusal. The
# page builds their keys at run time, so a missing label would show the bare key.
RATING_PERIOD_REASONS = ("too_few_pairs", "no_least_squares_minimum", "fit_failed")
RATING_CONSTRAINTS = (
    "enough_pairs",
    "levels_not_all_equal",
    "discharges_not_all_equal",
    "least_squares_minimum",
)


def test_every_reason_and_constraint_of_hydrologs_rating_curve_is_worded():
    keys = [f"gui.hydro.rating.reason.{name}" for name in RATING_PERIOD_REASONS]
    keys += [f"gui.sections.constraint.{name}" for name in RATING_CONSTRAINTS]
    known = dict(entries())

    assert [key for key in keys if key not in known] == []


# Hydrolog 0.10.0's reasons of the notice `interval_not_computed` (Hydrolog ADR-0074,
# `IntervalNotComputed`): the page words the notice by its reason at run time, so a
# reason without its entry would fall back to the general sentence.
INTERVAL_REASONS = (
    "fit_method",
    "bootstrap_failures",
    "nonregular_fit",
    "too_few_complete_years",
    "below_physical_range",
)


def test_every_reason_of_an_interval_not_computed_is_worded():
    known = dict(entries())
    keys = [
        f"gui.sections.notice.interval_not_computed.{name}" for name in INTERVAL_REASONS
    ]

    assert [key for key in keys if key not in known] == []
    assert "gui.sections.notice.interval_not_computed" in known


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def test_a_message_is_english_by_default_and_remembers_its_key_and_values():
    text = message("errors.file_system", reason="disk full")

    assert DEFAULT_LANG == "en"
    assert isinstance(text, str)
    assert text == "File system error: disk full"
    assert (text.key, text.lang, dict(text.params)) == (
        "errors.file_system",
        "en",
        {"reason": "disk full"},
    )


def test_localized_renders_the_same_key_and_values_in_the_other_language():
    text = message("errors.file_system_path", reason="x", path="/data/a")

    polish = text.localized("pl")

    assert polish == "Błąd systemu plików: x: /data/a"
    assert polish.lang == "pl"
    assert polish.localized("en") == text
    assert text.localized("en") is text


def test_a_message_among_the_values_is_rendered_in_the_language_of_its_parent():
    nested = message("errors.os_no_space")
    text = message("errors.file_system", reason=nested)

    assert text == "File system error: no space left on the device"
    assert text.localized("pl") == "Błąd systemu plików: brak miejsca na urządzeniu"


def test_operations_on_a_message_give_plain_text_but_copies_keep_it_translatable():
    text = message("errors.os_file_exists")

    assert type(f"{text}!") is str
    for clone in (
        copy.deepcopy(text),
        pickle.loads(pickle.dumps(text)),
        pickle.loads(pickle.dumps(text.localized("pl"))),
    ):
        assert isinstance(clone, Message)
        assert clone.key == text.key
        assert clone.localized("pl") == "plik już istnieje"


def test_reason_keeps_the_message_of_an_exception_translatable_and_stringifies_others():
    nested = message("errors.os_no_space")
    text = message("errors.file_system", reason=reason(ValueError(nested)))

    assert reason(ValueError(nested)) is nested
    assert reason(ObserwatorError(nested)) is nested
    assert text.localized("pl") == "Błąd systemu plików: brak miejsca na urządzeniu"
    assert reason(OSError(2, "No such file")) == "[Errno 2] No such file"
    assert type(reason(ValueError("plain"))) is str


def test_localize_changes_only_catalog_messages():
    assert localize(message("errors.title_not_found"), "pl") == "Nie znaleziono"
    assert localize("Nie znaleziono", "en") == "Nie znaleziono"
    assert localize("plain text", "pl") == "plain text"


def test_a_wrong_key_or_language_is_a_program_error():
    with pytest.raises(KeyError):
        message("errors.no_such_message")
    with pytest.raises(KeyError):
        message("no_such_area.title")
    with pytest.raises(KeyError):
        message("errors")
    with pytest.raises(ValueError, match="allowed"):
        message("errors.title_conflict", "de")
    with pytest.raises(ValueError):
        placeholders("{0}")
    with pytest.raises(ValueError):
        placeholders("{value.name}")
    assert placeholders("{a} {b!r:>5} {{literal}}") == {"a", "b"}
