// The catchment attributes a dataset of the CAMELS family publishes of a gauge, joined by
// the server into the station's properties (`camels`: the release and one object per
// attribute file of it): „Atrybuty zlewni CAMELS-PL” of an IMGW-PIB gauge (ADR-036),
// „Atrybuty zlewni CAMELS-CZ” of a ČHMÚ one (ADR-073). First a few key figures, then each
// file's attributes as the release names and gives them. Only of a gauge the dataset
// describes (`available`). The panel draws the attributes' lines under the card (the part
// named by the dataset's provider: CAMELS-PL's L of the release, LP and E-OBS's line and
// terms, since the climatic attributes and the runoff ratio derive from E-OBS; CAMELS-CZ's
// LC and LCP, ČHMÚ's and ERA5-Land's).

import { fmt, html, t } from "../lib.js";
import { Figures, Section, Table } from "./common.js";

/** CAMELS-PL's attribute files in the order shown: keys of `properties.camels`. */
const GROUPS = [
  "topographic_glo30",
  "topographic_dem10",
  "climatic",
  "hydrologic",
  "landcover",
  "landcover_bdot10k",
  "soil",
  "soil_swat",
  "geologic",
  "human_influence",
  "simulation_benchmark",
];

/** CAMELS-PL's key figures, each an attribute of a file: [file, attribute, decimals]. */
const FIGURES = [
  ["topographic_glo30", "area_metadata", 1],
  ["topographic_glo30", "elev_mean", 0],
  ["climatic", "p_mean", 2],
  ["hydrologic", "q_mean", 2],
  ["hydrologic", "runoff_ratio", 2],
  ["hydrologic", "baseflow_index", 2],
  ["climatic", "frac_snow", 2],
  ["landcover", "forests_and_seminatural_areas_perc", 1],
];

const TEXTS = { release: "station.camels.release", info: "station.camels.info", note: "station.camels.note" };

/** CAMELS-CZ's attribute files and key figures, alike. */
const GROUPS_CZ = ["other", "caravan", "hydroatlas"];
const FIGURES_CZ = [
  ["other", "area", 1],
  ["hydroatlas", "ele_mt_sav", 0],
  ["caravan", "p_mean", 2],
  ["caravan", "frac_snow", 2],
  ["hydroatlas", "for_pc_sse", 1],
];

const TEXTS_CZ = { release: "station.camels_cz.release", info: "station.camels_cz.info", note: "station.camels_cz.note" };

/** The decimals a number was published with, at most six. */
function decimals(value) {
  const text = String(value);
  const dot = text.indexOf(".");
  return dot < 0 || /e/i.test(text) ? 0 : Math.min(text.length - dot - 1, 6);
}

/** A value of an attribute as published: a number in the page's form, a text as it is. */
function shown(value) {
  if (value === null || value === undefined || value === "") return "–";
  return typeof value === "number" ? fmt(value, decimals(value)) : String(value);
}

/** The card's body: `texts` the keys of its texts, `files` and `chosen` what it shows. */
function Attributes({ station, texts, guide, files, chosen }) {
  const camels = station.properties.camels;
  const figures = chosen.filter(([file, name]) => typeof (camels[file] || {})[name] === "number").map(([file, name, digits]) => ({
    label: t(`station.camels.figure.${name}`),
    value: fmt(camels[file][name], digits),
  }));
  const groups = files.filter((file) => camels[file] && typeof camels[file] === "object");
  return html`<${Section} title=${t(texts.release, { version: camels.release })} info=${t(texts.info)} guide=${guide}>
    <p class="note" data-part="camels-note">${t(texts.note)}</p>
    ${figures.length ? html`<${Figures} items=${figures} />` : null}
    ${groups.map((file) => {
      const rows = Object.entries(camels[file]).map(([name, value]) => ({ name, value }));
      return html`<details class="camels-group" key=${file} data-group=${file}>
        <summary>${t(`station.camels.group.${file}`)} <span class="muted">(${fmt(rows.length, 0)})</span></summary>
        <${Table}
          columns=${[
            { key: "name", label: t("station.camels.attribute"), format: (name) => html`<code>${name}</code>` },
            { key: "value", label: t("station.camels.value"), format: shown },
          ]}
          rows=${rows}
        />
      </details>`;
    })}
  </${Section}>`;
}

/** Whether a station of `provider` has attributes joined. */
function joined(station, provider) {
  return station.provider === provider && Boolean(station.properties.camels && typeof station.properties.camels === "object");
}

/** The section „Atrybuty zlewni CAMELS-PL”: only of a gauge CAMELS-PL describes. */
export const CAMELS = {
  id: "camels",
  title: "station.camels.title",
  component: ({ station }) => html`<${Attributes} station=${station} texts=${TEXTS} guide="camels" files=${GROUPS} chosen=${FIGURES} />`,
  part: "camels",
  available: (station) => joined(station, "IMGW"),
};

/** The section „Atrybuty zlewni CAMELS-CZ”: only of a gauge CAMELS-CZ describes. */
export const CAMELS_CZ = {
  id: "camels-cz",
  title: "station.camels_cz.title",
  component: ({ station }) => html`<${Attributes} station=${station} texts=${TEXTS_CZ} guide="camels-cz" files=${GROUPS_CZ} chosen=${FIGURES_CZ} />`,
  part: "camelschmu",
  available: (station) => joined(station, "CHMU"),
};
