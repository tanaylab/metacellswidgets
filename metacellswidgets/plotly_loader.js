// The browser code of the editor's plotly loader (see ``_PlotlyLoader`` in ``forms.py``), which follows
// ``plotly_widget_shared.js``: it loads plotly's widget module once, for every figure widget, from its gzipped
// ``bundle``.

export default {
  async initialize({ model }) {
    const compressed = new Blob([model.get("bundle")]).stream();
    const code = await new Response(compressed.pipeThrough(new DecompressionStream("gzip"))).text();
    const url = URL.createObjectURL(new Blob([code], { type: "text/javascript" }));
    try {
      plotlyWidgetModule().resolve(await import(url));
    } finally {
      URL.revokeObjectURL(url);
    }
  },
};
