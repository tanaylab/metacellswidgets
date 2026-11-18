// Shared by the browser code of the editor's plotly loader, figure widgets and graph attachers (see
// ``_PlotlyLoader``, ``_EditorFigureWidget`` and ``_GraphAttacher`` in ``forms.py``): the promise of plotly's widget
// ``module`` and the copy of ``plotly`` it brings, which the loader resolves once it loads them, and the others await.
// Whichever runs first makes it.
//
// It lives on ``window``, which outlives a kernel restart, so a page may hold one made by older code. Its name changes
// whenever what it holds changes, so older code's value is never read as this code's.

const PLOTLY_WIDGET_MODULE_NAME = "metacells_widgets_plotly_2";

function plotly_widget_module() {
  if (!window[PLOTLY_WIDGET_MODULE_NAME]) {
    let resolve = null;
    const promise = new Promise((resolver) => {
      resolve = resolver;
    });
    window[PLOTLY_WIDGET_MODULE_NAME] = { promise, resolve };
  }
  return window[PLOTLY_WIDGET_MODULE_NAME];
}
