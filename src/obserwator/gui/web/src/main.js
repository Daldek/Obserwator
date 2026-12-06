// Obserwator's GUI (plan 2026-11-12-obserwator-gui): every station of the catalogs on a
// map, the chosen station in the right panel (Hydrograf's form), in Nogat's shell (design/
// README.md): the top bar, „Stacje” | map | „Stacja”, bottom sheets on a phone. The map's
// bar switches the views: „Stacje” (the catalogs), „Pomiary bieżące” (IMGW-PIB's current
// measurements, current.js) and „PMAXTP” (plan D12: the form takes the left panel and the
// results the right one; no layer of the PMAXTP grid). The address keeps the station, its
// open section, the view, the PMAXTP point and the choices of the card „Zlewnia”
// (state.js). Every view shows the lines of its data in one compact strip across the page
// under the map and both panels (attribution.js `Sources`, Nogat DEV-20.5; the layout's
// `foot`): the union of the lines of what the list and the map show and of what the right
// panel shows (the station's cards, the stations' files, PMAXTP's tables), with the lines
// of the packaged borders while they are the map's background (GUGiK's and ČÚZK's,
// ADR-018), the lines of the selected gauge's CAMELS-PL catchment while „Stacje” draws it
// or „tylko ta stacja i wodowskazy powyżej” chooses the stations by it (catchment.js,
// ADR-037); never one per card, and never the base map's credit, which is in the map's
// own corner (map.js, ADR-040). The card „Zlewnia”
// holds two choices kept for the session (ADR-037 erratum of 2026-11-30, catchment.js
// `CatchmentView`): „Pokaż zlewnię” (#5, on by default; off, nothing of the catchment is
// drawn or shown and its lines leave the strip) and „tylko ta stacja i wodowskazy powyżej”
// (#6): the list and the map of „Stacje” hold only the chosen station and the gauges
// upstream of it (catchment.js `upstreamStations`), following the station chosen, under
// `UPSTREAM_FILTERS`; the list's filters are kept as they were when it was turned on and
// come back when it is off. The list's filters are one state of the page, not of a view:
// „Pomiary bieżące” keeps the list in the left panel, and its points follow the list's
// „Rodzaj stacji” (#16), which there offers only the kinds of its points (current.js
// `currentKinds`). On a phone the sheets stop above the strip. A first visit
// opens the welcome window with every line and, in a public deployment, „Regulamin
// serwisu” (ui/welcome.js); a public deployment also links „Regulamin” at the bottom of
// the left panel (`TermsLink`).
// „Zgłoś uwagę” (ui/feedback.js) sends the view, the station and the address's parameters.
// The providers and their datasets are the session's (api/session `providers`, `datasets`:
// the registry's, a provider fed by files among them; words.js `setRegistry`), so the list
// and the map wait for it. On an operator's instance (ADR-025, instance.js: api/session's
// `instance`) nothing the instance leaves out shows for a moment then; the map's bar offers
// only the views it serves (an address asking for another falls back to „Stacje”) and the
// map starts on the instance's box.
//
// Every word comes from the message catalog in the page's language (i18n.js): the texts
// load before the first render, and the page renders again when the language changes.

import { api } from "./api.js";
import { BORDER_SOURCES, Sources, TermsLink, catalogSources, compose, merge, setTexts, useTexts } from "./attribution.js";
import { CatchmentView, hasCatchments, upstreamStations, useCatchment } from "./catchment.js";
import { clock, currentKinds, useCurrent, viewFilters } from "./current.js";
import { lang, loadTexts, onLangChange, storedLang } from "./i18n.js";
import { fadesOthers, scopeOf } from "./instance.js";
import { html, render, t, useEffect, useMemo, useRef, useState } from "./lib.js";
import { StationList, UPSTREAM_FILTERS, chosenProvider, featuredFirst, onMap, prepareStations, startFilters } from "./list.js";
import { StationMap } from "./map.js";
import { NoStation, StationPanel, sectionTitle } from "./panel.js";
import { PmaxtpForm } from "./pmaxtp/form.js";
import { PmaxtpResult } from "./pmaxtp/result.js";
import { pointLabel, round4, usePmaxtp } from "./pmaxtp/state.js";
import { VIEWS, readAddress, writeAddress } from "./state.js";
import { FeedbackDialog } from "./ui/feedback.js";
import { Seg } from "./ui/seg.js";
import { openPanel } from "./ui/sheet.js";
import { ToastHost, toast } from "./ui/toast.js";
import { TopBar } from "./ui/top-bar.js";
import { ViewLayout } from "./ui/view-layout.js";
import { WelcomeDialog } from "./ui/welcome.js";
import { setRegistry, shownClasses, shownKinds } from "./words.js";

