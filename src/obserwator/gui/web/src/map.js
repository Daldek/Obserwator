// The map (ADR-013 D8, D11): MapLibre GL JS 6 from vendor/ (its module worker is a same-origin
// file, so the CSP keeps `worker-src 'self'`), set up as Archiwista's map views are
// (Archiwista src/archiwista/web/src/maplibre.js). Its base map is one of Nogat's kit
// (nogat/nogat-basemaps.js, Nogat DEV-15.15, DEV-15.19, ADR-040): the entries the deployment
// allows (`basemaps` of api/session, in the catalogue's order), offered by the kit's switcher
// <nogat-basemaps> in the kit's base-map control, the button „Podkład mapy” in the map's
// top-right corner (none without an entry), which keeps the choice in the browser
// (localStorage `nogat-basemap`) and opens on it, else on the catalogue's default
// (OpenFreeMap); the chosen one drawn by the kit's `maplibreBasemap` under the overlays,
// place names in the packaged glyphs and in the page's language where the tiles have
// them (`name:pl` by default). With „bez podkładu”, without any entry allowed, or when
// the chosen one does not answer (the switcher then marks it „Podkład nie odpowiada”),
// the state borders of Poland and Czechia from Obserwator's package (data/*.geojson:
// PRG of GUGiK and RÚIAN of ČÚZK, ADR-018) are the background.
//
// The three views of main.js share it, each with only its own layer:
// - „Stacje”: every located station of the catalogs in hydro.imgw.pl's symbols
//   (symbols.js): a triangle for a hydrological station, a circle for a meteorological
//   one, in the colours hydro.imgw.pl gives a station of each kind in its legend, whoever
//   provides it, the GUI's own brown diamond for groundwater objects (ČHMÚ's bores and
//   springs, ADR-032; PIG-PIB's points, ADR-035) and its own sea-coloured square for sea
//   platforms (Copernicus Marine's, ADR-047), which the legend names only where a catalog
//   holds one (`kinds`); a hollow centre when the data root holds no data of the station
//   (list.js `holdsData`: a series, or a sea platform's profiles), inactive ones faded; the
//   outline tells the class of the station's source (ADR-034): solid
//   for a state service, dashed for any other source, which the legend names
//   only where a catalog holds a station of another source (`classes`);
// - „Pomiary bieżące”: only IMGW-PIB's current measurements (api/current through
//   current.js), hydrological stations filled by their water state and meteorological ones
//   by their precipitation, as hydro.imgw.pl fills them; only those of the kind chosen in
//   the switch „Rodzaj stacji” of the left panel (`kind`);
// - „PMAXTP”: no station and no layer of the PMAXTP grid, only the point picked by a click.
// The selected station is its symbol at 32 px, as on hydro.imgw.pl. No text labels: a
// tooltip names the station and its latest values with their times; a click selects it.
// A selected gauge's CAMELS-PL catchment (ADR-037, catchment.js: `catchment`, given by
// main.js only in „Stacje” and while „Pokaż zlewnię” of the card „Zlewnia” is on) lies
// under the stations: its outline with a light fill, the catchments of the gauges upstream
// faint (a thin outline, no fill), none downstream; the legend then names both. They take
// no pointer: a click inside selects nothing. With „tylko ta stacja i wodowskazy powyżej”
// on, `stations` holds only the chosen station and the gauges upstream of it (main.js).
// Colours come from css/map.css (tokens), read again when the theme changes.
//
// The legend is the kit's <nogat-map-legend> (nogat/nogat-map-legend.js, Nogat DEV-15.19),
// one card in the map's bottom-left corner placed by `maplibreLegendControl`: the heading
// „Legenda” folds it, the fold kept in the browser (localStorage `obserwator/map-legend`),
// folded at the start up to 860 px unless a fold is kept; the parts are the view's symbols
// and notes, the instance's area, a gauge's catchment and the note on the background, each a
// <section data-part> of the kit's rows, rendered here and moved with the element.
//
// The base map's credit, the catalogue's (Polish on every page), is in MapLibre's own
// attribution control, bottom right beside the zoom buttons, as the kit styles it: up to
// 860 px shown when the map opens and folded behind „i” at the first drag; never in the
// view's strip, whose lines are the data's (Nogat DEV-20.5). While the borders are the
// background, the strip carries their lines (`onBorders`). The zoom buttons are the
// page's own, so their names follow the page's language. The map's element keeps the
// MapLibre map as `maplibre`, for a test or a console asking what is drawn.
//
// On an operator's instance (ADR-025, instance.js) the map starts on the instance's box
// (`startBox`: its featured provider's stations, its area or its `start_box`, ADR-048
// D11) unless the address names a station or a PMAXTP point or the map has moved first;
// it draws the outline of the area
// (api/area) over the background and under the stations, and in `clip` stays within the
// area's bounds; the featured provider's stations lie on top and, while „Pokaż
// pozostałych dostawców” is off, the class switch on „Wszystkie” and no dataset chip
// chosen (instance.js `fadesOthers`), the other providers' are drawn smaller and at the
// instance's `others_opacity` (`fade`), and the legend names the featured provider's
// stations apart from „Pozostałe źródła”.

import {
  maplibreBasemap,
  maplibreBasemapControl,
  removeMaplibreBasemap,
  repaintMaplibreBasemap,
} from "../nogat/nogat-basemaps.js";
import { maplibreLegendControl } from "../nogat/nogat-map-legend.js";
import { get } from "./api.js";
import { REFRESH_MS, clock, measuredAt } from "./current.js";
import { has } from "./i18n.js";
import { fmt, html, lang, t, tn, useEffect, useRef, useState } from "./lib.js";
import { holdsData } from "./list.js";
import { boundsLabel } from "./pmaxtp/state.js";
import {
  HEAVY_10_MIN,
  HYDRO_STATES,
  KIND_COLORS,
  METEO_CLASSES,
  SHAPES,
  SYMBOL_PX,
  StationSymbol,
  SymbolIcon,
  drawSymbol,
  hydroState,
  kindShape,
  meteoClass,
} from "./symbols.js";
import { PHONE } from "./ui/sheet.js";
import { useDark } from "./ui/theme.js";
import { SOURCE_CLASSES, groundwaterKindName, kindName, platformTypesName, providerName, sourceClass } from "./words.js";

