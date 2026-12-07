// The left panel „Stacje” (plan D10): search by name, river or code ignoring case and
// diacritics (as `obserwator stations find` does: a fragment of the name or the river, a
// prefix of the code), filters by the class of the stations' sources, kind, the datasets
// holding the station (chips, any of those chosen) and „tylko czynne” (checked on a first
// visit, the person's choice remembered), the counts „na mapie N · bez współrzędnych M”
// and the list, which keeps the stations without coordinates, marked; a click selects the
// station and the map flies to it when it has a location. The filters choose the map's
// stations too (`onMap`); the search is the list's. The kind switch offers groundwater
// objects (ČHMÚ's bores and springs, PIG-PIB's points) and sea platforms (Copernicus
// Marine's, ADR-047) only where the catalogs hold one (words.js
// `shownKinds`). The class switch „Wszystkie | Służby państwowe | Inne źródła” (hydromet P11, P12; state services S1, S3)
// shows only where the stations' sources hold both classes (words.js `shownClasses`) and
// stays three buttons however many providers come; one provider is chosen by its chips,
// which stand under their provider's name and country („IMGW-PIB · PL”; a provider of no
// single country under its name alone), the providers
// under the heading of their class where the chips shown hold both classes, sorted by
// country, then name, and under country headings where one class holds more of them than
// fit the panel (`COUNTRY_HEADINGS_ABOVE`). On an operator's instance (ADR-025,
// instance.js) the chips name only the providers served, the featured one first, whose
// stations lead the list (`featuredFirst`); „Pokaż pozostałych dostawców” (off on every
// visit) puts a hidden provider's stations back, which also choosing a class does. While
// „tylko ta stacja i wodowskazy powyżej” of the card „Zlewnia” is on (#6, main.js), the
// list and the map of „Stacje” hold only the stations it leaves (`only`), the filters are
// `UPSTREAM_FILTERS` and a note above the counts names the station, with a button that
// turns the option off and so brings the filters before it back.

import { leftOut } from "./instance.js";
import { fmt, html, t, tn, useEffect, useMemo, useRef, useState } from "./lib.js";
import { StationSymbol } from "./symbols.js";
import { Seg } from "./ui/seg.js";
import {
  classGroups,
  countryName,
  datasetShort,
  datasetTitle,
  groundwaterKindName,
  kindName,
  NO_COUNTRY,
  platformTypesName,
  providerName,
  providerOf,
  seriesDatasets,
  sourceClass,
  sourceClassName,
} from "./words.js";

/** The words of each kind in the switch „Rodzaj stacji”: catalog keys. */
const KIND_LABELS = {
  hydro: "stations.list.kind_hydro",
  meteo: "stations.list.kind_meteo",
  groundwater: "stations.list.kind_groundwater",
  sea: "stations.list.kind_sea",
};

/** The words of the class switch „Wszystkie | Służby państwowe | Inne źródła”: catalog keys. */
const CLASS_LABELS = { all: "stations.list.class_all", state: "stations.list.class_state", other: "stations.list.class_other" };

/**
 * The most providers of one class whose chips fit the panel without country headings
 * (hydromet P12): six, each its heading and a row or two of chips, take about a third of
 * the left panel of a laptop's screen; a class with more stands under the headings of its
 * providers' countries.
 */
export const COUNTRY_HEADINGS_ABOVE = 6;

/**
 * The filters of „Wyczyść filtry”, which keeps „Pokaż pozostałych dostawców” as it is: every
 * station of the catalogs. `class` is "all", "state" or "other" (words.js `SOURCE_CLASSES`).
 */
export const NO_FILTERS = Object.freeze({ query: "", class: "all", kind: "all", datasets: Object.freeze([]), active: false, others: false });

/**
 * The filters while „tylko ta stacja i wodowskazy powyżej” is on (#6, main.js): none, and
 * the other providers' stations back, so every station the option leaves is drawn, none
 * left out or faded; the filters before it come back when it is off.
 */
export const UPSTREAM_FILTERS = Object.freeze({ ...NO_FILTERS, others: true });

/** localStorage key of the person's „tylko czynne” choice: "1" checked, "0" not. */
export const ACTIVE_KEY = "obserwator-active-only";

/**
 * The filters a visit starts with: every station but „tylko czynne” as the person last
 * left it, checked on a first visit.
 *
 * @returns {object} the filters (NO_FILTERS' fields)
 */
