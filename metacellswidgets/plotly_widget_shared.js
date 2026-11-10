// Shared by the browser code of the editor's plotly loader and figure widgets (see ``_PlotlyLoader`` and
// ``_EditorFigureWidget`` in ``forms.py``): the promise of plotly's widget module, which the loader resolves once it
// loads it, and each figure widget awaits. Whichever runs first makes it.

function plotlyWidgetModule() {
  if (!window.metacellsWidgetsPlotly) {
    let resolve = null;
    const promise = new Promise((resolver) => {
      resolve = resolver;
    });
    window.metacellsWidgetsPlotly = { promise, resolve };
  }
  return window.metacellsWidgetsPlotly;
}