// The vendored libraries' versions the page names (<meta name="obserwator-vendor">, from
// vendor/vendor.json, gui/_page.py): MapLibre's module and the glyphs are asked for at the
// page's own vendor/ with their version (?v=), an address the server lets the browser keep
// for a year; without the element (index.html served as a plain file) without one.
const VERSIONS = (() => {
  try {
    return JSON.parse(document.querySelector('meta[name="obserwator-vendor"]')?.content || "{}");
  } catch {
    return {};
  }
})();

/** The address of a vendored file, relative to the page, with its library's version. */
function vendored(path) {
  const version = VERSIONS[path.split("/")[0]];
  return `${new URL(`vendor/${path}`, document.baseURI).href}${version ? `?v=${encodeURIComponent(version)}` : ""}`;
}

const GLYPHS = vendored(`glyphs/{fontstack}/{range}.pbf`).replace(/%7B/gi, "{").replace(/%7D/gi, "}");
const BORDERS = ["poland_border_wgs84.geojson", "czechia_border_wgs84.geojson"];
/** Poland and Czechia, the first view. */
const HOME = [
  [12.0, 48.4],
  [24.3, 55.0],
];
const EMPTY = { type: "FeatureCollection", features: [] };
/** The lowest layer above the background (a base map or the borders), which goes under
 * it: the instance's area, then a gauge's catchment and the stations. */
const OVERLAY = "area";
/** The layers of a selected gauge's catchment (ADR-037), drawn in „Stacje” only. */
const CATCHMENT_LAYERS = ["catchment-fill", "catchment-upstream", "catchment-line"];
/** Room around a box the map fits [px]. */
const FIT_PADDING = 16;
/** The symbols are drawn at four times their size, so the selected one (2×) stays sharp. */
const ICON_RATIO = 4;
/** hydro.imgw.pl's 16 px from zoom 7 (where it opens), smaller over the whole of Poland and Czechia. */
const ICON_SIZE = ["interpolate", ["linear"], ["zoom"], 4, 0.6, 6, 0.8, 7, 1];
const SELECTED_SIZE = ["interpolate", ["linear"], ["zoom"], 4, 1.5, 7, 2];
/** A station of a provider beside the featured one while the list asks for no other
 * provider (instance.js `fadesOthers`): ICON_SIZE times FADED_SIZE, its opacity times
 * the instance's `others_opacity`. */
const FADED = ["==", ["get", "dim"], 1];
const FADED_SIZE = 0.7;
const SHRINK = ["case", FADED, FADED_SIZE, 1];
const STATION_SIZE = ["interpolate", ["linear"], ["zoom"], 4, ["*", 0.6, SHRINK], 6, ["*", 0.8, SHRINK], 7, SHRINK];
/** Room the tooltip needs right of and around the pointer [px], else it opens on the other side. */
const TIP_WIDTH = 300;
const TIP_HALF_HEIGHT = 90;

// --- colours from css/map.css ----------------------------------------------------------

function cssColor(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888888";
}

function palette() {
  const out = {};
  for (const name of ["bg", "land", "water", "border", "area", "catchment"]) out[name] = cssColor(`--map-${name}`);
  out.accent = cssColor("--accent");
  out.surface = cssColor("--surface");
  return out;
}

// --- the background: a base map of Nogat's kit or the packaged borders ------------------------

/**
 * The words of the switcher and of its map control in the page's language (the kit's own in
 * Polish) and the labels of the entries the catalog names.
 */
function basemapTexts(entries) {
  const labels = {};
  for (const { id } of entries) {
    const key = `stations.map.basemaps.labels.${id.replace(/-/g, "_")}`;
    if (has(key)) labels[id] = t(key);
  }
  return {
    name: t("stations.map.basemaps.name"),
    none: t("stations.map.basemaps.none"),
    failed: t("stations.map.basemaps.failed"),
    credit: t("stations.map.basemaps.credit"),
    control: t("stations.map.basemaps.control"),
    close: t("stations.map.basemaps.close"),
    labels,
  };
}

/** The packaged borders of Poland and Czechia as one collection, asked for once. */
let bordersData = null;

function loadBorders() {
  bordersData ||= Promise.all(BORDERS.map((name) => fetch(new URL(`data/${name}`, document.baseURI)).then((r) => r.json())))
    .then((parts) => ({ type: "FeatureCollection", features: parts.flatMap((part) => part.features || []) }))
    .catch((error) => {
      bordersData = null;
      throw error;
    });
  return bordersData;
}

/** The borders on the colour of the sea, under the overlays, if `wanted()` still says so once they have loaded. */
async function addBorders(map, colors, wanted) {
  const data = await loadBorders();
  if (!wanted() || map.getSource("borders")) return;
  map.addSource("borders", { type: "geojson", data });
  map.addLayer({ id: "borders-fill", type: "fill", source: "borders", paint: { "fill-color": colors.land }, metadata: { fill: "land" } }, OVERLAY);
  map.addLayer({ id: "borders-line", type: "line", source: "borders", paint: { "line-color": colors.border, "line-width": 1.4 }, metadata: { line: "border" } }, OVERLAY);
  map.setPaintProperty("background", "background-color", colors.water);
}

/** Take the borders off: a base map is the background, on the base map's grey. */
function removeBorders(map, colors) {
  for (const id of ["borders-line", "borders-fill"]) {
    if (map.getLayer(id)) map.removeLayer(id);
  }
  if (map.getSource("borders")) map.removeSource("borders");
  map.setPaintProperty("background", "background-color", colors.bg);
}

/** Repaint the background, the borders, the overlays' outlines and the kit's base map in the theme's colours. */
function paintBackground(map, colors) {
  map.setPaintProperty("background", "background-color", map.getSource("borders") ? colors.water : colors.bg);
  for (const layer of map.getStyle().layers) {
    const meta = layer.metadata || {};
    if (meta.fill) map.setPaintProperty(layer.id, "fill-color", colors[meta.fill]);
    if (meta.line) map.setPaintProperty(layer.id, "line-color", colors[meta.line]);
  }
  repaintMaplibreBasemap(map);
}

// --- the symbols (symbols.js) ----------------------------------------------------------------

/**
 * The image of a station in the view „Stacje”: the shape of its kind, whether it has series
 * and the class of its source, whose outline it draws, never its provider.
 */
function stationIcon(kind, data, source) {
  return `st-${kindShape(kind)}-${data ? 1 : 0}-${source === "other" ? "other" : "state"}`;
}

