// The browser code of the browser tests (see ``conftest.py``), which runs in every page they open. It works on the
// notebook open in JupyterLab, through the application JupyterLab exposes to the page.
window.browserTests = {
  // Whether a notebook is open and its kernel is idle.
  isKernelIdle() {
    const panel = window.jupyterapp && window.jupyterapp.shell.currentWidget;
    const session = panel && panel.sessionContext && panel.sessionContext.session;
    return Boolean(session && session.kernel && session.kernel.status === "idle");
  },

  // Append a cell with the `source` code to the notebook, start running it, and give its index. The notebook makes the
  // new cell's widget a little after the cell is inserted, so this waits for it, lest it run the previous cell.
  async runCell(source) {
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
  cellSource(index) {
    return window.jupyterapp.shell.currentWidget.content.widgets[index].model.sharedModel.getSource();
  },

  // Whether the cell at the `index` was run and the kernel is done with it.
  isCellDone(index) {
    const cell = window.jupyterapp.shell.currentWidget.content.widgets[index];
    return cell.model.executionCount !== null && this.isKernelIdle();
  },

  // Whether a unit is as many pixels along both axes of the drawn Plotly `graph` (within 1%).
  isSameScale(graph) {
    const pixelsPerUnit = (axis) => axis._length / Math.abs(axis.range[1] - axis.range[0]);
    const xPixels = pixelsPerUnit(graph._fullLayout.xaxis);
    const yPixels = pixelsPerUnit(graph._fullLayout.yaxis);
    return Math.abs(xPixels - yPixels) <= 0.01 * yPixels;
  },

  // The number of points of the drawn Plotly `graph` which a selection (a box or a lasso) selected.
  nSelectedPoints(graph) {
    return graph.data.reduce((count, trace) => count + (trace.selectedpoints ? trace.selectedpoints.length : 0), 0);
  },

  // Whether the Plotly graph in the `cell` element is drawn, and the hovers of its first trace are built.
  isFirstTraceHoverBuilt(cell) {
    const graph = cell.querySelector(".js-plotly-plot");
    return Boolean(graph && graph.data && graph.data[0].text !== undefined);
  },
};
