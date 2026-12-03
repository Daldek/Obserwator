// A gauge's CAMELS-PL catchment (ADR-037, api/catchments/{code}), asked for once per page
// (api.js keeps the answer) by the map, which draws it in „Stacje” with its lines in the
// view's strip (main.js), and by the station panel's section „Zlewnia”
// (sections/catchment.js). Only a hydrological station of the provider whose gauges the
// data root's catchments cover has one to ask for (api/session `root.catchments`, null
// without any or on an instance that does not serve that provider); CAMELS-PL may still
// hold none of it (`held` false: the answer is no error, so the page logs none).
//
// The card „Zlewnia” holds two choices of the session (ADR-037 erratum of 2026-11-30),
// kept by main.js and in the address (state.js), handed to the card as `CatchmentView`:
// „Pokaż zlewnię” (#5, on by default) and „tylko ta stacja i wodowskazy powyżej” (#6,
// `upstreamStations`).

import { api } from "./api.js";
import { createContext, useEffect, useState } from "./lib.js";

/**
 * The card's choices (main.js): `{shown, onShown, upstream, onUpstream}`, whether the
 * chosen gauge's catchment is shown (drawn in „Stacje”, its data in „Zlewnia”, its lines in
 * the strip) and whether only the chosen station and the gauges upstream of it are, each
 * with its handler; null outside main.js's page.
 */
export const CatchmentView = createContext(null);

/**
 * Whether the catchments cover a station: a hydrological one of their provider.
 *
 * @param {object|null} session api/session (null until it answers)
 * @param {string} provider the station's provider
 * @param {string|undefined} kind the station's kind
 * @returns {boolean}
 */
export function hasCatchments(session, provider, kind) {
  const found = session && session.root ? session.root.catchments : null;
  return Boolean(found && found.provider === provider && kind === "hydro");
}

/**
 * The stations „tylko ta stacja i wodowskazy powyżej” leaves (#6): the chosen one and the
 * gauges upstream of it the catalogs hold (`upstream` of api/catchments/{code}: hydrological
 * gauges of the catchments' provider, a catchment strictly smaller lying within its own by
 * at least 99 %); the chosen one alone while no catchment of it is held (a station of
 * another kind, a gauge CAMELS-PL holds none of, the answer still coming or failed).
 *
 * @param {string} code the chosen station
 * @param {object|null} doc its catchment (`useCatchment`'s `doc`)
 * @returns {Set<string>} the codes
 */
export function upstreamStations(code, doc) {
  const codes = new Set([code]);
  for (const item of doc ? doc.upstream : []) if (item.station) codes.add(item.code);
  return codes;
}

/**
 * The catchment of a station, asked for while `enabled`.
 *
 * @param {string|null} code the station
 * @param {boolean} enabled whether to ask (`hasCatchments`)
 * @returns {{doc: object|null, error: Error|null, loading: boolean, none: boolean}} `doc`
 *   the catchment held, `none` when CAMELS-PL holds no catchment of the station
 */
export function useCatchment(code, enabled) {
  const asked = enabled && Boolean(code);
  const [state, setState] = useState({ code: null, doc: null, error: null });
  useEffect(() => {
    if (!asked) {
      setState({ code: null, doc: null, error: null });
      return undefined;
    }
    let live = true;
    setState({ code, doc: null, error: null });
    api.catchment(code).then(
      (doc) => live && setState({ code, doc, error: null }),
      (error) => live && setState({ code, doc: null, error }),
    );
    return () => {
      live = false;
    };
  }, [code, asked]);
  const current = asked && state.code === code;
  const doc = current ? state.doc : null;
  return {
    doc: doc && doc.held ? doc : null,
    error: current ? state.error : null,
    loading: asked && (!current || (!state.doc && !state.error)),
    none: Boolean(doc && !doc.held),
  };
}