/** Every image the map draws: its name and look. */
function looks() {
  const out = [];
  for (const kind of Object.keys(SHAPES)) {
    for (const data of [true, false]) {
      for (const source of SOURCE_CLASSES) {
        out.push({ name: stationIcon(kind, data, source), shape: kind, color: KIND_COLORS[kind], hollow: !data, source });
      }
    }
  }
  for (const state of HYDRO_STATES) {
    out.push({ name: `now-hydro-${state.key}-0`, shape: "hydro", color: state.color });
    if (state.ageing) out.push({ name: `now-hydro-${state.key}-1`, shape: "hydro", color: state.color, hollow: true });
  }
  for (const entry of METEO_CLASSES) out.push({ name: `now-meteo-${entry.key}`, shape: "meteo", color: entry.color });
  return out;
}

/** Draw (or redraw for a theme) every image: 16 px tall, at ICON_RATIO pixels per pixel. */
function drawImages(map) {
  const outline = cssColor("--imgw-outline");
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  for (const look of looks()) {
    const box = SHAPES[look.shape];
    const scale = (SYMBOL_PX / box.height) * ICON_RATIO;
    canvas.width = Math.ceil(box.width * scale);
    canvas.height = Math.ceil(box.height * scale);
    context.clearRect(0, 0, canvas.width, canvas.height);
    drawSymbol(context, { ...look, fill: cssColor(look.color), outline }, scale);
    const image = context.getImageData(0, 0, canvas.width, canvas.height);
    if (map.hasImage(look.name)) map.updateImage(look.name, image);
    else map.addImage(look.name, image, { pixelRatio: ICON_RATIO });
  }
}

function point(lon, lat, properties) {
  return { type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties };
}

/** A box [west, south, east, north] as MapLibre's bounds: its south-west and north-east corners. */
function corners([west, south, east, north]) {
  return [
    [west, south],
    [east, north],
  ];
}

/**
 * The features of „Stacje”: the featured provider's stations on top and, while `fade`, the
 * other providers' marked to be drawn smaller and fainter.
 *
 * @param {object[]} stations
 * @param {string|null} featured the instance's featured provider
 * @param {boolean} fade whether the other providers' stations are faded
 */
function stationFeatures(stations, featured, fade) {
  const features = [];
  for (const station of stations) {
    if (station.lon === null || station.lat === null) continue;
    const data = holdsData(station);
    const first = featured !== null && station.provider === featured;
    features.push(
      point(station.lon, station.lat, {
        code: station.code,
        icon: stationIcon(station.kind, data, sourceClass(station.provider)),
        active: station.active ? 1 : 0,
        rank: (first ? 4 : 0) + (data ? 2 : 0) + (station.active ? 1 : 0),
        dim: fade && featured !== null && !first ? 1 : 0,
      }),
    );
  }
  return { type: "FeatureCollection", features };
}

/** The drawing order of the current measurements: meteorological below, the gravest water states on top. */
const HYDRO_RANK = { alarm: 9, warning: 8, high: 7, below: 6, medium: 5, low: 4, unknown: 3, "no-water-state-data": 2 };
const METEO_RANK = { "high-precip": 1.6, precip: 1.4, "no-precip": 1.2, "no-precip-data": 1 };

/** The points of „Pomiary bieżące” of the kind chosen ("all": both). */
function currentFeatures(doc, kind) {
  if (!doc) return EMPTY;
  const features = [];
  for (const row of kind === "hydro" ? [] : doc.meteo) {
    const entry = meteoClass(row.p10, row.p10_at);
    features.push(point(row.lon, row.lat, { code: row.code, icon: `now-meteo-${entry.key}`, rank: METEO_RANK[entry.key] }));
  }
  for (const row of kind === "meteo" ? [] : doc.hydro) {
    const state = hydroState(row.state);
    features.push(point(row.lon, row.lat, { code: row.code, icon: `now-hydro-${state.key}-${state.outdated ? 1 : 0}`, rank: HYDRO_RANK[state.key] - (state.outdated ? 0.5 : 0) }));
  }
  return { type: "FeatureCollection", features };
}

const NONE = ["==", ["get", "code"], ""];

/** The opacity of „Stacje”'s symbols: an inactive station half, a faded one `others` times. */
function stationOpacity(others) {
  return ["*", ["case", ["==", ["get", "active"], 1], 1, 0.5], ["case", FADED, others, 1]];
}

/** The instance's `others_opacity` (api/session); 1 without an instance, which fades nothing. */
function othersOpacity(scope) {
  return scope && scope.instance ? scope.instance.others_opacity : 1;
}

/** The layers of each view; every other layer of these is hidden. */
const VIEW_LAYERS = {
  stations: ["stations", "stations-selected"],
  current: ["current", "current-selected"],
  pmaxtp: ["pmaxtp-ring", "pmaxtp-dot"],
};

function addLayers(map, colors) {
  drawImages(map);
  map.addSource("area", { type: "geojson", data: EMPTY });
  map.addSource("stations", { type: "geojson", data: EMPTY });
  map.addSource("current", { type: "geojson", data: EMPTY });
  map.addSource("pmaxtp", { type: "geojson", data: EMPTY });
  // The instance's area in every view: a faint fill and its outline
  map.addLayer({ id: "area", type: "fill", source: "area", paint: { "fill-color": colors.area, "fill-opacity": 0.06 }, metadata: { fill: "area" } });
  map.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": colors.area, "line-width": 2 }, metadata: { line: "area" } });
  // A selected gauge's catchment under the stations: a light fill, those upstream faint
  // over it (a thin outline, no fill) and its own outline on top
  map.addSource("catchment", { type: "geojson", data: EMPTY });
  map.addSource("catchment-upstream", { type: "geojson", data: EMPTY });
  const hidden = { visibility: "none" };
  map.addLayer({ id: "catchment-fill", type: "fill", source: "catchment", layout: hidden, paint: { "fill-color": colors.catchment, "fill-opacity": 0.12 }, metadata: { fill: "catchment" } });
  map.addLayer({
    id: "catchment-upstream",
    type: "line",
    source: "catchment-upstream",
    layout: hidden,
    paint: { "line-color": colors.catchment, "line-width": 0.8, "line-opacity": 0.5 },
    metadata: { line: "catchment" },
  });
  map.addLayer({ id: "catchment-line", type: "line", source: "catchment", layout: hidden, paint: { "line-color": colors.catchment, "line-width": 2 }, metadata: { line: "catchment" } });
  const symbols = (id, source, { size = ICON_SIZE, filter = null, paint = {} } = {}) => ({
    id,
    type: "symbol",
    source,
    ...(filter ? { filter } : {}),
    layout: {
      visibility: "none",
      "icon-image": ["get", "icon"],
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
      "icon-size": size,
      "symbol-sort-key": ["get", "rank"],
    },
    paint,
  });
  map.addLayer(symbols("stations", "stations", { size: STATION_SIZE, paint: { "icon-opacity": stationOpacity(1) } }));
  map.addLayer(symbols("stations-selected", "stations", { size: SELECTED_SIZE, filter: NONE }));
  map.addLayer(symbols("current", "current"));
  map.addLayer(symbols("current-selected", "current", { size: SELECTED_SIZE, filter: NONE }));
  map.addLayer({
    id: "pmaxtp-ring",
    type: "circle",
    source: "pmaxtp",
    layout: { visibility: "none" },
    paint: { "circle-radius": 11, "circle-color": "rgba(0, 0, 0, 0)", "circle-stroke-color": colors.accent, "circle-stroke-width": 3 },
  });
  map.addLayer({
    id: "pmaxtp-dot",
    type: "circle",
    source: "pmaxtp",
    layout: { visibility: "none" },
    paint: { "circle-radius": 3.5, "circle-color": colors.accent, "circle-stroke-color": colors.surface, "circle-stroke-width": 1.5 },
  });
}

