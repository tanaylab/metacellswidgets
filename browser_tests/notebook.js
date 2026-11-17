// The browser code of the browser tests (see ``conftest.py``), which runs in every page they open. It works on the
// notebook open in JupyterLab, through the application JupyterLab exposes to the page.
window.browserTests = {
  // Whether a notebook is open and its kernel is idle.
  isKernelIdle() {
    const panel = window.jupyterapp && window.jupyterapp.shell.currentWidget;
    const session = panel && panel.sessionContext && panel.sessionContext.session;
    return Boolean(session && session.kernel && session.kernel.status === "idle");
  },

  // Append a cell with the `source` code to the notebook, start running it, and give its index.
  runCell(source) {
    const notebook = window.jupyterapp.shell.currentWidget.content;
    const model = notebook.model.sharedModel;
    model.insertCell(model.cells.length, { cell_type: "code", source });
    notebook.activeCellIndex = notebook.widgets.length - 1;
    window.jupyterapp.commands.execute("notebook:run-cell");
    return notebook.widgets.length - 1;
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

  // Whether the Plotly graph in the `cell` element is drawn, and the hovers of its first trace are built.
  isFirstTraceHoverBuilt(cell) {
    const graph = cell.querySelector(".js-plotly-plot");
    return Boolean(graph && graph.data && graph.data[0].text !== undefined);
  },
};
