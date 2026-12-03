// The guide's page (guide/index.html): the theme switch of the app's top bar (Auto, Jasny,
// Ciemny), drawn by the page's own markup because the guide is Polish only and loads none
// of the app's texts. The choice is the app's: ../src/ui/theme.js keeps it under
// "nogat-theme" for every page of the origin, theme-init.js applied it before the first
// paint, and a choice made in the app's tab shows here too. The rest is static HTML.
//
// The guide's former anchors (ADR-042, Nogat DEV-2.6, ECO-101): until 3.5.0 its ids were
// Polish, and a link written then names one (`instrukcja/#metody-opady`; the server
// answers instrukcja/ with 308 to guide/, and the browser keeps the fragment). `ANCHORS`
// maps each to the id of its part: the page writes the new one into the address with
// history.replaceState, without a new history entry, and scrolls to the part. An alias is
// never written, never offered in a link and never removed.

import { THEME_KEY, setTheme, storedTheme } from "../src/ui/theme.js";

/** The guide's former anchors and the ids of their parts (the plan's Appendix A). */
const ANCHORS = {
  "tresc": "content",
  "na-start": "getting-started",
  "na-start-title": "getting-started-title",
  "czym-jest": "what-it-is",
  "czym-jest-title": "what-it-is-title",
  "czego-oczekiwac": "what-to-expect",
  "czego-oczekiwac-title": "what-to-expect-title",
  "trzy-kroki": "three-steps",
  "trzy-kroki-title": "three-steps-title",
  "ekran": "screen",
  "ekran-title": "screen-title",
  "panele": "panels",
  "telefon": "phone",
  "adres": "address",
  "mapa": "map",
  "mapa-title": "map-title",
  "znaki": "symbols",
  "lista": "list",
  "pomiary-biezace": "current-measurements",
  "wykres-godzinowy": "hourly-chart",
  "podklad": "basemap",
  "serwis-operatora": "operator-service",
  "stacja": "station",
  "stacja-title": "station-title",
  "karty": "cards",
  "zlewnia": "catchment",
  "dane": "data",
  "analizy": "analyses",
  "wykresy": "charts",
  "metody": "methods",
  "metody-title": "methods-title",
  "metody-characteristic": "methods-characteristic",
  "metody-characteristic-wartosci": "methods-characteristic-values",
  "metody-characteristic-progi": "methods-characteristic-thresholds",
  "metody-rating": "methods-rating",
  "metody-rating-krzywa": "methods-rating-curve",
  "metody-rating-okresy": "methods-rating-periods",
  "metody-extremes": "methods-extremes",
  "metody-extremes-maksima": "methods-extremes-maxima",
  "metody-extremes-jednorodnosc": "methods-extremes-homogeneity",
  "metody-extremes-minima": "methods-extremes-minima",
  "metody-lowflow": "methods-lowflow",
  "metody-lowflow-q": "methods-lowflow-q",
  "metody-lowflow-h": "methods-lowflow-h",
  "metody-lowflow-zrodla": "methods-lowflow-sources",
  "metody-przedzialy": "methods-intervals",
  "metody-duration": "methods-duration",
  "metody-duration-curve": "methods-duration-curve",
  "metody-duration-classes": "methods-duration-classes",
  "metody-duration-zones": "methods-duration-zones",
  "metody-duration-zrodla": "methods-duration-sources",
  "metody-regime": "methods-regime",
  "metody-regime-daily": "methods-regime-daily",
  "metody-regime-parde": "methods-regime-parde",
  "metody-regime-seasonality": "methods-regime-seasonality",
  "metody-regime-zrodla": "methods-regime-sources",
  "metody-temperature": "methods-temperature",
  "metody-temperature-harmonics": "methods-temperature-harmonics",
  "metody-temperature-days": "methods-temperature-days",
  "metody-temperature-years": "methods-temperature-years",
  "metody-temperature-zrodla": "methods-temperature-sources",
  "metody-trends": "methods-trends",
  "metody-trends-mann-kendall": "methods-trends-mann-kendall",
  "metody-trends-runoff": "methods-trends-runoff",
  "metody-trends-baseflow": "methods-trends-baseflow",
  "metody-trends-zrodla": "methods-trends-sources",
  "metody-opady": "methods-precipitation",
  "metody-opady-sumy": "methods-precipitation-totals",
  "metody-opady-rezim": "methods-precipitation-regime",
  "metody-opady-dni": "methods-precipitation-days",
  "metody-opady-duze": "methods-precipitation-heavy",
  "metody-opady-maksima": "methods-precipitation-maxima",
  "metody-opady-kwantyle": "methods-precipitation-quantiles",
  "metody-susze": "methods-drought",
  "metody-susze-ciagi": "methods-drought-spells",
  "metody-susze-spi": "methods-drought-spi",
  "metody-susze-wzgledny": "methods-drought-relative",
  "metody-temperatura": "methods-air-temperature",
  "metody-temperatura-srednie": "methods-air-temperature-means",
  "metody-temperatura-paski": "methods-air-temperature-stripes",
  "metody-temperatura-dni": "methods-air-temperature-days",
  "metody-temperatura-harmoniki": "methods-air-temperature-harmonics",
  "metody-temperatura-hydrotermiczny": "methods-air-temperature-hydrothermal",
  "metody-snieg": "methods-snow",
  "metody-trendy": "methods-meteo-trends",
  "pobieranie": "downloads",
  "pobieranie-title": "downloads-title",
  "szeregi": "series",
  "lista-stacji": "station-list",
  "zlewnia-pliki": "catchment-files",
  "wyniki-analiz": "analysis-results",
  "pmaxtp-pliki": "pmaxtp-files",
  "przekazanie": "handoff",
  "wiersz-polecen": "command-line",
  "czytanie": "reading-files",
  "licencje": "licences",
  "licencje-title": "licences-title",
  "pmaxtp-warunki": "pmaxtp-terms",
  "granice": "borders",
  "mapa-zrodla": "map-sources",
  "gdzie-wiersze": "where-lines-appear",
  "cytowanie": "citing",
  "regulamin": "terms",
  "regulamin-title": "terms-title",
  "serwis-publiczny": "public-service",
  "prywatnosc": "privacy",
  "zglos-uwage": "feedback",
  "slowniczek": "glossary",
  "slowniczek-title": "glossary-title",
};

/** A former anchor in the address: its new id written there, without a new entry, and its part shown. */
function followAnchor() {
  const anchor = window.location.hash.slice(1);
  if (!Object.hasOwn(ANCHORS, anchor)) return;
  const id = ANCHORS[anchor];
  const { pathname, search } = window.location;
  window.history.replaceState(window.history.state, "", `${pathname}${search}#${id}`);
  document.getElementById(id).scrollIntoView();
}

followAnchor();
window.addEventListener("hashchange", followAnchor);

const buttons = [...document.querySelectorAll("[data-theme-choice]")];

/** Mark the button of the choice pressed. */
function show(choice) {
  for (const button of buttons) {
    const on = button.dataset.themeChoice === choice;
    button.classList.toggle("on", on);
    button.setAttribute("aria-pressed", String(on));
  }
}

for (const button of buttons) {
  button.addEventListener("click", () => {
    setTheme(button.dataset.themeChoice);
    show(button.dataset.themeChoice);
  });
}

window.addEventListener("storage", (event) => {
  if (event.key !== THEME_KEY && event.key !== null) return;
  const choice = storedTheme();
  setTheme(choice);
  show(choice);
});

show(storedTheme());