function repaintLayers(map, colors) {
  drawImages(map);
  map.setPaintProperty("pmaxtp-ring", "circle-stroke-color", colors.accent);
  map.setPaintProperty("pmaxtp-dot", "circle-color", colors.accent);
  map.setPaintProperty("pmaxtp-dot", "circle-stroke-color", colors.surface);
}

/**
 * The map.
 *
 * @param {{stations: object[], byCode: Map<string, object>, kinds: string[], classes: string[],
 *   selected: string|null, catchment: object|null, fly: {code: string, n: number}|null,
 *   view: "stations"|"current"|"pmaxtp",
 *   current: {doc: object|null, error: Error|null, loading: boolean}, kind: string,
 *   pick: {lat: number, lon: number}|null, pickFly: {n: number}|null,
 *   onBorders: (drawn: boolean) => void,
 *   session: object|null, scope: object|null, fade: boolean,
 *   startBox: number[]|null, onSelect: (code: string) => void,
 *   onPick: (point: {lat: number, lon: number}) => void}} props
 *   the stations drawn in „Stacje” (already filtered), all stations by code (the tooltip),
 *   the kinds the legend names (words.js `shownKinds`), the classes of the stations' sources
 *   (words.js `shownClasses`: the legend explains the outlines where a station of another
 *   source is held), the selected one, its catchment (api/catchments/{code}, null for none),
 *   a request to fly to a station, the view, the current
 *   measurements (current.js) and the kind of those drawn ("all", "hydro" or "meteo": the
 *   list's filter), the point picked for PMAXTP and a request to fly to it,
 *   whether the packaged borders are the background, api/session (null until it
 *   answers: its `basemaps`, the entries the switcher offers), what the deployment shows
 *   (instance.js `scopeOf`, null until
 *   the session answers: the instance's featured provider and area), whether the other
 *   providers' stations are faded, the instance's start box [west, south, east, north]
 *   (null: none, or the address names a place), the selection's and the pick's handlers
 * @returns {object} the map with its legend and its zoom buttons
 */
