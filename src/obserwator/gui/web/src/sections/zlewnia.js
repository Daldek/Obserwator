// „Zlewnia” (ADR-037): the gauge's CAMELS-PL catchment (catchment.js,
// api/catchments/{code}): its area on the GRS 1980 ellipsoid, the gauges upstream (their
// catchments lie within it; the largest first) as links that select them, one the
// catalogs lack named without a link, „Granice zlewni: CAMELS-PL <version>” with the
// release's DOI, the reason of a boundary CAMELS-PL publishes invalid and Obserwator
// repaired, how far the map simplifies the outlines and the two files of
// `export_catchments` (GeoJSON, GeoPackage: `obserwator_catchment_<code>`). The map
// draws the catchment and, faintly, those upstream; none downstream (map.js). A station
// CAMELS-PL holds no catchment of says so. Only of a hydrological station of the
// provider whose gauges the catchments cover (catchment.js `hasCatchments`); the
// catchment's lines go to the strip (`ResultLines`), the card has no part of its own.

import { hasCatchments, useCatchment } from "../catchment.js";
import { fmt, html, t, useContext, useEffect } from "../lib.js";
import { Figures, ResultLines, Section } from "./common.js";

/** The names of the formats of a catchment file. */
const FORMATS = { geojson: "GeoJSON", gpkg: "GeoPackage" };

/** An area in km², one decimal (as „Informacje o stacji” gives the catalog's). */
function area(value) {
  return `${fmt(value, 1)} km²`;
}

/**
 * The gauges upstream: a link selects one the catalogs hold (and opens it on its own in
 * a new tab), one they lack is only named.
 *
 * @param {{items: object[], onSelect: (code: string) => void}} props `upstream` of
 *   api/catchments/{code}
 * @returns {object}
 */
function Upstream({ items, onSelect }) {
  if (!items.length) return html`<p class="note" data-part="upstream-none">${t("station.zlewnia.upstream_none")}</p>`;
  const choose = (event, code) => {
    // A plain click selects the gauge here; a modified one opens its own page
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onSelect(code);
  };
  return html`<h4>${t("station.zlewnia.upstream", { count: items.length })}</h4>
    <ul class="catchment-upstream" data-part="upstream">
      ${items.map(
        (item) => html`<li key=${item.code}>
          ${item.station
            ? html`<a href=${`?station=${encodeURIComponent(item.code)}&section=zlewnia`} data-code=${item.code} onClick=${(event) => choose(event, item.code)}>${item.name || item.code}</a>`
            : html`<span data-code=${item.code} title=${t("station.zlewnia.not_in_catalog")}>${item.name || item.code}</span>`}
          ${item.river ? html`<span class="muted"> (${item.river})</span>` : null}
          <span class="cell-sub">${area(item.area_km2)}</span>
        </li>`,
      )}
    </ul>`;
}

/** The section's body: the catchment, or why there is none. */
function Zlewnia({ station, session, onSelect }) {
  const report = useContext(ResultLines);
  const state = useCatchment(station.code, true);
  const doc = state.doc;
  useEffect(() => {
    if (doc && report) report(doc);
  }, [doc]);
  const release = session.root.catchments.release;
  const shown = doc ? Math.max(doc.map.tolerance_m, doc.upstream.length ? doc.map.upstream_tolerance_m : 0) : 0;
  return html`<${Section} info=${t("station.zlewnia.info")} guide="zlewnia">
    ${state.loading ? html`<p class="muted" role="status">${t("station.zlewnia.loading")}</p>` : null}
    ${state.error ? html`<p class="ana-error" role="alert">${state.error.message}</p>` : null}
    ${state.none ? html`<p class="note-box" data-part="no-catchment">${t("station.zlewnia.none", { release })}</p>` : null}
    ${doc
      ? html`<${Figures} items=${[{ label: t("station.zlewnia.area"), value: area(doc.area_km2) }]} />
          <${Upstream} items=${doc.upstream} onSelect=${onSelect} />
          ${doc.repaired ? html`<p class="note" data-part="repaired">${t("station.zlewnia.repaired", { reason: doc.repaired })}</p>` : null}
          <h4>${t("station.zlewnia.files")}</h4>
          <p class="catchment-files" data-part="files">
            ${Object.entries(doc.files).map(
              ([format, file], at) => html`${at ? " · " : ""}<a href=${file.url} download=${file.file} data-format=${format}>${FORMATS[format] || format}</a>`,
            )}
          </p>
          <p class="small muted" data-part="release">
            ${t("station.zlewnia.release", { release: doc.release.version })}${doc.release.doi
              ? html`${" · "}<a href=${`https://doi.org/${doc.release.doi}`} target="_blank" rel="noopener">doi:${doc.release.doi}</a>`
              : null}
          </p>
          <p class="small muted">${t("station.zlewnia.simplified", { tolerance: shown })}</p>`
      : null}
  </${Section}>`;
}

/**
 * The section „Zlewnia”: of a hydrological station of the catchments' provider while the
 * data root holds catchments (`shown`, given the station and api/session).
 */
export const ZLEWNIA = {
  id: "zlewnia",
  title: "station.zlewnia.title",
  component: Zlewnia,
  part: null,
  shown: (station, session) => hasCatchments(session, station.provider, station.properties.kind),
};
