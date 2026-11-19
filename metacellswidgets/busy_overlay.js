// The browser code of the editor's busy overlay (see ``_BusyOverlay`` in ``forms.py``): while ``is_busy``, a
// translucent layer which dims the shown figure, with a spinning ring and a "Drawing..." label at its center. The
// overlay shares the figure's grid cell, so it covers the figure; this code only fills the cell. If
// ``is_until_displayed``, the layer also hides itself once the content beside it is displayed (for a graph shown by a
// cell, outside the editor).

const STYLE_ID = "mw-busy-overlay-style";

function add_style() {
  // The ring's spinning, defined once per page.
  if (document.getElementById(STYLE_ID)) {
    return;
  }
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = "@keyframes mw-busy-spin { to { transform: rotate(360deg); } }";
  document.head.append(style);
}

function render({ model, el }) {
  add_style();
  // The widget's element gets only what its ipywidgets ``Layout`` doesn't manage (applying the layout resets the
  // others, e.g. ``display``), and passes the mouse through to the figure. The visible layer is an element of its own.
  el.style.position = "relative";
  el.style.zIndex = "20";
  el.style.pointerEvents = "none";
  const layer = document.createElement("div");
  layer.style.position = "absolute";
  layer.style.inset = "0";
  layer.style.background = "rgba(255, 255, 255, 0.6)";
  layer.style.display = "flex";
  layer.style.flexDirection = "column";
  layer.style.alignItems = "center";
  layer.style.justifyContent = "center";
  layer.style.gap = "8px";
  layer.style.pointerEvents = "auto";

  const ring = document.createElement("div");
  ring.style.width = "64px";
  ring.style.height = "64px";
  ring.style.boxSizing = "border-box";
  ring.style.border = "6px solid #dde3ec";
  ring.style.borderTopColor = "#3b5d93";
  ring.style.borderRadius = "50%";
  ring.style.animation = "mw-busy-spin 0.9s linear infinite";
  const label = document.createElement("div");
  label.textContent = "Drawing...";
  label.style.color = "#3b5d93";
  label.style.fontSize = "13px";
  layer.append(ring, label);
  el.append(layer);

  const show = () => {
    layer.style.visibility = model.get("is_busy") ? "visible" : "hidden";
  };
  show();
  model.on("change:is_busy", show);
  if (model.get("is_until_displayed")) {
    hide_when_displayed(model, el);
  }
  return () => model.off("change:is_busy", show);
}

// The time (in milliseconds) the content must stay unchanged to count as displayed.
const SETTLED_MILLISECONDS = 500;

function hide_when_displayed(model, el) {
  // Stop being busy once the content beside the overlay in its box (the overlay's parent) is displayed: it has
  // something of a non-zero size, and neither it nor its size changed for a while. The same test serves every kind of
  // content (an interactive figure, an image, a page). The kernel learns of it, so it can show the overlay again later
  // (e.g. while it renders a file to download).
  const box = el.parentElement;
  if (!box) {
    requestAnimationFrame(() => hide_when_displayed(model, el));
    return;
  }
  let timer = null;
  const is_shown = () =>
    [...box.children].some(
      (child) => child !== el && child.getBoundingClientRect().height > 0 && child.querySelector("*"),
    );
  const mutations = new MutationObserver(() => settle());
  const resizes = new ResizeObserver(() => settle());
  const settle = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (is_shown()) {
        model.set("is_busy", false);
        model.save_changes();
        box.style.minHeight = "";
        mutations.disconnect();
        resizes.disconnect();
      }
    }, SETTLED_MILLISECONDS);
  };
  mutations.observe(box, { childList: true, subtree: true, attributes: true, characterData: true });
  resizes.observe(box);
  settle();
}

export default { render };
