"""Messages of ``store/hec.py``: the forms of HEC-RAS and HEC-HMS (ADR-045)."""

from obserwator.messages import Text

MESSAGES = {
    "unknown_value": Text(
        "Unknown {option} {value!r}; allowed: {allowed}",
        "Nieznana wartość {option} {value!r}; dozwolone: {allowed}",
    ),
    "variables_list": Text(
        "variables is a list of H and Q, not one text: {value}",
        "variables to lista H i Q, nie jeden tekst: {value}",
    ),
    "unknown_variables": Text(
        "The variables of series hec are H (HEC's stage) and Q (its flow); given: "
        "{given}",
        "Zmienne series hec to H (stage w HEC) i Q (flow); podano: {given}",
    ),
    "one_column": Text(
        "The table of HEC-HMS has one column, Discharge or Stage: give variables Q or "
        "H (form=dss writes both)",
        "Tabela HEC-HMS ma jedną kolumnę, Discharge albo Stage: podaj variables Q albo "
        "H (form=dss zapisuje obie)",
    ),
    "dss_needs_output": Text(
        "form=dss is one ZIP file, not a text: give output, the file to write (REST "
        "answers it as an attachment)",
        "form=dss to jeden plik ZIP, nie tekst: podaj output, plik do zapisania (REST "
        "zwraca go jako załącznik)",
    ),
    "table_in_result": Text(
        "form=table returns its table in the result; output is the ZIP of form=dss",
        "form=table zwraca tabelę w wyniku; output to plik ZIP formy dss",
    ),
    "no_hec_type": Text(
        "The dataset {dataset} has no HEC type: series hec exports the series {datasets}",
        "Zbiór {dataset} nie ma typu HEC: series hec eksportuje szeregi {datasets}",
    ),
    "tz_daily": Text(
        "tz={tz} moves the stamps of an hourly series only: the daily series {dataset} "
        "keeps its source's day, each value stamped at the end of its day",
        "tz={tz} przesuwa znaczniki czasu tylko szeregu godzinowego: szereg dobowy "
        "{dataset} zachowuje dobę źródła, każda wartość z czasem końca swojej doby",
    ),
    "dss_needs_extra": Text(
        "form=dss needs HEC's library hecdss, the extra obserwator[hec] (x86-64 Linux "
        "and Windows only)",
        "form=dss wymaga biblioteki HEC hecdss, dodatku obserwator[hec] (tylko x86-64 "
        "Linux i Windows)",
    ),
    "hint_extra": Text(
        "Install the extra: {install} (x86-64 Linux or Windows); "
        "elsewhere use form=table",
        "Zainstaluj dodatek: {install} (x86-64 Linux albo Windows); "
        "gdzie indziej użyj form=table",
    ),
    "dss_library_missing": Text(
        "HEC's native library of hecdss cannot be loaded ({error}): it exists for "
        "x86-64 Linux and Windows only",
        "Nie można wczytać natywnej biblioteki HEC pakietu hecdss ({error}): istnieje "
        "tylko dla x86-64 Linux i Windows",
    ),
    "dss_not_written": Text(
        "HEC-DSS did not write the record {pathname} (status {status})",
        "HEC-DSS nie zapisał rekordu {pathname} (status {status})",
    ),
    "no_values": Text(
        "The station {station} has no value of {variable} in the series {dataset} "
        "within the range",
        "Stacja {station} nie ma wartości {variable} w szeregu {dataset} w wybranym "
        "zakresie",
    ),
    "gap": Text(
        "A table of HEC-RAS holds no gap: {variable} has no value at {time}; only the "
        "stage may end before the flow",
        "Tabela HEC-RAS nie przyjmuje luki: {variable} nie ma wartości w {time}; tylko "
        "stan wody może skończyć się przed przepływem",
    ),
    "hint_gap": Text(
        "Choose start and end without the gap, or program=hms, which leaves a missing "
        "value blank",
        "Wybierz start i end bez luki albo program=hms, który zostawia brakującą "
        "wartość pustą",
    ),
    "no_gauge_zero": Text(
        "The station {station} has no gauge zero in the station catalog of {provider}: "
        "stage=elevation needs one",
        "Stacja {station} nie ma zera wodowskazu w katalogu stacji {provider}: "
        "stage=elevation go wymaga",
    ),
    "hint_no_gauge_zero": Text(
        "Use stage=gauge (metres above the gauge zero), or build the station catalog "
        "with the station details of hydro.imgw.pl (obserwator stations build)",
        "Użyj stage=gauge (metry nad zerem wodowskazu) albo zbuduj katalog stacji ze "
        "szczegółami stacji z hydro.imgw.pl (obserwator stations build)",
    ),
    "stage_gauge": Text(
        "The stage is in metres above the gauge zero, not an elevation, which HEC's "
        "stage is",
        "Stan wody jest w metrach nad zerem wodowskazu, nie jako rzędna, którą jest "
        "stage w HEC",
    ),
    "stage_elevation": Text(
        "The stage is an elevation: H plus the gauge zero {zero} m (datum {datum}) of "
        "the station page fetched on {date}; Obserwator knows no earlier zero, so a "
        "period before a change of the zero is shifted by it",
        "Stan wody jest rzędną: H plus zero wodowskazu {zero} m (układ {datum}) ze "
        "strony stacji pobranej {date}; Obserwator nie zna wcześniejszego zera, więc "
        "okres przed zmianą zera jest o nią przesunięty",
    ),
    "stage_elevation_catalog": Text(
        "The stage is an elevation: H plus the gauge zero {zero} m (datum {datum}) of "
        "the station catalog; Obserwator knows no earlier zero, so a period before a "
        "change of the zero is shifted by it",
        "Stan wody jest rzędną: H plus zero wodowskazu {zero} m (układ {datum}) z "
        "katalogu stacji; Obserwator nie zna wcześniejszego zera, więc okres przed "
        "zmianą zera jest o nią przesunięty",
    ),
    "level_not_daily_mean": Text(
        "Before {day} IMGW-PIB's daily water level is mostly the reading of 06:00 UTC, "
        "not the mean of the day that the type PER-AVER says; the provider does not "
        "document it. The discharge is not affected by this change",
        "Przed {day} dobowy stan wody IMGW-PIB jest przeważnie odczytem z 6:00 UTC, a nie "
        "średnią doby, jak mówi typ PER-AVER; dostawca tego nie opisuje. Przepływu ta "
        "zmiana nie dotyczy",
    ),
    "unknown": Text("unknown", "nieznany"),
    "unverified": Text(
        "Values of the tiers {tiers}: operational data, unverified",
        "Wartości poziomów {tiers}: dane operacyjne, niezweryfikowane",
    ),
}
