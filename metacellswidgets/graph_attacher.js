// The browser code of the graph attacher (see ``_GraphAttacher`` in ``forms.py``), which follows SomeGraphs'
// ``SOME_GRAPHS_SCRIPT`` and ``plotly_widget_shared.js``: an invisible element which applies ``someGraphsAttach`` to
// each figure drawn in its figure box (fitting a same scale graph, and building a heatmap's cell hovers). It may be
// rendered before it is in the page, so it first waits for its figure box to contain it. A figure must be changed by
// the copy of Plotly which drew it: plotly's widget module brings its own copy (``is_plotly_widget``), and a Plotly
// output is drawn by the global one (which ``someGraphsAttach`` takes by default once the figure is drawn).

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
    const attach = () =>
      plotlyPromise.then((plotly) =>
        box.querySelectorAll(".js-plotly-plot").forEach((graph) => someGraphsAttach(graph, plotly)));
    observer.disconnect();
    observer = new MutationObserver(attach);
    observer.observe(box, { childList: true, subtree: true });
    attach();
    return true;
  };
  observer = new MutationObserver(watchBox);
  if (!watchBox()) {
    observer.observe(document.body, { childList: true, subtree: true });
  }
  return () => observer.disconnect();
}

export default { render };
