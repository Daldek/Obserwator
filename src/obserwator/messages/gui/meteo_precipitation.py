"""Meteorological sections: „Opady”, „Susze i okresy bezopadowe”.

Also the titles of every meteorological section (the registry ``meteo/index.js``), the
words both halves of the meteorological sections share (``meteo.common.*``) and the
notices of Meteorolog's ``climate precipitation`` and ``climate spi`` and Statystyk's
``series frequency`` (``sections.notice.<code>``, their placeholders the notices' details).
"""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    # --- the registry's titles -----------------------------------------------------------
    "meteo.title.precipitation": Text("Precipitation", "Opady"),
    "meteo.title.drought": Text("Droughts and dry spells", "Susze i okresy bezopadowe"),
    "meteo.title.temperature": Text("Temperature", "Temperatura"),
    "meteo.title.snow": Text("Snow", "Śnieg"),
    "meteo.title.trends": Text("Trends", "Trendy"),
    # --- words of both halves ----------------------------------------------------------
    "meteo.common.year": Text("Year", "Rok"),
    "meteo.common.years": Text("Years", "Lata"),
    "meteo.common.month": Text("Month", "Miesiąc"),
    "meteo.common.year_axis": Text("year", "rok"),
    "meteo.common.hydro_year_axis": Text("hydrological year", "rok hydrologiczny"),
    "meteo.common.month_axis": Text("month", "miesiąc"),
    "meteo.common.year_readout": Text("year {year}", "rok {year}"),
    "meteo.common.year_type_label": Text("Kind of year", "Rodzaj roku"),
    "meteo.common.year_type.calendar": Text("calendar", "kalendarzowy"),
    "meteo.common.year_type.hydrological": Text(
        "hydrological XI–X", "hydrologiczny XI–X"
    ),
    "meteo.common.reference": Text("Reference period", "Okres odniesienia"),
    "meteo.common.normal": Text("Normal {from}–{to}", "Normalna {from}–{to}"),
    "meteo.common.chart": Text("Chart", "Wykres"),
    "meteo.common.threshold": Text("Threshold", "Próg"),
    "meteo.common.days_unit": Text("days", "dni"),
    "meteo.common.mean_value": Text("mean {value}", "średnio {value}"),
    "meteo.common.complete_years.one": Text("{n} complete year", "{n} rok pełny"),
    "meteo.common.complete_years.few": Text("{n} complete years", "{n} lata pełne"),
    "meteo.common.complete_years.many": Text("{n} complete years", "{n} lat pełnych"),
    "meteo.common.complete_years.other": Text("{n} complete years", "{n} roku pełnego"),
    # --- distributions and their fits -------------------------------------------------
    "meteo.dist.all": Text("all four", "wszystkie cztery"),
    "meteo.dist.log_normal": Text("log-normal", "log-normalny"),
    "meteo.fit.l_moments": Text("L-moments", "L-momenty"),
    "meteo.fit.mle": Text("maximum likelihood", "największa wiarygodność"),
    "meteo.fit.moments": Text("moments", "momenty"),
    "meteo.fit.least_squares": Text("least squares", "najmniejsze kwadraty"),
    "meteo.fit.param.shape": Text("shape", "kształt"),
    "meteo.fit.param.loc": Text("location", "położenie"),
    "meteo.fit.param.scale": Text("scale", "skala"),
    "meteo.fit.param.skew": Text("skewness", "skośność"),
    # --- „Opady”: sums and normals --------------------------------------------------------
    "meteo.precipitation.sums.title": Text(
        "Precipitation totals and the normal", "Sumy opadów i normalna"
    ),
    "meteo.precipitation.sums.info": Text(
        "Precipitation totals of a month, a half-year (XI–IV, V–X), a season and a "
        "year, from the station's daily totals. The normal is the mean of such totals "
        "over the years of the reference period, by default the station's whole "
        "record; at least 30 years are recommended.\n\n"
        "Pr = 100 · P / N\n"
        "Cv = σ / P̄\n"
        "where: Pr – relative precipitation [%], P – precipitation total [mm], N – its "
        "normal [mm], P̄, σ – mean and standard deviation of the annual totals of the "
        "years analysed [mm], Cv – coefficient of variation [–]\n\n"
        "A relative precipitation of 100 % is a total equal to the normal; less means "
        "a drier period, more a wetter one than usual. The larger Cv, the more the "
        "annual totals differ from year to year.\n\n"
        "Sources: WMO-No. 1203, 2017",
        "Suma opadów miesiąca, półrocza (XI–IV, V–X), pory roku i roku, liczona z "
        "dobowych sum stacji. Normalna to średnia takich sum z lat okresu odniesienia, "
        "domyślnie całego zapisu stacji; zalecane jest co najmniej 30 lat.\n\n"
        "Pw = 100 · P / N\n"
        "Cv = σ / P̄\n"
        "gdzie: Pw – opad względny [%], P – suma opadów [mm], N – jej normalna [mm], "
        "P̄, σ – średnia i odchylenie standardowe sum rocznych lat analizy [mm], Cv – "
        "współczynnik zmienności [–]\n\n"
        "Opad względny 100 % to suma równa normalnej; mniejszy oznacza okres suchszy, "
        "a większy wilgotniejszy od przeciętnego. Im większy Cv, tym bardziej sumy "
        "roczne różnią się między latami.\n\n"
        "Źródła: WMO-No. 1203, 2017",
    ),
    "meteo.precipitation.sums.mean": Text("Mean annual total", "Średnia suma roczna"),
    "meteo.precipitation.sums.normal_years.one": Text(
        "{n} year with an annual total", "{n} rok z sumą roczną"
    ),
    "meteo.precipitation.sums.normal_years.few": Text(
        "{n} years with an annual total", "{n} lata z sumą roczną"
    ),
    "meteo.precipitation.sums.normal_years.many": Text(
        "{n} years with an annual total", "{n} lat z sumą roczną"
    ),
    "meteo.precipitation.sums.normal_years.other": Text(
        "{n} years with an annual total", "{n} roku z sumą roczną"
    ),
    "meteo.precipitation.sums.year": Text("Year {year}", "Rok {year}"),
    "meteo.precipitation.sums.pct_of_normal": Text(
        "{pct} % of the normal", "{pct} % normalnej"
    ),
    "meteo.precipitation.sums.extremes": Text(
        "Driest · wettest", "Najsuchszy · najmokrzejszy"
    ),
    "meteo.precipitation.sums.cv": Text(
        "Coefficient of variation", "Współczynnik zmienności"
    ),
    "meteo.precipitation.sums.view_label": Text("Chart of the totals", "Wykres sum"),
    "meteo.precipitation.sums.view.mm": Text("total [mm]", "suma [mm]"),
    "meteo.precipitation.sums.view.pct": Text("% of the normal", "% normalnej"),
    "meteo.precipitation.sums.axis_mm": Text("annual total [mm]", "suma roczna [mm]"),
    "meteo.precipitation.sums.series_mm": Text("annual total", "suma roczna"),
    "meteo.precipitation.sums.normal_mark": Text(
        "normal {value} mm", "normalna {value} mm"
    ),
    "meteo.precipitation.sums.chart_mm": Text(
        "Annual precipitation totals", "Sumy roczne opadu"
    ),
    "meteo.precipitation.sums.axis_pct": Text(
        "relative precipitation − 100 [%]", "opad względny − 100 [%]"
    ),
    "meteo.precipitation.sums.series_pct": Text(
        "departure from the normal", "odchylenie od normalnej"
    ),
    "meteo.precipitation.sums.chart_pct": Text(
        "Annual precipitation in % of the normal", "Opad roczny w % normalnej"
    ),
    "meteo.precipitation.sums.months": Text("Months [mm]", "Miesiące [mm]"),
    "meteo.precipitation.sums.mean_col": Text("Mean", "Średnia"),
    "meteo.precipitation.sums.min_col": Text("Min (year)", "Min. (rok)"),
    "meteo.precipitation.sums.max_col": Text("Max (year)", "Maks. (rok)"),
    "meteo.precipitation.sums.share_col": Text("Share %", "Udział %"),
    "meteo.precipitation.sums.normals": Text(
        "Normals of the half-years and seasons [mm]",
        "Normalne półroczy i pór roku [mm]",
    ),
    "meteo.precipitation.sums.total_col": Text("Total [mm]", "Suma [mm]"),
    "meteo.precipitation.sums.pct_col": Text("% of the normal", "% normalnej"),
    "meteo.precipitation.sums.all_years": Text(
        "Months and seasons of every year", "Miesiące i pory roku wszystkich lat"
    ),
    "meteo.precipitation.sums.table_label": Text("Table of the years", "Tabela lat"),
    "meteo.precipitation.sums.table.mm": Text("months [mm]", "miesiące [mm]"),
    "meteo.precipitation.sums.table.pct": Text(
        "months [% of the normal]", "miesiące [% normalnej]"
    ),
    "meteo.precipitation.sums.table.seasons": Text("seasons [mm]", "pory roku [mm]"),
    # --- „Opady”: the regime ----------------------------------------------------------------
    "meteo.precipitation.regime.title": Text(
        "Regime and seasonality of precipitation", "Reżim i sezonowość opadów"
    ),
    "meteo.precipitation.regime.info": Text(
        "The regime is the share of each month's normal in the sum of the twelve "
        "normals. The indices PCI and SI tell how unevenly precipitation spreads over "
        "the months of the year.\n\n"
        "PCI = 100 · Σpₙ² / (Σpₙ)²\n"
        "SI = Σ|pₙ − R/12| / R\n"
        "kₙ = 12 · pₙ / R\n"
        "where: pₙ – normal of the month n = 1–12 (for a year, its monthly total) "
        "[mm], R – annual total, Σpₙ [mm], kₙ – coefficient of the month [–]\n\n"
        "A bar above the line 1/12 (kₙ > 1) is a month wetter than the average month. "
        "PCI up to 10 and SI up to 0.20 mean an even spread, PCI above 20 a strongly "
        "irregular one, SI above 1.20 almost all precipitation in one or two "
        "months.\n\n"
        "Sources: Oliver 1980 (PCI); Walsh and Lawler 1981 (SI)",
        "Reżim to udział normalnej każdego miesiąca w sumie dwunastu normalnych. "
        "Wskaźniki PCI i SI mówią, jak nierównomiernie opad rozkłada się na miesiące "
        "roku.\n\n"
        "PCI = 100 · Σpₙ² / (Σpₙ)²\n"
        "SI = Σ|pₙ − R/12| / R\n"
        "kₙ = 12 · pₙ / R\n"
        "gdzie: pₙ – normalna miesiąca n = 1–12 (dla roku jego suma miesięczna) [mm], "
        "R – suma roczna, Σpₙ [mm], kₙ – współczynnik miesiąca [–]\n\n"
        "Słupek ponad linią 1/12 (kₙ > 1) to miesiąc wilgotniejszy od przeciętnego. "
        "PCI do 10 i SI do 0,20 oznaczają opad równomierny, PCI powyżej 20 silnie "
        "nieregularny, a SI powyżej 1,20 prawie cały w jednym lub dwóch "
        "miesiącach.\n\n"
        "Źródła: Oliver 1980 (PCI); Walsh i Lawler 1981 (SI)",
    ),
    "meteo.precipitation.regime.axis_x": Text("month", "miesiąc"),
    "meteo.precipitation.regime.axis_y": Text(
        "share of the annual total [%]", "udział w sumie rocznej [%]"
    ),
    "meteo.precipitation.regime.series": Text("share", "udział"),
    "meteo.precipitation.regime.chart": Text("Precipitation regime", "Reżim opadów"),
    "meteo.precipitation.regime.pci": Text("PCI of the normals", "PCI normalnych"),
    "meteo.precipitation.regime.pci_years": Text(
        "PCI of the years, mean", "PCI lat, średnio"
    ),
    "meteo.precipitation.regime.si": Text("SI of the normals", "SI normalnych"),
    "meteo.precipitation.regime.si_years": Text(
        "SI of the years, mean", "SI lat, średnio"
    ),
    "meteo.precipitation.regime.coefficient": Text("coefficient", "współczynnik"),
    "meteo.precipitation.regime.no_normal": Text(
        "A monthly normal of {from}–{to} has values in fewer than 80 % of the years: "
        "choose another reference period.",
        "Normalna któregoś miesiąca lat {from}–{to} ma wartości w mniej niż 80 % lat: "
        "wybierz inny okres odniesienia.",
    ),
    "meteo.precipitation.regime.years": Text(
        "PCI and SI of each year", "PCI i SI każdego roku"
    ),
    "meteo.precipitation.regime.class_col": Text("class", "klasa"),
    "meteo.precipitation.pci.uniform": Text("uniform", "równomierny"),
    "meteo.precipitation.pci.moderate": Text(
        "moderately concentrated", "umiarkowanie skoncentrowany"
    ),
    "meteo.precipitation.pci.irregular": Text("irregular", "nieregularny"),
    "meteo.precipitation.pci.strongly_irregular": Text(
        "strongly irregular", "silnie nieregularny"
    ),
    "meteo.precipitation.si.very_equable": Text("very equable", "bardzo równomierny"),
    "meteo.precipitation.si.equable_wetter_season": Text(
        "equable with a wetter season", "równomierny z porą wilgotniejszą"
    ),
    "meteo.precipitation.si.rather_seasonal": Text(
        "rather seasonal with a short drier season",
        "raczej sezonowy z krótką porą suchszą",
    ),
    "meteo.precipitation.si.seasonal": Text("seasonal", "sezonowy"),
    "meteo.precipitation.si.markedly_seasonal": Text(
        "markedly seasonal with a long drier season",
        "wyraźnie sezonowy z długą porą suchszą",
    ),
    "meteo.precipitation.si.most_in_three_months": Text(
        "most precipitation in three months or less",
        "większość opadu w trzech miesiącach lub krócej",
    ),
    "meteo.precipitation.si.extreme": Text(
        "extreme, almost all in one or two months",
        "skrajny, prawie cały opad w jednym lub dwóch miesiącach",
    ),
    # --- „Opady”: days with precipitation and the intensity -------------------------------
    "meteo.precipitation.days.title": Text(
        "Days with precipitation and its intensity", "Dni z opadem i natężenie"
    ),
    "meteo.precipitation.days.info": Text(
        "The number of days with daily precipitation of at least 0.1, 1, 10 and 20 mm, "
        "on average in a year and in a month (the counts of days of at least 10 and 20 "
        "mm are the indices R10mm and R20mm). The intensity of a wet day, SDII, is the "
        "mean precipitation of a day with at least 1 mm or, if chosen, 0.1 mm.\n\n"
        "SDII = ΣP / W\n"
        "where: SDII – intensity of a wet day [mm/d], P – precipitation of a wet day "
        "[mm], W – number of wet days [–]\n\n"
        "The larger SDII, the more precipitation an average wet day brings. The count "
        "of a month with a few missing days is scaled to all its days.\n\n"
        "Sources: ETCCDI (Zhang et al. 2011); WMO-No. 1203, 2017",
        "Liczba dni z opadem dobowym co najmniej 0,1, 1, 10 i 20 mm, średnio w roku i "
        "w miesiącu (liczby dni z co najmniej 10 i 20 mm to wskaźniki R10mm i R20mm). "
        "Natężenie dnia mokrego SDII to średni opad dnia z opadem co najmniej 1 mm "
        "albo, do wyboru, 0,1 mm.\n\n"
        "SDII = ΣP / W\n"
        "gdzie: SDII – natężenie dnia mokrego [mm/d], P – opad dnia mokrego [mm], W – "
        "liczba dni mokrych [–]\n\n"
        "Im większe SDII, tym więcej opadu przynosi przeciętny dzień mokry. Liczba dni "
        "miesiąca z nielicznymi brakami pomiaru jest przeliczona na wszystkie jego "
        "dni.\n\n"
        "Źródła: ETCCDI (Zhang i in. 2011); WMO-No. 1203, 2017",
    ),
    "meteo.precipitation.days.figure": Text(
        "Days ≥ {threshold} mm", "Dni ≥ {threshold} mm"
    ),
    "meteo.precipitation.days.per_year": Text("mean in a year", "średnio w roku"),
    "meteo.precipitation.days.sdii": Text(
        "Intensity of a wet day (≥ {threshold} mm)",
        "Natężenie dnia mokrego (≥ {threshold} mm)",
    ),
    "meteo.precipitation.days.wet_day": Text("Wet day", "Dzień mokry"),
    "meteo.precipitation.days.threshold_label": Text(
        "Threshold of daily precipitation", "Próg opadu dobowego"
    ),
    "meteo.precipitation.days.axis": Text(
        "days with precipitation ≥ {threshold} mm", "dni z opadem ≥ {threshold} mm"
    ),
    "meteo.precipitation.days.series": Text(
        "days ≥ {threshold} mm", "dni ≥ {threshold} mm"
    ),
    "meteo.precipitation.days.chart": Text(
        "Days with precipitation in the years", "Dni z opadem w latach"
    ),
    "meteo.precipitation.days.months": Text("Mean in a month", "Średnio w miesiącu"),
    # --- „Opady”: heavy precipitation -----------------------------------------------------
    "meteo.precipitation.heavy.title": Text(
        "Heavy precipitation (R95p, R99p)", "Opady duże (R95p, R99p)"
    ),
    "meteo.precipitation.heavy.info": Text(
        "R95p and R99p are the precipitation of the days of a year with precipitation "
        "above a threshold: the 95th or the 99th percentile of the precipitation of "
        "the wet days (at least 1 mm) of the reference period. R95pTOT and R99pTOT are "
        "the share of that sum in the precipitation of the year's wet days.\n\n"
        "R95pTOT = 100 · R95p / P\n"
        "where: R95p – precipitation of the year's days above the threshold P95 [mm], "
        "P – precipitation of all the year's wet days [mm], R95pTOT – share [%]; R99p "
        "and R99pTOT likewise with the threshold P99\n\n"
        "About one wet day in twenty of the reference period exceeds P95, one in a "
        "hundred P99. The larger R95pTOT, the more of the year's wet-day precipitation "
        "fell on the days above the threshold.\n\n"
        "Sources: ETCCDI (Zhang et al. 2011; Klein Tank et al. 2009); Hyndman and Fan "
        "1996; WMO-No. 1203, 2017",
        "R95p i R99p to suma opadu dni roku z opadem powyżej progu: 95. albo 99. "
        "percentyla opadu dni mokrych (co najmniej 1 mm) okresu odniesienia. R95pTOT i "
        "R99pTOT to udział tej sumy w opadzie dni mokrych roku.\n\n"
        "R95pTOT = 100 · R95p / P\n"
        "gdzie: R95p – opad dni roku powyżej progu P95 [mm], P – opad wszystkich dni "
        "mokrych roku [mm], R95pTOT – udział [%]; R99p i R99pTOT tak samo z progiem "
        "P99\n\n"
        "Próg P95 przekracza około co dwudziesty dzień mokry okresu odniesienia, a P99 "
        "co setny. Im większy R95pTOT, tym większą część opadu dni mokrych roku "
        "przyniosły dni powyżej progu.\n\n"
        "Źródła: ETCCDI (Zhang i in. 2011; Klein Tank i in. 2009); Hyndman i Fan 1996; "
        "WMO-No. 1203, 2017",
    ),
    "meteo.precipitation.heavy.threshold": Text("Threshold P{p}", "Próg P{p}"),
    "meteo.precipitation.heavy.threshold_note": Text(
        "{from}–{to}, days ≥ {wet} mm: {n}", "{from}–{to}, dni ≥ {wet} mm: {n}"
    ),
    "meteo.precipitation.heavy.share_mean": Text("{index}, mean", "{index} średnio"),
    "meteo.precipitation.heavy.axis": Text(
        "share in the total of the days ≥ {wet} mm [%]",
        "udział w sumie dni ≥ {wet} mm [%]",
    ),
    "meteo.precipitation.heavy.chart": Text(
        "Share of heavy precipitation", "Udział opadów dużych"
    ),
    "meteo.precipitation.heavy.total_col": Text(
        "Total of the days ≥ {wet} mm", "Suma dni ≥ {wet} mm"
    ),
    "meteo.precipitation.heavy.sum_col": Text(
        "{index} [mm] (days)", "{index} [mm] (dni)"
    ),
    # --- „Opady”: maxima of 1 to 10 days --------------------------------------------------
    "meteo.precipitation.maxima.title": Text(
        "Maximum precipitation of 1–10 days", "Opady maksymalne 1–10 dni"
    ),
    "meteo.precipitation.maxima.info": Text(
        "The annual maximum is the largest precipitation total of n consecutive days "
        "of the year (n = 1, 2, 3, 5, 10; for 1 and 5 days the indices Rx1day and "
        "Rx5day). An n-day total belongs to the year of its last day.\n\n"
        "A year with a day without a measurement is left out; the note under the table "
        "names such years. In the table of the months, “Annual maxima” gives in how "
        "many complete years the largest daily total fell in the month.\n\n"
        "Sources: ETCCDI (Zhang et al. 2011); WMO-No. 1203, 2017",
        "Maksimum roczne to największa suma opadu z n kolejnych dni roku (n = 1, 2, 3, "
        "5, 10; dla 1 i 5 dni to wskaźniki Rx1day i Rx5day). Suma n-dniowa należy do "
        "roku swojego ostatniego dnia.\n\n"
        "Rok z dniem bez pomiaru jest pominięty; takie lata wymienia notka pod tabelą. "
        "W tabeli miesięcy „Maks. roczne” podaje, w ilu latach pełnych największa suma "
        "dobowa przypadła na dany miesiąc.\n\n"
        "Źródła: ETCCDI (Zhang i in. 2011); WMO-No. 1203, 2017",
    ),
    "meteo.precipitation.days_n.one": Text("{n} day", "{n} doba"),
    "meteo.precipitation.days_n.few": Text("{n} days", "{n} doby"),
    "meteo.precipitation.days_n.many": Text("{n} days", "{n} dób"),
    "meteo.precipitation.days_n.other": Text("{n} days", "{n} doby"),
    "meteo.precipitation.maxima.duration": Text("Duration", "Czas trwania"),
    "meteo.precipitation.maxima.duration_label": Text(
        "Number of days of the sums", "Liczba dni sumy"
    ),
    "meteo.precipitation.maxima.mean": Text("Mean maximum", "Średnie maksimum"),
    "meteo.precipitation.maxima.median": Text("median {value}", "mediana {value}"),
    "meteo.precipitation.maxima.largest": Text("Largest", "Największe"),
    "meteo.precipitation.maxima.smallest": Text("Smallest", "Najmniejsze"),
    "meteo.precipitation.maxima.complete": Text("Complete years", "Lata pełne"),
    "meteo.precipitation.maxima.left_out": Text(
        "incomplete left out: {n}", "pominięte niepełne: {n}"
    ),
    "meteo.precipitation.maxima.axis": Text(
        "maximum, {duration} [mm]", "maksimum, {duration} [mm]"
    ),
    "meteo.precipitation.maxima.series": Text("annual maximum", "maksimum roczne"),
    "meteo.precipitation.maxima.chart": Text(
        "Annual maxima, {duration}", "Maksima roczne, {duration}"
    ),
    "meteo.precipitation.maxima.table": Text(
        "Annual maxima [mm]", "Maksima roczne [mm]"
    ),
    "meteo.precipitation.maxima.dates_col": Text(
        "Dates ({duration})", "Termin ({duration})"
    ),
    "meteo.precipitation.maxima.incomplete": Text(
        "Years left out (a day without a value): {years}.",
        "Lata pominięte (dzień bez pomiaru): {years}.",
    ),
    "meteo.precipitation.maxima.months": Text(
        "Monthly maxima of daily precipitation", "Maksima miesięczne opadu dobowego"
    ),
    "meteo.precipitation.maxima.highest_col": Text(
        "Highest [mm] (date)", "Najwyższy [mm] (data)"
    ),
    "meteo.precipitation.maxima.mean_col": Text(
        "Mean of the maxima [mm]", "Średnie maks. [mm]"
    ),
    "meteo.precipitation.maxima.annual_col": Text("Annual maxima", "Maks. roczne"),
    "meteo.precipitation.maxima.top": Text(
        "The ten largest annual maxima ({duration})",
        "Dziesięć największych maksimów rocznych ({duration})",
    ),
    "meteo.precipitation.maxima.value_col": Text("Precipitation [mm]", "Opad [mm]"),
    "meteo.precipitation.maxima.date_col": Text("Dates", "Termin"),
    # --- „Opady”: quantiles and PMAXTP ----------------------------------------------------
    "meteo.precipitation.quantiles.title": Text(
        "Maximum precipitation of probability p",
        "Opad maksymalny o prawdopodobieństwie p",
    ),
    "meteo.precipitation.quantiles.info": Text(
        "The precipitation total of the chosen number of days that the annual maximum "
        "exceeds with the probability p, that is once in T years on average. Computed "
        "from distributions fitted to the annual maxima; beside them IMGW-PIB's PMAXTP "
        "of the cell of its grid at the station's point (kriged, so it may differ from "
        "IMGW-PIB's own estimate for a station).\n\n"
        "T = 1 / p\n"
        "pₘ = m / (n + 1)\n"
        "where: p – exceedance probability [–], T – return period [years], pₘ – "
        "exceedance probability of the m-th largest annual maximum [–], n – number of "
        "years\n\n"
        "The distribution with the smallest AIC fits best. A station's daily total "
        "(the day of 06–06 UTC) is smaller than the largest 24-hour total of a moving "
        "window, about 1.13 times on average, and is not converted.\n\n"
        "Sources: Hosking and Wallis 1997; Weiss 1964; PMAXTP: IMGW-PIB",
        "Suma opadu z wybranej liczby dni, którą maksimum roczne przekracza z "
        "prawdopodobieństwem p, czyli średnio raz na T lat. Liczona z rozkładów "
        "dopasowanych do maksimów rocznych; obok PMAXTP IMGW-PIB dla oczka jego siatki "
        "w punkcie stacji (z krigingu, więc może różnić się od oszacowania IMGW-PIB "
        "dla samej stacji).\n\n"
        "T = 1 / p\n"
        "pₘ = m / (n + 1)\n"
        "gdzie: p – prawdopodobieństwo przewyższenia [–], T – okres powtarzalności "
        "[lata], pₘ – prawdopodobieństwo przewyższenia m-tego co do wielkości maksimum "
        "rocznego [–], n – liczba lat\n\n"
        "Najlepszy jest rozkład o najmniejszym AIC. Suma dobowa stacji (doba 06–06 "
        "UTC) jest mniejsza od największej sumy 24-godzinnej w przesuwanym oknie, "
        "średnio około 1,13 raza, i nie jest przeliczana.\n\n"
        "Źródła: Hosking i Wallis 1997; Weiss 1964; PMAXTP: IMGW-PIB",
    ),
    "meteo.precipitation.quantiles.distribution": Text("Distribution", "Rozkład"),
    "meteo.precipitation.quantiles.method": Text("Method", "Metoda"),
    "meteo.precipitation.quantiles.method_label": Text(
        "Method of estimation", "Metoda estymacji"
    ),
    "meteo.precipitation.quantiles.years": Text("Years (maxima)", "Lata (maksimów)"),
    "meteo.precipitation.quantiles.best": Text("Best (AIC)", "Najlepszy (AIC)"),
    "meteo.precipitation.quantiles.best_mark": Text(
        "(best by AIC)", "(najlepszy wg AIC)"
    ),
    "meteo.precipitation.quantiles.p1": Text(
        "p = 1 % (T = 100 years)", "p = 1 % (T = 100 lat)"
    ),
    "meteo.precipitation.quantiles.pmaxtp_note": Text(
        "{hours} h, the station's point", "{hours} h, punkt stacji"
    ),
    "meteo.precipitation.quantiles.axis_x": Text(
        "exceedance probability", "prawdopodobieństwo przewyższenia"
    ),
    "meteo.precipitation.quantiles.axis_y": Text(
        "maximum precipitation, {duration} [mm]", "opad maksymalny, {duration} [mm]"
    ),
    "meteo.precipitation.quantiles.empirical": Text(
        "annual maxima (m/(n+1))", "maksima roczne (m/(n+1))"
    ),
    "meteo.precipitation.quantiles.chart": Text(
        "Distributions of the annual maxima of precipitation on Gumbel paper",
        "Rozkłady maksimów rocznych opadu na siatce Gumbela",
    ),
    "meteo.precipitation.quantiles.table": Text(
        "Maximum precipitation P_p [mm]", "Opad maksymalny P_p [mm]"
    ),
    "meteo.precipitation.quantiles.t_col": Text("T [years]", "T [lata]"),
    "meteo.precipitation.quantiles.pmaxtp_caption": Text(
        "POT and AMP: IMGW-PIB's PMAXTP (precipitation lasting {hours} h, the atlas of "
        "{years}) of the cell of its grid at the point {point}, asked of IMGW-PIB, not "
        "computed here. PMAXTP's data have their own terms:",
        "POT i AMP: PMAXTP IMGW-PIB (opad o czasie trwania {hours} h, atlas z ciągów "
        "{years}) dla oczka jego siatki w punkcie {point}, pobrane z IMGW-PIB, nie "
        "liczone tutaj. Dane PMAXTP mają własne warunki korzystania:",
    ),
    "meteo.precipitation.quantiles.pmaxtp_link": Text(
        "All PMAXTP tables of this point", "Wszystkie tabele PMAXTP tego punktu"
    ),
    "meteo.precipitation.quantiles.all": Text(
        "All distributions and the goodness of fit",
        "Wszystkie rozkłady i miary zgodności",
    ),
    "meteo.precipitation.quantiles.params_col": Text("parameters", "parametry"),
    "meteo.precipitation.quantiles.ks_note": Text(
        "* The p-value of KS is approximate: the parameters were estimated from the "
        "same sample (Statystyk ranks by AIC).",
        "* Wartość p testu KS jest orientacyjna: parametry oszacowano z tej samej "
        "próby (Statystyk porządkuje według AIC).",
    ),
    "meteo.precipitation.quantiles.cli": Text(
        "The same computation in a terminal", "To samo obliczenie w terminalu"
    ),
    "meteo.precipitation.pmaxtp.poland_only": Text(
        "PMAXTP covers Poland only (IMGW-PIB's stations).",
        "PMAXTP obejmuje tylko Polskę (stacje IMGW-PIB).",
    ),
    "meteo.precipitation.pmaxtp.no_point": Text(
        "PMAXTP needs the station's coordinates, which the catalog does not give.",
        "PMAXTP wymaga współrzędnych stacji, których katalog nie podaje.",
    ),
    "meteo.precipitation.pmaxtp.up_to_3_days": Text(
        "PMAXTP gives precipitation lasting up to 72 hours (3 days).",
        "PMAXTP podaje opady o czasie trwania do 72 godzin (3 dób).",
    ),
    "meteo.precipitation.pmaxtp.no_duration": Text(
        "PMAXTP's answer for this point has no precipitation lasting {hours} h.",
        "Odpowiedź PMAXTP dla tego punktu nie ma opadu o czasie trwania {hours} h.",
    ),
    "meteo.precipitation.pmaxtp.loading": Text(
        "PMAXTP: asking IMGW-PIB…", "PMAXTP: pytam IMGW-PIB…"
    ),
    "meteo.precipitation.pmaxtp.failed": Text(
        "PMAXTP is not available: {error}", "PMAXTP jest niedostępne: {error}"
    ),
    # --- „Susze i okresy bezopadowe”: spells ---------------------------------------------
    "meteo.drought.spells.title": Text(
        "Dry and wet spells", "Okresy bezopadowe i opadowe"
    ),
    "meteo.drought.spells.info": Text(
        "A dry spell is a run of consecutive days with precipitation below the "
        "threshold, a wet spell a run of days with at least the threshold (1 mm by "
        "default). A spell over 1 January counts whole in the year in which it ends; "
        "a year that lies wholly inside a longer spell has no longest spell of its "
        "own („–”).\n\n"
        "At a threshold of 1 mm, the longest spell of a year is the index CDD or CWD. "
        "The mark ≥ is an open spell, cut by a missing measurement: it may have been "
        "longer; the figures of the years take only the years with a measurement on "
        "every day.\n\n"
        "Sources: ETCCDI (Zhang et al. 2011; climdex.pcic); ECA&D ATBD 2021; "
        "Tallaksen and van Lanen 2004",
        "Okres bezopadowy to ciąg kolejnych dni z opadem mniejszym od progu, a okres "
        "opadowy ciąg dni z opadem co najmniej równym progowi (domyślnie 1 mm). Ciąg "
        "przez 1 stycznia należy w całości do roku, w którym się skończył; rok leżący "
        "w całości wewnątrz dłuższego ciągu nie ma własnego najdłuższego ciągu "
        "(„–”).\n\n"
        "Przy progu 1 mm najdłuższy ciąg roku to wskaźnik CDD albo CWD. Znak ≥ oznacza "
        "ciąg otwarty, przerwany brakiem pomiaru: mógł być dłuższy; wartości lat liczą "
        "się tylko z lat z pomiarem w każdym dniu.\n\n"
        "Źródła: ETCCDI (Zhang i in. 2011; climdex.pcic); ECA&D ATBD 2021; Tallaksen "
        "i van Lanen 2004",
    ),
    "meteo.drought.spells.kind_label": Text("Spells", "Ciągi"),
    "meteo.drought.spells.kind.dry": Text("dry", "bezopadowe"),
    "meteo.drought.spells.kind.wet": Text("wet", "opadowe"),
    "meteo.drought.spells.threshold_label": Text(
        "Threshold of the spells", "Próg ciągów"
    ),
    "meteo.drought.spells.threshold_input": Text(
        "Threshold of the spells [mm]", "Próg ciągów [mm]"
    ),
    "meteo.drought.spells.mean_longest": Text(
        "Longest in a year, mean", "Najdłuższy w roku, średnio"
    ),
    "meteo.drought.spells.record": Text("Longest on record", "Najdłuższy w zapisie"),
    "meteo.drought.spells.counts": Text(
        "Spells ≥ 10 · 15 · 20 days a year", "Ciągów ≥ 10 · 15 · 20 dni na rok"
    ),
    "meteo.drought.spells.counts_note": Text(
        "mean of the complete years", "średnio w latach pełnych"
    ),
    "meteo.drought.spells.number": Text(
        "Spells in a year, mean", "Ciągów w roku, średnio"
    ),
    "meteo.drought.spells.number_note": Text("{n} in the period", "{n} w okresie"),
    "meteo.drought.spells.ongoing": Text(
        "Lasting at the end of the record", "Trwa na końcu zapisu"
    ),
    "meteo.drought.spells.since": Text(
        "from {start} (as of {end})", "od {start} (stan na {end})"
    ),
    "meteo.drought.spells.none": Text("no", "nie"),
    "meteo.drought.spells.none_long": Text(
        "none of ≥ {n} days", "brak ciągu ≥ {n} dni"
    ),
    "meteo.drought.spells.axis": Text("longest spell [days]", "najdłuższy ciąg [dni]"),
    "meteo.drought.spells.series": Text("longest spell", "najdłuższy ciąg"),
    "meteo.drought.spells.chart": Text(
        "The longest spell of each year", "Najdłuższy ciąg w roku"
    ),
    "meteo.drought.spells.classes_axis": Text(
        "duration of a spell [days]", "długość ciągu [dni]"
    ),
    "meteo.drought.spells.per_year": Text("spells a year", "ciągów na rok"),
    "meteo.drought.spells.classes_chart": Text(
        "Distribution of the durations of the spells", "Rozkład długości ciągów"
    ),
    "meteo.drought.spells.longest": Text("The longest spells", "Najdłuższe ciągi"),
    "meteo.drought.spells.longest_listed": Text(
        "The longest spells (of those of at least {n} days)",
        "Najdłuższe ciągi (spośród ciągów co najmniej {n}-dniowych)",
    ),
    "meteo.drought.spells.no_long": Text(
        "No spell of at least {n} days.", "Brak ciągów co najmniej {n}-dniowych."
    ),
    "meteo.drought.spells.days_col": Text("Days", "Dni"),
    "meteo.drought.spells.dates_col": Text("Dates", "Okres"),
    "meteo.drought.spells.longest_col": Text("Longest", "Najdłuższy"),
    "meteo.drought.spells.count_col": Text("Spells", "Ciągów"),
    # --- „Susze i okresy bezopadowe”: the SPI ---------------------------------------------
    "meteo.drought.spi.title": Text(
        "Standardized precipitation index SPI", "Wskaźnik standaryzowanego opadu SPI"
    ),
    "meteo.drought.spi.info": Text(
        "The SPI is the precipitation total of k months (1, 3, 6, 12) ending in a "
        "month, expressed as a value of the standard normal distribution against such "
        "totals of the same month in the reference period.\n\n"
        "SPI = Φ⁻¹(H(x))\n"
        "H(x) = q + (1 − q) · G(x)\n"
        "where: x – total of k months [mm], G – distribution function of the gamma "
        "distribution fitted to the positive totals, q – probability of a zero total "
        "[–], Φ⁻¹ – inverse distribution function of the standard normal "
        "distribution\n\n"
        "A negative SPI is a total below the median of the fitted distribution, a "
        "positive one above it. The colours are McKee's classes; “near normal” lies "
        "between the lines −1 and 1.\n\n"
        "Sources: McKee et al. 1993; Edwards and McKee 1997; Thom 1958; WMO-No. 1090, "
        "2012",
        "SPI to suma opadów z k miesięcy (1, 3, 6, 12) kończących się w danym "
        "miesiącu, wyrażona jako wartość standardowego rozkładu normalnego względem "
        "takich sum tego samego miesiąca w okresie odniesienia.\n\n"
        "SPI = Φ⁻¹(H(x))\n"
        "H(x) = q + (1 − q) · G(x)\n"
        "gdzie: x – suma z k miesięcy [mm], G – dystrybuanta rozkładu gamma "
        "dopasowanego do sum dodatnich, q – prawdopodobieństwo sumy zerowej [–], Φ⁻¹ – "
        "funkcja odwrotna dystrybuanty standardowego rozkładu normalnego\n\n"
        "Ujemny SPI to suma mniejsza od mediany dopasowanego rozkładu, dodatni "
        "większa. Kolory to klasy McKee; klasa „normalny” leży między liniami −1 i "
        "1.\n\n"
        "Źródła: McKee i in. 1993; Edwards i McKee 1997; Thom 1958; WMO-No. 1090, 2012",
    ),
    "meteo.drought.spi.scale": Text("Scale", "Skala"),
    "meteo.drought.spi.scale_label": Text("Scale of the SPI", "Skala SPI"),
    "meteo.drought.spi.calibration": Text("Calibration", "Kalibracja"),
    "meteo.drought.spi.gamma": Text("gamma distribution, Thom", "rozkład gamma, Thom"),
    "meteo.drought.spi.last": Text("Last value of {name}", "Ostatnia wartość {name}"),
    "meteo.drought.spi.fits": Text(
        "Parameters of the gamma distribution ({name})",
        "Parametry rozkładu gamma ({name})",
    ),
    "meteo.drought.spi_class.extremely_dry": Text(
        "extremely dry", "ekstremalnie suchy"
    ),
    "meteo.drought.spi_class.severely_dry": Text("severely dry", "bardzo suchy"),
    "meteo.drought.spi_class.moderately_dry": Text(
        "moderately dry", "umiarkowanie suchy"
    ),
    "meteo.drought.spi_class.near_normal": Text("near normal", "normalny"),
    "meteo.drought.spi_class.moderately_wet": Text(
        "moderately wet", "umiarkowanie wilgotny"
    ),
    "meteo.drought.spi_class.very_wet": Text("very wet", "bardzo wilgotny"),
    "meteo.drought.spi_class.extremely_wet": Text(
        "extremely wet", "ekstremalnie wilgotny"
    ),
    # --- „Susze i okresy bezopadowe”: relative precipitation ----------------------------
    "meteo.drought.relative.title": Text(
        "Relative precipitation and its classes", "Opad względny i jego klasy"
    ),
    "meteo.drought.relative.info": Text(
        "The relative precipitation is the total of a month or a year in % of its "
        "normal, the mean of the reference period. The years are classed after "
        "Kaczorowska, the months by the limits of Polish practice.\n\n"
        "Pr = 100 · P / N\n"
        "where: Pr – relative precipitation [%], P – total of the month or the year "
        "[mm], N – its normal [mm]\n\n"
        "A year is normal at 90–110 %, extremely dry below 50 % and extremely wet "
        "above 150 %. A month is normal at 75–125 %, extremely dry below 25 % and "
        "extremely wet above 200 %.\n\n"
        "Sources: Kaczorowska 1962 (years); Tomaszewska 1994 after Kosiba 1948, as "
        "given by Gąsiorek and Musiał 2011 (months)",
        "Opad względny to suma miesiąca albo roku w procentach jej normalnej, czyli "
        "średniej z okresu odniesienia. Lata są klasyfikowane według Kaczorowskiej, a "
        "miesiące według progów polskiej praktyki.\n\n"
        "Pw = 100 · P / N\n"
        "gdzie: Pw – opad względny [%], P – suma miesiąca albo roku [mm], N – jej "
        "normalna [mm]\n\n"
        "Rok jest normalny przy 90–110 %, skrajnie suchy poniżej 50 %, a skrajnie "
        "wilgotny powyżej 150 %. Miesiąc jest normalny przy 75–125 %, skrajnie suchy "
        "poniżej 25 %, a skrajnie wilgotny powyżej 200 %.\n\n"
        "Źródła: Kaczorowska 1962 (lata); Tomaszewska 1994 za Kosibą 1948, według "
        "Gąsiorka i Musiał 2011 (miesiące)",
    ),
    "meteo.drought.relative.table": Text(
        "Relative precipitation of the months and years [% of the normal]",
        "Opad względny miesięcy i lat [% normalnej]",
    ),
    "meteo.drought.relative.class.extremely_dry": Text(
        "extremely dry", "skrajnie suchy"
    ),
    "meteo.drought.relative.class.very_dry": Text("very dry", "bardzo suchy"),
    "meteo.drought.relative.class.dry": Text("dry", "suchy"),
    "meteo.drought.relative.class.normal": Text("normal", "normalny"),
    "meteo.drought.relative.class.wet": Text("wet", "wilgotny"),
    "meteo.drought.relative.class.very_wet": Text("very wet", "bardzo wilgotny"),
    "meteo.drought.relative.class.extremely_wet": Text(
        "extremely wet", "skrajnie wilgotny"
    ),
    # --- the notices of these commands ---------------------------------------------------
    "sections.notice.accumulated_totals": Text(
        "{count} values of {column} are totals of several days after days without a "
        "measurement: they stand for those days in the monthly sums and are missing "
        "days in the daily statistics.",
        "{count} wartości {column} to sumy z kilku dni po dniach bez pomiaru: w sumach "
        "miesięcznych zastępują te dni, w statystykach dobowych są brakami.",
    ),
    "sections.notice.normal_not_computed": Text(
        "A monthly normal of {first_year}–{last_year} needs values in {required} of its "
        "years and the month with the fewest has {years} (WMO-No. 1203, 4.4.2): that "
        "normal, the normals made of it (half-years, seasons, the year) and the "
        "percentages of them are empty.",
        "Normalna miesiąca lat {first_year}–{last_year} wymaga wartości w {required} "
        "latach okresu, a miesiąc z najmniejszą ich liczbą ma je w {years} (WMO-No. "
        "1203, 4.4.2): ta normalna, normalne z niej złożone (półrocza, pory roku, rok) "
        "i procenty tych normalnych są puste.",
    ),
    "sections.notice.spi_not_fitted": Text(
        "SPI-{scale_months}: the sums of the months {months} have no gamma fit (known "
        "in fewer than 80 % of the years or fewer than 3 positive), so their SPI is "
        "empty.",
        "SPI-{scale_months}: sumy miesięcy {months} nie mają dopasowania gamma (znane w "
        "mniej niż 80 % lat albo mniej niż 3 dodatnie), więc ich SPI jest puste.",
    ),
    "sections.notice.ks_test_approximate": Text(
        "The p-values of the Kolmogorov–Smirnov test are approximate: the parameters "
        "were estimated from the same sample. Choose the distribution by AIC. An A² "
        "above the critical value of its fit (L-moments only) speaks against the "
        "distribution; an A² below it speaks for the distribution only at the levels "
        "whose critical value is not inflated, and Pearson III and Weibull often have "
        "no such level.",
        "Wartości p testu Kołmogorowa–Smirnowa są orientacyjne: parametry oszacowano "
        "z tej samej próby. Rozkład wybieraj według AIC. A² powyżej wartości krytycznej "
        "swojego dopasowania (tylko L-momenty) świadczy przeciw rozkładowi; A² poniżej "
        "niej przemawia za nim tylko na poziomach istotności, na których wartość "
        "krytyczna nie jest zawyżona, a dla Pearsona III i Weibulla często nie ma "
        "takiego poziomu.",
    ),
    "sections.notice.outside_support": Text(
        "{distribution} ({fit_method}) gives no density to the annual maxima {values}: "
        "under it they could not have occurred. Its AIC is empty and it ranks last; a "
        "low K-S or A² is no sign of a good fit.",
        "{distribution} ({fit_method}) nie obejmuje maksimów {values}: według tego "
        "rozkładu nie mogłyby wystąpić. Jego AIC jest puste, rozkład jest ostatni, a "
        "niska statystyka K-S albo A² nie świadczy o zgodności.",
    ),
    "sections.notice.ad_critical_values_inflated": Text(
        "{distribution}: fitted again to samples drawn from it, the distribution leaves "
        "out some of their values (in a share of {share} of the samples), which raises "
        "the critical values of A² at the levels {levels}. An A² below them is no sign "
        "of a good fit: compare the distributions by AIC and with the maxima on the "
        "chart.",
        "{distribution}: rozkład dopasowany ponownie do prób z niego wylosowanych nie "
        "obejmuje części ich wartości (udział takich prób: {share}), co zawyża wartości "
        "krytyczne A² na poziomach istotności {levels}. A² poniżej nich nie świadczy o "
        "zgodności: porównuj rozkłady według AIC i z maksimami na wykresie.",
    ),
    "sections.notice.narrow_intervals": Text(
        "{distribution}, maximum likelihood: with {years} values, fewer than {minimum}, "
        "the confidence intervals are too narrow, most for long return periods. The "
        "L-moments give truer ones.",
        "{distribution}, największa wiarygodność: przy {years} wartościach, mniej niż "
        "{minimum}, przedziały ufności są za wąskie, najbardziej dla długich okresów "
        "powtarzalności. Trafniejsze dają L-momenty.",
    ),
    "sections.notice.small_sample": Text(
        "The sample has {years} years, fewer than {minimum}: the frequency estimates "
        "may be unreliable.",
        "Liczba lat próby: {years}, mniej niż {minimum}: oszacowania częstości mogą być "
        "niepewne.",
    ),
    "sections.notice.short_record": Text(
        "KZGW (2017) requires at least {minimum} years of data for a frequency "
        "analysis; the sample has {years}.",
        "KZGW (2017) wymaga co najmniej {minimum} lat danych do analizy częstości; "
        "próba ma {years}.",
    ),
    "sections.notice.distribution_left_out": Text(
        "{distribution}: the method ({fit_method}) gives no parameters for this "
        "sample, so the distribution is left out.",
        "{distribution}: metoda ({fit_method}) nie daje parametrów dla tej próby, więc "
        "rozkład pominięto.",
    ),
}
