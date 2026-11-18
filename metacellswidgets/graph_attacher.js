// The browser code of the graph attacher (see ``_GraphAttacher`` in ``forms.py``), which follows SomeGraphs'
// ``SOME_GRAPHS_SCRIPT`` and ``plotly_widget_shared.js``: an invisible element which applies ``some_graphs_attach`` to
// each figure drawn in its figure box (fitting a same scale graph, and building a heatmap's cell hovers). It may be
// rendered before it is in the page, so it first waits for its figure box to contain it. A figure must be changed by
// the copy of Plotly which drew it: plotly's widget module brings its own copy (``is_plotly_widget``), and a Plotly
// output is drawn by the global one (which ``some_graphs_attach`` takes by default once the figure is drawn).

function render({ model, el }) {
  el.style.height = "0";
  const plotly_promise = model.get("is_plotly_widget")
    ? plotly_widget_module().promise.then((plotly_widget) => plotly_widget.plotly)
    : Promise.resolve(undefined);
  let observer = null;
  const watch_box = () => {
    const box = el.closest(".mw-figure-box");
    if (!box) {
      return false;
    }
    const attach = () =>
      plotly_promise.then((plotly) =>
        box.querySelectorAll(".js-plotly-plot").forEach((graph) => some_graphs_attach(graph, plotly)));
    observer.disconnect();
    observer = new MutationObserver(attach);
    observer.observe(box, { childList: true, subtree: true });
    attach();
    return true;
  };
  observer = new MutationObserver(watch_box);
  if (!watch_box()) {
    observer.observe(document.body, { childList: true, subtree: true });
  }
  return () => observer.disconnect();
}

export default { render };