export function StationMap({ stations, byCode, kinds, classes, selected, catchment, fly, view, current, kind = "all", pick, pickFly, onBorders, session, scope, fade, startBox, onSelect, onPick }) {
  const box = useRef(null);
  const mapRef = useRef(null);
  const handlers = useRef({});
  handlers.current = { onSelect, onPick, view };
  // Whether the map has moved since it started (the person, a fly): an instance's start
  // box no longer applies
  const settled = useRef(false);
  const [ready, setReady] = useState(false);
  const [failure, setFailure] = useState(null);
  // "pending" until the chosen base map is drawn or the borders are the background;
  // then "basemap", "borders" (no base map chosen or allowed) or "failed" (the chosen one
  // does not answer: the borders instead)
  const [background, setBackground] = useState("pending");
  // The id of the base map shown (the switcher's value, "none" for „bez podkładu”), null
  // until the session names the entries; each choice counts, so one that failed is asked
  // again when chosen again; the ids marked „Podkład nie odpowiada”
  const [chosen, setChosen] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState([]);
  // Whether the borders are still wanted when their files arrive
  const wantBorders = useRef(false);
  const [tip, setTip] = useState(null);
  // The kit's switcher, made once: the base-map control holds it once the map starts, and
  // it tells the base map the map opens on before; the legend's element, rendered by
  // `Legend` and moved into the legend control as the map starts
  const switcher = useRef(null);
  switcher.current ||= document.createElement("nogat-basemaps");
  const legend = useRef(null);
  const dark = useDark();
  const rows = current.doc;
  const entries = session ? session.basemaps || [] : undefined;
  const entryIds = entries ? entries.map((entry) => entry.id).join(",") : undefined;
  const featured = scope ? scope.featured : null;
  const others = othersOpacity(scope);
  const area = scope && scope.instance ? scope.instance.area : null;
  const outline = area ? area.outline : null;
  const bounds = area ? area.bounds : null;

  useEffect(() => {
    let live = true;
    let map = null;
    const element = box.current;
    import(vendored("maplibre-gl/maplibre-gl.mjs"))
      .then((maplibre) => {
        if (!live) return;
        const colors = palette();
        map = new maplibre.Map({
          container: element,
          style: { version: 8, glyphs: GLYPHS, sources: {}, layers: [{ id: "background", type: "background", paint: { "background-color": colors.bg } }] },
          bounds: HOME,
          fitBoundsOptions: { padding: FIT_PADDING },
          // The base map's credit, folded behind „i” at the first drag up to 860 px
          // (nogat-basemaps.css)
          attributionControl: { compact: matchMedia(PHONE).matches },
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
          maxPitch: 0,
          renderWorldCopies: false,
          locale: { "Map.Title": t("stations.map.label"), "AttributionControl.ToggleAttribution": t("stations.map.basemaps.credit") },
        });
        map.touchZoomRotate.disableRotation();
        map.keyboard.disableRotation();
        // The map's corners (Nogat DEV-15.19): the base-map control top right, the legend
        // bottom left
        map.addControl(maplibreBasemapControl(switcher.current), "top-right");
        map.addControl(maplibreLegendControl(legend.current), "bottom-left");
        Object.defineProperty(element, "maplibre", { value: map, configurable: true });
        // The person's own move (a drag, the wheel, a key, a pinch, the zoom buttons) settles
        // the map, as a fly does (below); a resize of the page does not
        const settle = (event) => {
          if (event.type === "zoomstart" || event.originalEvent) settled.current = true;
        };
        map.on("movestart", settle);
        map.on("zoomstart", settle);
        // With a listener MapLibre logs nothing itself: a tile or a glyph range that does
        // not load leaves the map as it is (a base map none of whose first tiles loads
        // gives way to the borders, below); anything else is a fault of this page
        map.on("error", (event) => {
          if (!event.sourceId) console.warn(event.error);
        });
        map.once("load", () => {
          if (!live) return;
          addLayers(map, colors);
          // A point of the view shown; MapLibre answers a hidden layer's symbols for a
          // moment after the view changes, and those are not there to point at
          const pointed = (event) => {
            const feature = event.features && event.features[0];
            if (!feature) return null;
            const layer = feature.layer.id.startsWith("current") ? "current" : "stations";
            return layer === handlers.current.view ? { code: feature.properties.code, layer } : null;
          };
          const show = (event) => {
            const found = pointed(event);
            if (!found) return;
            map.getCanvas().style.cursor = "pointer";
            setTip({ x: event.point.x, y: event.point.y, ...found });
          };
          const hide = () => {
            map.getCanvas().style.cursor = handlers.current.view === "pmaxtp" ? "crosshair" : "";
            setTip(null);
          };
          for (const id of [...VIEW_LAYERS.stations, ...VIEW_LAYERS.current]) {
            map.on("mousemove", id, show);
            map.on("mouseleave", id, hide);
            map.on("click", id, (event) => {
              const found = pointed(event);
              if (found) handlers.current.onSelect(found.code);
            });
          }
          // „PMAXTP”: the stations are hidden, a click anywhere picks the point
          map.on("click", (event) => {
            if (handlers.current.view === "pmaxtp") handlers.current.onPick({ lat: event.lngLat.lat, lon: event.lngLat.lng });
          });
          mapRef.current = map;
          setReady(true);
        });
      })
      .catch((error) => {
        if (live) setFailure(error);
      });
    return () => {
      live = false;
      if (map) map.remove();
      delete element.maplibre;
      mapRef.current = null;
    };
  }, []);

  // The switcher's entries and words; the base map the map opens on, once the session
  // names the entries: the choice kept in the browser while it is offered, else the
  // catalogue's default, else „bez podkładu”
  useEffect(() => {
    if (entryIds === undefined) return;
    switcher.current.texts = basemapTexts(entries);
    switcher.current.entries = entries;
  }, [entryIds, lang()]);
  useEffect(() => {
    if (entryIds !== undefined) setChosen(switcher.current.value);
  }, [entryIds]);
  useEffect(() => {
    if (chosen !== null) switcher.current.value = chosen;
  }, [entryIds, chosen]);
  useEffect(() => {
    for (const id of failed) switcher.current.fail(id);
  }, [entryIds, failed]);

  // A person's choice in the switcher (the kit keeps it in the browser)
  useEffect(() => {
    const element = switcher.current;
    const changed = (event) => {
      const id = event.detail.id;
      setFailed((ids) => ids.filter((other) => other !== id));
      setChosen(id);
      setAttempt((n) => n + 1);
    };
    element.addEventListener("change", changed);
    return () => element.removeEventListener("change", changed);
  }, []);

  // The background: the chosen base map under the overlays (the kit's `maplibreBasemap`,
  // drawn again in the page's language), else the borders; a base map whose TileJSON or
  // first tiles fail gives way to the borders and is marked in the switcher. While the
  // next one loads, the background shown stays and says so.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || chosen === null) return undefined;
    const borders = (state) => {
      wantBorders.current = true;
      setBackground(state);
      addBorders(map, palette(), () => wantBorders.current).catch((error) => console.warn(error));
    };
    const entry = entries.find((candidate) => candidate.id === chosen);
    if (!entry) {
      removeMaplibreBasemap(map);
      borders("borders");
      return undefined;
    }
    let live = true;
    const onFailure = (id) => {
      if (!live) return;
      setFailed((ids) => (ids.includes(id) ? ids : [...ids, id]));
      borders("failed");
    };
    maplibreBasemap(entry, { map, glyphs: GLYPHS, locale: lang(), before: OVERLAY, onFailure }).then(
      () => {
        if (!live) return;
        wantBorders.current = false;
        removeBorders(map, palette());
        setBackground("basemap");
      },
      // A failure has called onFailure; a call overtaken by a later one draws nothing
      () => {},
    );
    return () => {
      live = false;
    };
  }, [ready, chosen, attempt, entryIds, lang()]);

  // The instance: in `clip` the map stays within the area's bounds; it starts on
  // the instance's box unless it has moved before the session answered
  const startKey = startBox ? startBox.join(",") : "";
  const boundsKey = bounds ? bounds.join(",") : "";
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    if (bounds) map.setMaxBounds(corners(bounds));
    if (startBox && !settled.current) {
      settled.current = true;
      map.fitBounds(corners(startBox), { padding: FIT_PADDING, animate: false });
    }
  }, [ready, startKey, boundsKey]);

  // The outline of the instance's area, asked for once
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !outline) return undefined;
    let live = true;
    get(outline).then(
      (feature) => {
        if (live) map.getSource("area").setData(feature);
      },
      (error) => console.warn(error),
    );
    return () => {
      live = false;
    };
  }, [ready, outline]);

  // The view: only its own layers are shown
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    for (const [name, ids] of Object.entries(VIEW_LAYERS)) {
      for (const id of ids) map.setLayoutProperty(id, "visibility", name === view ? "visible" : "none");
    }
    for (const id of CATCHMENT_LAYERS) map.setLayoutProperty(id, "visibility", view === "stations" ? "visible" : "none");
    map.getCanvas().style.cursor = view === "pmaxtp" ? "crosshair" : "";
    // The canvas is a landmark of its own (MapLibre's role="region"): named by what it shows
    map.getCanvas().setAttribute("aria-label", view === "pmaxtp" ? t("shell.map_pmaxtp") : t("stations.map.label"));
    setTip(null);
  }, [ready, view, lang()]);

  // The stations of „Stacje”
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.getSource("stations").setData(stationFeatures(stations, featured, fade));
  }, [ready, stations, featured, fade]);

  // The opacity of the stations faded beside the featured provider (the instance's)
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.setPaintProperty("stations", "icon-opacity", stationOpacity(others));
  }, [ready, others]);

  // The points of „Pomiary bieżące” of the kind chosen
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.getSource("current").setData(currentFeatures(rows, kind));
  }, [ready, rows, kind]);

  // The point of „PMAXTP”
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.getSource("pmaxtp").setData(pick ? { type: "FeatureCollection", features: [point(pick.lon, pick.lat, {})] } : EMPTY);
  }, [ready, pick && pick.lat, pick && pick.lon]);

  // The selected station, drawn at 32 px
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const filter = ["==", ["get", "code"], selected || ""];
    map.setFilter("stations-selected", filter);
    map.setFilter("current-selected", filter);
  }, [ready, selected]);

  // The selected gauge's catchment and those upstream (ADR-037)
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.getSource("catchment").setData(catchment ? catchment.map.catchment : EMPTY);
    map.getSource("catchment-upstream").setData(catchment ? catchment.map.upstream : EMPTY);
  }, [ready, catchment]);

  // Fly to a station chosen from the list or named by the address
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !fly) return;
    const station = byCode.get(fly.code);
    if (!station || station.lon === null) return;
    settled.current = true;
    map.flyTo({ center: [station.lon, station.lat], zoom: Math.max(map.getZoom(), 9), duration: 900 });
  }, [ready, fly, byCode]);

  // Fly to a PMAXTP point typed in the form
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !pickFly || !pick) return;
    settled.current = true;
    map.flyTo({ center: [pick.lon, pick.lat], zoom: Math.max(map.getZoom(), 8), duration: 900 });
  }, [ready, pickFly]);

  // The theme's colours
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const colors = palette();
    paintBackground(map, colors);
    repaintLayers(map, colors);
  }, [ready, dark]);

  // The canvas's name and the name of the credit's „i” in the page's language (MapLibre
  // names its controls once, as the map starts)
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.getCanvas().setAttribute("aria-label", t("stations.map.label"));
    const toggle = map.getContainer().querySelector(".maplibregl-ctrl-attrib-button");
    if (toggle) {
      toggle.title = t("stations.map.basemaps.credit");
      toggle.setAttribute("aria-label", t("stations.map.basemaps.credit"));
    }
  }, [ready, lang()]);

  let tipBody = null;
  if (tip && tip.layer === "current" && rows) {
    const hydro = rows.hydro.find((row) => row.code === tip.code);
    const meteo = hydro ? null : rows.meteo.find((row) => row.code === tip.code);
    if (hydro) tipBody = html`<${HydroTip} row=${hydro} station=${byCode.get(tip.code)} />`;
    else if (meteo) tipBody = html`<${MeteoTip} row=${meteo} station=${byCode.get(tip.code)} />`;
  } else if (tip && byCode.get(tip.code)) {
    tipBody = html`<${StationTip} station=${byCode.get(tip.code)} />`;
  }
  const bordersDrawn = background === "borders" || background === "failed";
  useEffect(() => onBorders(bordersDrawn), [bordersDrawn]);
  return html`<div class="map-wrap">
    <div class="map-stage">
      <div class="map" ref=${box}></div>
      ${failure
        ? html`<div class="map-failure" role="status">
            <strong>${t("stations.map.failure")}</strong>. ${t("stations.map.failure_rest")}
            <span class="map-failure-reason">MapLibre: ${failure.message || String(failure)}</span>
          </div>`
        : null}
      ${tipBody ? html`<${Tip} x=${tip.x} y=${tip.y} stage=${box.current}>${tipBody}</${Tip}>` : null}
      <${Legend}
        home=${legend}
        view=${view}
        background=${background}
        current=${current}
        scope=${scope}
        fade=${fade}
        area=${area !== null}
        kinds=${kinds}
        classes=${classes}
        catchment=${view === "stations" ? catchment : null}
      />
      ${ready ? html`<${ZoomButtons} map=${mapRef.current} />` : null}
    </div>
  </div>`;
}

