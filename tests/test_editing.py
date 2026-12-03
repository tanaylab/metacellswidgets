"""
Test editing a form, without a kernel: its widgets change its arguments, and the graph is redrawn once per poll.
"""

import gzip
import time
from types import SimpleNamespace
from typing import Any
from typing import List

import plotly  # type: ignore
import pytest
from ipywidgets import Box  # type: ignore
from plotly.graph_objects import Figure  # type: ignore
from plotly.graph_objects import FigureWidget  # type: ignore
from somegraphspy import HeatmapGraph
from somegraphspy import MaybeFloatSize
from somegraphspy import PngImage

import metacellswidgets as mw
from metacellswidgets import forms
from metacellswidgets.forms import _BusyOverlay
from metacellswidgets.forms import _downloaded_file
from metacellswidgets.forms import _DownloadMenu
from metacellswidgets.forms import _EditSession
from metacellswidgets.forms import _GraphAttacher
from metacellswidgets.forms import _GraphButtons
from metacellswidgets.forms import _plotly_loader
from metacellswidgets.forms import _replace_figure
from metacellswidgets.forms import _show_with_buttons

from .test_daf_widgets import _full_daf
from .test_genes_heatmap import _daf as _heatmap_daf


def test_figure_follows_its_width() -> None:
    """
    The editor starts without the form's editors and figure, which its first poll makes and draws. It shows its busy
    overlay first, at the figure's height to be, so it waits for its width from the start. A shown figure waits for its
    width watcher to report a width (the editor shows its spinner meanwhile). Each width it reports fits the figure to
    its box. If none arrives in time after the figure is first drawn, the editor reports that the watcher failed and
    stops waiting.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    assert session._busy_overlay.is_busy and session._cancel.icon == "times"
    assert session._figure_box.layout.display is None and session._figure_stack.layout.min_height == "450px"
    assert not session._body.children
    assert session._poll_width()
    session._show_form()
    assert session._body.children
    assert form._is_redraw_due()
    form._poll_redraw(session._redraw)
    assert session._poll_width()
    assert session._figure is not None
    session._width_watcher.width = 1000
    assert not session._poll_width()
    assert session._figure.layout.width == 1000

    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    assert session._poll_width()
    session._unmeasured_since = time.monotonic() - 60
    assert session._poll_width()
    assert session._figure is not None
    session._figure.drawn_request = session._figure.draw_request
    assert session._poll_width()
    session._unmeasured_since = time.monotonic() - 60
    assert not session._poll_width()
    assert session._has_width_failed
    assert not session._poll_width()


def test_graph_attacher() -> None:
    """
    The figure's box holds a graph attacher, before and after the figure is made. The attacher's browser code is
    SomeGraphs' script, applied to the figure it finds in the box (by its class). The editor draws the scripted figure.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    assert "mw-figure-box" in session._figure_box._dom_classes
    assert session._graph_attacher in session._figure_column.children
    session._show_form()
    form._poll_redraw(session._redraw)
    assert session._figure is not None
    assert session._graph_attacher in session._figure_column.children
    assert "function some_graphs_attach(graph, plotly" in session._graph_attacher._esm
    assert 'el.closest(".mw-figure-box")' in session._graph_attacher._esm
    assert session._graph_attacher.is_plotly_widget


def _shown_output(box: Any) -> Any:
    """
    The output holding the graph in the ``box`` of a shown graph: the first of the stack at its end.
    """
    return box.children[-1].children[0]


