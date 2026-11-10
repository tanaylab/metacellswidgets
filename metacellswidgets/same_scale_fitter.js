// The browser code of the editor's same scale fitter (see ``_SameScaleFitter`` in ``forms.py``), which follows
// SomeGraphs' ``SAME_SCALE_SCRIPT``: an invisible element which applies ``someGraphsFitSameScale`` to each figure drawn
// in its figure box. It may be rendered before it is in the page, so it first waits for its figure box to contain it.

function render({ el }) {
  el.style.height = "0";
  let observer = null;
  const watchBox = () => {
    const box = el.closest(".mw-figure-box");
    if (!box) {
      return false;
    }
    const fit = () => box.querySelectorAll(".js-plotly-plot").forEach(someGraphsFitSameScale);
    observer.disconnect();
    observer = new MutationObserver(fit);
    observer.observe(box, { childList: true, subtree: true });
    fit();
    return true;
  };
  observer = new MutationObserver(watchBox);
  if (!watchBox()) {
    observer.observe(document.body, { childList: true, subtree: true });
  }
  return () => observer.disconnect();
}

export default { render };