/** The tooltip at the pointer, turned to the side with room. */
function Tip({ x, y, stage, children }) {
  const width = stage ? stage.clientWidth : Infinity;
  const height = stage ? stage.clientHeight : Infinity;
  const classes = ["map-tip", x > width - TIP_WIDTH ? "west" : "", y < TIP_HALF_HEIGHT ? "below" : y > height - TIP_HALF_HEIGHT ? "above" : ""].filter(Boolean).join(" ");
  return html`<div class=${classes} style=${{ left: `${x}px`, top: `${y}px` }} role="tooltip">${children}</div>`;
}

/** The page's zoom buttons, bottom right (Nogat design/README.md). */
function ZoomButtons({ map }) {
  const [zoom, setZoom] = useState(() => map.getZoom());
  useEffect(() => {
    const update = () => setZoom(map.getZoom());
    map.on("zoomend", update);
    return () => map.off("zoomend", update);
  }, [map]);
  return html`<div class="map-zoom" role="group" aria-label=${t("stations.map.zoom")}>
    <button type="button" title=${t("stations.map.zoom_in")} aria-label=${t("stations.map.zoom_in")} disabled=${zoom >= map.getMaxZoom()} onClick=${() => map.zoomIn()}>
      <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4.5v11M4.5 10h11" /></svg>
    </button>
    <button type="button" title=${t("stations.map.zoom_out")} aria-label=${t("stations.map.zoom_out")} disabled=${zoom <= map.getMinZoom()} onClick=${() => map.zoomOut()}>
      <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 10h11" /></svg>
    </button>
  </div>`;
}

/**
 * A station of „Stacje”: its name, river, code, provider, kind (a groundwater object's and a
 * sea platform's also what it is) and the years of its series, or of a sea platform's
 * profiles where the data root holds only those.
 */
function StationTip({ station }) {
  const facts = [
    providerName(station.provider),
    kindName(station.kind),
    groundwaterKindName(station.groundwater_kind),
    platformTypesName(station.platform_types),
    station.active ? null : t("stations.inactive"),
  ].filter(Boolean);
  const years = station.first ? `${station.first}–${station.last}` : null;
  return html`
    <strong>${station.name || station.code}</strong>
    ${station.river ? html`<span>${station.river}</span>` : null}
    <span class="muted"><code>${station.code}</code> · ${facts.join(" · ")}</span>
    <span class="muted">${years ? t(station.datasets.length ? "stations.tip.series" : "stations.tip.profiles", { years }) : t("stations.catalog_only")}</span>
  `;
}

