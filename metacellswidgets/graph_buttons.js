// The browser code of the buttons of a shown graph (see ``_GraphButtons`` in ``forms.py``): small buttons on top of the
// graph, at its top left corner. If ``is_editable``, the "Edit" button (a pencil) comes first. Clicking it replaces the
// code of its cell, if the cell still has the ``expected`` code, by the ``replacement`` code (which edits the graph),
// and runs the cell. This needs the notebook's app, which JupyterLab and Notebook 7 expose only when started with
// ``expose_app_in_browser=True``; otherwise it says how to edit the graph. Clicking the download button asks the kernel
// to open the menu of the formats to download (see ``_DownloadMenu`` in ``forms.py``).

function small_button(icon, title) {
  // A small button with the ``icon``, which looks like the editor's buttons.
  const button = document.createElement("button");
  button.className = "jupyter-widgets jupyter-button widget-button";
  button.title = title;
  button.style.width = "2.5em";
  button.innerHTML = `<i class="fa fa-${icon}"></i>`;
  return button;
}

function render({ model, el }) {
  // On top of the graph, which is the next element in the buttons' box.
  el.style.position = "absolute";
  el.style.top = "4px";
  el.style.left = "4px";
  el.style.zIndex = "10";
  requestAnimationFrame(() => {
    if (el.parentElement) {
      el.parentElement.style.position = "relative";
    }
  });

  const row = document.createElement("div");
  row.style.display = "flex";
  const message = document.createElement("div");
  el.append(row, message);

  if (model.get("is_editable")) {
    const edit = small_button("pencil", "Edit");
    row.append(edit);
    edit.addEventListener("click", async () => {
      const app = window.jupyterapp;
      if (!app) {
        message.textContent =
          "To edit the graph, add .edit() after its call and run the cell. " +
          "To make this button do it, start JupyterLab with --LabApp.expose_app_in_browser=True " +
          "(Notebook 7: --JupyterNotebookApp.expose_app_in_browser=True).";
        return;
      }
      const panel = app.shell.currentWidget;
      const notebook = panel && panel.content;
      const cell = notebook && notebook.widgets && notebook.widgets.find((each) => each.node.contains(el));
      if (!cell) {
        message.textContent = "Can't find the cell of this graph.";
        return;
      }
      // The kernel's record of the cell's code may differ in the white space at its end.
      if (cell.model.sharedModel.getSource().trimEnd() !== model.get("expected").trimEnd()) {
        message.textContent = "The cell changed since it ran. Run it again to edit the graph.";
        return;
      }
      cell.model.sharedModel.setSource(model.get("replacement"));
      notebook.activeCellIndex = notebook.widgets.indexOf(cell);
      await app.commands.execute("notebook:run-cell");
    });
  }

  const download = small_button("download", "Download");
  row.append(download);
  download.addEventListener("click", () => model.send({ request: "download" }));
}

export default { render };