export function startFilters() {
  try {
    return { ...NO_FILTERS, active: window.localStorage.getItem(ACTIVE_KEY) !== "0" };
  } catch {
    return { ...NO_FILTERS, active: true };
  }
}

function rememberActive(active) {
  try {
    window.localStorage.setItem(ACTIVE_KEY, active ? "1" : "0");
  } catch {
    // Storage blocked: the choice lasts until the page closes.
  }
}

const PAGE = 150;
/** Station names are Polish and Czech: sorted as Polish, whatever the page's language. */
const collator = new Intl.Collator("pl", { sensitivity: "base", numeric: true });

/**
 * Text folded for search: lower case without diacritics; Polish ł has no decomposition.
 *
 * @param {string|null|undefined} text
 * @returns {string} e.g. "lodz" for "ŁÓDŹ", "spindleruv" for "Špindlerův"
 */
function fold(text) {
  return String(text ?? "")
    .toLowerCase()
    .replace(/\u0142/g, "l")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "");
}

/**
 * Whether the data root holds data of a station: a series, or of a sea platform profiles
 * (ADR-047), which the GUI names and never draws; else its symbol has a hollow centre.
 *
 * @param {object} station a station of `api/stations`
 * @returns {boolean}
 */
export function holdsData(station) {
  return station.datasets.length > 0 || Boolean(station.profiles && station.profiles.length);
}

/**
 * The stations of `api/stations` with their folded names, in the list's order: those with
 * data (`holdsData`) first; within each group named stations before those without a
 * catalog name (IMGW-PIB rows whose name is their code, e.g. 151160270), then more series
 * first, then by name (code).
 *
 * @param {object[]} stations
 * @returns {object[]}
 */
export function prepareStations(stations) {
  const held = (station) => (holdsData(station) ? 1 : 0);
  return stations
    .map((station) => ({
      ...station,
      unnamed: !station.name || station.name === station.code,
      foldedName: fold(station.name),
      foldedRiver: fold(station.river),
      foldedCode: fold(station.code),
    }))
    .sort((a, b) => held(b) - held(a) || a.unnamed - b.unnamed || b.datasets.length - a.datasets.length || collator.compare(a.name || a.code, b.name || b.code));
}

/**
 * The stations in the list's order on an instance with a featured provider (I6): its
 * stations first, each part in the order of prepareStations.
 *
 * @param {object[]} stations of prepareStations
 * @param {string|null} featured the featured provider
 * @returns {object[]}
 */
export function featuredFirst(stations, featured) {
  if (!featured) return stations;
  return [...stations.filter((station) => station.provider === featured), ...stations.filter((station) => station.provider !== featured)];
}

/** Whether a provider's source is of the class chosen in the switch ("all": every one). */
function ofClass(provider, filters) {
  return filters.class === "all" || sourceClass(provider) === filters.class;
}

/**
 * Whether the map shows a station under the filters (the class of its source, kind,
 * datasets, active), the instance (a hidden provider, `leftOut`) and „tylko ta stacja i
 * wodowskazy powyżej” (`only`); the search is the list's only.
 *
 * @param {object} station of prepareStations
 * @param {object} filters the list's filters (NO_FILTERS' fields)
 * @param {object} scope what the deployment shows (instance.js `scopeOf`)
 * @param {Set<string>|null} [only] the stations the option leaves (catchment.js
 *   `upstreamStations`), null while it is off
 * @returns {boolean}
 */
export function onMap(station, filters, scope, only = null) {
  if (only && !only.has(station.code)) return false;
  if (!ofClass(station.provider, filters)) return false;
  if (leftOut(station.provider, filters, scope)) return false;
  if (filters.kind !== "all" && station.kind !== filters.kind) return false;
  if (filters.active && !station.active) return false;
  const chosen = filters.datasets || [];
  if (chosen.length && !station.datasets.some((key) => chosen.includes(key))) return false;
  return true;
}

/**
 * The one provider whose stations the class switch, the dataset chips and the instance
 * leave, for „Pobierz listę stacji” (panel.js `NoStation`); null where they leave more than
 * one, whose file then holds every provider's stations. The kind is the file's own filter,
 * and „tylko czynne” narrows no file.
 *
 * @param {object[]} stations stations of prepareStations
 * @param {object} filters the list's filters (NO_FILTERS' fields)
 * @param {object} scope what the deployment shows (instance.js `scopeOf`)
 * @returns {string|null} the provider's id
 */