/** A value with its unit and the time of its measurement, or nothing without a value; a
 * date of another year has its year. A stale value (`current hydro`'s `flow_stale`) is
 * struck through and says so. */
function Reading({ label, value, digits = 0, unit, at, stale = false }) {
  if (value === null || value === undefined) return null;
  const year = Boolean(at) && !String(at).startsWith(String(new Date().getUTCFullYear()));
  return html`<span class=${stale ? "tip-value stale" : "tip-value"}>${label}: <strong>${fmt(value, digits)} ${unit}</strong>${at ? html` <span class="muted">${measuredAt(at, { year })}</span>` : null}${stale ? html` <span class="stale-note">${t("stations.tip.flow_stale")}</span>` : null}</span>`;
}

function HydroTip({ row, station }) {
  const state = hydroState(row.state);
  return html`
    <strong>${(station && station.name) || row.name || row.code}</strong>
    ${row.river ? html`<span>${row.river}</span>` : null}
    <span class="muted"><code>${row.code}</code> · ${providerName("IMGW")} · ${kindName("hydro")}</span>
    <span class="tip-class"><${SymbolIcon} shape="hydro" color=${state.color} hollow=${state.outdated} size=${13} />${state.label}${state.outdated ? ` ${t("stations.tip.outdated")}` : ""}</span>
    <${Reading} label=${t("stations.tip.water_level")} value=${row.h} unit="cm" at=${row.h_at} />
    <${Reading} label=${t("stations.tip.discharge")} value=${row.q} digits=${row.q !== null && row.q < 10 ? 2 : 1} unit="m³/s" at=${row.q_at} stale=${row.q_stale === true} />
    <${Reading} label=${t("stations.tip.water_temperature")} value=${row.t} digits=${1} unit="°C" at=${row.t_at} />
    ${row.h === null && row.q === null && row.t === null ? html`<span class="muted">${t("stations.tip.no_values")}</span>` : null}
  `;
}

function MeteoTip({ row, station }) {
  const entry = meteoClass(row.p10, row.p10_at);
  return html`
    <strong>${(station && station.name) || row.name || row.code}</strong>
    <span class="muted"><code>${row.code}</code> · ${providerName("IMGW")} · ${kindName("meteo")}</span>
    <span class="tip-class"><${SymbolIcon} shape="meteo" color=${entry.color} size=${13} />${entry.label}${entry.note ? ` (${entry.note})` : ""}</span>
    <${Reading} label=${t("stations.tip.precipitation")} value=${row.p10} digits=${1} unit="mm" at=${row.p10_at} />
    <${Reading} label=${t("stations.tip.air_temperature")} value=${row.t} digits=${1} unit="°C" at=${row.t_at} />
    <${Reading} label=${t("stations.tip.wind")} value=${row.wind} digits=${1} unit="m/s" at=${row.wind_at} />
    <${Reading} label=${t("stations.tip.humidity")} value=${row.rh} unit="%" at=${row.rh_at} />
  `;
}

/** The fold of the legend the browser keeps (the kit's `storage-key`). */
const LEGEND_KEY = "obserwator/map-legend";

/**
 * A part of the legend (the kit's <section data-part>): `label` its subheading, none
 * without; `wide` asks for the kit's wider card above 860 px.
 */
function part(id, children, { label = null, wide = false } = {}) {
  return html`<section key=${id} data-part=${id} data-label=${label ?? undefined} data-wide=${wide ? "" : undefined}>${children}</section>`;
}

/**
 * A station's symbol of size `size` for each kind named, each with its name; `source` the
 * class of the sources whose outline they draw (null: a service's solid outline).
 */
function KindItems({ kinds, source = null, opacity = null, size = 14 }) {
  return kinds.map(
    (kind) => html`<li class="nogat-legend-row" key=${kind}><${SymbolIcon} shape=${kind} color=${KIND_COLORS[kind]} source=${source} opacity=${opacity} size=${size} className="st-sym" />${kindName(kind)}</li>`,
  );
}

/** The outline of each class of sources (ADR-034): a state service's solid, another source's dashed. */
function ClassItems() {
  return html`<ul class="legend-list legend-classes">
    <li class="nogat-legend-row"><${StationSymbol} kind="hydro" data=${true} source="state" />${t("stations.legend.source_state")}</li>
    <li class="nogat-legend-row"><${StationSymbol} kind="hydro" data=${true} source="other" />${t("stations.legend.source_other")}</li>
  </ul>`;
}

/**
 * The parts of „Stacje”: one symbol per kind of station named (groundwater and sea only
 * where a catalog holds such a station, each with the note that its symbol is the GUI's own),
 * whoever provides it, and where a catalog holds a station of another source the outline of
 * each class of sources, every symbol drawn with the outline of the one class
 * held, else a state service's. While the other providers' stations are faded beside the
 * featured one (`fade`), the featured provider's stations are one part, „Stacje:
 * <provider>”, and, while another provider is shown, „Pozostałe źródła” another, drawn as
 * the map draws them (smaller, at the instance's `others_opacity`, dashed where every one of
 * them is another source), then the marks of every station; no word of a view the instance
 * does not serve.
 *
 * @param {{scope: object|null, fade: boolean, kinds: string[], classes: string[]}} props
 *   what the deployment shows (null until the session answers), whether the other
 *   providers' stations are faded, the kinds named (words.js `shownKinds`) and the classes
 *   of the stations' sources (words.js `shownClasses`)
 * @returns {object[]} the parts
 */
