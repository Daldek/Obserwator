// Nogat GUI kit: the map's legend (DEV-15.19, ECO-103).
// <nogat-map-legend storage-key="hydrograf/map-legend"> is one card in the map's bottom-left
// corner: the heading „Legenda”, whose button folds the card to it (`aria-expanded`, the
// property and attribute `folded`), then the GUI's parts. A part is a child
// <section data-part="id" data-label="…"> under a subheading from its `data-label`; the GUI
// adds a part with its layer and removes it with it, and without a part the card is not drawn.
// The kit draws the card, the fold and a part's rows: `.nogat-legend-row`, a
// `.nogat-legend-swatch` (`data-shape` "fill", "line" or "point", coloured by its CSS
// variables) then the text; `.nogat-legend-ramp`, a colour ramp over its ticks; and
// `.nogat-legend-note`. The card is 196 px wide, 280 px above 860 px while a part has
// `data-wide`, and scrolls inside when taller than `--nogat-map-legend-max-height`; up to 860 px
// it opens folded. The fold a person chooses is kept in the browser's localStorage under the
// GUI's `storage-key`, without it nowhere. `maplibreLegendControl(legend)` puts it in a MapLibre
// GL JS map's bottom-left corner and keeps it within the map's height.
// No shadow DOM: the page's stylesheet nogat-map-legend.css styles it with the tokens.
// Copy this file byte for byte (DEV-15.6); change it in Nogat design/kit/.

/** The legend's own words, in Polish; another language replaces them. */
export const LEGEND_TEXTS = {
  title: "Legenda",
};

/** The screens on which the legend opens folded: the kit's phone. */
const PHONE = "(max-width: 860px)";
/** What the browser keeps under `storage-key`. */
const FOLDED = "folded";
const OPEN = "open";
/** A part of the GUI's: a child section with its id. */
const PART = "section[data-part]";
/** The class of a part's subheading, the kit's own. */
const LABEL = "nogat-map-legend-label";
/** The margin MapLibre GL JS keeps around a control in its corner [px]. */
const MARGIN = 10;
/** The least height the legend keeps on a small map [px]. */
const LEAST = 48;

const CHEVRON =
  '<svg class="nogat-map-legend-chevron" viewBox="0 0 20 20" aria-hidden="true">' +
  '<path d="M6 8l4 4 4-4"/></svg>';

/** The custom element `<nogat-map-legend>`. */
export class NogatMapLegend extends HTMLElement {
  static observedAttributes = ["folded", "storage-key"];

  constructor() {
    super();
    this._texts = LEGEND_TEXTS;
    this._heading = null;
    this._button = null;
    this._title = null;
    this._started = false;
    this._observer = new MutationObserver(() => this._adopt());
  }

  /** @returns {boolean} whether the card shows only its heading */
  get folded() {
    return this.hasAttribute("folded");
  }

  /** @param {boolean} value fold (true) or unfold (false) the card; not kept */
  set folded(value) {
    this.toggleAttribute("folded", Boolean(value));
  }

  /** @returns {object} the words */
  get texts() {
    return this._texts;
  }

  /** @param {object} value words in place of LEGEND_TEXTS */
  set texts(value) {
    this._texts = { ...LEGEND_TEXTS, ...value };
    if (this._title) this._title.textContent = this._texts.title;
  }

