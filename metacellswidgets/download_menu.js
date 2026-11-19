// The browser code of the menu of the formats to download a graph in (see ``_DownloadMenu`` in ``forms.py``): while
// ``is_open``, a small list floating over the figure, with an entry per format and "Cancel". In the editor's toolbar it
// floats under the place it has in the row (right after the download button); if ``is_at_corner``, it floats under the
// buttons at the top left corner of a shown graph. Picking a format closes the menu and asks the kernel for the file.
// The kernel answers with the file's name and its bytes, which the browser downloads (asking where to save them if the
// browser is set so).

function menu_button(label) {
  // An entry of the menu, which looks like the editor's buttons.
  const button = document.createElement("button");
  button.className = "jupyter-widgets jupyter-button widget-button";
  button.textContent = label;
  button.style.width = "100%";
  button.style.margin = "0";
  button.style.textAlign = "left";
  return button;
}

function download(file_name, buffer) {
  // Download the ``buffer`` (a ``DataView`` of the file's bytes) as a file named ``file_name``.
  const url = URL.createObjectURL(new Blob([buffer], { type: "application/octet-stream" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = file_name;
  document.body.append(link);
  link.click();
  link.remove();
  // The browser reads the file after the click returns, so it is released only later.
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function render({ model, el }) {
  el.style.position = model.get("is_at_corner") ? "absolute" : "relative";
  if (model.get("is_at_corner")) {
    el.style.top = "36px";
    el.style.left = "4px";
  }
  el.style.zIndex = "30";

  const panel = document.createElement("div");
  panel.className = "mw-download-menu";
  panel.style.position = "absolute";
  panel.style.top = model.get("is_at_corner") ? "0" : "100%";
  panel.style.left = "0";
  panel.style.display = "flex";
  panel.style.flexDirection = "column";
  panel.style.gap = "2px";
  panel.style.padding = "4px";
  panel.style.background = "white";
  panel.style.border = "1px solid #c0c0c0";
  panel.style.boxShadow = "0 2px 6px rgba(0, 0, 0, 0.2)";
  panel.style.whiteSpace = "nowrap";
  el.append(panel);

  const close = () => {
    model.set("is_open", false);
    model.save_changes();
  };
  for (const [label, format] of model.get("entries")) {
    const entry = menu_button(label);
    entry.addEventListener("click", () => {
      close();
      model.send({ format });
    });
    panel.append(entry);
  }
  const cancel = menu_button("Cancel");
  cancel.addEventListener("click", close);
  panel.append(cancel);

  const show = () => {
    panel.style.display = model.get("is_open") ? "flex" : "none";
  };
  show();
  model.on("change:is_open", show);

  const on_message = (content, buffers) => download(content.file_name, buffers[0]);
  model.on("msg:custom", on_message);
  return () => {
    model.off("change:is_open", show);
    model.off("msg:custom", on_message);
  };
}

export default { render };
