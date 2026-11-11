// The browser code of the editor's same scale fitter (see ``_SameScaleFitter`` in ``forms.py``), which follows
// SomeGraphs' ``SAME_SCALE_SCRIPT`` and ``plotly_widget_shared.js``: an invisible element which applies
// ``someGraphsFitSameScale`` to each figure drawn in its figure box. It may be rendered before it is in the page, so it
// first waits for its figure box to contain it. A figure must be changed by the copy of Plotly which drew it: plotly's
// widget module brings its own copy (``is_plotly_widget``), and a Plotly output is drawn by the global one (which
// ``someGraphsFitSameScale`` takes by default once the figure is drawn).

function render({ model, el }) {
  el.style.height = "0";
  const plotlyPromise = model.get("is_plotly_widget")
    ? plotlyWidgetModule().promise.then((plotlyWidget) => plotlyWidget.plotly)
    : Promise.resolve(undefined);
  let observer = null;
  const watchBox = () => {
    const box = el.closest(".mw-figure-box");
    if (!box) {
      return false;
    }
    const fit = () =>
      plotlyPromise.then((plotly) =>
        box.querySelectorAll(".js-plotly-plot").forEach((graph) => someGraphsFitSameScale(graph, plotly)));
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
