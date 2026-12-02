// The view in the address (plan D10): `?station=<code>&section=<id>`, the view
// (`view=current` for „Pomiary bieżące”, `view=pmaxtp` for „PMAXTP”; none for „Stacje”),
// the PMAXTP point (`lat`, `lon` at four decimals, `method=AMP` when not POT) and, with a
// station, the choices of the card „Zlewnia” (ADR-037 erratum of 2026-11-30):
// `catchment=0` while „Pokaż zlewnię” is off, `upstream=1` while „tylko ta stacja i
// wodowskazy powyżej” is on; each written only when it differs from the default, with
// history.replaceState so a copied link reopens the same view. Other parameters (e.g.
// `nogat=1`) are kept.
//
// A card's former id is a permanent alias of its id (ADR-042, Nogat DEV-2.6, ECO-101):
// until 3.5.0 ten cards had Polish ids, and a link written then names one
// (`?station=149190310&section=dane`); readAddress reads it as the card's id, which
// writeAddress then puts into the address. An alias is never written, never offered in a
// link and never removed.

/** The views of the map's bar; the first is the default, which the address leaves out. */
export const VIEWS = ["stations", "current", "pmaxtp"];

/** The cards' former ids (until 3.5.0) and their ids: lead cards, then meteorological analyses. */
const SECTION_ALIASES = {
  stacja: "info",
  dane: "data",
  teraz: "current",
  zlewnia: "catchment",
  pobierz: "download",
  opady: "precipitation",
  susze: "drought",
  temperatura: "temperature",
  snieg: "snow",
  trendy: "trends",
};

/** The card the address names: its id, also when the address gives its former id. */
function sectionOf(id) {
  return id && Object.hasOwn(SECTION_ALIASES, id) ? SECTION_ALIASES[id] : id || null;
}

/**
 * The view the address names.
 *
 * @returns {{station: string|null, section: string|null, view: "stations"|"current"|"pmaxtp",
 *   point: {lat: number, lon: number}|null, method: "POT"|"AMP", catchment: boolean,
 *   upstream: boolean}} `catchment` whether the chosen gauge's catchment is shown (on
 *   unless `catchment=0`), `upstream` whether only the chosen station and the gauges
 *   upstream of it are (`upstream=1`)
 */
export function readAddress() {
  const params = new URLSearchParams(window.location.search);
  const lat = Number.parseFloat(params.get("lat") || "");
  const lon = Number.parseFloat(params.get("lon") || "");
  const view = params.get("view");
  return {
    station: params.get("station") || null,
    section: sectionOf(params.get("section")),
    view: VIEWS.includes(view) ? view : VIEWS[0],
    point: Number.isFinite(lat) && Number.isFinite(lon) ? { lat, lon } : null,
    method: params.get("method") === "AMP" ? "AMP" : "POT",
    catchment: params.get("catchment") !== "0",
    upstream: params.get("upstream") === "1",
  };
}

/**
 * Write the view into the address without a new history entry.
 *
 * @param {{station: string|null, section: string|null, view: string,
 *   point: {lat: number, lon: number}|null, method: string, catchment: boolean,
 *   upstream: boolean}} state
 */
export function writeAddress({ station, section, view, point, method, catchment, upstream }) {
  const params = new URLSearchParams(window.location.search);
  const put = (key, value) => (value ? params.set(key, value) : params.delete(key));
  const pmaxtp = view === "pmaxtp";
  put("station", station);
  put("section", station ? section : null);
  put("view", view === VIEWS[0] ? null : view);
  put("lat", pmaxtp && point ? point.lat.toFixed(4) : null);
  put("lon", pmaxtp && point ? point.lon.toFixed(4) : null);
  put("method", pmaxtp && method === "AMP" ? "AMP" : null);
  put("catchment", station && !catchment ? "0" : null);
  put("upstream", station && upstream ? "1" : null);
  const query = params.toString();
  const next = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
  const now = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== now) window.history.replaceState(null, "", next);
}

/**
 * The address's parameters as an object: what „Zgłoś uwagę” sends as the view's
 * parameters (Nogat DEV-15.12), at most `limit` of them.
 *
 * @param {number} [limit] the most parameters kept (the server's PARAMETERS_MAX)
 * @returns {Record<string, string>}
 */
export function addressParameters(limit = 50) {
  return Object.fromEntries([...new URLSearchParams(window.location.search)].slice(0, limit));
}
