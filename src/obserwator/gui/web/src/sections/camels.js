// „Atrybuty zlewni CAMELS-PL” (ADR-036): what CAMELS-PL publishes of the catchment of an
// IMGW-PIB gauge, joined by the server into the station's properties (`camels`: the release
// and one object per attribute file of it). First a few key figures, then each file's
// attributes as the release names and gives them. Only of a gauge CAMELS-PL describes
// (`available`). The panel draws the attributes' lines under the card (part "camels":
// CAMELS-PL's L of the release, LP and E-OBS's line and terms, since the climatic
// attributes and the runoff ratio derive from E-OBS).

import { fmt, html, t } from "../lib.js";
import { Figures, Section, Table } from "./common.js";

/** The attribute files of a release in the order shown: keys of `properties.camels`. */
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

/** The key figures, each an attribute of a file: [file, attribute, decimals]. */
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

function Camels({ station }) {
  const camels = station.properties.camels;
  const figures = FIGURES.filter(([file, name]) => typeof (camels[file] || {})[name] === "number").map(([file, name, digits]) => ({
    label: t(`station.camels.figure.${name}`),
    value: fmt(camels[file][name], digits),
  }));
  const groups = GROUPS.filter((file) => camels[file] && typeof camels[file] === "object");
  return html`<${Section} title=${t("station.camels.release", { version: camels.release })} info=${t("station.camels.info")} guide="camels">
    <p class="note" data-part="camels-note">${t("station.camels.note")}</p>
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

/** The section „Atrybuty zlewni CAMELS-PL”: only of a gauge CAMELS-PL describes. */
export const CAMELS = {
  id: "camels",
  title: "station.camels.title",
  component: Camels,
  part: "camels",
  available: (station) => Boolean(station.properties.camels && typeof station.properties.camels === "object"),
};
