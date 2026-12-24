"""The view „PMAXTP”: the point, the method, the tables and the files."""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    # The methods of the PMAXTP model
    "pmaxtp.method.pot.name": Text(
        "Peak Over Threshold", "Peak Over Threshold, wartości szczytowe powyżej progu"
    ),
    "pmaxtp.method.amp.name": Text(
        "Annual Max Precipitation", "Annual Max Precipitation, maksima roczne"
    ),
    "pmaxtp.method.pot.text": Text(
        "Selection of every rainfall event exceeding a threshold, whatever the year it "
        "occurred in.\n\n"
        "A year may give several such events or none.\n\n"
        "IMGW-PIB recommends POT for p ≥ 50 %, e.g. for designing drainage, where the "
        "result then lies on the safe side; for p < 50 % it holds AMP and POT "
        "equivalent (the monograph, p. 23).\n\n"
        "Sources: IMGW-PIB, the PMAXTP project, ed. B. Ozga-Zieliński, Warsaw 2022 "
        "(klimat.imgw.pl/opady-maksymalne)",
        "Wybór wszystkich zdarzeń opadowych przekraczających próg, niezależnie od roku "
        "wystąpienia.\n\n"
        "Jeden rok może dać kilka takich zdarzeń albo żadnego.\n\n"
        "IMGW-PIB zaleca POT dla p ≥ 50 %, np. przy projektowaniu odwodnień, gdzie "
        "wynik leży wtedy po bezpiecznej stronie; dla p < 50 % uznaje AMP i POT za "
        "równorzędne (monografia, s. 23).\n\n"
        "Źródła: IMGW-PIB, Projekt PMAXTP, red. B. Ozga-Zieliński, Warszawa 2022 "
        "(klimat.imgw.pl/opady-maksymalne)",
    ),
    "pmaxtp.method.amp.text": Text(
        "Selection of only the largest rainfall of each year of the measurement "
        "series.\n\n"
        "Each year of the series gives exactly one value.\n\n"
        "For p < 50 % IMGW-PIB holds AMP and POT equivalent; for p ≥ 50 % it "
        "recommends POT (the monograph, p. 23).\n\n"
        "Sources: IMGW-PIB, the PMAXTP project, ed. B. Ozga-Zieliński, Warsaw 2022 "
        "(klimat.imgw.pl/opady-maksymalne)",
        "Wybór tylko największego opadu każdego roku serii pomiarowej.\n\n"
        "Każdy rok serii daje dokładnie jedną wartość.\n\n"
        "Dla p < 50 % IMGW-PIB uznaje AMP i POT za równorzędne; dla p ≥ 50 % zaleca "
        "POT (monografia, s. 23).\n\n"
        "Źródła: IMGW-PIB, Projekt PMAXTP, red. B. Ozga-Zieliński, Warszawa 2022 "
        "(klimat.imgw.pl/opady-maksymalne)",
    ),
    # The form of the left panel
    "pmaxtp.form.hint": Text(
        "Click a point on the map or type its coordinates: the panel on the right will "
        "show IMGW-PIB's PMAXTP, the maximum precipitation of a given duration and "
        "probability of exceedance, for the cell of its grid at that place.",
        "Kliknij punkt na mapie albo wpisz jego współrzędne: panel po prawej pokaże "
        "PMAXTP IMGW-PIB, maksymalne opady o określonym czasie trwania i "
        "prawdopodobieństwie przewyższenia, dla oczka jego siatki w tym miejscu.",
    ),
    "pmaxtp.form.method": Text("Method", "Metoda"),
    "pmaxtp.form.method_label": Text("PMAXTP method", "Metoda PMAXTP"),
    "pmaxtp.form.latitude": Text("Latitude [° N]", "Szerokość [° N]"),
    "pmaxtp.form.longitude": Text("Longitude [° E]", "Długość [° E]"),
    "pmaxtp.form.example": Text("e.g. {value}", "np. {value}"),
    "pmaxtp.form.bounds": Text(
        "Range: {bounds}; IMGW-PIB answers with the values of the cells of its grid in "
        "Poland, interpolated by kriging from estimates at 100 stations, so its own "
        "estimate for a station may differ at the same place. The point is rounded to "
        "4 decimal places, as in the address of IMGW-PIB's API.",
        "Zakres: {bounds}; IMGW-PIB odpowiada wartościami oczek swojej siatki w "
        "Polsce, interpolowanymi krigingiem z oszacowań na 100 stacjach, więc jego "
        "oszacowanie dla stacji w tym samym miejscu może się różnić. Punkt jest "
        "zaokrąglany do 4 miejsc po przecinku, jak w adresie API IMGW-PIB.",
    ),
    "pmaxtp.form.error_number": Text(
        "Enter the latitude and the longitude in decimal degrees.",
        "Podaj szerokość i długość geograficzną w stopniach dziesiętnych.",
    ),
    "pmaxtp.form.error_outside": Text(
        "The point {point} lies outside the range of PMAXTP: {bounds}.",
        "Punkt {point} leży poza zakresem PMAXTP: {bounds}.",
    ),
    "pmaxtp.form.submit": Text("Show results", "Pokaż wyniki"),
    "pmaxtp.form.places": Text("Example places", "Przykładowe miejsca"),
    "pmaxtp.form.methods": Text("Methods", "Metody"),
    "pmaxtp.place.warsaw": Text("Warsaw", "Warszawa"),
    "pmaxtp.place.krakow": Text("Krakow", "Kraków"),
    "pmaxtp.place.gdansk": Text("Gdansk", "Gdańsk"),
    "pmaxtp.place.wroclaw": Text("Wroclaw", "Wrocław"),
    "pmaxtp.place.poznan": Text("Poznan", "Poznań"),
    # The tables of the answer
    "pmaxtp.table.ks.label": Text("Quantiles", "Kwantyle"),
    "pmaxtp.table.ks.title": Text(
        "Quantiles of maximum precipitation [{unit}].",
        "Kwantyle opadu maksymalnego [{unit}].",
    ),
    "pmaxtp.table.sg.label": Text("Upper bound", "Górna granica"),
    "pmaxtp.table.sg.title": Text(
        "Upper bounds of the confidence interval of the quantiles [{unit}].",
        "Górne granice przedziału ufności kwantyli [{unit}].",
    ),
    "pmaxtp.table.rb.label": Text("Estimation error", "Błąd estymacji"),
    "pmaxtp.table.rb.title": Text(
        "Estimation errors of the quantiles [{unit}].",
        "Błędy estymacji kwantyli [{unit}].",
    ),
    # The rainfall intensity curves under the tables
    "pmaxtp.chart.heading": Text(
        "Rainfall intensity curves", "Krzywe natężenia deszczu"
    ),
    "pmaxtp.chart.title": Text(
        "Maximum rainfall intensity q against duration t, one curve per exceedance "
        "probability p, PMAXTP {method}, {point}",
        "Maksymalne natężenie deszczu q w zależności od czasu trwania t, krzywa dla "
        "każdego prawdopodobieństwa przewyższenia p, PMAXTP {method}, {point}",
    ),
    "pmaxtp.chart.axis_x": Text(
        "Rainfall duration t [min]", "Czas trwania opadu t [min]"
    ),
    "pmaxtp.chart.axis_y": Text(
        "Rainfall intensity q [dm³/(s·ha)]", "Natężenie deszczu q [dm³/(s·ha)]"
    ),
    "pmaxtp.chart.note": Text(
        "Maximum rainfall intensity q = 166.7·J [dm³/(s·ha)], where J = h/t [mm/min] "
        "is the intensity of the quantile h [mm] of duration t [min] (the table "
        "„Quantiles”), one curve per exceedance probability p; both axes logarithmic. "
        "Computed here from IMGW-PIB's quantiles, so processed PMAXTP data.",
        "Maksymalne natężenie deszczu q = 166,7·J [dm³/(s·ha)], gdzie J = h/t "
        "[mm/min] to natężenie kwantyla h [mm] o czasie trwania t [min] (tabela "
        "„Kwantyle”), krzywa dla każdego prawdopodobieństwa przewyższenia p; obie osie "
        "logarytmiczne. Liczone tutaj z kwantyli IMGW-PIB, więc to przetworzone dane "
        "PMAXTP.",
    ),
    # The results panel
    "pmaxtp.result.empty": Text(
        "Click a point on the map or type coordinates on the left: PMAXTP tables of "
        "that place and the files to download will appear here. The map draws no "
        "PMAXTP grid.",
        "Kliknij punkt na mapie albo wpisz współrzędne po lewej: tu pojawią się tabele "
        "PMAXTP tego miejsca i pliki do pobrania. Mapa nie rysuje siatki PMAXTP.",
    ),
    "pmaxtp.result.loading": Text(
        "Fetching PMAXTP from IMGW-PIB for {point} ({method})…",
        "Pobieram PMAXTP z IMGW-PIB dla {point} ({method})…",
    ),
    "pmaxtp.result.method": Text("Method", "Metoda"),
    "pmaxtp.result.point": Text("Point", "Punkt"),
    "pmaxtp.result.edition": Text("Atlas edition", "Atlas"),
    "pmaxtp.result.edition_years": Text(
        "from the precipitation series of {years}", "z ciągów opadów {years}"
    ),
    "pmaxtp.result.fetched": Text("IMGW-PIB's answer", "Odpowiedź IMGW-PIB"),
    "pmaxtp.result.source.asked": Text(
        "the server keeps it and asks IMGW-PIB again after 30 days",
        "serwer ją przechowuje i pyta IMGW-PIB ponownie po 30 dniach",
    ),
    "pmaxtp.result.source.store": Text(
        "from this service's own copy of the data",
        "z kopii danych przechowywanej w tym serwisie",
    ),
    "pmaxtp.result.stale": Text(
        "IMGW-PIB's service does not answer now: these are the values it gave on "
        "{date}.",
        "Serwis IMGW-PIB teraz nie odpowiada: to wartości, które podał {date}.",
    ),
    "pmaxtp.result.table_label": Text("PMAXTP table", "Tabela PMAXTP"),
    "pmaxtp.result.axes": Text(
        "Rows: rainfall duration t [min]; columns: exceedance probability p [%].",
        "Wiersze: czas trwania opadu t [min]; kolumny: prawdopodobieństwo "
        "przewyższenia p [%].",
    ),
    "pmaxtp.result.rare": Text(
        "IMGW-PIB's page shows p from 0.1 % up; the values of the rarer rains, which "
        "its service still gives, may be out of order.",
        "Strona IMGW-PIB pokazuje p od 0,1 %; wartości rzadszych opadów, które serwis "
        "nadal podaje, mogą nie rosnąć po kolei.",
    ),
    "pmaxtp.result.monograph": Text(
        "Monograph of the PMAXTP project (Open Access, CC BY 4.0):",
        "Monografia projektu PMAXTP (Open Access, CC BY 4.0):",
    ),
    "pmaxtp.result.monograph_link": Text(
        "PDF on IMGW-PIB's website", "PDF w serwisie IMGW-PIB"
    ),
    "pmaxtp.result.downloads": Text("Download", "Pobierz"),
    "pmaxtp.result.files": Text(
        "The server packs the files from IMGW-PIB's API answer for this point: three "
        "tables (ks, sg, rb), durations × probabilities ({durations} × "
        "{probabilities}). CSV: UTF-8, comma, decimal point, with the lines above and "
        "the terms in the columns attribution and terms_notice, one per row from the "
        "first data row; JSON: the document obserwator-pmaxtp-export/1 with the units "
        "and the fields attribution and terms_notice.",
        "Pliki składa serwer z odpowiedzi API IMGW-PIB dla tego punktu: trzy tabele "
        "(ks, sg, rb), czasy trwania × prawdopodobieństwa ({durations} × "
        "{probabilities}). CSV: UTF-8, przecinek, kropka dziesiętna, w kolumnach "
        "attribution i terms_notice powyższe linie i regulamin, po jednej w wierszu od "
        "pierwszego wiersza danych; JSON: dokument obserwator-pmaxtp-export/1 z "
        "jednostkami i polami attribution i terms_notice.",
    ),
    "pmaxtp.result.source_link": Text(
        "IMGW-PIB's API answer (JSON)", "Odpowiedź API IMGW-PIB (JSON)"
    ),
    "pmaxtp.result.source_note": Text(
        "this point straight from IMGW-PIB's service. IMGW-PIB publishes no PMAXTP "
        "files at a point's address: its page",
        "ten punkt wprost z serwisu IMGW-PIB. IMGW-PIB nie publikuje plików PMAXTP pod "
        "adresem punktu: jego strona",
    ),
    "pmaxtp.result.source_note_end": Text(
        "builds the files in the browser from the same answer.",
        "składa pliki w przeglądarce z tej samej odpowiedzi.",
    ),
}