export function chosenProvider(stations, filters, scope) {
  const chosen = filters.datasets || [];
  let found = null;
  for (const station of stations) {
    if (station.provider === found || !ofClass(station.provider, filters) || leftOut(station.provider, filters, scope)) continue;
    if (chosen.length && !station.datasets.some((key) => chosen.includes(key))) continue;
    if (found !== null) return null;
    found = station.provider;
  }
  return found;
}

function matches(station, filters, needle, scope, only) {
  if (!onMap(station, filters, scope, only)) return false;
  if (!needle) return true;
  return station.foldedName.includes(needle) || station.foldedRiver.includes(needle) || station.foldedCode.startsWith(needle);
}

/**
 * The datasets of the stations, each with the provider and kind of the stations it holds,
 * in the order of the registry (the session's, words.js), unknown ones last.
 *
 * @param {object[]} stations
 * @returns {Array<{key: string, provider: string, kind: string}>}
 */
function datasetsOf(stations) {
  const found = new Map();
  for (const station of stations) {
    for (const key of station.datasets) {
      if (!found.has(key)) found.set(key, { key, provider: station.provider, kind: station.kind });
    }
  }
  const order = Object.keys(seriesDatasets());
  const rank = (key) => (order.includes(key) ? order.indexOf(key) : order.length);
  return [...found.values()].sort((a, b) => rank(a.key) - rank(b.key) || a.key.localeCompare(b.key));
}

/** Whether a dataset's chip belongs under the class and kind chosen; a hidden provider's not while it is left out. */
function offered(entry, filters, scope) {
  return ofClass(entry.provider, filters) && (filters.kind === "all" || entry.kind === filters.kind) && !leftOut(entry.provider, filters, scope);
}

/** Bring a station's row into the list's view when its scrolling box shows (not a closed sheet). */
function reveal(item) {
  let box = item.parentElement;
  while (box && box !== document.body) {
    const overflow = getComputedStyle(box).overflowY;
    if ((overflow === "auto" || overflow === "scroll") && box.scrollHeight > box.clientHeight) break;
    box = box.parentElement;
  }
  if (!box || box === document.body || !box.clientHeight) return;
  const top = item.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
  const bottom = top + item.offsetHeight;
  if (top < box.scrollTop) box.scrollTop = top - 8;
  else if (bottom > box.scrollTop + box.clientHeight) box.scrollTop = bottom - box.clientHeight + 8;
}

/**
 * A provider's country by the session (ISO 3166-1 alpha-2), null while it names none and
 * for a provider of no single country (`NO_COUNTRY`: Copernicus Marine, ADR-047).
 */
function countryOf(provider) {
  const found = providerOf(provider);
  const country = (found && found.country) || null;
  return country === NO_COUNTRY ? null : country;
}

/**
 * The providers of a class in the parts the chips show: one part without a heading, or,
 * where they are more than COUNTRY_HEADINGS_ABOVE, a part per country in their order.
 *
 * @param {string[]} providers in their order (words.js `classGroups`)
 * @returns {{country: string|null, providers: string[]}[]}
 */
function countryParts(providers) {
  if (providers.length <= COUNTRY_HEADINGS_ABOVE) return [{ country: null, providers }];
  const parts = [];
  for (const provider of providers) {
    const country = countryOf(provider);
    const part = parts.find((item) => item.country === country);
    if (part) part.providers.push(provider);
    else parts.push({ country, providers: [provider] });
  }
  return parts;
}

/** One provider's chips under its name and country („IMGW-PIB · PL”). */
function ProviderChips({ provider, entries, filters, onToggle }) {
  const country = countryOf(provider);
  const source = sourceClass(provider);
  return html`<div class="ds-group">
    <span class="ds-provider">${country ? `${providerName(provider)} · ${country}` : providerName(provider)}</span>
    <span class="ds-chips">
      ${entries.map((entry) => {
        const on = filters.datasets.includes(entry.key);
        const title = datasetTitle(entry.key);
        return html`<button
          type="button"
          key=${entry.key}
          class=${on ? "chip ds-chip on" : "chip ds-chip"}
          aria-pressed=${String(on)}
          aria-label=${title}
          title=${title}
          onClick=${() => onToggle(entry.key)}
        >
          <${StationSymbol} kind=${entry.kind} data=${true} source=${source} size=${11} />${datasetShort(entry.key)}
        </button>`;
      })}
    </span>
  </div>`;
}

