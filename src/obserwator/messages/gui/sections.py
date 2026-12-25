"""The building blocks of the panel's analysis sections: periods, provenance, tables, explanations."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    "sections.failed": Text("The analysis failed.", "Analiza się nie powiodła."),
    "sections.info": Text("Explanation", "Objaśnienie"),
    "sections.info_methods": Text("How it is computed", "Objaśnienie metod"),
    "sections.guide": Text("More in the guide (in Polish)", "Więcej w instrukcji"),
    "sections.computing": Text("Computing…", "Liczę…"),
    "sections.stored": Text("stored result of {when}", "wynik zapisany {when}"),
    "sections.on_request": Text("computed on request", "policzony na żądanie"),
    "sections.series_version": Text("series {version}", "szereg {version}"),
    "sections.years": Text("Years", "Lata"),
    "sections.to_year": Text("to the year", "do roku"),
    "sections.recompute": Text("Recompute", "Przelicz"),
    "sections.min_years": Text(
        "Recommended minimum period: {years} years.",
        "Zalecany minimalny okres: {years} lat.",
    ),
    "sections.outside_record": Text(
        "Outside the station's record, {years}: choose years within it.",
        "Poza zapisem stacji, {years}: wybierz lata z tego okresu.",
    ),
    "sections.short_period.one": Text(
        "The period {from}–{to} has {n} year: the results are less certain.",
        "Okres {from}–{to} ma {n} rok: wyniki są mniej pewne.",
    ),
    "sections.short_period.few": Text(
        "The period {from}–{to} has {n} years: the results are less certain.",
        "Okres {from}–{to} ma {n} lata: wyniki są mniej pewne.",
    ),
    "sections.short_period.many": Text(
        "The period {from}–{to} has {n} years: the results are less certain.",
        "Okres {from}–{to} ma {n} lat: wyniki są mniej pewne.",
    ),
    "sections.short_period.other": Text(
        "The period {from}–{to} has {n} years: the results are less certain.",
        "Okres {from}–{to} ma {n} roku: wyniki są mniej pewne.",
    ),
    "sections.short_record.one": Text(
        "The period {from}–{to} has {n} year (the station's whole record): the results "
        "are less certain.",
        "Okres {from}–{to} ma {n} rok (cały zapis stacji): wyniki są mniej pewne.",
    ),
    "sections.short_record.few": Text(
        "The period {from}–{to} has {n} years (the station's whole record): the results "
        "are less certain.",
        "Okres {from}–{to} ma {n} lata (cały zapis stacji): wyniki są mniej pewne.",
    ),
    "sections.short_record.many": Text(
        "The period {from}–{to} has {n} years (the station's whole record): the results "
        "are less certain.",
        "Okres {from}–{to} ma {n} lat (cały zapis stacji): wyniki są mniej pewne.",
    ),
    "sections.short_record.other": Text(
        "The period {from}–{to} has {n} years (the station's whole record): the results "
        "are less certain.",
        "Okres {from}–{to} ma {n} roku (cały zapis stacji): wyniki są mniej pewne.",
    ),
    "sections.show_all": Text("Show all ({count})", "Pokaż wszystkie ({count})"),
    "sections.table_csv": Text("Download the table", "Pobierz tabelę"),
    "sections.notice.short_reference_period": Text(
        "The period has {years} years, fewer than the recommended {minimum}.",
        "Okres ma {years} lat, mniej niż zalecane {minimum}.",
    ),
    # --- the codes a notice's details hold, by detail and code (common.js) ---------------
    "sections.word.distribution.log_normal": Text("log-normal", "log-normalny"),
    "sections.word.distribution.gev": Text("GEV", "GEV"),
    "sections.word.distribution.pearson3": Text("Pearson III", "Pearson III"),
    "sections.word.distribution.weibull": Text("Weibull", "Weibull"),
    "sections.word.fit_method.l_moments": Text("L-moments", "L-momenty"),
    "sections.word.fit_method.mle": Text(
        "maximum likelihood", "największa wiarygodność"
    ),
    "sections.word.fit_method.moments": Text("moments", "momenty"),
    "sections.word.fit_method.least_squares": Text(
        "least squares", "najmniejsze kwadraty"
    ),
    # --- how a Mann–Kendall p was got (p_value_method) ----------------------------------
    "sections.p_value_method": Text("p method", "metoda p"),
    "sections.p_value_method.exact": Text("exact distribution", "rozkład dokładny"),
    "sections.p_value_method.normal": Text(
        "normal approximation", "przybliżenie normalne"
    ),
    # --- the versions of the formulas (Nogat CMP-2.8) ------------------------------------
    "sections.formulas": Text("formulas: {list}", "wzory: {list}"),
    "sections.formulas_title": Text(
        "The version (formula_version) of each formula that gave the result: a result "
        "of another version of a formula is computed by a changed formula.",
        "Wersja (formula_version) każdego wzoru, który dał wynik: wynik innej wersji "
        "wzoru policzył zmieniony wzór.",
    ),
    # --- the programs' refusals (details.reason of an error document) --------------------
    "sections.refusal.precondition_failed": Text(
        "Not computed: a condition of the method fails: {condition}.",
        "Nie policzono: niespełniony warunek stosowalności metody: {condition}.",
    ),
    "sections.refusal.outside_physical_constraint": Text(
        "Not computed: the data break a physical condition: {condition}.",
        "Nie policzono: dane łamią warunek fizyczny: {condition}.",
    ),
    "sections.refusal.outside_physical_range": Text(
        "Not computed: {name} = {value} lies outside its physical range {range}.",
        "Nie policzono: {name} = {value} leży poza zakresem fizycznym {range}.",
    ),
    "sections.refusal.invalid_type": Text(
        "Not computed: {name} is not a number.",
        "Nie policzono: {name} nie jest liczbą.",
    ),
    "sections.refusal.no_whole_year": Text(
        "Not computed: no hydrological year of the period has enough days with a value "
        "(300) and lies whole within the record.",
        "Nie policzono: żaden rok hydrologiczny okresu nie ma dość dni z wartością "
        "(300) i nie mieści się cały w zapisie.",
    ),
    "sections.refusal.gap_code": Text(
        "Not computed: the series holds {value}, the provider's code of a missing "
        "value ({count} times, first on {first_date}).",
        "Nie policzono: szereg ma wartość {value}, kod braku danych dostawcy ({count} "
        "razy, pierwszy raz {first_date}).",
    ),
    "sections.refusal.fit": Text(
        "{distribution} by {method}: {text}", "{distribution}, metoda {method}: {text}"
    ),
    # --- the conditions of the formulas the analyses meet (details.constraint) -----------
    "sections.constraint.enough_values": Text(
        "too few values for the method", "za mało wartości dla tej metody"
    ),
    "sections.constraint.values_not_all_equal": Text(
        "the values are all equal", "wszystkie wartości są równe"
    ),
    "sections.constraint.positive_values": Text(
        "the log-normal distribution needs values above 0",
        "rozkład log-normalny wymaga wartości większych od 0",
    ),
    "sections.constraint.l_moments_within_distribution": Text(
        "the L-moments of the sample lie outside those the distribution can have",
        "L-momenty próby leżą poza zakresem, jaki ten rozkład może mieć",
    ),
    "sections.constraint.skewness_within_distribution": Text(
        "the skewness of the sample lies outside that the distribution can have",
        "skośność próby leży poza zakresem, jaki ten rozkład może mieć",
    ),
    "sections.constraint.likelihood_has_a_maximum": Text(
        "the likelihood has no maximum the fit can settle on (it grows without bound "
        "at a bound of the distribution)",
        "funkcja wiarygodności nie ma maksimum, na którym dopasowanie może się zatrzymać "
        "(rośnie bez ograniczenia na granicy rozkładu)",
    ),
    "sections.constraint.squares_have_a_minimum": Text(
        "the sum of squares has no minimum the fit can settle on",
        "suma kwadratów nie ma minimum, na którym dopasowanie może się zatrzymać",
    ),
    "sections.constraint.discharges_not_negative": Text(
        "a discharge is below 0", "przepływ jest mniejszy od 0"
    ),
    "sections.constraint.year_covered": Text(
        "the days with a value leave too long a gap in the year for the harmonics",
        "dni z wartością zostawiają w roku zbyt długą lukę dla harmonik",
    ),
    "sections.constraint.has_values": Text(
        "no day has a value", "żaden dzień nie ma wartości"
    ),
    "sections.constraint.recession_segment": Text(
        "no run of falling discharges is long enough",
        "żaden ciąg malejących przepływów nie jest dość długi",
    ),
    "sections.constraint.positive_flow_volume": Text(
        "the period has no flow", "w okresie nie ma przepływu"
    ),
    "sections.constraint.every_month_has_a_value": Text(
        "a calendar month has no value", "któryś miesiąc kalendarzowy nie ma wartości"
    ),
    "sections.constraint.positive_mean": Text(
        "no day has a positive discharge", "żaden dzień nie ma dodatniego przepływu"
    ),
    "sections.constraint.positive_volume": Text(
        "no month has a positive mean", "żaden miesiąc nie ma dodatniej średniej"
    ),
    "sections.constraint.enough_pairs": Text(
        "fewer than 3 stage–discharge pairs", "mniej niż 3 pary stan–przepływ"
    ),
    "sections.constraint.levels_not_all_equal": Text(
        "the water levels are all equal", "wszystkie stany wody są równe"
    ),
    "sections.constraint.discharges_not_all_equal": Text(
        "the discharges are all equal", "wszystkie przepływy są równe"
    ),
    "sections.constraint.least_squares_minimum": Text(
        "the pairs do not follow one curve: their discharge rises like an exponential "
        "of the stage, as with two ratings in the years (a moved gauge zero, a changed "
        "channel), so least squares have no minimum; choose the years of one rating",
        "pary nie układają się w jedną krzywą: przepływ rośnie jak funkcja wykładnicza "
        "stanu, jak przy dwóch krzywych w wybranych latach (przesunięte zero "
        "wodowskazu, zmienione koryto), więc suma kwadratów nie ma minimum; wybierz "
        "lata jednej krzywej",
    ),
    "sections.constraint.enough_gaugings": Text(
        "WMO-No. 1044 recommends at least 12 to 15 gaugings for a rating curve",
        "WMO-No. 1044 zaleca do krzywej natężenia przepływu co najmniej 12–15 pomiarów",
    ),
    "sections.constraint.a_wet_day": Text(
        "no day has precipitation of a wet day", "żaden dzień nie ma opadu dnia mokrego"
    ),
    "sections.constraint.a_positive_total": Text(
        "the precipitation total of the twelve months is 0",
        "suma opadu dwunastu miesięcy wynosi 0",
    ),
    "sections.constraint.three_positive_sums": Text(
        "fewer than three sums are positive", "mniej niż trzy sumy są dodatnie"
    ),
    "sections.constraint.positive_sums_differ": Text(
        "the positive sums are all equal", "wszystkie dodatnie sumy są równe"
    ),
    "sections.constraint.a_positive_temperature_sum": Text(
        "the sum of temperatures is not above 0", "suma temperatur nie jest dodatnia"
    ),
    "sections.constraint.the_same_days": Text(
        "Tmax and Tmin do not hold the same days",
        "Tmax i Tmin nie mają tych samych dni",
    ),
    "sections.constraint.two_times": Text(
        "the values are of one year only", "wartości są tylko z jednego roku"
    ),
    # --- notices of a value outside a range of a formula ----------------------------------
    "sections.notice.outside_applicability.range": Text(
        "{method}: {parameter} = {value} lies outside the applicability range of the "
        "method, {minimum} to {maximum}: the result may be unreliable.",
        "{method}: {parameter} = {value} poza zakresem stosowalności metody, od "
        "{minimum} do {maximum}: wynik może być niepewny.",
    ),
    "sections.notice.outside_applicability.below": Text(
        "{method}: {parameter} = {value} lies below the applicability range of the "
        "method, from {minimum}: the result may be unreliable.",
        "{method}: {parameter} = {value} poniżej zakresu stosowalności metody, od "
        "{minimum}: wynik może być niepewny.",
    ),
    "sections.notice.outside_applicability.above": Text(
        "{method}: {parameter} = {value} lies above the applicability range of the "
        "method, up to {maximum}: the result may be unreliable.",
        "{method}: {parameter} = {value} powyżej zakresu stosowalności metody, do "
        "{maximum}: wynik może być niepewny.",
    ),
    "sections.notice.outside_applicability.condition": Text(
        "{method}: {parameter} = {value} breaks a condition of the method's "
        "applicability ({condition}): the result may be unreliable.",
        "{method}: {parameter} = {value} nie spełnia warunku stosowalności metody "
        "({condition}): wynik może być niepewny.",
    ),
    "sections.notice.outside_unverified_range.range": Text(
        "{method}: {parameter} = {value} lies outside the typical range {minimum} to "
        "{maximum}, which no published source gives yet: the result may be unreliable.",
        "{method}: {parameter} = {value} poza typowym zakresem od {minimum} do "
        "{maximum}, którego nie podaje jeszcze żadne opublikowane źródło: wynik może "
        "być niepewny.",
    ),
    "sections.notice.outside_unverified_range.below": Text(
        "{method}: {parameter} = {value} lies below the typical range, from {minimum}, "
        "which no published source gives yet: the result may be unreliable.",
        "{method}: {parameter} = {value} poniżej typowego zakresu, od {minimum}, "
        "którego nie podaje jeszcze żadne opublikowane źródło: wynik może być niepewny.",
    ),
    "sections.notice.outside_unverified_range.above": Text(
        "{method}: {parameter} = {value} lies above the typical range, up to "
        "{maximum}, which no published source gives yet: the result may be unreliable.",
        "{method}: {parameter} = {value} powyżej typowego zakresu, do {maximum}, "
        "którego nie podaje jeszcze żadne opublikowane źródło: wynik może być niepewny.",
    ),
    "sections.notice.outside_unverified_range.condition": Text(
        "{method}: {parameter} = {value} breaks a condition ({condition}) that no "
        "published source gives yet: the result may be unreliable.",
        "{method}: {parameter} = {value} nie spełnia warunku ({condition}), którego nie "
        "podaje jeszcze żadne opublikowane źródło: wynik może być niepewny.",
    ),
    "sections.notice.unreferenced_formula": Text(
        "The formula {formula} (version {formula_version}) has no reference case of a "
        "source and no independent check: its result is not verified against a "
        "source.",
        "Wzór {formula} (wersja {formula_version}) nie ma przypadku wzorcowego ze "
        "źródła ani niezależnego sprawdzenia: jego wyniku nie zweryfikowano względem "
        "źródła.",
    ),
    # --- intervals beside the point estimates (Nogat ECO-091,
    # ADR-038): the level shown, the band, the brackets of the tables and figures --------
    "sections.interval.level": Text("Confidence level", "Poziom ufności"),
    "sections.interval.band": Text(
        "confidence interval {level}", "przedział ufności {level}"
    ),
    "sections.interval.caption": Text(
        "[lower–upper]: confidence interval {level}",
        "[dolna–górna]: przedział ufności {level}",
    ),
    "sections.interval.figure": Text("CI {level}: {range}", "PU {level}: {range}"),
    # the quantiles' 68 %: the upper end of the two-sided interval is the one-sided 84 %
    # bound of the regulation and KZGW (c = 2β − 1; ADR-038 erratum of 2026-11-30)
    "sections.interval.level_upper": Text(
        "{level} (upper bound {upper})", "{level} (górna granica {upper})"
    ),
    "sections.interval.caption_upper": Text(
        "[lower–upper]: confidence interval {level} (one-sided upper bound {upper})",
        "[dolna–górna]: przedział ufności {level} (górna granica jednostronna {upper})",
    ),
    "sections.interval.figure_upper": Text(
        "CI {level}: {range} (one-sided upper bound {upper})",
        "PU {level}: {range} (górna granica jednostronna {upper})",
    ),
    "sections.interval.info_flood": Text(
        "Confidence interval {level} of a quantile: an interval found by a method that, "
        "over many repetitions of observations of the same length, would cover the true "
        "quantile in about {level} of the cases. Computed by a parametric bootstrap "
        "(L-moments) or by the delta method (maximum likelihood, also NQ_T); the method "
        "of moments and least squares give none. The upper bound at 68 % is the "
        "one-sided 84 % bound, as in KZGW (c = 2β − 1); for L-moments it is the "
        "bootstrap's 84th percentile, not KZGW 2017's delta method for maximum "
        "likelihood, so not KZGW's number. For T longer than the record the interval "
        "widens quickly.\n\n"
        "Sources: Efron and Tibshirani 1993; Coles 2001; KZGW 2017",
        "Przedział ufności {level} kwantyla: przedział wyznaczony metodą, która przy "
        "wielokrotnym powtórzeniu obserwacji tej samej długości obejmowałaby prawdziwy "
        "kwantyl w około {level} przypadków. Liczony bootstrapem parametrycznym "
        "(L-momenty) albo metodą delta (największa wiarygodność, także NQ_T); metody "
        "momentów i najmniejszych kwadratów go nie dają. Górna granica przy 68 % to "
        "jednostronna granica 84 %, jak w KZGW (c = 2β − 1); przy L-momentach to 84. "
        "percentyl bootstrapu, a nie metoda delta KZGW 2017 dla największej "
        "wiarygodności, więc nie wartość KZGW. Dla T dłuższego niż ciąg obserwacji "
        "przedział szybko się rozszerza.\n\n"
        "Źródła: Efron i Tibshirani 1993; Coles 2001; KZGW 2017",
    ),
    "sections.interval.info_precipitation": Text(
        "Confidence interval {level} of a precipitation quantile: an interval found by a "
        "method that, over many repetitions of observations of the same length, would "
        "cover the true quantile in about {level} of the cases. Computed by a parametric "
        "bootstrap (L-moments) or by the delta method (maximum likelihood); the method "
        "of moments and least squares give none. The upper bound at 68 % is the "
        "one-sided 84 % bound, as in KZGW (c = 2β − 1); for L-moments it is the "
        "bootstrap's 84th percentile, not KZGW 2017's delta method for maximum "
        "likelihood, so not KZGW's number. For T longer than the record of maxima the "
        "interval widens quickly.\n\n"
        "Sources: Efron and Tibshirani 1993; Coles 2001; KZGW 2017",
        "Przedział ufności {level} kwantyla opadu: przedział wyznaczony metodą, która "
        "przy wielokrotnym powtórzeniu obserwacji tej samej długości obejmowałaby "
        "prawdziwy kwantyl w około {level} przypadków. Liczony bootstrapem "
        "parametrycznym (L-momenty) albo metodą delta (największa wiarygodność); metody "
        "momentów i najmniejszych kwadratów go nie dają. Górna granica przy 68 % to "
        "jednostronna granica 84 %, jak w KZGW (c = 2β − 1); przy L-momentach to 84. "
        "percentyl bootstrapu, a nie metoda delta KZGW 2017 dla największej "
        "wiarygodności, więc nie wartość KZGW. Dla T dłuższego niż ciąg maksimów "
        "przedział szybko się rozszerza.\n\n"
        "Źródła: Efron i Tibshirani 1993; Coles 2001; KZGW 2017",
    ),
    "sections.interval.info_duration": Text(
        "Median annual curve: for each p the median of the values of the duration "
        "curves of the single complete hydrological years, the curve of a typical year, "
        "beside the period-of-record curve. Its confidence interval {level}: the "
        "narrowest symmetric pair of order statistics of these values that covers the "
        "median with a probability of at least {level}, the years taken as independent; "
        "it needs at least 6 complete years at 95 % and 3 at 68 %.\n\n"
        "Sources: Vogel and Fennessey 1994; Helsel and Hirsch 2002",
        "Mediana roczna: dla każdego p mediana wartości krzywych czasu trwania "
        "poszczególnych pełnych lat hydrologicznych, czyli krzywa typowego roku, obok "
        "krzywej z całego okresu. Jej przedział ufności {level}: najwęższa symetryczna "
        "para statystyk pozycyjnych tych wartości, która obejmuje medianę z "
        "prawdopodobieństwem co najmniej {level}, przy latach traktowanych jako "
        "niezależne; wymaga co najmniej 6 pełnych lat przy 95 % i 3 przy 68 %.\n\n"
        "Źródła: Vogel i Fennessey 1994; Helsel i Hirsch 2002",
    ),
    # --- an interval, or bounds of it, not computed: the notice
    # interval_not_computed by its details.reason; the general
    # sentence for a reason not worded here --------------------------------------------
    "sections.notice.interval_not_computed": Text(
        "The confidence interval at the confidence level {levels} is not computed.",
        "Przedziału ufności przy poziomie ufności {levels} nie wyznaczono.",
    ),
    "sections.notice.interval_not_computed.fit_method": Text(
        "No confidence interval is computed for the method of moments and least "
        "squares.",
        "Dla metody momentów i najmniejszych kwadratów przedział ufności nie jest "
        "wyznaczany.",
    ),
    "sections.notice.interval_not_computed.bootstrap_failures": Text(
        "{fit}: the confidence interval at the confidence level {levels} is not "
        "computed: too few samples of the parametric bootstrap could be fitted again.",
        "{fit}: przedziału ufności przy poziomie ufności {levels} nie wyznaczono, bo "
        "zbyt mało prób bootstrapu parametrycznego dało się ponownie dopasować.",
    ),
    "sections.notice.interval_not_computed.nonregular_fit": Text(
        "{fit}: the confidence interval at the confidence level {levels} is not "
        "computed: the likelihood is not regular at the estimate, so the delta method "
        "gives none.",
        "{fit}: przedziału ufności przy poziomie ufności {levels} nie wyznaczono, bo "
        "funkcja wiarygodności nie jest regularna w oszacowaniu, więc metoda delta go "
        "nie daje.",
    ),
    "sections.notice.interval_not_computed.too_few_complete_years": Text(
        "Median annual curve: its confidence interval at the confidence level {level} "
        "needs at least {required} complete hydrological years and the record has "
        "{complete}; it is not computed.",
        "Mediana roczna: przedział ufności przy poziomie ufności {level} wymaga co "
        "najmniej {required} pełnych lat hydrologicznych, a jest ich {complete}; nie "
        "wyznaczono go.",
    ),
    "sections.notice.interval_not_computed.below_physical_range": Text(
        "{fit}: the bounds of the confidence interval at the confidence level {levels} "
        "that lie below zero, at T = {periods} years, are left out: a discharge or a "
        "precipitation is never negative.",
        "{fit}: granice przedziału ufności przy poziomie ufności {levels}, które leżą "
        "poniżej zera, dla T = {periods} lat, pominięto, bo przepływ ani opad nie bywa "
        "ujemny.",
    ),
}
