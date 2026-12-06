// „Dwa okresy” of the card „Śnieg” (report #18 of 2026-12-05): Hydrolog's snow cover (`meteo
// snow`, the id `snow`) of two periods the person chooses, side by side: the number of
// complete winters and the means of the days with snow cover and of the winter's largest
// depth over them. Each period is Hydrolog's computation on request with its first and last
// winter, asked on „Przelicz” only (a period of the whole record is the stored result); the
// page computes nothing: every number is a field of Hydrolog's summary (`period`), shown as
// it is.

import { html, t } from "../../lib.js";
import { Notices, Section, Table, YearRange } from "../common.js";
import { num, season, useMeteo, useOptions } from "./util.js";

/** The two halves of a record of winters, the second one longer by a winter when they are odd. */
function halves(record) {
  const middle = record.first + Math.floor((record.last - record.first + 1) / 2);
  return [
    [record.first, middle - 1],
    [middle, record.last],
  ];
}

/** The choices of a period: none for the whole record (its stored result), else its winters. */
function choicesOf(period, record) {
  if (!period || (period[0] === record.first && period[1] === record.last)) return {};
  return { first_year: period[0], last_year: period[1] };
}

/**
 * The part „Dwa okresy” of the card „Śnieg”: two ranges of winters within the record and
 * Hydrolog's summary of each once the person applies it. A server without Hydrolog's program
 * (`session.compute.available` false) asks nothing and says so.
 *
 * @param {{station: object, session: object|null, analyses: object[],
 *   record: {first: number, last: number}|null}} props `record`: the winters of the card's record
 */
export function SnowPeriods({ station, session, analyses, record }) {
  const code = station.code;
  const [opt, setOpt] = useOptions({ first: undefined, second: undefined }, code);
  const whole = record || { first: 0, last: 0 };
  const first = useMeteo(code, analyses, record && opt.first ? "snow" : null, choicesOf(opt.first, whole));
  const second = useMeteo(code, analyses, record && opt.second ? "snow" : null, choicesOf(opt.second, whole));
  if (!record || record.last <= record.first) return null;
  const title = t("meteo.snow.periods.title");
  const info = t("meteo.snow.periods.info");
  if (session && session.compute && session.compute.available === false) {
    return html`<${Section} title=${title} info=${info} guide="methods-snow-periods"><p class="note" data-part="snow-periods-unavailable">${t("meteo.snow.periods.no_hydrolog")}</p></${Section}>`;
  }
  const [a, b] = halves(record);
  const shown = (period, fallback) => period || fallback;
  const row = (id, name, state) => {
    const result = state.result;
    if (!result) return null;
    return {
      id,
      name,
      first_year: result.first_year,
      last_year: result.last_year,
      winters: `${season(result.first_year)}–${season(result.last_year)}`,
      complete: result.period.n_years,
      days: result.period.mean_cover_days,
      max: result.period.mean_max_depth_cm,
    };
  };
  const rows = [row("first", t("meteo.snow.periods.first"), first), row("second", t("meteo.snow.periods.second"), second)].filter(Boolean);
  const columns = [
    { key: "name", label: t("meteo.snow.periods.col.period"), format: (v) => v, csv: [["period", (v, r) => r.id]] },
    {
      key: "winters",
      label: t("meteo.snow.periods.col.winters"),
      format: (v) => v,
      csv: [
        ["first_year", (v, r) => r.first_year],
        ["last_year", (v, r) => r.last_year],
      ],
    },
    { key: "complete", label: t("meteo.snow.periods.col.complete"), format: (v) => num(v, 0), csv: [["n_years", (v) => v]] },
    { key: "days", label: t("meteo.snow.periods.col.days"), format: (v) => num(v, 1), csv: [["mean_cover_days", (v) => v]] },
    { key: "max", label: t("meteo.snow.periods.col.max"), format: (v) => num(v, 1), csv: [["mean_max_depth_cm", (v) => v]] },
  ];
  const states = [first, second].filter((state) => state.loading || state.data || state.error);
  return html`<${Section} title=${title} info=${info} guide="methods-snow-periods">
    <div class="me-options" data-part="snow-periods">
      <${YearRange}
        first=${record.first}
        last=${record.last}
        from=${shown(opt.first, a)[0]}
        to=${shown(opt.first, a)[1]}
        label=${t("meteo.snow.periods.first")}
        onApply=${(from, to) => setOpt({ first: [from, to] })}
      />
      <${YearRange}
        first=${record.first}
        last=${record.last}
        from=${shown(opt.second, b)[0]}
        to=${shown(opt.second, b)[1]}
        label=${t("meteo.snow.periods.second")}
        onApply=${(from, to) => setOpt({ second: [from, to] })}
      />
    </div>
    ${states.length === 0
      ? html`<p class="muted me-caption">${t("meteo.snow.periods.hint")}</p>`
      : html`<${Section} states=${states}>
          ${rows.length > 0 &&
          html`<${Table} columns=${columns} rows=${rows} csv="snow-periods" />
            <p class="muted me-caption">${t("meteo.snow.periods.caption")}</p>`}
          <${Notices} states=${states} />
        </${Section}>`}
  </${Section}>`;
}
