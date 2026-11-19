// The browser code of the browser tests (see ``conftest.py``), which runs in every page they open. It works on the
// notebook open in JupyterLab, through the application JupyterLab exposes to the page.
window.browser_tests = {
  // Whether a notebook is open and its kernel is idle.
  is_kernel_idle() {
    const panel = window.jupyterapp && window.jupyterapp.shell.currentWidget;
    const session = panel && panel.sessionContext && panel.sessionContext.session;
    return Boolean(session && session.kernel && session.kernel.status === "idle");
  },

  // Append a cell with the `source` code to the notebook, start running it, and give its index. The notebook makes the
  // new cell's widget a little after the cell is inserted, so this waits for it, lest it run the previous cell.
  async run_cell(source) {
    const notebook = window.jupyterapp.shell.currentWidget.content;
    const model = notebook.model.sharedModel;
    const index = model.cells.length;
    model.insertCell(index, { cell_type: "code", source });
    while (notebook.widgets.length <= index) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    notebook.activeCellIndex = index;
    window.jupyterapp.commands.execute("notebook:run-cell");
    return index;
  },

  // The code of the cell at the `index`.
  cell_source(index) {
    return window.jupyterapp.shell.currentWidget.content.widgets[index].model.sharedModel.getSource();
  },

  // Whether the cell at the `index` was run and the kernel is done with it.
  is_cell_done(index) {
    const cell = window.jupyterapp.shell.currentWidget.content.widgets[index];
    return cell.model.executionCount !== null && this.is_kernel_idle();
  },

  // Whether a unit is as many pixels along both axes of the drawn Plotly `graph` (within 1%).
  is_same_scale(graph) {
    const pixels_per_unit = (axis) => axis._length / Math.abs(axis.range[1] - axis.range[0]);
    const x_pixels = pixels_per_unit(graph._fullLayout.xaxis);
    const y_pixels = pixels_per_unit(graph._fullLayout.yaxis);
    return Math.abs(x_pixels - y_pixels) <= 0.01 * y_pixels;
  },

  // The number of points of the drawn Plotly `graph` which a selection (a box or a lasso) selected.
  n_selected_points(graph) {
    return graph.data.reduce((count, trace) => count + (trace.selectedpoints ? trace.selectedpoints.length : 0), 0);
  },

  // Whether the Plotly graph in the `cell` element is drawn, and the hovers of its first trace are built.
  is_first_trace_hover_built(cell) {
    const graph = cell.querySelector(".js-plotly-plot");
    return Boolean(graph && graph.data && graph.data[0].text !== undefined);
  },

  // Start recording the names of the attributes in each widget update the page sends to the kernel (see
  // `sent_update_names`). Recording again starts afresh.
  record_sent_updates() {
    const kernel = window.jupyterapp.shell.currentWidget.sessionContext.session.kernel;
    this.sent_updates = [];
    if (!kernel.browser_tests_send) {
      kernel.browser_tests_send = kernel.sendShellMessage.bind(kernel);
      kernel.sendShellMessage = (message, ...rest) => {
        const data = message.header.msg_type === "comm_msg" ? message.content.data : null;
        if (data && data.method === "update") {
          this.sent_updates.push(...Object.keys(data.state || {}));
        }
        return kernel.browser_tests_send(message, ...rest);
      };
    }
  },

  // The names of the attributes in the widget updates sent since `record_sent_updates`.
  sent_update_names() {
    return this.sent_updates;
  },
};
