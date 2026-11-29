// A gauge's CAMELS-PL catchment (ADR-037, api/catchments/{code}), asked for once per page
// (api.js keeps the answer) by the map, which draws it in „Stacje” with its lines in the
// view's strip (main.js), and by the station panel's section „Zlewnia”
// (sections/zlewnia.js). Only a hydrological station of the provider whose gauges the
// data root's catchments cover has one to ask for (api/session `root.catchments`, null
// without any or on an instance that does not serve that provider); CAMELS-PL may still
// hold none of it (`held` false: the answer is no error, so the page logs none).

import { api } from "./api.js";
import { useEffect, useState } from "./lib.js";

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
