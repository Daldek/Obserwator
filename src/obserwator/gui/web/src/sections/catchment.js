// „Zlewnia” (ADR-037): the gauge's catchment of CAMELS-PL or, of a ČHMÚ gauge, of
// CAMELS-CZ (ADR-076; catchment.js, api/catchments/{code}, `source_name`): its area on
// the GRS 1980 ellipsoid, the gauges upstream (their
// catchments lie within it; the largest first) as links that select them, one the
// catalogs lack named without a link, „Granice zlewni: CAMELS-PL <version>” with the
// release's DOI, the reason of a boundary published invalid and Obserwator
// repaired, how far the map simplifies the outlines and the two files of
// `export_catchments` (GeoJSON, GeoPackage: `obserwator_catchment_<code>`). The map
// draws the catchment and, faintly, those upstream; none downstream (map.js). A station
// the collection holds no catchment of says so. Only of a hydrological station of a
// provider whose gauges the catchments cover (catchment.js `hasCatchments`); the
// catchment's lines go to the strip (`ResultLines`), the card has no part of its own.
//
// Above it the two choices of the session (catchment.js `CatchmentView`, ADR-037 erratum
// of 2026-11-30): „Pokaż zlewnię” (#5): off, the map draws nothing of the catchment and
// the card shows only that it is hidden, so it asks for none and takes its lines back from
// the strip (`report(doc, false)`); „tylko ta stacja i wodowskazy powyżej” (#6): the list
// and the map hold only this station and the gauges upstream of it (main.js).

import { CatchmentView, catchmentsOf, hasCatchments, useCatchment } from "../catchment.js";
import { fmt, html, t, useContext, useEffect } from "../lib.js";
import { Figures, ResultLines, Section } from "./common.js";

/** The names of the formats of a catchment file. */
const FORMATS = { geojson: "GeoJSON", gpkg: "GeoPackage" };

/** What „i” says of the boundaries of each provider's gauges. */
const INFO = { IMGW: "station.catchment.info", CHMU: "station.catchment.info_camels_cz" };

/** An area in km², one decimal (as „Informacje o stacji” gives the catalog's). */
function area(value) {
  return `${fmt(value, 1)} km²`;
}

/**
 * The gauges upstream: a link selects one the catalogs hold (and opens it on its own in
 * a new tab), one they lack is only named.
 *
 * @param {{items: object[], source: string, onSelect: (code: string) => void}} props
 *   `upstream` and `source_name` of api/catchments/{code}
 * @returns {object}
 */
function Upstream({ items, source, onSelect }) {
  if (!items.length) return html`<p class="note" data-part="upstream-none">${t("station.catchment.upstream_none", { source })}</p>`;
  const choose = (event, code) => {
    // A plain click selects the gauge here; a modified one opens its own page
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onSelect(code);
  };
  return html`<h4>${t("station.catchment.upstream", { count: items.length })}</h4>
    <ul class="catchment-upstream" data-part="upstream">
      ${items.map(
        (item) => html`<li key=${item.code}>
          ${item.station
            ? html`<a href=${`?station=${encodeURIComponent(item.code)}&section=catchment`} data-code=${item.code} onClick=${(event) => choose(event, item.code)}>${item.name || item.code}</a>`
            : html`<span data-code=${item.code} title=${t("station.catchment.not_in_catalog")}>${item.name || item.code}</span>`}
          ${item.river ? html`<span class="muted"> (${item.river})</span>` : null}
          <span class="cell-sub">${area(item.area_km2)}</span>
        </li>`,
      )}
    </ul>`;
}

/** The card's choices: „Pokaż zlewnię” and „tylko ta stacja i wodowskazy powyżej”. */
function Choices({ view }) {
  return html`<div class="check-row catchment-choices" data-part="choices">
    <label class="check"><input type="checkbox" checked=${view.shown} onChange=${(event) => view.onShown(event.target.checked)} />${t("station.catchment.show")}</label>
    <label class="check"><input type="checkbox" checked=${view.upstream} onChange=${(event) => view.onUpstream(event.target.checked)} />${t("station.catchment.upstream_only")}</label>
  </div>`;
}

/** The section's body: the choices, then the catchment, why there is none, or that it is hidden. */
function Catchment({ station, session, onSelect }) {
  const report = useContext(ResultLines);
  const view = useContext(CatchmentView);
  const shown = !view || view.shown;
  const state = useCatchment(station.code, shown);
  const doc = state.doc;
  useEffect(() => {
    if (!doc || !report) return undefined;
    report(doc);
    return () => report(doc, false);
  }, [doc]);
  const { release, source_name: source } = catchmentsOf(session, station.provider);
  const tolerance = doc ? Math.max(doc.map.tolerance_m, doc.upstream.length ? doc.map.upstream_tolerance_m : 0) : 0;
  return html`<${Section} info=${t(INFO[station.provider])} guide="catchment">
    ${view ? html`<${Choices} view=${view} />` : null}
    ${shown ? null : html`<p class="note" data-part="hidden">${t("station.catchment.hidden")}</p>`}
    ${state.loading ? html`<p class="muted" role="status">${t("station.catchment.loading")}</p>` : null}
    ${state.error ? html`<p class="ana-error" role="alert">${state.error.message}</p>` : null}
    ${state.none ? html`<p class="note-box" data-part="no-catchment">${t("station.catchment.none", { source, release })}</p>` : null}
    ${doc
      ? html`<${Figures} items=${[{ label: t("station.catchment.area"), value: area(doc.area_km2) }]} />
          <${Upstream} items=${doc.upstream} source=${source} onSelect=${onSelect} />
          ${doc.repaired ? html`<p class="note" data-part="repaired">${t("station.catchment.repaired", { source, reason: doc.repaired })}</p>` : null}
          <h4>${t("station.catchment.files")}</h4>
          <p class="catchment-files" data-part="files">
            ${Object.entries(doc.files).map(
              ([format, file], at) => html`${at ? " · " : ""}<a href=${file.url} download=${file.file} data-format=${format}>${FORMATS[format] || format}</a>`,
            )}
          </p>
          <p class="small muted" data-part="release">
            ${t("station.catchment.release", { source, release: doc.release.version })}${doc.release.doi
              ? html`${" · "}<a href=${`https://doi.org/${doc.release.doi}`} target="_blank" rel="noopener">doi:${doc.release.doi}</a>`
              : null}
          </p>
          <p class="small muted">${t("station.catchment.simplified", { tolerance })}</p>`
      : null}
  </${Section}>`;
}

/**
 * The section „Zlewnia”: of a hydrological station of a provider with catchments while the
 * data root holds catchments (`shown`, given the station and api/session).
 */
export const CATCHMENT = {
  id: "catchment",
  title: "station.catchment.title",
  component: Catchment,
  part: null,
  shown: (station, session) => hasCatchments(session, station.provider, station.properties.kind),
};