/** The sections open on a first visit: the current measurements and the measurement data. */
const FIRST_OPEN = ["current", "data"];

/** The views of the map's bar, named in the page's language. */
function views() {
  return [
    { value: "stations", label: t("shell.view_stations") },
    { value: "current", label: t("shell.view_current") },
    { value: "pmaxtp", label: "PMAXTP" },
  ];
}

/** What the bar says in „Pomiary bieżące”: the snapshot's time (plan D9). */
function currentHint(current) {
  if (current.doc) {
    const times = Object.values(current.doc.snapshots)
      .map((snap) => snap.fetched_at)
      .filter(Boolean)
      .sort();
    return t("shell.hint.current", { time: clock(times[times.length - 1]) });
  }
  if (current.error) return t("shell.hint.current_failed", { reason: current.error.message });
  return t("shell.hint.current_loading");
}

function App({ lang: language }) {
  const [start] = useState(readAddress);
  const [session, setSession] = useState(null);
  // Whether api/session has answered, or failed: the stations, the views' requests and the
  // map's start wait for it
  const [asked, setAsked] = useState(false);
  const [stations, setStations] = useState(null);
  const [failure, setFailure] = useState(null);
  const [selected, setSelected] = useState(start.station);
  const [open, setOpen] = useState(start.section ? [start.section] : FIRST_OPEN);
  const [section, setSection] = useState(start.section);
  // The card „Zlewnia”'s choices (#5, #6), the second only with a station chosen
  const [catchmentShown, setCatchmentShown] = useState(start.catchment);
  const [upstreamOnly, setUpstreamOnly] = useState(start.upstream && start.station !== null);
  // The list's filters; while „tylko ta stacja i wodowskazy powyżej” is on, those before it
  // as they were (`kept`, null while it is off), which come back when it is off
  const [filters, setFilters] = useState(() => (upstreamOnly ? UPSTREAM_FILTERS : startFilters()));
  const kept = useRef(undefined);
  if (kept.current === undefined) kept.current = upstreamOnly ? startFilters() : null;
  const [chosen, setView] = useState(start.view);
  const [fly, setFly] = useState(start.station ? { code: start.station, n: 0 } : null);
  const [pick, setPick] = useState(start.point ? { lat: round4(start.point.lat), lon: round4(start.point.lon) } : null);
  const [pickFly, setPickFly] = useState(start.point && start.view === "pmaxtp" ? { n: 0 } : null);
  const [method, setMethod] = useState(start.method);
  // What the deployment shows (instance.js), null until the session answers; the same
  // object while the instance and the providers stay (the session comes again in each
  // language)
  const scopeKey = asked ? JSON.stringify(session ? [session.instance, Object.keys(session.providers)] : null) : null;
  const scope = useMemo(() => (asked ? scopeOf(session) : null), [scopeKey]);
  // A view the instance does not serve (an old link) falls back to „Stacje”
  const view = scope && !scope.views.includes(chosen) ? VIEWS[0] : chosen;
  const pmaxtpServed = scope !== null && scope.views.includes("pmaxtp");
  const current = useCurrent(view === "current" && scope !== null);
  const pmaxtp = usePmaxtp(pmaxtpServed ? pick : null, method);
  // The lines of what the station panel shows (panel.js `onLines`) and whether the
  // packaged borders are the map's background (map.js `onBorders`)
  const [panelLines, setPanelLines] = useState(null);
  const [borders, setBorders] = useState(false);

  useEffect(() => {
    api.stations().then((doc) => setStations(prepareStations(doc.stations)), setFailure);
    // A link to a station or to a PMAXTP point opens its panel, on a phone as the sheet
    if (start.view === "pmaxtp" ? start.point : start.station) openPanel("right");
  }, []);
  // The session again in each language: its error texts follow the page's language
  useEffect(() => {
    let live = true;
    api.session().then(
      (doc) => {
        if (!live) return;
        setTexts(doc.attribution);
        setRegistry(doc);
        setSession(doc);
        setAsked(true);
      },
      (error) => {
        if (!live) return;
        toast(t("shell.session_failed", { reason: error.message }), "bad");
        setAsked(true);
      },
    );
    return () => {
      live = false;
    };
  }, [language]);
  useEffect(
    () => writeAddress({ station: selected, section, view, point: pick, method, catchment: catchmentShown, upstream: upstreamOnly }),
    [selected, section, view, pick, method, catchmentShown, upstreamOnly],
  );

  const featured = scope ? scope.featured : null;
  const all = useMemo(() => (stations && scope ? featuredFirst(stations, featured) : []), [stations, scope !== null, featured]);
  const byCode = useMemo(() => new Map(all.map((station) => [station.code, station])), [all]);
  // The kinds the switch offers and the legend names: groundwater only where a catalog has
  // it; the classes of the stations' sources: the class switch and the legend's outlines
  // only where a station of another source is held (hydromet P12, P13)
  const kinds = useMemo(() => shownKinds(all), [all]);
  const classes = useMemo(() => shownClasses(all), [all]);
  // „Pomiary bieżące” offers the kinds of its points, and its points follow the list's kind
  // (#16): one choice for both views, as every filter of the list is; a kind the view does
  // not offer reads as „Wszystkie” there and is kept for „Stacje”
  const viewKinds = useMemo(() => (view === "current" ? currentKinds(current.doc) : kinds), [view, current.doc, kinds]);
  const shownFilters = useMemo(() => viewFilters(filters, viewKinds), [filters, viewKinds]);
  const station = selected ? byCode.get(selected) || null : null;
  // The selected gauge's catchment: „Stacje” draws it while „Pokaż zlewnię” is on (map.js),
  // „tylko ta stacja i wodowskazy powyżej” chooses the stations by it in every view
  const gauge = station !== null && hasCatchments(session, station.provider, station.kind);
  const catchment = useCatchment(selected, gauge && ((view === "stations" && catchmentShown) || upstreamOnly));
  const drawnCatchment = view === "stations" && catchmentShown ? catchment.doc : null;
  // The stations the option leaves (#6), null while it is off: the chosen one alone until
  // its catchment answers
  const only = useMemo(() => (upstreamOnly && selected ? upstreamStations(selected, catchment.doc) : null), [upstreamOnly, selected, catchment.doc]);
  const drawn = useMemo(
    () => (scope ? all.filter((station) => onMap(station, shownFilters, scope, only)) : []),
    [all, scope, shownFilters.class, shownFilters.kind, shownFilters.datasets, shownFilters.active, shownFilters.others, only],
  );
  // The one provider the class switch and the dataset chips leave, for „Pobierz listę stacji”
  const listProvider = useMemo(
    () => (scope ? chosenProvider(all, filters, scope) : null),
    [all, scope, filters.class, filters.datasets, filters.others],
  );
  // The other providers' stations faded beside the featured one (I6); the instance's start
  // box (I5) unless the address names a station or a PMAXTP point of a view it serves
  const fade = scope !== null && fadesOthers(filters, scope);
  const named = start.station || (start.point && start.view === "pmaxtp" && pmaxtpServed);
  const startBox = scope && scope.instance && !named ? scope.instance.start.box : null;
  // A link to a station of a hidden provider (I2) shows the other providers' stations, as
  // they were when it was copied, also once the option that was on at the start is off
  useEffect(() => {
    const linked = start.station ? byCode.get(start.station) : null;
    if (!linked || !scope.hidden.includes(linked.provider)) return;
    setFilters((now) => ({ ...now, others: true }));
    if (kept.current) kept.current = { ...kept.current, others: true };
  }, [byCode]);
  const texts = useTexts();
  const listed = useMemo(() => compose(texts, catalogSources(drawn)), [texts, drawn]);
  const background = useMemo(() => (borders ? compose(texts, BORDER_SOURCES) : null), [texts, borders]);
  const pmaxtpView = view === "pmaxtp";
  // The view's lines: what the list and the map show, the map's background, the catchment
  // that is drawn or chooses the stations and what the right panel shows
  const catchmentLines = drawnCatchment || (only ? catchment.doc : null);
  const shown = pmaxtpView ? [pmaxtp.doc, background] : [listed, view === "current" ? current.doc : null, background, catchmentLines, panelLines];
  const lines = merge(texts, shown);
  const viewItems = views().filter((item) => !scope || scope.views.includes(item.value));
  const viewName = viewItems.find((item) => item.value === view).label;
  // What „Zgłoś uwagę” shows and sends: the view and, outside PMAXTP, the station of the
  // catalog with its open section, read when the dialog opens
  const captureFeedback = () => {
    const shown = pmaxtpView ? null : station;
    return {
      view,
      viewName,
      station: shown ? shown.code : null,
      stationName: shown ? shown.name || null : null,
      sectionTitle: shown && section ? sectionTitle(shown.kind, section) : null,
    };
  };

  const select = (code, { fly: go = false } = {}) => {
    setSelected(code);
    if (go) setFly({ code, n: Date.now() });
    openPanel("right");
  };
  const toggle = (id) => {
    if (open.includes(id)) {
      const rest = open.filter((item) => item !== id);
      setOpen(rest);
      if (section === id) setSection(rest.length ? rest[rest.length - 1] : null);
    } else {
      setOpen([...open, id]);
      setSection(id);
    }
  };
  const choosePoint = (point, { fly: go = false } = {}) => {
    setPick({ lat: round4(point.lat), lon: round4(point.lon) });
    if (go) setPickFly({ n: Date.now() });
    openPanel("right");
  };
  // „tylko ta stacja i wodowskazy powyżej” on: the list's filters are kept as they are and
  // every filter goes off; off: the kept filters come back as they were
  const chooseUpstream = (on) => {
    if (on === upstreamOnly) return;
    if (on) {
      kept.current = filters;
      setFilters(UPSTREAM_FILTERS);
    } else {
      if (kept.current) setFilters(kept.current);
      kept.current = null;
    }
    setUpstreamOnly(on);
  };
  const catchmentView = { shown: catchmentShown, onShown: setCatchmentShown, upstream: upstreamOnly, onUpstream: chooseUpstream };

  const terms = session && session.terms ? html`<${TermsLink} session=${session} />` : null;
  const left = pmaxtpView
    ? { title: "PMAXTP", body: html`<${PmaxtpForm} point=${pick} method=${method} onPoint=${choosePoint} onMethod=${setMethod} />`, foot: terms }
    : {
        title: t("shell.panel.stations"),
        body: failure
          ? html`<p class="ana-error" role="alert">${t("shell.stations_failed", { reason: failure.message })}</p>`
          : stations && scope
            ? html`<${StationList}
                stations=${all}
                kinds=${viewKinds}
                classes=${classes}
                filters=${shownFilters}
                scope=${scope}
                onFilters=${setFilters}
                selected=${selected}
                onSelect=${select}
                only=${only}
                upstream=${only ? { name: station ? station.name || station.code : selected } : null}
                onUpstream=${chooseUpstream}
              />`
            : html`<p class="muted" role="status">${t("shell.stations_loading")}</p>`,
        foot: terms,
      };
  const hints = {
    stations: t("shell.hint.stations"),
    current: currentHint(current),
    pmaxtp: t("shell.hint.pmaxtp"),
  };
  const center = {
    label: t("shell.view_region", { view: viewName }),
    bar: html`<${Seg} items=${viewItems} value=${view} onChange=${setView} label=${t("shell.views")} />
      <span class="hint">${hints[view]}</span>`,
    body: html`<${StationMap}
      stations=${drawn}
      byCode=${byCode}
      kinds=${kinds}
      classes=${classes}
      selected=${selected}
      catchment=${drawnCatchment}
      fly=${fly}
      view=${view}
      current=${current}
      kind=${shownFilters.kind}
      pick=${pick}
      pickFly=${pmaxtpServed ? pickFly : null}
      onBorders=${setBorders}
      session=${session}
      scope=${scope}
      fade=${fade}
      startBox=${startBox}
      onSelect=${(code) => select(code)}
      onPick=${choosePoint}
    />`,
  };
  const foot = lines
    ? html`<div class="view-sources">
        <${Sources} fields=${lines} session=${session} />
      </div>`
    : null;
  const right = pmaxtpView
    ? {
        title: t("shell.panel.pmaxtp"),
        sub: pick ? method : null,
        short: t("shell.panel.pmaxtp"),
        body: html`<${PmaxtpResult} point=${pick} method=${method} state=${pmaxtp} />`,
      }
    : {
        title: t("shell.panel.station"),
        sub: station ? station.code : null,
        short: station ? station.name || station.code : t("shell.panel.station"),
        body: selected
          ? html`<${CatchmentView.Provider} value=${catchmentView}>
              <${StationPanel} key=${selected} code=${selected} session=${session} open=${open} focus=${start.station === selected ? start.section : null} onToggle=${toggle} onLines=${setPanelLines} onSelect=${(code) => select(code, { fly: true })} />
            </${CatchmentView.Provider}>`
          : html`<${NoStation} session=${session} stations=${all} provider=${listProvider} kind=${shownFilters.kind} onLines=${setPanelLines} />`,
      };
  return html`
    <${TopBar}
      session=${session}
      station=${pmaxtpView ? null : station}
      section=${viewName}
      context=${pmaxtpView && pick ? `${method} · ${pointLabel(pick)}` : null}
    />
    <main class="main">
      <h1 class="visually-hidden">${t("shell.heading")}</h1>
      <${ViewLayout} left=${left} center=${center} right=${right} foot=${foot} />
    </main>
    <${FeedbackDialog} capture=${captureFeedback} session=${session} />
    <${WelcomeDialog} session=${session} />
    <${ToastHost} />
  `;
}

const root = document.getElementById("app");

/** Draw the page in the language of the texts now loaded. */
function draw() {
  render(html`<${App} lang=${lang()} />`, root);
}

loadTexts(storedLang()).then(
  () => {
    draw();
    onLangChange(draw);
  },
  () => {
    // Without its texts the page cannot speak: index.html's own message, in both languages
    const message = document.getElementById("boot-error");
    if (message) message.hidden = false;
  },
);