  connectedCallback() {
    // A property set before the element was defined shadows its setter; take it over.
    for (const name of ["folded", "texts"]) {
      if (!Object.prototype.hasOwnProperty.call(this, name)) continue;
      const value = this[name];
      delete this[name];
      this[name] = value;
    }
    if (!this._heading) this._build();
    if (!this._started) {
      this._started = true;
      const kept = this._kept();
      if (kept !== null) this.folded = kept;
      else if (!this.folded && window.matchMedia(PHONE).matches) this.folded = true;
    }
    this._adopt();
    this._observer.observe(this, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-label"],
    });
  }

  disconnectedCallback() {
    this._observer.disconnect();
  }

  attributeChangedCallback(name) {
    if (name === "folded") {
      this._button?.setAttribute("aria-expanded", String(!this.folded));
    } else if (this._started) {
      const kept = this._kept();
      if (kept !== null) this.folded = kept;
    }
  }

  /** The fold kept under `storage-key`: true folded, false open, null nothing kept. */
  _kept() {
    const key = this.getAttribute("storage-key");
    if (!key) return null;
    try {
      const kept = localStorage.getItem(key);
      return kept === FOLDED ? true : kept === OPEN ? false : null;
    } catch {
      return null;
    }
  }

  /** A person's fold: shown, then kept under `storage-key`. */
  _toggle() {
    this.folded = !this.folded;
    const key = this.getAttribute("storage-key");
    if (!key) return;
    try {
      localStorage.setItem(key, this.folded ? FOLDED : OPEN);
    } catch {
      // A browser that keeps nothing still folds the card.
    }
  }

  /** Draw the heading „Legenda” and its fold button. */
  _build() {
    const heading = document.createElement("h2");
    heading.className = "nogat-map-legend-title";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "nogat-map-legend-fold";
    button.setAttribute("aria-expanded", String(!this.folded));
    const title = document.createElement("span");
    title.textContent = this._texts.title;
    button.append(title);
    button.insertAdjacentHTML("beforeend", CHEVRON);
    button.addEventListener("click", () => this._toggle());
    heading.append(button);
    this._heading = heading;
    this._button = button;
    this._title = title;
  }

  /**
   * Keep the heading first and give each part its subheading from `data-label`, after any change
   * of the GUI's: a part added, moved, emptied or relabelled. Changes nothing when all is in
   * place, so its own changes end the round.
   */
  _adopt() {
    if (this.firstElementChild !== this._heading) this.prepend(this._heading);
    for (const part of this.children) {
      if (!part.matches(PART)) continue;
      const label = (part.getAttribute("data-label") ?? "").trim();
      let sub = [...part.children].find((child) => child.classList.contains(LABEL)) ?? null;
      if (!label) {
        sub?.remove();
        continue;
      }
      if (!sub) {
        sub = document.createElement("h3");
        sub.className = LABEL;
      }
      if (sub.textContent !== label) sub.textContent = label;
      if (part.firstElementChild !== sub) part.prepend(sub);
    }
  }
}

if (!customElements.get("nogat-map-legend")) {
  customElements.define("nogat-map-legend", NogatMapLegend);
}

/**
 * The legend as a control of a MapLibre GL JS map (DEV-15.19): its container holds `legend` in
 * the bottom-left corner unless `addControl` names another, and on each resize of the map gives
 * it `--nogat-map-legend-max-height`, the map's height less the controls above and beside it in
 * the corner, so a tall legend scrolls inside. A value the GUI sets on the element itself wins.
 *
 * @param {NogatMapLegend} legend the GUI's legend, its parts added before or after
 * @param {{position?: string}} [options] the corner when `addControl` names none, "bottom-left"
 * @returns {{onAdd: Function, onRemove: Function, getDefaultPosition: Function}} the IControl
 */
export function maplibreLegendControl(legend, options = {}) {
  let map = null;
  let container = null;
  let frame = 0;
  const fit = () => {
    if (!map || !container?.isConnected) return;
    const area = map.getContainer();
    const corner = container.parentElement;
    const above = area.querySelector(".maplibregl-ctrl-top-left")?.offsetHeight ?? 0;
    const beside = Math.max(corner.offsetHeight - container.offsetHeight - MARGIN, 0);
    const room = Math.max(area.clientHeight - above - beside - 2 * MARGIN, LEAST);
    container.style.setProperty("--nogat-map-legend-max-height", `${Math.floor(room)}px`);
  };
  return {
    onAdd(added) {
      map = added;
      container = document.createElement("div");
      container.className = "maplibregl-ctrl nogat-map-legend-control";
      container.append(legend);
      map.on("resize", fit);
      // MapLibre puts the container in its corner after onAdd returns.
      frame = requestAnimationFrame(fit);
      return container;
    },
    onRemove() {
      cancelAnimationFrame(frame);
      map?.off("resize", fit);
      container?.remove();
      map = null;
      container = null;
    },
    getDefaultPosition() {
      return options.position ?? "bottom-left";
    },
  };
}
