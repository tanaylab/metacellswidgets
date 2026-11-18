// The browser code of the editor's plotly loader (see ``_PlotlyLoader`` in ``forms.py``), which follows
// ``plotly_widget_shared.js``: it loads plotly's widget module once, for every figure widget. It fetches the module's
// code from its ``url``, which the browser caches. If that fails (e.g. offline, or the code isn't ``code_size`` bytes,
// or it doesn't load), it asks the kernel for the code, by setting ``is_bundle_needed``, and loads it from the gzipped
// ``bundle`` the kernel then sends.
//
// The module brings its own copy of Plotly, which sets the global ``Plotly``. A page may already hold another copy
// (e.g. the one which draws Plotly outputs), so this keeps the module's copy with the module, and restores the previous
// one.

// How long to wait for the response to start before asking the kernel for the code instead.
const RESPONSE_TIMEOUT_MILLISECONDS = 10000;

async function fetched_code(url, size) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), RESPONSE_TIMEOUT_MILLISECONDS);
  try {
    const response = await fetch(url, { signal: controller.signal });
    clearTimeout(timer);
    if (!response.ok) {
      throw new Error(`fetching ${url} failed: ${response.status}`);
    }
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength !== size) {
      throw new Error(`fetched ${bytes.byteLength} bytes of ${url} instead of ${size}`);
    }
    return new TextDecoder().decode(bytes);
  } finally {
    clearTimeout(timer);
  }
}

function kernel_code(model) {
  return new Promise((resolve) => {
    model.on("change:bundle", async () => {
      const compressed = new Blob([model.get("bundle")]).stream();
      resolve(await new Response(compressed.pipeThrough(new DecompressionStream("gzip"))).text());
    });
    model.set("is_bundle_needed", true);
    model.save_changes();
  });
}

async function loaded_module(code) {
  const url = URL.createObjectURL(new Blob([code], { type: "text/javascript" }));
  const previous_plotly = window.Plotly;
  try {
    const module = await import(url);
    return { module, plotly: window.Plotly };
  } finally {
    URL.revokeObjectURL(url);
    if (previous_plotly) {
      window.Plotly = previous_plotly;
    }
  }
}

export default {
  async initialize({ model }) {
    let loaded = null;
    try {
      loaded = await loaded_module(await fetched_code(model.get("url"), model.get("code_size")));
    } catch (error) {
      console.warn("metacellswidgets: loading plotly's widget code from the kernel:", error);
      loaded = await loaded_module(await kernel_code(model));
    }
    plotly_widget_module().resolve(loaded);
  },
};
