// The sections of a meteorological station (Nogat plan M1 to M15), in the panel's order.
// Each: {id, title, component, available} where `title` is the catalog key of the card's
// header, component({station, session, analyses}) renders the section and
// available(station, ids) says whether the analysis ids of the station (`api/analyses`, a
// Set) include one the section shows: a station without precipitation has no „Opady”, one
// without temperature no „Temperatura”, a ČHMÚ station no „Śnieg”.

import { Precipitation } from "./precipitation.js";
import { Snow } from "./snow.js";
import { Drought } from "./drought.js";
import { AirTemperature } from "./temperature.js";
import { MeteoTrends } from "./trends.js";
import { hasAny } from "./util.js";

const PRECIPITATION = [
  "precipitation.sums",
  "precipitation.seasonality",
  "precipitation.days",
  "precipitation.intensity",
  "precipitation.heavy",
  "precipitation.maxima",
  "precipitation_quantiles",
];
const DROUGHT = ["spells.dry", "spells.wet", "spi"];
const TEMPERATURE = ["temperature.means", "temperature.days", "temperature.degree_days", "temperature.range", "harmonics.Tmean", "hydrothermal"];

/** The trends of meteorological series: Mann–Kendall of precipitation, spells and temperature. */
const meteoTrend = (id) => id.startsWith("mann_kendall.precipitation.") || id === "mann_kendall.spells.dry" || id.startsWith("mann_kendall.temperature.");

export const METEO_SECTIONS = [
  { id: "precipitation", title: "meteo.title.precipitation", component: Precipitation, available: (station, ids) => hasAny(ids, PRECIPITATION) },
  { id: "drought", title: "meteo.title.drought", component: Drought, available: (station, ids) => hasAny(ids, DROUGHT) },
  { id: "temperature", title: "meteo.title.temperature", component: AirTemperature, available: (station, ids) => hasAny(ids, TEMPERATURE) },
  { id: "snow", title: "meteo.title.snow", component: Snow, available: (station, ids) => ids.has("snow") },
  { id: "trends", title: "meteo.title.trends", component: MeteoTrends, available: (station, ids) => [...ids].some(meteoTrend) },
];