def test_shown_figure_has_a_graph_attacher(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    A shown figure is in a figure box with a graph attacher, with or without an "Edit" button. The graph is in the
    state of the box's output (not only in the browser).
    """
    shown: List[Any] = []
    monkeypatch.setattr(forms, "display_in_cell", shown.append)
    monkeypatch.setattr(forms, "_is_in_notebook", lambda: True)
    graph = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B").graph()
    _show_with_buttons(None, "graph", graph, "file", is_scripted=True)
    _show_with_buttons(("expected", "replacement"), "graph", graph, "file", is_scripted=True)
    assert len(shown) == 2
    for box in shown:
        assert "mw-figure-box" in box._dom_classes
        assert any(isinstance(child, _GraphAttacher) and not child.is_plotly_widget for child in box.children)
        assert _shown_output(box).outputs[0]["data"]["text/plain"] == "'graph'"

    # A Plotly figure goes into the box too, rather than showing itself beside it. Its data is what plotly's renderer
    # gives, which outside a notebook is nothing unless one is chosen.
    monkeypatch.setattr(plotly.io.renderers, "default", "plotly_mimetype")
    shown.clear()
    _show_with_buttons(None, Figure(), graph, "file", is_scripted=True)
    assert len(shown) == 1
    assert _shown_output(shown[0]).outputs[0]["data"]


def test_shown_png_is_base64(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    A shown PNG image goes into the box's output as base64 text, as a notebook's output holds binary data.
    """
    shown: List[Any] = []
    monkeypatch.setattr(forms, "display_in_cell", shown.append)
    monkeypatch.setattr(forms, "_is_in_notebook", lambda: True)
    graph = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B").graph()
    _show_with_buttons(("expected", "replacement"), PngImage(b"abc"), graph, "file")
    assert len(shown) == 1
    assert _shown_output(shown[0]).outputs[0]["data"]["image/png"] == "YWJj"


def test_shown_graph_outside_a_notebook(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Outside a notebook (e.g. a plain IPython shell), a shown graph is shown as is, without buttons.
    """
    shown: List[Any] = []
    monkeypatch.setattr(forms, "display_in_cell", shown.append)
    graph = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B").graph()
    _show_with_buttons(("expected", "replacement"), "graph", graph, "file")
    assert shown == ["graph"]


def test_downloaded_files() -> None:
    """
    A graph is downloaded in each format as a file named by the format's suffix, holding what the graph's property of
    the format gives (text as UTF-8).
    """
    graph = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B").graph()
    name, data = _downloaded_file(graph, "A_vs_B.metacells", "png")
    assert name == "A_vs_B.metacells.png" and data[:8] == b"\x89PNG\r\n\x1a\n"
    name, data = _downloaded_file(graph, "A_vs_B.metacells", "svg")
    assert name == "A_vs_B.metacells.svg" and data.startswith(b"<svg")
    name, data = _downloaded_file(graph, "A_vs_B.metacells", "html")
    assert name == "A_vs_B.metacells.html" and b'<script src="https://cdn.plot.ly' in data
    name, data = _downloaded_file(graph, "A_vs_B.metacells", "standalone_html")
    assert name == "A_vs_B.metacells.standalone.html" and b"plotly.js v4.1.1" in data
    with pytest.raises(ValueError, match="unknown download format: jpeg"):
        _downloaded_file(graph, "A_vs_B.metacells", "jpeg")


def test_shown_graph_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    A shown graph has a download button, after the "Edit" button if it has one. Clicking it opens the menu of the
    formats. Picking one sends the file of the graph to the browser, while the busy overlay covers the graph.
    """
    shown: List[Any] = []
    monkeypatch.setattr(forms, "display_in_cell", shown.append)
    monkeypatch.setattr(forms, "_is_in_notebook", lambda: True)
    sent: List[Any] = []
    graph = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B").graph()
    _show_with_buttons(None, "graph", graph, "A_vs_B.metacells")
    _show_with_buttons(("expected", "replacement"), "graph", graph, "A_vs_B.metacells")
    for box, is_editable in zip(shown, (False, True)):
        buttons, menu = box.children[:2]
        assert isinstance(buttons, _GraphButtons) and buttons.is_editable == is_editable
        assert isinstance(menu, _DownloadMenu) and menu.is_at_corner and not menu.is_open
        overlay = box.children[-1].children[1]
        assert isinstance(overlay, _BusyOverlay) and not overlay.is_busy

        # The overlay is bound by a default, as pylint requires of a function defined in a loop (``cell-var-from-loop``).
        def send(content: Any, buffers: Any, overlay: _BusyOverlay = overlay) -> None:
            sent.append((content, len(buffers[0]), overlay.is_busy))

        monkeypatch.setattr(menu, "send", send)
        buttons._handle_custom_msg({"request": "download"}, [])
        assert menu.is_open
        menu._handle_custom_msg({"format": "svg"}, [])
        assert sent[-1][0] == {"file_name": "A_vs_B.metacells.svg"}
        assert sent[-1][1] > 0 and sent[-1][2]
        assert not overlay.is_busy


def test_editor_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    The editor's "Download" button is between "Revert" and "Done", and is disabled while no graph is shown. Clicking it
    opens the menu of the formats. Picking one sends the file of the shown graph, named by the form, to the browser.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    toolbar = session._editor.children[0].children
    assert list(toolbar[:5]) == [
        session._cancel,
        session._revert_button,
        session._download_button,
        session._download_menu,
        session._done,
    ]
    assert session._download_button.disabled
    session._show_form()
    form._poll_redraw(session._redraw)
    session._update_buttons()
    assert not session._download_button.disabled
    session._on_download(session._download_button)
    assert session._download_menu.is_open
    sent: List[Any] = []
    monkeypatch.setattr(session._download_menu, "send", lambda content, buffers: sent.append((content, buffers)))
    session._download("png")
    assert sent[0][0] == {"file_name": "A_vs_B.metacells.png"}
    assert sent[0][1][0][:8] == b"\x89PNG\r\n\x1a\n"


def test_spinner_follows_the_draws() -> None:
    """
    The figure widget gets plotly's code from one plotly loader per kernel. The browser fetches the code from a URL of
    the installed plotly's version, and only if that fails, gets it gzipped from the kernel. The spinner shows until the
    browser reports it has shown the figure's last change: the first draw, then each redraw.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    session._width_watcher.width = 1000
    session._poll_width()
    assert session._figure is not None
    loader = _plotly_loader()
    assert loader is _plotly_loader()
    assert f"@v{plotly.__version__}/" in loader.url
    assert loader.code_size == len(str(FigureWidget._esm).encode("utf8"))
    assert not loader.bundle
    loader.is_bundle_needed = True
    assert gzip.decompress(loader.bundle).decode("utf8") == str(FigureWidget._esm)
    assert len(session._figure._esm) < 10_000

    session._update_spinner()
    assert session._busy_overlay.is_busy
    session._figure.drawn_request = session._figure.draw_request
    session._update_spinner()
    assert not session._busy_overlay.is_busy

    form.request_redraw()
    form._poll_redraw(session._redraw)
    session._update_spinner()
    assert session._busy_overlay.is_busy
    session._figure.drawn_request = session._figure.draw_request
    session._update_spinner()
    assert not session._busy_overlay.is_busy
    assert session._cancel.icon == "times"


def test_drawing_in_a_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    In a notebook, a cell which shows a form's graph shows the busy spinner while the graph is drawn, at the size the
    figure is expected to get. The shown graph replaces it, with a spinner on top of it until the browser displays it.
    A graph which isn't shown has its spinner emptied when the cell ends. Without a notebook kernel (e.g. in a script),
    nothing is shown.
    """
    shown: List[Any] = []
    updates: List[Any] = []

    def display(value: Any, display_id: bool = False) -> Any:
        assert display_id
        shown.append(value)
        return SimpleNamespace(update=updates.append)

    monkeypatch.setattr(forms, "display_in_cell", display)
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", tweaks=[mw.Size(data_height=300)])
    form.svg  # pylint: disable=pointless-statement
    assert not shown

    monkeypatch.setattr(forms, "_is_in_notebook", lambda: True)
    monkeypatch.setattr(forms, "_IS_SPINNER_CLEANUP_REGISTERED", True)
    svg = form.svg
    assert len(shown) == 1 and not updates
    assert "Drawing..." in shown[0].data and "height: 400px" in shown[0].data and "width: 100%" in shown[0].data
    assert isinstance(svg, forms._EditableSvgImage)
    svg._ipython_display_()
    assert len(updates) == 1
    stacks = [child for child in updates[0].children if isinstance(child, Box)]
    assert len(stacks) == 1
    overlay = stacks[0].children[1]
    stack = stacks[0]
    assert isinstance(overlay, _BusyOverlay) and overlay.is_busy and overlay.is_until_displayed
    assert stack.layout.min_height == "400px"

    form.svg  # pylint: disable=pointless-statement
    forms._empty_pending_spinner()
    assert len(shown) == 2 and len(updates) == 2 and updates[1].data == ""


def test_busy_overlay_before_the_first_figure() -> None:
    """
    Before the first figure, the busy overlay shows at the size the figure is expected to get. In each dimension, the
    last ``Size`` tweak which gives it decides: its figure size, or its data size plus 100 pixels. Otherwise, the whole
    width and Plotly's default height. Once idle, the figure's box is hidden until there is a figure to show.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(
        x_gene="A", y_gene="B", tweaks=[mw.Size(height=200), mw.Size(width=600, data_height=300)]
    )
    session = _EditSession(form.source, form)
    assert session._figure_stack.children == (session._figure_cell, session._busy_overlay)
    assert session._figure_cell.layout.grid_area == session._busy_overlay.layout.grid_area == "stack"
    assert (session._figure_column.layout.width, session._figure_stack.layout.min_height) == ("600px", "400px")
    assert session._figure_column.layout.flex == "0 0 auto"
    session._show_busy(False)
    assert session._figure_box.layout.display == "none"

    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    assert (session._figure_column.layout.width, session._figure_stack.layout.min_height) == (None, "450px")


def test_incomplete_form_hides_the_figure() -> None:
    """
    While the form's arguments are incomplete (e.g. a cleared gene), the figure is hidden, since no change redraws it.
    Once they are complete, the pending redraw shows it again.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    assert session._figure_box.layout.display is None

    form.y_gene = None
    form.request_redraw()
    session._hide_incomplete_figure()
    assert session._figure_box.layout.display == "none"
    assert not form._is_redraw_due()

    form.y_gene = "B"
    assert form._is_redraw_due()
    form._poll_redraw(session._redraw)
    assert session._figure_box.layout.display is None


def test_drag_bars() -> None:
    """
    Dragging a bar sets that dimension of the last ``Size`` tweak, adding one if there is none, and leaves the other
    dimension as it was. The bars follow the figure's size: the drags start from it, and stop at the smallest figure's
    size. An explicit width makes the figure's column (and so the height bar) that wide. Otherwise, the column is no
    narrower than the smallest figure.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    session._width_watcher.width = 900
    session._poll_width()
    graph = form._kept_graph
    assert graph is not None
    minimal = graph.sizes.minimal
    assert (session._width_bar.start, session._height_bar.start) == (900, 450)
    assert (session._width_bar.smallest, session._height_bar.smallest) == (minimal.width, minimal.height)
    assert session._figure_column.layout.flex == "1 1 auto"
    assert session._figure_column.layout.min_width == f"{minimal.width}px"
    assert session._width_bar.layout.height == "450px"
    assert session._height_bar in session._figure_column.children

    session._height_bar.dragged = 600
    assert form.tweaks == [mw.Size(height=600)]
    session._width_bar.dragged = 500
    assert form.tweaks == [mw.Size(width=500, height=600)]

    form._poll_redraw(session._redraw)
    assert (session._width_bar.start, session._height_bar.start) == (500, 600)
    assert session._figure_column.layout.width == "500px"
    assert session._figure_column.layout.min_width is None
    assert session._width_bar.layout.height == "600px"
    assert session._width_bar.layout.flex == "0 0 auto"


def test_automatic_width_follows_the_box() -> None:
    """
    A graph which doesn't give its width keeps it automatic. Its figure is drawn as wide as its box, but no narrower than
    its smallest figure, without building or laying out the graph again (the browser's script keeps its pixel sizes
    exact). Nothing of this is written into the graph or the cell.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    graph = form._kept_graph
    assert graph is not None

    session._width_watcher.width = 900
    session._poll_width()
    assert form._kept_graph is graph
    assert graph.configuration.figure.size.width is None
    assert session._figure is not None and session._figure.layout.width == 900

    session._width_watcher.width = 10
    session._poll_width()
    assert session._figure.layout.width == graph.sizes.minimal.width
    assert graph.configuration.figure.size.width is None
    assert "Size" not in repr(form)


def test_drag_bars_keep_the_data_size() -> None:
    """
    Dragging a bar of a dimension which a ``Size`` gives as the data area's size keeps giving it so. It gets the dragged
    size less what the figure spends beside its data area.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", tweaks=[mw.Size(data_width=400)])
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    graph = form._kept_graph
    assert graph is not None
    sizes = graph.sizes
    assert sizes.data.width == 400
    assert session._figure_column.layout.width == f"{sizes.figure.width}px"
    assert session._width_bar.start == sizes.figure.width
    session._width_bar.dragged = sizes.figure.width + 100
    assert form.tweaks == [mw.Size(data_width=500)]


def test_drag_bars_keep_the_cell_size() -> None:
    """
    Dragging a bar of a dimension which a ``Size`` gives as the size of a heatmap's cells keeps giving it so. It gets the
    cell size which gives the dragged data area's size.
    """
    form = mw.DafWidgets(_heatmap_daf()).genes_heatmap(tweaks=[mw.Size(cell_width=40.0)])
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw)
    graph = form._kept_graph
    assert isinstance(graph, HeatmapGraph)
    sizes = graph.sizes
    session._width_bar.dragged = sizes.figure.width + 100
    assert form.tweaks is not None
    (size,) = form.tweaks
    assert isinstance(size, mw.Size)
    assert isinstance(size.cell_width, float)
    assert graph.data_size(cell_size=MaybeFloatSize(width=size.cell_width)).width == sizes.data.width + 100


def test_size_starts_at_the_shown_width() -> None:
    """
    A ``Size`` switched from "auto" starts from the width the figure is shown at (as wide as its box), not from the
    width its graph was laid out at. It follows the box when it is resized, which builds no graph.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", tweaks=[mw.Size()])
    session = _EditSession(form.source, form)
    session._show_form()
    session._width_watcher.width = 1200
    form._poll_redraw(session._redraw)
    graph = form._kept_graph
    assert graph is not None
    assert graph.sizes.figure.width != 1200
    assert session._tweaks is not None
    (row,) = session._tweaks._rows
    width = row._editor._width
    width.mode._dropdown.index = 1
    assert width.number.value == 1200
    width.mode._dropdown.index = 0
    session._width_watcher.width = 1300
    session._poll_width()
    width.mode._dropdown.index = 1
    assert width.number.value == 1300


def test_same_changes_dont_redraw() -> None:
    """
    A change of the tweaks which changes the shown graph the same way (a size switched from the figure to its data
    area, or a tweak added untouched) doesn't redraw it. Another change does. So does any change while the figure is
    hidden.
    """
    form = mw.DafWidgets(_heatmap_daf()).genes_heatmap(tweaks=[mw.Size(width=900)])
    session = _EditSession(form.source, form)
    session._show_form()
    form._poll_redraw(session._redraw, session._drawn_graph)
    graph = form._kept_graph
    assert graph is not None
    assert session._drawn_graph is graph
    sizes = graph.sizes
    redrawn: List[Any] = []

    def redraw(new_graph: Any) -> None:
        redrawn.append(new_graph)
        session._redraw(new_graph)

    same_tweaks: List[List[mw.Tweak]] = [
        [mw.Size(data_width=sizes.data.width)],
        [mw.Size(data_width=sizes.data.width), mw.Margins()],
    ]
    for tweaks in same_tweaks:
        form.tweaks = tweaks
        form.request_redraw()
        form._poll_redraw(redraw, session._drawn_graph)
        assert not redrawn
        assert form._kept_graph is graph

    form.tweaks = [mw.Size(width=950)]
    form.request_redraw()
    form._poll_redraw(redraw, session._drawn_graph)
    assert len(redrawn) == 1

    session._draw(None)
    form.request_redraw()
    form._poll_redraw(redraw, session._drawn_graph)
    assert len(redrawn) == 2


def test_advanced_sections() -> None:
    """
    The lists among the children of a form's editor, and the tweaks, are its sections, without their heads. The
    "Advanced" dropdown, above the first of them, shows the picked one and hides the others. Showing the form's widgets
    again (as a graph switch or Revert does) keeps the pick.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    session = _EditSession(form.source, form)
    session._show_form()
    sections = session._sections
    assert sections is not None
    assert [label for label, _title in sections._dropdown.options] == ["", "Hovers", "Tweaks"]
    editor, tweaks = session._body.children
    *_, advanced, hovers = editor.children
    assert advanced is sections
    assert hovers.children == (hovers._rows_box,) and tweaks.children == (tweaks._rows_box,)
    assert (hovers.layout.display, tweaks.layout.display) == ("none", "none")

    sections._dropdown.value = "Tweaks"
    assert (hovers.layout.display, tweaks.layout.display) == ("none", None)
    session._show_form()
    assert session._sections is not None and session._sections.value == "Tweaks"


def test_redraw_keeps_the_full_width() -> None:
    """
    Redrawing the figure keeps it as wide as the cell: replacing its layout doesn't drop its ``autosize``.
    """
    widget = FigureWidget()
    widget.layout.autosize = True
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    _replace_figure(widget, form.fig, 450)
    assert widget.layout.autosize is True


def test_redraw_resets_the_shown_layout() -> None:
    """
    Redrawing a figure first resets every property of the shown layout in the browser, so a property which the new
    figure doesn't set (e.g. a title removed with its tweak) doesn't remain there.
    """
    widget = FigureWidget()
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", tweaks=[mw.Title(text="Foo")])
    _replace_figure(widget, form.fig, 450)
    sent: List[Any] = []
    widget._send_relayout_msg = lambda layout_data, source_view_id=None: sent.append(layout_data)
    form.tweaks = None
    _replace_figure(widget, form.fig, 450)
    assert sent[0]["title"] is None
    assert "title" not in sent[-1]


def test_redraw_without_height() -> None:
    """
    Redrawing a figure which sets no height after one which does gives it the given height (its graph's), not the
    previous one.
    """
    widget = FigureWidget()
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", tweaks=[mw.Size(height=689)])
    _replace_figure(widget, form.fig, 500)
    assert widget.layout.height == 689
    form.tweaks = None
    _replace_figure(widget, form.fig, 500)
    assert widget.layout.height == 500


def _form_and_redraws() -> Any:
    """
    A gene-gene form with its editor, and a list collecting its redrawn graphs.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", colors=mw.GeneExpression("D"))
    form.editor()
    redraws: List[Any] = []
    return form, redraws


def test_edit() -> None:
    """
    Changing a widget changes its argument, and the next poll redraws the graph once.
    """
    form, redraws = _form_and_redraws()
    form._poll_redraw(redraws.append)
    assert not redraws

    form._bound["y_gene"]._combobox.value = "D (M)"
    # Gene B isn't a marker, so it is offered only once the choices aren't restricted to the markers.
    form._bound["x_gene"]._filter._dropdown.index = 1
    form._bound["x_gene"]._combobox.value = "B (L)"
    assert form.y_gene == "D"
    assert form.x_gene == "B"
    form._poll_redraw(redraws.append)
    assert len(redraws) == 1
    form._poll_redraw(redraws.append)
    assert len(redraws) == 1


def test_hold_redraw() -> None:
    """
    While held, the graph is not redrawn; once released, the pending request redraws it.
    """
    form, redraws = _form_and_redraws()
    with form.hold_redraw():
        form._bound["x_gene"]._combobox.value = "D (M)"
        form._poll_redraw(redraws.append)
        assert not redraws
    form._poll_redraw(redraws.append)
    assert len(redraws) == 1


def test_incomplete() -> None:
    """
    A missing gene leaves the graph undrawn; no sizes don't.
    """
    form, redraws = _form_and_redraws()
    form._bound["sizes"]._dropdown.value = None
    assert form.sizes is None
    assert form.is_complete()

    form._bound["x_gene"]._combobox.value = ""
    assert form.x_gene is None
    assert not form.is_complete()
    # A redraw isn't due while the form is incomplete, so the editor shows no busy spinner either.
    assert not form._is_redraw_due()
    form._poll_redraw(redraws.append)
    assert not redraws

    form._bound["x_gene"]._combobox.value = "A (M R)"
    assert form._is_redraw_due()
    form._poll_redraw(redraws.append)
    assert len(redraws) == 1
    assert not form._is_redraw_due()


def test_axis() -> None:
    """
    Switching the axis keeps the colors of the gene expression, and the graph is of the new axis.
    """
    form, redraws = _form_and_redraws()
    form._bound["axis"]._dropdown.value = "block"
    assert form.axis == "block"
    assert form.colors == mw.GeneExpression("D")
    form._poll_redraw(redraws.append)
    assert len(redraws) == 1
    assert list(redraws[0].data.points.entities.names) == ["B1", "B2"]