function stationsParts({ scope, fade, kinds, classes = [] }) {
  const featured = fade && scope ? scope.featured : null;
  const rest = featured ? scope.providers.filter((id) => id !== featured && !scope.hidden.includes(id)) : [];
  const only = classes.length === 1 ? classes[0] : null;
  const marks = html`<li class="nogat-legend-row"><${StationSymbol} kind="hydro" data=${false} source=${only} />${t("stations.catalog_only")}</li>
    <li class="nogat-legend-row"><${StationSymbol} kind="hydro" data=${true} active=${false} source=${only} />${t("stations.legend.inactive")}</li>
    <li class="nogat-legend-row"><${StationSymbol} kind="hydro" data=${true} source=${only} size=${24} />${t("stations.legend.selected")}</li>`;
  const outlines = classes.includes("other") ? html`<${ClassItems} />` : null;
  const note = html`<p class="nogat-legend-note">${t(!scope || scope.views.includes("current") ? "stations.legend.stations_note" : "stations.legend.symbols_note")}</p>
    ${kinds.includes("groundwater") ? html`<p class="nogat-legend-note">${t("stations.legend.groundwater_note")}</p>` : null}
    ${kinds.includes("sea") ? html`<p class="nogat-legend-note">${t("stations.legend.sea_note")}</p>` : null}`;
  if (!featured) {
    return [part("stations", html`<ul class="legend-list two"><${KindItems} kinds=${kinds} source=${only} />${marks}</ul>${outlines}${note}`, { wide: true })];
  }
  const restSource = rest.length && rest.every((id) => sourceClass(id) === "other") ? "other" : null;
  return [
    part("featured", html`<ul class="legend-list two"><${KindItems} kinds=${kinds} source=${sourceClass(featured)} /></ul>`, {
      label: t("stations.legend.featured", { provider: providerName(featured) }),
      wide: true,
    }),
    rest.length
      ? part("others", html`<ul class="legend-list two"><${KindItems} kinds=${kinds} source=${restSource} opacity=${othersOpacity(scope)} size=${Number((14 * FADED_SIZE).toFixed(1))} /></ul>`, {
          label: t("stations.legend.others"),
          wide: true,
        })
      : null,
    part("marks", html`<ul class="legend-list two">${marks}</ul>${outlines}${note}`, { wide: true }),
  ];
}

/** The words of a snapshot of api/current ("states", "hydro", "meteo"), its name when unknown. */
function sourceName(name) {
  return has(`stations.source.${name}`) ? t(`stations.source.${name}`) : name;
}

/** The parts of „Pomiary bieżące”: the water states, then the precipitation classes with the snapshot's state. */
function currentParts({ current }) {
  const doc = current.doc;
  const snapshots = doc ? Object.entries(doc.snapshots) : [];
  const times = snapshots.map(([, snap]) => snap.fetched_at).filter(Boolean).sort();
  const hydro = html`<ul class="legend-list">
      ${HYDRO_STATES.map(
        (state) => html`<li class="nogat-legend-row" key=${state.key}>
          <${SymbolIcon} shape="hydro" color=${state.color} size=${13} />
          ${state.ageing ? html`<${SymbolIcon} shape="hydro" color=${state.color} hollow=${true} size=${13} />` : html`<i class="legend-gap"></i>`}
          ${t(state.text)}
        </li>`,
      )}
    </ul>
    <p class="nogat-legend-note">${t("stations.legend.hydro_note")}</p>`;
  const meteo = html`<ul class="legend-list">
      ${METEO_CLASSES.map(
        (entry) => html`<li class="nogat-legend-row" key=${entry.key}>
          <${SymbolIcon} shape="meteo" color=${entry.color} size=${13} />${t(entry.text)}${entry.key === "high-precip" ? ` (≥ ${fmt(HEAVY_10_MIN, 1)} mm)` : ""}
        </li>`,
      )}
    </ul>
    <p class="nogat-legend-note">${t("stations.legend.meteo_note")}</p>
    <div class="legend-status" aria-live="polite">
      ${current.loading && !doc ? html`<p class="nogat-legend-note">${t("stations.legend.loading")}</p>` : null}
      ${doc && times.length
        ? html`<p class="nogat-legend-note">
            ${t("stations.legend.snapshot", {
              time: clock(times[times.length - 1]),
              hydro: tn("stations.legend.hydro_count", doc.hydro.length),
              meteo: tn("stations.legend.meteo_count", doc.meteo.length),
              minutes: fmt(REFRESH_MS / 60000),
            })}
          </p>`
        : null}
      ${snapshots
        .filter(([, snap]) => snap.error)
        .map(([name, snap]) => html`<p class="nogat-legend-note bad-text" key=${name}>${sourceName(name)}: ${snap.error}</p>`)}
      ${current.error
        ? html`<p class="nogat-legend-note bad-text">${current.error.message}${doc ? ` ${t("stations.legend.last_snapshot")}` : ""}</p>`
        : null}
    </div>`;
  return [
    part("hydro", hydro, { label: t("stations.legend.hydro_title"), wide: true }),
    part("meteo", meteo, { label: t("stations.legend.meteo_title"), wide: true }),
  ];
}

/** The part of „PMAXTP”: the point picked. */
function pmaxtpParts() {
  return [
    part(
      "pmaxtp",
      html`<ul class="legend-list"><li class="nogat-legend-row"><i class="pick-ring"></i>${t("stations.legend.pick")}</li></ul>
        <p class="nogat-legend-note">${t("stations.legend.pmaxtp_note", { bounds: boundsLabel() })}</p>`,
    ),
  ];
}

/**
 * The map's legend, the kit's <nogat-map-legend> (Nogat DEV-15.19): the view's parts, the
 * instance's area, while „Stacje” draws a catchment its outline and those upstream (when
 * there are any), and a note while the borders are the background. The element is rendered
 * here, in a home of its own, and the map's legend control (`maplibreLegendControl`) moves
 * it into the map's bottom-left corner as the map starts; without a map it stays at home,
 * in the same corner. The kit folds it and keeps the fold under `LEGEND_KEY`.
 *
 * @param {object} props `home` the ref the element is given, the rest as StationMap's
 */
function Legend({ home, view, background, current, scope, fade, area, kinds, classes, catchment }) {
  const parts = view === "current" ? currentParts({ current }) : view === "pmaxtp" ? pmaxtpParts() : stationsParts({ scope, fade, kinds, classes });
  return html`<div class="map-legend-home">
    <nogat-map-legend ref=${home} storage-key=${LEGEND_KEY} texts=${{ title: t("stations.legend.title") }}>
      ${parts}
      ${area ? part("area", html`<ul><li class="nogat-legend-row"><span class="nogat-legend-swatch legend-area"></span>${t("stations.legend.area")}</li></ul>`) : null}
      ${catchment
        ? part(
            "catchment",
            html`<ul>
              <li class="nogat-legend-row"><span class="nogat-legend-swatch legend-catchment"></span>${t("stations.legend.catchment")}</li>
              ${catchment.upstream.length ? html`<li class="nogat-legend-row"><span class="nogat-legend-swatch legend-upstream"></span>${t("stations.legend.upstream")}</li>` : null}
            </ul>`,
          )
        : null}
      ${background === "borders" || background === "failed"
        ? part("background", html`<p class="nogat-legend-note">${t(background === "borders" ? "stations.legend.borders" : "stations.legend.basemap_failed")}</p>`)
        : null}
    </nogat-map-legend>
  </div>`;
}
