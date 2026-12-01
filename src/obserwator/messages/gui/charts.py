"""
The words of Nogat's chart module (``CHART_TEXTS`` of ``nogat-chart.js``, DEV-15.16).

The page gives them to every chart as the kit's ``spec.texts`` (``chartTexts`` of
``src/charts/chart.js``): the Polish ones are the kit's own, word for word, so the axes, the
readout and the range bar read alike in every GUI of Nogat (ADR-039); the English ones are
Obserwator's. The placeholders are the kit's, filled by the module.
"""

from obserwator.messages import Text

MESSAGES: dict[str, Text] = {
    "charts.axis.return_period": Text("T [years]", "T [lata]"),
    "charts.readout.probability": Text(
        "p = {p} % · T = {years} years", "p = {p} % · T = {years} lat"
    ),
    "charts.keys.readout": Text(
        "Left and right arrows: read the values; Shift or Page Up and Page Down: "
        "ten steps; Home, End: the first and the last; Esc: hide the readout.",
        "Strzałki w lewo i w prawo: odczyt wartości; Shift albo Page Up i Page Down: "
        "dziesięć kroków; Home, End: początek i koniec; Esc: ukryj odczyt.",
    ),
    "charts.keys.zoom": Text(
        "Plus and minus: zoom in and out; arrows past the edge of the range: move it; 0, "
        "a double click or “Full range”: the full range; drag over the chart to show a "
        "part of it; Ctrl with the mouse wheel: zoom in at the cursor; Shift with a drag "
        "or a drag with the middle mouse button: move; on a touch screen two fingers: "
        "zoom in and move.",
        "Plus i minus: przybliż i oddal; strzałki za brzegiem zakresu: przesuń go; 0, "
        "podwójne kliknięcie albo „Cały zakres”: cały zakres; przeciągnij po wykresie, "
        "aby pokazać jego część; Ctrl z kółkiem myszy: przybliż w miejscu kursora; "
        "Shift z przeciąganiem albo przeciąganie środkowym przyciskiem myszy: przesuń; "
        "na ekranie dotykowym dwa palce: przybliż i przesuń.",
    ),
    "charts.zoom.in": Text("Zoom in", "Przybliż"),
    "charts.zoom.out": Text("Zoom out", "Oddal"),
    "charts.zoom.reset": Text("Full range", "Cały zakres"),
    "charts.zoom.range": Text("{from} – {to}", "{from} – {to}"),
    "charts.zoom.range_xy": Text(
        "{x}: {xFrom} – {xTo}, {y}: {yFrom} – {yTo}",
        "{x}: {xFrom} – {xTo}, {y}: {yFrom} – {yTo}",
    ),
}