/**
 * The chips of the datasets that hold stations, by the class of their providers' sources
 * (each class under its heading where the chips shown hold both), then by provider
 * (words.js `classGroups`: the featured one first, then by country and short name).
 */
function DatasetChips({ entries, filters, scope, onToggle }) {
  const shownOf = (provider) => entries.filter((entry) => entry.provider === provider && offered(entry, filters, scope));
  const providers = [...new Set([...scope.providers, ...entries.map((entry) => entry.provider)])].filter((provider) => shownOf(provider).length);
  if (!providers.length) return null;
  const groups = classGroups(providers, scope.featured);
  const headed = groups.length > 1;
  return html`<div class="ds-filter" role="group" aria-label=${t("stations.list.datasets")}>
    <span class="ds-title">${t("stations.list.datasets")}</span>
    ${groups.map(
      (group) => html`<div class="ds-class" key=${group.cls || "-"} data-class=${group.cls || null}>
        ${headed ? html`<span class="ds-class-title">${sourceClassName(group.cls)}</span>` : null}
        ${countryParts(group.providers).map(
          (part) => html`${part.country ? html`<span class="ds-country">${countryName(part.country)}</span>` : null}
            ${part.providers.map(
              (provider) => html`<${ProviderChips} key=${provider} provider=${provider} entries=${shownOf(provider)} filters=${filters} onToggle=${onToggle} />`,
            )}`,
        )}
      </div>`,
    )}
  </div>`;
}

/**
 * The second line of a station's row: river (or kind, with what a groundwater object or a
 * sea platform is), provider and years of its data, shortened when long, then what never
 * is: inactive, no coordinates.
 */
function StationSub({ station }) {
  const facts = [
    station.river || kindName(station.kind),
    groundwaterKindName(station.groundwater_kind),
    platformTypesName(station.platform_types),
    providerName(station.provider),
    station.first ? `${station.first}–${station.last}` : t("stations.catalog_only"),
  ].filter(Boolean);
  return html`<span class="st-sub">
    <span class="st-facts">${facts.join(" · ")}</span>
    ${station.active ? null : html`<span class="st-flag">· ${t("stations.inactive")}</span>`}
    ${station.lon === null ? html`<span class="st-flag">· <span class="no-loc">${t("stations.list.no_location")}</span></span>` : null}
  </span>`;
}

/**
 * The panel's body.
 *
 * @param {{stations: object[], kinds: string[], classes: string[], filters: object, scope:
 *   object, onFilters: (next: object) => void, selected: string|null, onSelect: (code:
 *   string, options: {fly: boolean}) => void, only?: Set<string>|null, upstream?:
 *   {name: string}|null, onUpstream?: (on: boolean) => void}} props the stations of
 *   prepareStations, the kinds offered (words.js `shownKinds`), the classes of the
 *   stations' sources (words.js `shownClasses`: the class switch shows only with both), the
 *   filters (NO_FILTERS' fields), what the deployment shows (instance.js `scopeOf`), the
 *   filters' handler, the selected station and the selection's handler; while „tylko ta
 *   stacja i wodowskazy powyżej” is on the stations it leaves (`onMap`), the chosen
 *   station's name for the note and what turns the option off
 * @returns {object}
 */
