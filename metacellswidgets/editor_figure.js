// The browser code of the editor's figure widget (see ``_EditorFigureWidget`` in ``forms.py``), which follows
// ``plotly_widget_shared.js``: plotly's own figure widget, from the module the plotly loader loads, which also reports
// its draws. The kernel sends a new ``draw_request`` after each change of the figure. One change may make plotly draw
// several times, so once plotly has drawn nothing for a while after a new request, this sets ``drawn_request`` to it.

const plotly_widget = (await plotly_widget_module().promise).module;

const DRAW_EVENTS = ["plotly_afterplot", "plotly_relayout", "plotly_restyle", "plotly_update"];

// How long plotly must draw nothing after a request before it counts as shown.
const QUIET_MILLISECONDS = 200;

export default () => {
  const widget = plotly_widget.default();
  return {
    initialize: widget.initialize,
    render(context) {
      const { model, el } = context;
      let timer = null;
      const report_when_quiet = () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
          if (model.get("drawn_request") !== model.get("draw_request")) {
            model.set("drawn_request", model.get("draw_request"));
            model.save_changes();
          }
        }, QUIET_MILLISECONDS);
      };
      model.on("change:draw_request", report_when_quiet);
      // Plotly's events are available only once plotly has made the figure, which it announces on the document.
      const on_first_render = (event) => {
        if (event.detail.element === el) {
          document.removeEventListener("plotlywidget-after-render", on_first_render);
          DRAW_EVENTS.forEach((name) => el.on(name, report_when_quiet));
          report_when_quiet();
        }
      };
      document.addEventListener("plotlywidget-after-render", on_first_render);
      const remove = widget.render(context);
      return () => {
        clearTimeout(timer);
        model.off("change:draw_request", report_when_quiet);
        document.removeEventListener("plotlywidget-after-render", on_first_render);
        remove();
      };
    },
  };
};