export function StationList({ stations, kinds, classes = [], filters, scope, onFilters, selected, onSelect, only = null, upstream = null, onUpstream }) {
  const [shown, setShown] = useState(PAGE);
  const list = useRef(null);
  const needle = fold(filters.query.trim());
  const found = useMemo(() => stations.filter((station) => matches(station, filters, needle, scope, only)), [stations, filters, needle, scope, only]);
  const datasets = useMemo(() => datasetsOf(stations), [stations]);
  const located = found.filter((station) => station.lon !== null).length;
  const change = (next) => {
    setShown(PAGE);
    if (next.active !== filters.active) rememberActive(next.active);
    // A dataset chosen under another class or kind, or of a provider left out again, is
    // dropped with its chip
    const chosen = (next.datasets || []).filter((key) => {
      const entry = datasets.find((item) => item.key === key);
      return entry && offered(entry, next, scope);
    });
    onFilters({ ...next, datasets: chosen });
  };
  const set = (key) => (value) => change({ ...filters, [key]: value });
  const toggle = (key) => change({ ...filters, datasets: filters.datasets.includes(key) ? filters.datasets.filter((item) => item !== key) : [...filters.datasets, key] });
  const filtered = filters.class !== "all" || filters.kind !== "all" || filters.active || filters.datasets.length > 0 || filters.query.trim() !== "";
  // „N stacji · na mapie N · bez współrzędnych M”, wrapped only between its parts
  const counts = [
    html`<strong>${fmt(found.length)}</strong> ${tn("stations.list.found", found.length)}`,
    t("stations.list.on_map", { n: fmt(located) }),
    t("stations.list.unlocated", { n: fmt(found.length - located) }),
  ];

  // A station chosen on the map or by the address: its row comes into view when listed
  useEffect(() => {
    if (!selected || !list.current) return;
    const item = [...list.current.querySelectorAll("[data-code]")].find((node) => node.dataset.code === selected);
    if (item) reveal(item);
  }, [selected, stations]);

  return html`<div class="station-list">
    <label class="search">
      <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" /><path d="M13 13l4 4" /></svg>
      <input
        type="search"
        placeholder=${t("stations.list.search_placeholder")}
        aria-label=${t("stations.list.search_label")}
        value=${filters.query}
        onInput=${(event) => set("query")(event.target.value)}
      />
    </label>
    <div class="filters">
      ${classes.length > 1
        ? html`<${Seg}
            full
            tiny
            className="classes"
            label=${t("stations.list.class")}
            value=${filters.class}
            onChange=${set("class")}
            items=${["all", ...classes].map((value) => ({ value, label: t(CLASS_LABELS[value]) }))}
          />`
        : null}
      <${Seg}
        full
        tiny
        className=${kinds.length === 3 ? "kinds three" : "kinds"}
        label=${t("stations.list.kind")}
        value=${filters.kind}
        onChange=${set("kind")}
        items=${[...kinds.map((kind) => ({ value: kind, label: t(KIND_LABELS[kind]) })), { value: "all", label: t("stations.list.kind_all") }]}
      />
      <${DatasetChips} entries=${datasets} filters=${filters} scope=${scope} onToggle=${toggle} />
      <div class="check-row">
        <label class="check"><input type="checkbox" checked=${filters.active} onChange=${(event) => set("active")(event.target.checked)} />${t("stations.list.active_only")}</label>
        ${scope.offersOthers
          ? html`<label class="check"><input type="checkbox" checked=${filters.others} onChange=${(event) => set("others")(event.target.checked)} />${t("stations.list.others")}</label>`
          : null}
      </div>
    </div>
    ${upstream
      ? html`<div class="note-box upstream-note" data-part="upstream-only">
          <span>${t("stations.list.upstream_only", { name: upstream.name })}</span>
          <button type="button" class="btn sm" onClick=${() => onUpstream(false)}>${t("stations.list.upstream_off")}</button>
        </div>`
      : null}
    <p class="counts" aria-live="polite">${counts.map((part, index) => html`${index ? " · " : ""}<span class="count">${part}</span>`)}</p>
    ${found.length
      ? html`<ul class="stations" role="list" ref=${list}>
          ${found.slice(0, shown).map(
            (station) => html`<li key=${station.code}>
              <button
                type="button"
                data-code=${station.code}
                class=${station.code === selected ? "st-item sel" : "st-item"}
                aria-current=${station.code === selected ? "true" : undefined}
                onClick=${() => onSelect(station.code, { fly: true })}
              >
                <${StationSymbol} kind=${station.kind} data=${holdsData(station)} active=${station.active} source=${sourceClass(station.provider)} />
                <span class="st-name">${station.name || station.code}</span>
                <code class="st-code">${station.code}</code>
                <${StationSub} station=${station} />
              </button>
            </li>`,
          )}
        </ul>`
      : html`<div class="empty-note">
          <p>${t("stations.list.none")}</p>
          ${filtered ? html`<button type="button" class="btn sm" onClick=${() => change({ ...NO_FILTERS, others: filters.others })}>${t("stations.list.clear")}</button>` : null}
        </div>`}
    ${found.length > shown
      ? html`<button type="button" class="btn sm more" onClick=${() => setShown(shown + PAGE)}>
          ${t("stations.list.more", { count: fmt(Math.min(PAGE, found.length - shown)), rest: fmt(found.length - shown) })}
        </button>`
      : null}
  </div>`;
}
