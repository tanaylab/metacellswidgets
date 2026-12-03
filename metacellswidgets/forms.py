"""
Forms: the graphs a notebook cell shows, holding the arguments they were created with.

A form is created by a method of a kind of data source, e.g. ``mw.DafWidgets(daf).gene_gene(x_gene="Foxa1", ...)``.
Its graph is shown by naming a format, e.g. ``.fig`` or ``.svg``. Its ``edit`` method shows an editor of its arguments.
A kind's ``menu`` method (e.g. ``mw.DafWidgets(daf).menu()``) shows a menu of its graphs, and an editor of the chosen
one.

A form's editor is made of widgets, each tied to one of its arguments (see :py:meth:`GraphForm.bind`). Changing a
widget changes the argument and asks for the graph to be redrawn. Requests only mark the form; the graph is redrawn
once for all the requests pending, when the editor polls the form.
"""

# The forms and their editor share their private helpers, so they are in one module.
# pylint: disable=too-many-lines

import base64
import copy
import functools
import gzip
import inspect
import sys
import threading
import time
import traceback
import typing
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any
from typing import Callable
from typing import ClassVar
from typing import Dict
from typing import FrozenSet
from typing import Iterator
from typing import List
from typing import Sequence
from typing import Tuple
from typing import Type
from typing import overload

import anywidget  # type: ignore
import plotly  # type: ignore
import traitlets  # type: ignore
from dafpy.julia_import import DEFAULT
from dafpy.julia_import import DefaultValue
from IPython import get_ipython
from IPython.core.formatters import format_display_data
from IPython.display import HTML
from IPython.display import display as display_in_cell
from ipywidgets import Box  # type: ignore
from ipywidgets import Button  # type: ignore
from ipywidgets import Dropdown  # type: ignore
from ipywidgets import HBox  # type: ignore
from ipywidgets import Label  # type: ignore
from ipywidgets import Layout  # type: ignore
from ipywidgets import Output  # type: ignore
from ipywidgets import VBox  # type: ignore
from ipywidgets import Widget  # type: ignore
from plotly.graph_objects import Figure  # type: ignore
from plotly.graph_objects import FigureWidget  # type: ignore
from plotly.io import from_json  # type: ignore
from somegraphspy import SOME_GRAPHS_SCRIPT
from somegraphspy import Graph
from somegraphspy import HeatmapGraph
from somegraphspy import HtmlText
from somegraphspy import PixelSize
from somegraphspy import PngImage
from somegraphspy import SvgImage

from .common import Arguments
from .common import _give_own_dispatchers
from .common import _safe_file_name
from .editors import _SMALL_BUTTON_LAYOUT
from .editors import ArgumentsEditor
from .editors import ListEditor
from .editors import _dropdown_layout
from .kernel import _MainThreadJobs
from .kernel import _noticing_cell_runs
from .kernel import _on_main_thread
from .kernel import _owned_subshell_id
from .kernel import _reporting_callback_errors
from .kernel import _route_to_subshell
from .kernel import _routing_new_widgets
from .rewrite import _CallSite
from .rewrite import _cell_site
from .rewrite import _cell_with_edit
from .rewrite import _check_cell_rewrite
from .rewrite import _claim_cell_rewrite
from .rewrite import _current_cell_id
from .rewrite import _current_cell_source
from .rewrite import _current_cell_token
from .rewrite import _rewritten_cell
from .rewrite import _rewritten_menu_cell
from .selections import _points_key
from .selections import _without_selection
from .sources import SourceWidgets
from .tweaks import _DEFAULT_HEIGHT
from .tweaks import Size
from .tweaks import Tweak
from .tweaks import TweakPicker

__all__: List[str] = [
    "Branch",
    "Cancelled",
    "GraphForm",
    "GraphMenu",
    "Paused",
    "graph_menu",
]


# Fail if one of the ``tweaks`` is a ``Size`` which gives a cell size, unless the ``graph_type`` is a heatmap. A graph
# switched to in the editor keeps such a ``Size``, which then leaves the cell size out (see ``Size.apply``).
def _check_cell_sizes(tweaks: Sequence[Tweak] | None, graph_type: Type[Graph]) -> None:
    if issubclass(graph_type, HeatmapGraph):
        return
    for tweak in tweaks or []:
        if isinstance(tweak, Size) and not (
            isinstance(tweak.cell_width, DefaultValue) and isinstance(tweak.cell_height, DefaultValue)
        ):
            raise ValueError(f"the tweak {tweak!r} gives a cell size to a {graph_type.__name__}, which isn't a heatmap")


# Whether the ``tweaks`` change the ``graph`` (built with the ``kept_tweaks``) the same way as the ``kept_tweaks``, in
# the same order, leaving out on both sides the tweaks which don't change it at all.
def _are_same_changes(kept_tweaks: Sequence[Tweak] | None, tweaks: Sequence[Tweak] | None, graph: Graph) -> bool:
    kept_changes = [tweak for tweak in kept_tweaks or [] if not tweak.is_same_change(None, graph)]
    changes = [tweak for tweak in tweaks or [] if not tweak.is_same_change(None, graph)]
    return len(kept_changes) == len(changes) and all(
        change.is_same_change(kept_change, graph) for change, kept_change in zip(changes, kept_changes)
    )


class GraphForm(Arguments):  # pylint: disable=too-many-instance-attributes
    """
    The base class of the forms of graphs. It holds the data ``source`` the graph is drawn from, and the values of the
    graph's arguments (see :py:class:`~metacellswidgets.common.Arguments`). A graph class must derive directly from this
    class.

    Every graph takes ``tweaks`` as its last argument: the tweaks which change it after it is built, in order (see
    :py:class:`~metacellswidgets.tweaks.Tweak`), or ``None`` for none.
    """

    #: The type of the graph the form builds (e.g. ``PointsGraph``), which decides which tweaks apply to it. Each graph
    #: sets this.
    graph_type: ClassVar[Type[Graph]]

    # The data source is written into the code of the cell as the receiver of the call (e.g. ``source.gene_gene(...)``),
    # not as an argument.
    _not_arguments: ClassVar[FrozenSet[str]] = frozenset(["source"])

    # The arguments which hold the selection of a graph which has one (e.g. ``selected_box``). A graph shown with other
    # points than those the selection was made on clears them.
    _selection_arguments: ClassVar[FrozenSet[str]] = frozenset()

    # Where in its cell the form was created, if it was created by a method of a kind of data source from the top level
    # of the running cell. Set by ``graph_constructor``.
    _call_site: _CallSite | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _give_own_dispatchers(cls, GraphForm, ("exists", "base_graph"))

    def __init__(self, source: SourceWidgets, tweaks: Sequence[Tweak] | None = None) -> None:
        self.source = source
        self.tweaks = None if tweaks is None else list(tweaks)
        _check_cell_sizes(self.tweaks, self.graph_type)
        self._bound: Dict[str, Widget] = {}
        self._is_dirty = False
        self._held_redraws = 0
        self._kept_graph: Graph | None = None
        self._kept_arguments: Dict[str, Any] | None = None
        # The points the selection was made on (see ``_points_key``), or ``None`` if it wasn't made in a shown graph
        # (e.g. it was given in the code of the cell).
        self._selection_points: Any | None = None

    @classmethod
    def exists(cls, source: SourceWidgets) -> bool:  # pylint: disable=unused-argument
        """
        Whether the ``source`` has the data for this graph. Each kind of data source implements this for the graphs it
        offers; for any other, the graph does not exist.
        """
        return False

    def base_graph(self, source: SourceWidgets) -> Graph:
        """
        The graph built from the data of the ``source``, before its slots (e.g. its colors) are filled. Each kind of
        data source implements this for the graphs it offers; for any other, this is an error.
        """
        raise TypeError(f"{type(self).__name__}.base_graph is not implemented for: {type(source).__name__}")

    def graph(self) -> Graph:
        """
        The graph, built from the data source and the arguments: the base graph, with its slots filled, then changed by
        each of the ``tweaks``, in order.
        """
        graph = self.base_graph(self.source)
        self.fill_slots(graph)
        for tweak in self.tweaks or []:
            tweak.apply(graph, self.source)
        return graph

    @property
    def json(self) -> str:
        """
        The graph (see :py:meth:`graph`) as the JSON text of its Plotly figure.
        """
        return self._shown_graph().json

    @property
    def fig(self) -> Figure:
        """
        The graph (see :py:meth:`graph`) as a Plotly figure. A notebook shows it as an interactive figure, with an "Edit"
        button (see :py:meth:`edit`) and a download button (see :py:meth:`file_name`).

        In a notebook, the figure holds no hover text for the cells of a heatmap: the browser builds it once the figure
        is shown, so much less is sent to it. Using the figure in any other way (e.g. its ``to_html``, ``write_html``,
        ``to_json`` or ``show``) gives the full figure, hovers included. Copying it by ``Figure(...)`` or
        ``FigureWidget(...)`` doesn't, so such a copy hovers only the value of a cell. Use :py:attr:`html` for a page.
        """
        with _drawing_in_cell(self.tweaks):
            graph = self._shown_graph()
            if _is_in_notebook():
                return _EditableFigure(
                    _scripted_figure(graph), self._edit_texts(), graph, self.file_name(), lambda: graph.fig
                )
            return _EditableFigure(graph.fig, self._edit_texts(), graph, self.file_name())

    @property
    def html(self) -> HtmlText:
        """
        The graph (see :py:meth:`graph`) as an HTML page, which shows the interactive Plotly figure. The page loads
        plotly.js from the internet. It is the HTML text, which a notebook shows as the page, with an "Edit" button (see
        :py:meth:`edit`) and a download button (see :py:meth:`file_name`).
        """
        with _drawing_in_cell(self.tweaks):
            graph = self._shown_graph()
            return _EditableHtmlText(graph.html, self._edit_texts(), graph, self.file_name())

    @property
    def standalone_html(self) -> HtmlText:
        """
        The graph (see :py:meth:`graph`) as a standalone HTML page, which shows the interactive Plotly figure. The page
        includes plotly.js (a few megabytes), so it works offline. It is the HTML text, which a notebook shows as the
        page, with an "Edit" button (see :py:meth:`edit`) and a download button (see :py:meth:`file_name`).
        """
        with _drawing_in_cell(self.tweaks):
            graph = self._shown_graph()
            return _EditableHtmlText(graph.standalone_html, self._edit_texts(), graph, self.file_name())

    @property
    def svg(self) -> SvgImage:
        """
        The graph (see :py:meth:`graph`) as a static SVG image, which obeys the graph's size. It is the SVG text, which a
        notebook shows as the image, with an "Edit" button (see :py:meth:`edit`) and a download button (see
        :py:meth:`file_name`).
        """
        with _drawing_in_cell(self.tweaks):
            graph = self._shown_graph()
            return _EditableSvgImage(graph.svg, self._edit_texts(), graph, self.file_name())

    @property
    def png(self) -> PngImage:
        """
        The graph (see :py:meth:`graph`) as a static PNG image, which obeys the graph's size. It is the PNG bytes, which
        a notebook shows as the image, with an "Edit" button (see :py:meth:`edit`) and a download button (see
        :py:meth:`file_name`).
        """
        with _drawing_in_cell(self.tweaks):
            graph = self._shown_graph()
            return _EditablePngImage(graph.png, self._edit_texts(), graph, self.file_name())

    def file_name(self) -> str:
        """
        The name of a file holding the graph, without the suffix of its format (e.g. ``.png``). It ends with the axis
        of the entries, if the graph has one (e.g. ``.metacells``). By default it is the name of the method which offers
        the graph (e.g. ``gene_gene``). A graph may override this to name its file by its arguments.

        In a notebook, a shown graph and the editor have a download button. It opens a menu of the formats: a PNG image,
        an SVG image, a small HTML page (which loads plotly.js from the internet), and a standalone HTML page. Picking one
        downloads the graph in that format to the browser's machine, as a file of this name with the format's suffix
        (``.png``, ``.svg``, ``.html`` or ``.standalone.html``).
        """
        return _safe_file_name(_method_name(self.source, type(self)) + self._axis_file_name_part())

    def shown_axis(self) -> str | None:
        """
        The axis of the entries the graph shows, or ``None`` if it has none. A graph with an ``axis`` argument overrides
        this.
        """
        return None

    def _axis_file_name_part(self) -> str:
        # The end of the file name of the graph naming the axis of its entries (e.g. ``.metacells``), or nothing if the
        # graph has no axis.
        axis = self.shown_axis()  # pylint: disable=assignment-from-none
        if axis is None:
            return ""
        return f".{axis}s"

    def _edit_texts(self) -> Tuple[str, str] | None:
        # The code the running cell is expected to have, and the code which edits this form, for the "Edit" button of
        # its shown graph. If this run edited the form, these are the texts it recorded (see ``_EditedCell``). Otherwise
        # they are the cell's code, and that code with an edit call after the call which created the form. ``None`` if
        # the graph has no "Edit" button (e.g. the form was created in another cell, or outside a notebook).
        if get_ipython() is None:
            return None
        cell_token = _current_cell_token()
        edited = _EDITED_CELL
        if edited is not None and edited.cell_token == cell_token and edited.form is self:
            return (edited.text, edited.edit_text)
        call_site = self._call_site
        if call_site is None or call_site.cell_token != cell_token:
            return None
        try:
            _check_cell_rewrite(call_site)
            source = _current_cell_source()
            return (source, _cell_with_edit(source, call_site.position))
        except RuntimeError:
            return None

    def _shown_graph(self) -> Graph:
        # The graph, to show. If its points differ from those the selection was made on, the selection is cleared (only
        # a change of the look keeps it). The graph is kept, with the arguments it was built from (not counting the
        # selection), so what is selected in it can be computed without building it again.
        graph = self.graph()
        points = _points_key(graph)
        has_selection = any(getattr(self, name) is not None for name in self._selection_arguments)
        if has_selection and self._selection_points is not None and points != self._selection_points:
            for name in self._selection_arguments:
                setattr(self, name, None)
            _without_selection(graph)
        self._selection_points = points
        self._kept_graph = graph
        self._kept_arguments = self._unselected_arguments()
        return graph

    def _selection_graph(self) -> Graph:
        # The graph to compute the selected points in: the kept graph, unless an argument other than the selection
        # changed since it was built (or there is none), and then a new one.
        if self._kept_graph is None or self._kept_arguments != self._unselected_arguments():
            return self._shown_graph()
        return self._kept_graph

    def _unselected_arguments(self) -> Dict[str, Any]:
        # The arguments, other than the selection.
        return {name: value for name, value in self.arguments().items() if name not in self._selection_arguments}

    def _on_selection(self, selector: Any) -> None:  # pylint: disable=unused-argument
        # Store the selection plotly reports by the ``selector`` (a box or a lasso) in the shown graph. A graph with a
        # selection implements this.
        return

    def _on_deselect(self) -> None:
        # Clear the selection, when it is cleared in the shown graph. A graph with a selection implements this.
        return

    def fill_slots(self, graph: Graph) -> None:
        """
        Fill the slots of the base ``graph`` (e.g. its colors) from the data source, according to the arguments. Each
        graph implements this, according to its slots.
        """
        raise NotImplementedError(f"{type(self).__name__}.fill_slots")

    def is_complete(self) -> bool:
        """
        Whether the arguments are complete enough to draw the graph: no argument whose type doesn't allow ``None`` is
        ``None``. While editing, such an argument may be missing (e.g. a gene not yet picked). A graph with another
        rule overrides this.
        """
        hints = typing.get_type_hints(type(self).__init__)
        return all(
            getattr(self, name) is not None
            for name in self.arguments()
            if type(None) not in typing.get_args(hints.get(name))
        )

    def editor(self) -> Widget:
        """
        The widgets for editing the arguments, each tied to its argument by
        :py:meth:`~metacellswidgets.forms.GraphForm.bind`. Each graph implements this. Each list among the returned
        box's children is a section of the editor, which its "Advanced" dropdown offers by the list's title.
        """
        raise NotImplementedError(f"{type(self).__name__}.editor")

    def bind(self, **widgets: Widget) -> None:
        """
        Tie each of the arguments to the ``widgets`` with its name. The argument takes the ``value`` of its widget at
        once, which leaves out what isn't valid in the editor's context (e.g. a property the axis doesn't have). When the
        ``value`` of a widget changes, so does the argument, and the graph is redrawn.
        """
        for name, widget in widgets.items():
            self._bound[name] = widget
            setattr(self, name, widget.value)
            widget.observe(functools.partial(self._on_bound_change, name), names="value")

    def _on_bound_change(self, name: str, change: Dict) -> None:
        setattr(self, name, change["new"])
        self.request_redraw()

    def request_redraw(self) -> None:
        """
        Ask for the graph to be redrawn. Any number of requests made before the graph is redrawn give one redraw.
        """
        self._is_dirty = True

    @contextmanager
    def hold_redraw(self) -> Iterator[None]:
        """
        Hold the redrawing of the graph, e.g. while changing several arguments together, until the end of this context.
        """
        self._held_redraws += 1
        try:
            yield
        finally:
            self._held_redraws -= 1

    def _is_redraw_due(self) -> bool:
        # Whether a redraw was requested, it isn't held, and the arguments are complete.
        return self._is_dirty and self._held_redraws == 0 and self.is_complete()

    def _poll_redraw(self, redraw: Callable[[Graph], None], drawn_graph: Graph | None = None) -> None:
        # If a redraw is due, give the graph to ``redraw``. This runs on the main thread (which runs Julia), polled by
        # the editor. If the ``drawn_graph`` (which the editor shows, if known) is the kept graph, and the arguments
        # would build it again, nothing is redrawn.
        if self._is_redraw_due():
            self._is_dirty = False
            if drawn_graph is not None and drawn_graph is self._kept_graph and self._is_kept_graph_current():
                self._kept_arguments = self._unselected_arguments()
            else:
                redraw(self._shown_graph())

    def _is_kept_graph_current(self) -> bool:
        # Whether the kept graph is what the arguments would build: the arguments other than the tweaks (and the
        # selection) are those it was built from, and the tweaks change it the same way (e.g. a size of the figure
        # switched to the same size of its data area, or a tweak added untouched).
        graph = self._kept_graph
        kept = self._kept_arguments
        if graph is None or kept is None:
            return False
        arguments = self._unselected_arguments()
        if {name: value for name, value in arguments.items() if name != "tweaks"} != {
            name: value for name, value in kept.items() if name != "tweaks"
        }:
            return False
        return _are_same_changes(kept.get("tweaks"), arguments.get("tweaks"), graph)

    def edit(self) -> "GraphForm | Paused":
        """
        Show an editor of the arguments and the graph, and block the cell until "Done" is clicked ("Done" is disabled
        while the arguments are incomplete). Then rewrite the code of the cell so that it creates the form with the
        edited arguments, without this call (e.g. ``source.gene_gene(...).edit().svg`` becomes
        ``source.gene_gene(...).svg``). Returns the edited form, which is a form of another graph if the graph was
        switched in the editor. Clicking "Cancel" instead leaves the cell as it is, and returns the form with its
        arguments as they were.

        Running another cell while the editor is shown pauses it: the cell is rewritten to edit the form as it was
        (keeping this call), so re-running the cell continues editing. This returns the form, or a :py:class:`Paused`
        if its arguments are incomplete (so there is no graph to show). Running the cell itself again shows the editor
        again, as it was.

        This shows nothing after the editor closes. Follow it by a format to show the graph (e.g. ``.edit().fig``). It
        requires the form to be created in the same cell, at its top level, by a method of a kind of data source (e.g.
        ``source.gene_gene(...)``).

        A notebook shows such a form's graph with an "Edit" button, which adds this call back and runs the cell again.
        It works only in JupyterLab or Notebook 7 started with ``expose_app_in_browser=True``. Otherwise, it says how to
        edit the graph by hand.
        """
        edited = self._edit(_cell_site(sys._getframe(1)))  # pylint: disable=protected-access
        return self if edited is None else edited

    def _tweaks_editor(self) -> ListEditor[Tweak]:
        # The editor of the tweaks: a list of them, which the editor shows as its "Tweaks" section. The choices of
        # each row are the tweaks of the form's graph type, and a new tweak's editor starts from the graph last shown
        # (if any).
        def make_row(current: Tweak | None) -> TweakPicker:
            return TweakPicker(self.source, type(self).graph_type, self._kept_graph, current)

        tweaks = ListEditor(make_row, self.tweaks, title="Tweaks")
        self.bind(tweaks=tweaks)
        return tweaks

    def _edit(self, edit_site: _CallSite | None) -> "GraphForm | Paused | None":
        # Show the editor until "Done" is clicked, then rewrite the cell. Returns the form the editor ended with. If
        # "Cancel" is clicked instead, leave the cell as it is, restore the arguments (the editor changes them in place),
        # and return ``None``. Either way, record the run for the "Edit" button of the graph shown after it. If another
        # cell is run, rewrite the cell to continue editing, and return the form (so its graph is shown), or a ``Paused``
        # if its arguments are incomplete. If no graph is chosen in the editor's menu then, rewrite the form's call into
        # the kind's menu, and return a ``Paused``. If the cell itself is run again, return a ``Paused``, so nothing more
        # is computed for this run, whose output the notebook no longer shows.
        global _EDITED_CELL  # pylint: disable=global-statement
        call_site = self._call_site
        _check_cell_rewrite(call_site, edit_site)
        if call_site is None or edit_site is None or edit_site.cell_token != call_site.cell_token:
            raise RuntimeError(
                "an edited form must be created and edited in the same cell, at its top level, "
                "by a method of a kind of data source (e.g. source.gene_gene(...))"
            )
        _claim_cell_rewrite()
        original_arguments = copy.deepcopy(self.arguments())
        form, ending = _EditSession(self.source, self, _kind_tree(self.source)).run()
        source = _current_cell_source()
        if ending is _EditEnding.RERUN:
            return Paused()
        if ending is _EditEnding.CANCELLED:
            for name, value in original_arguments.items():
                setattr(self, name, value)
            _EDITED_CELL = _EditedCell(cell_token=_current_cell_token(), form=self, text=source, edit_text=source)
            return None
        shell = get_ipython()
        if form is None:
            # No graph was chosen in the editor's menu, which can only be paused, so the cell continues as the menu.
            assert ending is _EditEnding.PAUSED
            menu_text = _rewritten_cell(
                source,
                form_position=call_site.position,
                form_keywords={},
                edit_position=edit_site.position,
                form_method=_menu_method_name(self.source),
                namespace=shell.user_ns,
            )
            shell.set_next_input(menu_text, replace=True)
            return Paused()

        def rewritten(is_edit_kept: bool) -> str:
            return _rewritten_cell(
                source,
                form_position=call_site.position,
                form_keywords=_written_arguments(form),
                edit_position=edit_site.position,
                form_method=None if type(form) is type(self) else _method_name(self.source, type(form)),
                namespace=shell.user_ns,
                is_edit_kept=is_edit_kept,
            )

        if ending is _EditEnding.PAUSED:
            text = rewritten(True)
            shell.set_next_input(text, replace=True)
            if not form.is_complete():
                return Paused()
            _EDITED_CELL = _EditedCell(cell_token=_current_cell_token(), form=form, text=text, edit_text=text)
            return form
        text = rewritten(False)
        _EDITED_CELL = _EditedCell(cell_token=_current_cell_token(), form=form, text=text, edit_text=rewritten(True))
        shell.set_next_input(text, replace=True)
        return form


# How long the figure may be shown without a width from its ``_WidthWatcher`` before the editor reports that the watcher
# failed (e.g. its JavaScript didn't load).
_WIDTH_TIMEOUT_SECONDS = 10.0

# The icon of an editor's "Cancel" button.
_CANCEL_ICON = "times"

# The muted colors of the icons of an editor's "Cancel", "Revert", "Download" and "Done" buttons.
_CANCEL_COLOR = "#b05050"
_REVERT_COLOR = "#3b5d93"
_DOWNLOAD_COLOR = "#6a5a8a"
_DONE_COLOR = "#4a8a4a"


class _BusyOverlay(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # A layer over the figure (in the same grid cell), which dims it and shows a large spinner while ``is_busy``. If
    # ``is_until_displayed``, its browser code hides it once the content beside it is displayed.

    _esm = Path(__file__).parent / "busy_overlay.js"

    is_busy = traitlets.Bool(False).tag(sync=True)
    is_until_displayed = traitlets.Bool(False).tag(sync=True)


# The pixels a figure is expected to spend beside its data area (margins, legends, annotations), for the busy overlay's
# size before a figure whose data size is given is first drawn.
_EXPECTED_DATA_OVERHEAD = 100


# The length of a dimension of a figure, as a ``Size`` gives it: its figure ``size``, or its ``data_size`` plus the
# expected overhead, or ``None`` if it gives neither.
def _expected_length(size: int | DefaultValue, data_size: int | DefaultValue) -> int | None:
    if not isinstance(size, DefaultValue):
        return size
    if not isinstance(data_size, DefaultValue):
        return data_size + _EXPECTED_DATA_OVERHEAD
    return None


# The size a figure with the ``tweaks`` is expected to get, before it is drawn. In each dimension, the last ``Size`` tweak
# which gives it decides: its figure size, or its data size plus the expected overhead. Otherwise, the width is ``None``
# (the whole width), and the height is Plotly's default.
def _expected_figure_size(tweaks: Sequence[Tweak] | None) -> Tuple[int | None, int]:
    width: int | None = None
    height = _DEFAULT_HEIGHT
    for tweak in tweaks or []:
        if isinstance(tweak, Size):
            expected_width = _expected_length(tweak.width, tweak.data_width)
            if expected_width is not None:
                width = expected_width
            expected_height = _expected_length(tweak.height, tweak.data_height)
            if expected_height is not None:
                height = expected_height
    return width, height


# The busy spinner as HTML, of the CSS ``width`` and the ``height`` in pixels: a spinning ring and a "Drawing..." label at
# its center (the editor's busy overlay draws the same in its browser code).
def _drawing_html(width: str, height: int) -> str:
    ring_style = (
        "width: 64px; height: 64px; box-sizing: border-box; border: 6px solid #dde3ec; border-top-color: #3b5d93; "
        "border-radius: 50%; animation: mw-busy-spin 0.9s linear infinite"
    )
    box_style = (
        f"width: {width}; height: {height}px; display: flex; flex-direction: column; align-items: center; "
        "justify-content: center; gap: 8px"
    )
    return (
        "<style>@keyframes mw-busy-spin { to { transform: rotate(360deg); } }</style>"  # NOT F-STRING
        f'<div style="{box_style}"><div style="{ring_style}"></div>'  # NOT F-STRING
        '<div style="color: #3b5d93; font-size: 13px">Drawing...</div></div>'
    )


def _is_in_notebook() -> bool:
    # Whether this runs in a notebook's kernel (rather than, e.g., a script or a plain IPython shell).
    return getattr(get_ipython(), "kernel", None) is not None


@dataclass
class _PendingSpinner:
    # The busy spinner shown in a cell's output while its graph is drawn: its display ``handle`` (to replace it by the
    # shown graph), and the ``height`` it holds (in pixels).
    handle: Any
    height: int


# The spinner of the graph the running cell is drawing, which the graph replaces when it is shown (see
# ``_show_with_buttons``), or which is emptied when the cell ends without showing it.
_PENDING_SPINNER: _PendingSpinner | None = None
_IS_SPINNER_CLEANUP_REGISTERED = False


def _empty_pending_spinner(*_arguments: Any) -> None:
    # Empty the pending spinner (if any), whose graph wasn't shown (e.g. it was assigned to a variable).
    global _PENDING_SPINNER  # pylint: disable=global-statement
    if _PENDING_SPINNER is not None:
        _PENDING_SPINNER.handle.update(HTML(""))
        _PENDING_SPINNER = None


def _take_pending_spinner() -> _PendingSpinner | None:
    # The pending spinner (if any), for the graph about to be shown to replace.
    global _PENDING_SPINNER  # pylint: disable=global-statement
    spinner = _PENDING_SPINNER
    _PENDING_SPINNER = None
    return spinner


@contextmanager
def _drawing_in_cell(tweaks: Sequence[Tweak] | None) -> Iterator[None]:
    # In a notebook, show the busy spinner in the cell's output while a graph with the ``tweaks`` is drawn, at the size
    # its figure is expected to get. It stays until the graph is shown in its place and the browser displays it (see
    # ``_show_with_buttons``). If the cell ends without showing the graph, it is emptied. Elsewhere (e.g. a script),
    # nothing is shown.
    global _PENDING_SPINNER, _IS_SPINNER_CLEANUP_REGISTERED  # pylint: disable=global-statement
    if not _is_in_notebook():
        yield
        return
    if not _IS_SPINNER_CLEANUP_REGISTERED:
        get_ipython().events.register("post_run_cell", _empty_pending_spinner)
        _IS_SPINNER_CLEANUP_REGISTERED = True
    _empty_pending_spinner()
    width, height = _expected_figure_size(tweaks)
    handle = display_in_cell(HTML(_drawing_html("100%" if width is None else f"{width}px", height)), display_id=True)
    if handle is not None:
        _PENDING_SPINNER = _PendingSpinner(handle=handle, height=height)
    yield


class _WidthWatcher(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # An invisible element as wide as the figure's box, which reports its ``width`` (in pixels) whenever it changes, and
    # 0 while it is hidden. The interactive figure is drawn before its cell has a width, so it starts narrower than the
    # cell, and it measures the cell again only when its layout changes. So the editor changes the figure's layout each
    # time this reports a new width: when the cell gets its width, and whenever it is resized.

    _esm = Path(__file__).parent / "width_watcher.js"

    width = traitlets.Int(0).tag(sync=True)


# The browser code shared by the plotly loader, the editor's figure widgets and the same scale fitters.
_PLOTLY_WIDGET_SHARED = (Path(__file__).parent / "plotly_widget_shared.js").read_text(encoding="utf8")


class _GraphAttacher(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # An invisible element in the figure's box, which completes a scripted figure once the browser draws it, as
    # SomeGraphs' HTML pages do (see ``SOME_GRAPHS_SCRIPT``): it keeps the plot area of a same scale graph at the size
    # the scale allows, with the side panel right after it, whatever the width the figure is drawn at, and it builds the
    # hovers of a heatmap's cells. It finds the figure as the Plotly graph in its box, whose class is ``mw-figure-box``.
    # The figure is an ``_EditorFigureWidget`` if ``is_plotly_widget``, and else a Plotly output.

    _esm = (
        SOME_GRAPHS_SCRIPT
        + _PLOTLY_WIDGET_SHARED
        + (Path(__file__).parent / "graph_attacher.js").read_text(encoding="utf8")
    )

    is_plotly_widget = traitlets.Bool(False).tag(sync=True)


# Where a browser can fetch plotly's widget code for the installed plotly: the file plotly's repository holds at the
# version's tag, which a CDN serves (and the browser caches) as is.
_PLOTLY_WIDGET_URL = (
    f"https://cdn.jsdelivr.net/gh/plotly/plotly.py@v{plotly.__version__}/plotly/package_data/widgetbundle.js"
)


class _PlotlyLoader(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # An invisible widget, never displayed, which loads plotly's widget code (about 5 MB) in the browser once, for every
    # ``_EditorFigureWidget``. A plain ``FigureWidget`` sends this code each time one is made. The browser fetches it
    # from the ``url``, and checks it is ``code_size`` bytes (a download cut short is a failure). If that fails, it sets
    # ``is_bundle_needed``, and gets the ``bundle``: the code, gzipped (about 1.5 MB), which ipywidgets sends as binary
    # data.

    _esm = _PLOTLY_WIDGET_SHARED + (Path(__file__).parent / "plotly_loader.js").read_text(encoding="utf8")

    url = traitlets.Unicode(_PLOTLY_WIDGET_URL).tag(sync=True)
    code_size = traitlets.Int(len(str(FigureWidget._esm).encode("utf8"))).tag(sync=True)
    is_bundle_needed = traitlets.Bool(False).tag(sync=True)
    bundle = traitlets.Bytes(b"").tag(sync=True)

    def __init__(self) -> None:
        super().__init__()
        self.observe(self._send_bundle, names="is_bundle_needed")

    def _send_bundle(self, change: Dict) -> None:
        # The browser couldn't fetch the code from the URL, so it gets the code from the kernel.
        if change["new"] and not self.bundle:
            self.bundle = gzip.compress(str(FigureWidget._esm).encode("utf8"))


_PLOTLY_LOADER: _PlotlyLoader | None = None


def _plotly_loader() -> _PlotlyLoader:
    # The plotly loader of this kernel, made (so the browser loads plotly's widget code) the first time it is needed.
    global _PLOTLY_LOADER  # pylint: disable=global-statement
    if _PLOTLY_LOADER is None:
        _PLOTLY_LOADER = _PlotlyLoader()
    return _PLOTLY_LOADER


class _EditorFigureWidget(FigureWidget):  # pylint: disable=too-many-ancestors
    # Plotly's figure widget, whose browser code comes from the plotly loader, so making one sends only a few lines. It
    # reports when its changes are shown: the editor increments ``draw_request`` after each change of the figure, and
    # the browser sets ``drawn_request`` to it once plotly is done drawing. The browser gets the request after the
    # change, since it gets the kernel's messages in order.

    _esm = _PLOTLY_WIDGET_SHARED + (Path(__file__).parent / "editor_figure.js").read_text(encoding="utf8")

    draw_request = traitlets.Int(0).tag(sync=True)
    drawn_request = traitlets.Int(0).tag(sync=True)

    def request_draw(self) -> None:  # pylint: disable=missing-function-docstring
        # Called after each change of the figure, so it counts as not drawn until the browser shows the change.
        self.draw_request += 1

    def is_drawn(self) -> bool:  # pylint: disable=missing-function-docstring
        # Whether the browser has shown the last requested change.
        return self.drawn_request >= self.draw_request


class _Sections(HBox):  # pylint: disable=too-many-ancestors,abstract-method
    # The "Advanced" row of an editor: a dropdown of the titles of its ``lists``, which shows the picked list and hides
    # the others. The lists stay where they are placed, without their heads. Nothing is picked at first (an empty
    # entry), unless the ``picked`` title is one of them.

    def __init__(self, lists: Sequence[ListEditor[Any]], picked: str | None) -> None:
        super().__init__()
        self._lists = list(lists)
        titles = [list_editor.title for list_editor in self._lists]
        for list_editor in self._lists:
            list_editor._drop_head()  # pylint: disable=protected-access
        self._dropdown = Dropdown(
            options=[("", None)] + [(title, title) for title in titles],
            value=picked if picked in titles else None,
            layout=_dropdown_layout(),
        )
        self.children = [Label("Advanced"), self._dropdown]
        self._show()
        self._dropdown.observe(self._on_dropdown_change, names="value")

    @property
    def value(self) -> str | None:  # pylint: disable=missing-function-docstring
        # The title of the picked list, or ``None`` if none is picked.
        return self._dropdown.value

    def _on_dropdown_change(self, _change: Dict) -> None:
        self._show()

    def _show(self) -> None:
        # Show the picked list (if any), and hide the others.
        picked = self._dropdown.value
        for list_editor in self._lists:
            list_editor.layout.display = None if list_editor.title == picked else "none"


class _DragBar(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # A bar under the figure (for its ``height``) or to its right (for its ``width``), which reports the size the figure
    # is dragged to (in pixels) as ``dragged``, when the mouse is released. The drag starts from the ``start`` size, and
    # stops at the ``smallest`` size. Its layout alone sets its size and margins (its browser code sets only its color
    # and pointer).

    _esm = Path(__file__).parent / "drag_bar.js"

    dimension = traitlets.Unicode().tag(sync=True)
    start = traitlets.Int(0).tag(sync=True)
    smallest = traitlets.Int(1).tag(sync=True)
    dragged = traitlets.Int(0).tag(sync=True)


class _GraphButtons(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # The buttons of a shown graph, on top of its top left corner: "Edit" if ``is_editable``, then download. Clicking
    # "Edit" replaces the code of its cell, if the cell still has the ``expected`` code, by the ``replacement`` code,
    # which edits the graph, and runs the cell. Clicking download calls ``on_download``.

    _esm = Path(__file__).parent / "graph_buttons.js"

    is_editable = traitlets.Bool(False).tag(sync=True)
    expected = traitlets.Unicode("").tag(sync=True)
    replacement = traitlets.Unicode("").tag(sync=True)

    def __init__(self, on_download: Callable[[], None], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.on_msg(lambda _widget, _content, _buffers: on_download())


# The formats a graph may be downloaded in: the label of each in the download menu, the property of a ``Graph`` which
# renders it, and the suffix of its file's name.
_DOWNLOAD_FORMATS: Tuple[Tuple[str, str, str], ...] = (
    ("PNG", "png", ".png"),
    ("SVG", "svg", ".svg"),
    ("HTML (small)", "html", ".html"),
    ("HTML (standalone)", "standalone_html", ".standalone.html"),
)


def _downloaded_file(graph: Graph, file_name: str, download_format: str) -> Tuple[str, bytes]:
    # The name and the bytes of the file of the ``graph`` in the ``download_format`` (the property which renders it, see
    # ``_DOWNLOAD_FORMATS``). The ``file_name`` is the name without the suffix of the format.
    suffixes = {name: suffix for _label, name, suffix in _DOWNLOAD_FORMATS}
    if download_format not in suffixes:
        raise ValueError(f"unknown download format: {download_format}")
    data = getattr(graph, download_format)
    return file_name + suffixes[download_format], data if isinstance(data, bytes) else data.encode("utf-8")


class _DownloadMenu(anywidget.AnyWidget):  # pylint: disable=too-many-ancestors,abstract-method
    # The menu of the formats to download a graph in, floating over the figure while ``is_open``, which the kernel sets
    # when a download button is clicked. Picking a format calls ``on_pick`` with it (see ``_DOWNLOAD_FORMATS``); then
    # ``send_file`` sends the file, which the browser downloads. If ``is_at_corner``, the menu floats under the buttons at
    # the top left corner of a shown graph; otherwise it floats under its place in a row (the editor's toolbar).

    _esm = Path(__file__).parent / "download_menu.js"

    is_open = traitlets.Bool(False).tag(sync=True)
    is_at_corner = traitlets.Bool(False).tag(sync=True)
    entries = traitlets.List([[label, name] for label, name, _suffix in _DOWNLOAD_FORMATS]).tag(sync=True)

    def __init__(self, on_pick: Callable[[str], None], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.on_msg(lambda _widget, content, _buffers: on_pick(content["format"]))

    def open_menu(self) -> None:  # pylint: disable=missing-function-docstring
        # Show the menu.
        self.is_open = True

    def send_file(self, file_name: str, data: bytes) -> None:  # pylint: disable=missing-function-docstring
        # Send the file's name and its ``data`` to the browser, which downloads it.
        self.send({"file_name": file_name}, buffers=[data])


@dataclass(frozen=True)
class _EditedCell:
    # A run of a cell which edited a form: the code it leaves in the cell (``text``), and the code which edits the form
    # again (``edit_text``). The "Edit" button of the graph of the edited ``form``, shown later in the same run, uses
    # these, since the cell's code is replaced only when the run ends.
    cell_token: int
    form: "GraphForm"
    text: str
    edit_text: str


# The last run which edited a form (see ``_EditedCell``).
_EDITED_CELL: _EditedCell | None = None


def _show_with_buttons(
    edit_texts: Tuple[str, str] | None, shown: Any, graph: Graph, file_name: str, *, is_scripted: bool = False
) -> None:
    # In a notebook, show the ``shown`` form of the ``graph``, with buttons on top of it: "Edit" if there are
    # ``edit_texts`` (the code the cell is expected to have, and the code which edits the graph), then download, which
    # downloads the ``graph`` in a format picked from a menu, as a file named ``file_name`` (with the format's suffix).
    # The busy overlay covers the graph while the file is rendered. If ``is_scripted``, the graph is a scripted Plotly
    # figure, which a graph attacher completes once it is drawn, as the editor does. The graph's data is put into the
    # state of an ``Output`` beside them: displayed into it instead, only the browser holds it, and a figure may then
    # disappear right after it is shown (as a genes heatmap did). A Plotly figure's data comes from its
    # ``_repr_mimebundle_``, since formatting it would call its ``_ipython_display_``, which shows it outside the box. If
    # the cell shows the busy spinner while the graph was drawn, the graph replaces it, with the spinner on top of the
    # graph until the browser displays it. Elsewhere (e.g. a plain IPython shell), the ``shown`` graph is shown as is.
    spinner = _take_pending_spinner()
    if not _is_in_notebook():
        display_in_cell(shown)
        return
    if hasattr(shown, "_repr_mimebundle_"):
        data = shown._repr_mimebundle_()
    else:
        data, _metadata = format_display_data(shown)
    # A notebook's output holds binary data (e.g. a PNG) as base64 text, as IPython encodes it when it shows it itself.
    data = {
        mime_type: base64.b64encode(value).decode("ascii") if isinstance(value, bytes) else value
        for mime_type, value in data.items()
    }
    output = Output(layout=Layout(grid_area="stack"))
    output.outputs = ({"output_type": "display_data", "data": data, "metadata": {}},)
    overlay = _BusyOverlay(
        is_busy=spinner is not None, is_until_displayed=spinner is not None, layout=Layout(grid_area="stack")
    )
    stack = Box(
        [output, overlay],
        layout=Layout(
            display="grid",
            grid_template_areas='"stack"',
            grid_template_columns="100%",
            min_height=None if spinner is None else f"{spinner.height}px",
        ),
    )

    def download(download_format: str) -> None:
        overlay.is_busy = True
        try:
            menu.send_file(*_downloaded_file(graph, file_name, download_format))
        finally:
            overlay.is_busy = False

    # A widget callback, which may run on a subshell thread. Rendering the file runs Julia, on the main thread.
    menu = _DownloadMenu(lambda download_format: _on_main_thread(lambda: download(download_format)), is_at_corner=True)
    expected, replacement = ("", "") if edit_texts is None else edit_texts
    buttons = _GraphButtons(
        menu.open_menu, is_editable=edit_texts is not None, expected=expected, replacement=replacement
    )
    children: List[Widget] = [buttons, menu]
    if is_scripted:
        children.append(_GraphAttacher())
    children.append(stack)
    box = VBox(children)
    if is_scripted:
        box.add_class("mw-figure-box")
    if spinner is None:
        display_in_cell(box)
    else:
        spinner.handle.update(box)


class _EditableFigure(Figure):  # pylint: disable=too-many-ancestors
    # A Plotly figure of a form's ``graph``, which a notebook shows with an "Edit" button (see
    # ``GraphForm._edit_texts``) and a download button (of a file named ``file_name``, see ``_show_with_buttons``).
    # Given a ``full_figure``, it holds the graph's scripted figure, which the box it is shown in completes once it is
    # drawn. Any other use of it (e.g. ``to_html``, ``write_html``, ``to_json`` or ``show``) goes through ``to_dict``,
    # which gives the full figure instead, made only then. ``Figure(figure)`` and ``FigureWidget(figure)`` copy the
    # scripted figure as is.

    def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        figure: Figure,
        edit_texts: Tuple[str, str] | None,
        graph: Graph,
        file_name: str,
        full_figure: Callable[[], Figure] | None = None,
    ) -> None:
        super().__init__(figure)
        self._edit_texts = edit_texts
        self._graph = graph
        self._file_name = file_name
        self._full_figure = full_figure

    def to_dict(self) -> Dict:
        if self._full_figure is None:
            return super().to_dict()
        return self._full_figure().to_dict()

    def _ipython_display_(self) -> None:
        # A plain copy, since showing this figure itself would call this again.
        _show_with_buttons(self._edit_texts, Figure(self), self._graph, self._file_name, is_scripted=True)


def _scripted_figure(graph: Graph) -> Figure:
    # The scripted Plotly figure of the ``graph`` (see ``Graph.scripted_json``), with no template, as ``Graph.fig`` is.
    figure = from_json(graph.scripted_json)
    figure.layout.template = "none"
    return figure


class _EditableSvgImage(SvgImage):
    # An SVG image of a form's ``graph``, which a notebook shows with an "Edit" button (see ``GraphForm._edit_texts``)
    # and a download button (of a file named ``file_name``, see ``_show_with_buttons``).

    _edit_texts: Tuple[str, str] | None
    _graph: Graph
    _file_name: str

    def __new__(
        cls, text: str, edit_texts: Tuple[str, str] | None, graph: Graph, file_name: str
    ) -> "_EditableSvgImage":
        image = super().__new__(cls, text)
        image._edit_texts = edit_texts
        image._graph = graph
        image._file_name = file_name
        return image

    def _ipython_display_(self) -> None:
        _show_with_buttons(self._edit_texts, SvgImage(self), self._graph, self._file_name)


class _EditablePngImage(PngImage):
    # A PNG image of a form's ``graph``, which a notebook shows with an "Edit" button (see ``GraphForm._edit_texts``)
    # and a download button (of a file named ``file_name``, see ``_show_with_buttons``).

    _edit_texts: Tuple[str, str] | None
    _graph: Graph
    _file_name: str

    def __new__(
        cls, data: bytes, edit_texts: Tuple[str, str] | None, graph: Graph, file_name: str
    ) -> "_EditablePngImage":
        image = super().__new__(cls, data)
        image._edit_texts = edit_texts
        image._graph = graph
        image._file_name = file_name
        return image

    def _ipython_display_(self) -> None:
        _show_with_buttons(self._edit_texts, PngImage(self), self._graph, self._file_name)


class _EditableHtmlText(HtmlText):
    # The HTML page of a form's ``graph``, which a notebook shows with an "Edit" button (see ``GraphForm._edit_texts``)
    # and a download button (of a file named ``file_name``, see ``_show_with_buttons``).

    _edit_texts: Tuple[str, str] | None
    _graph: Graph
    _file_name: str

    def __new__(
        cls, text: str, edit_texts: Tuple[str, str] | None, graph: Graph, file_name: str
    ) -> "_EditableHtmlText":
        page = super().__new__(cls, text)
        page._edit_texts = edit_texts
        page._graph = graph
        page._file_name = file_name
        return page

    def _ipython_display_(self) -> None:
        _show_with_buttons(self._edit_texts, HtmlText(self), self._graph, self._file_name)


@dataclass(frozen=True)
class Branch:
    """
    A node of the tree of the graphs a kind of data source offers: a ``name``, and its ``children`` in the order they
    are shown. Each child is a graph class (a leaf, named by its class name) or another branch. The root of the tree is
    a branch too; its name titles the tree.
    """

    name: str
    children: "Sequence[Type[GraphForm] | Branch]"

    def leaves(self) -> List[Type[GraphForm]]:
        """
        The graph classes in the tree, in the order they are shown.
        """
        leaves: List[Type[GraphForm]] = []
        for child in self.children:
            if isinstance(child, Branch):
                leaves += child.leaves()
            else:
                leaves.append(child)
        return leaves

    def visible(self, source: SourceWidgets) -> "Branch | None":
        """
        The tree as shown for the ``source``: without the graphs which don't exist for it, nor the branches left empty.
        If nothing is left, ``None``.
        """
        children: List[Type[GraphForm] | Branch] = []
        for child in self.children:
            if isinstance(child, Branch):
                visible_child = child.visible(source)
                if visible_child is not None:
                    children.append(visible_child)
            elif child.exists(source):
                children.append(child)
        return Branch(self.name, children) if children else None


# A node of the tree of the graphs: a graph class (a leaf), or a branch.
_Node = Type[GraphForm] | Branch


class GraphMenu(HBox):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Choose a graph from the ``tree`` of the graphs of a kind of data source, as shown for the ``source`` (see
    :py:meth:`Branch.visible`). This is a row of dropdowns, one per level of the tree, each starting with nothing
    chosen. Choosing a sub-menu (a branch) adds a dropdown of its children. Choosing a graph ends the row. The row starts
    with the path to the ``current`` graph class, if it is in the tree.

    The ``value`` is the chosen graph class, or ``None`` while no graph is chosen.
    """

    value = traitlets.Any(None, allow_none=True)

    def __init__(self, source: SourceWidgets, tree: Branch, current: Type[GraphForm] | None = None) -> None:
        super().__init__()
        visible = tree.visible(source)
        if visible is None:
            raise ValueError(f"no graph of: {tree.name} exists for this: {type(source).__name__}")
        self._root = visible
        self._path: List[_Node] = []
        self._dropdowns: List[Dropdown] = []
        self._set_path([] if current is None else _path_to(visible, current))

    def show(self, graph_class: Type[GraphForm] | None) -> None:
        """
        Show the path to the ``graph_class`` (if it is in the tree), or nothing chosen.
        """
        self._set_path([] if graph_class is None else _path_to(self._root, graph_class))

    def _set_path(self, path: Sequence[_Node]) -> None:
        # Show a dropdown of the root and of each branch on the ``path`` of chosen nodes, with the next node chosen.
        self._path = list(path)
        branches = [self._root, *[node for node in path if isinstance(node, Branch)]]
        for dropdown in self._dropdowns:
            dropdown.close()
        self._dropdowns = []
        for level, branch in enumerate(branches):
            options = [("", None)] + [(_node_name(child), child) for child in branch.children]
            index = 1 + branch.children.index(path[level]) if level < len(path) else 0
            dropdown = Dropdown(options=options, index=index, layout=_dropdown_layout())
            dropdown.observe(functools.partial(self._on_dropdown_change, level), names="value")
            self._dropdowns.append(dropdown)
        self.children = self._dropdowns
        last = path[-1] if path else None
        self.value = None if last is None or isinstance(last, Branch) else last

    def _on_dropdown_change(self, level: int, change: Dict) -> None:
        path = self._path[:level] + ([] if change["new"] is None else [change["new"]])
        _on_main_thread(lambda: self._set_path(path))


def _node_name(node: _Node) -> str:
    # How a node is named in a menu: a branch by its name, a graph by its class name.
    return node.name if isinstance(node, Branch) else node.__name__


def _path_to(branch: Branch, graph_class: Type[GraphForm]) -> List[_Node]:
    # The nodes from the children of the ``branch`` down to the ``graph_class``, or an empty list if it isn't there.
    for child in branch.children:
        if child is graph_class:
            return [child]
        if isinstance(child, Branch):
            path = _path_to(child, graph_class)
            if path:
                return [child, *path]
    return []


class _GraphMenu:
    # Shows a menu of the graphs of the ``tree`` for the data source it is read through.

    def __init__(self, tree: Branch) -> None:
        self.tree = tree

    @overload
    def __get__(self, source: None, owner: type) -> "_GraphMenu": ...

    @overload
    def __get__(self, source: SourceWidgets, owner: type) -> "Callable[[], GraphForm | Paused]": ...

    def __get__(self, source: SourceWidgets | None, owner: type) -> "_GraphMenu | Callable[[], GraphForm | Paused]":
        if source is None:
            return self
        tree = self.tree

        def menu() -> GraphForm | Paused:
            """
            Show a menu of the graphs, with an editor of the chosen graph's arguments and the graph, and block the cell
            until "Done" is clicked ("Done" is disabled until a graph is chosen and its arguments are complete). Then
            rewrite this call in the code of the cell so that it creates the chosen graph's form with the edited
            arguments (e.g. ``source.menu().svg`` becomes ``source.gene_gene(...).svg``). Returns the form. Clicking
            "Cancel" instead leaves the cell as it is, and raises :py:class:`Cancelled`. Running another cell while the
            menu is shown pauses it (see :py:class:`Paused`), and running this cell again shows it again, as it was.

            This shows nothing after the menu closes. Follow it by a format to show the graph (e.g. ``.menu().fig``). It
            must be called at the top level of the cell.
            """
            return _show_menu(source, tree, _cell_site(sys._getframe(1)))  # pylint: disable=protected-access

        return menu


def graph_menu(tree: Branch) -> _GraphMenu:
    """
    Offer a menu of the graphs of the ``tree`` as a method of a kind of data source, e.g. ``menu = graph_menu(tree)``.
    Then ``source.menu()`` shows the menu, with an editor of the chosen graph (see :py:class:`GraphMenu`), and rewrites
    its call into the chosen graph's when "Done" is clicked.
    """
    return _GraphMenu(tree)


class Cancelled(Exception):
    """
    Raised by a kind's ``menu`` method when "Cancel" is clicked, since there is no form to return. A notebook shows only
    its message, without a traceback.
    """

    def _render_traceback_(self) -> List[str]:
        # IPython shows the lines this returns instead of the traceback.
        return [str(self)]


class Paused:
    """
    Returned by :py:meth:`GraphForm.edit` or a kind's ``menu`` method when another cell is run while the editor is
    shown, and its arguments are incomplete (or no graph was chosen), so there is no graph to show. The editor ends, and
    its cell is rewritten to edit the form as it was (keeping the edit call, or the menu call if no graph was chosen), so
    re-running the cell continues editing. Then the other cell runs. Any public attribute of this is itself, so the rest
    of the expression (e.g. ``.fig``) shows nothing, and a notebook shows only its message. It isn't an exception, since
    a failed cell would stop the other cell from running.
    """

    def __getattr__(self, name: str) -> "Paused":
        # IPython looks for private methods (e.g. ``_repr_html_``) to show an object, which this doesn't have.
        if name.startswith("_"):
            raise AttributeError(name)
        return self

    def __repr__(self) -> str:
        return "Editing was paused by running another cell. Re-run this cell to continue."


def _show_menu(source: SourceWidgets, tree: Branch, call_site: _CallSite | None) -> GraphForm | Paused:
    # Show the menu of the graphs of the ``tree`` until "Done" is clicked, then rewrite the menu call (at the
    # ``call_site``) into the chosen form's, and record the run for the "Edit" button of the graph shown after it. If
    # "Cancel" is clicked instead, leave the cell as it is, and raise ``Cancelled``. If another cell is run, rewrite the
    # menu call into the chosen form's edit call (or leave it, if no graph was chosen), and return the form, or a
    # ``Paused`` if there is no graph to show. If the cell itself is run again, return a ``Paused`` (see
    # ``GraphForm._edit``).
    global _EDITED_CELL  # pylint: disable=global-statement
    _check_cell_rewrite(call_site)
    if call_site is None:
        raise RuntimeError("a menu must be shown at the top level of a cell (e.g. source.menu())")
    _claim_cell_rewrite()
    form, ending = _EditSession(source, None, tree).run()
    if ending is _EditEnding.CANCELLED:
        raise Cancelled("The menu was cancelled.")
    if ending is _EditEnding.RERUN or form is None:
        return Paused()
    shell = get_ipython()

    def rewritten(is_edit_added: bool) -> str:
        return _rewritten_menu_cell(
            _current_cell_source(),
            menu_position=call_site.position,
            method=_method_name(source, type(form)),
            form_keywords=_written_arguments(form),
            namespace=shell.user_ns,
            is_edit_added=is_edit_added,
        )

    if ending is _EditEnding.PAUSED:
        text = rewritten(True)
        shell.set_next_input(text, replace=True)
        if not form.is_complete():
            return Paused()
        _EDITED_CELL = _EditedCell(cell_token=_current_cell_token(), form=form, text=text, edit_text=text)
        return form
    text = rewritten(False)
    _EDITED_CELL = _EditedCell(cell_token=_current_cell_token(), form=form, text=text, edit_text=rewritten(True))
    shell.set_next_input(text, replace=True)
    return form


def _kind_tree(source: SourceWidgets) -> Branch | None:
    # The tree of the menu the kind of the ``source`` offers (see ``graph_menu``), if it offers one.
    for kind in type(source).__mro__:
        for value in kind.__dict__.values():
            if isinstance(value, _GraphMenu):
                return value.tree
    return None


def _menu_method_name(source: SourceWidgets) -> str:
    # The name of the method by which the kind of the ``source`` offers its menu (see ``graph_menu``).
    for kind in type(source).__mro__:
        for name, value in kind.__dict__.items():
            if isinstance(value, _GraphMenu):
                return name
    raise TypeError(f"no menu is offered by: {type(source).__name__}")


def _written_arguments(form: GraphForm) -> Dict[str, Any]:
    # The arguments of the ``form`` to write into the code of the cell. A ``None`` is left out where it is the default
    # of its parameter (e.g. no ``colors``), but written where it means something else (e.g. a linear ``log_base``).
    parameters = inspect.signature(type(form).__init__).parameters
    return {
        name: value
        for name, value in form.arguments().items()
        if value is not None or parameters[name].default is not None
    }


def _method_name(source: SourceWidgets, graph_class: Type[GraphForm]) -> str:
    # The name of the method by which the kind of the ``source`` offers the ``graph_class``.
    return next(name for name, offered in type(source).offered_graphs().items() if offered is graph_class)


# The values of the arguments of the forms left during an editing session: per name, the last value and its type
# annotation.
_Pool = Dict[str, Tuple[Any, Any]]


def _intended_arguments(form: GraphForm) -> Dict[str, Any]:
    # The arguments of the ``form``, where an argument edited by an ``ArgumentsEditor`` is what the editor intends,
    # including what isn't valid for this form (e.g. a hidden tweak which applies to another graph type).
    arguments: Dict[str, Any] = {}
    for name, value in form.arguments().items():
        widget = form._bound.get(name)  # pylint: disable=protected-access
        arguments[name] = widget.intended() if isinstance(widget, ArgumentsEditor) else value
    return arguments


def _pooled(pool: _Pool, form: GraphForm) -> None:
    # Put the intended arguments of the ``form`` (see ``_intended_arguments``) into the ``pool``, replacing the earlier
    # values of the same names.
    hints = typing.get_type_hints(type(form).__init__)
    for name, value in _intended_arguments(form).items():
        pool[name] = (value, hints.get(name))


def _switched_form(
    graph_class: Type[GraphForm], source: SourceWidgets, pool: _Pool, selection_points: Any | None
) -> GraphForm:
    # A form of the ``graph_class`` for the ``source``, with the values of the ``pool`` whose name and type annotation fit
    # its arguments, and ``None`` for each of its other required arguments. A selection it takes from the ``pool`` was
    # made on the ``selection_points``, so it is kept only if the form's graph has the same points.
    #
    # The pooled values are intended values, which the checks of the constructor may reject (e.g. a hidden hover which
    # the colors show). So they are set after the form is constructed, and its editors leave out what isn't valid (see
    # ``GraphForm.bind``).
    hints = typing.get_type_hints(graph_class.__init__)
    required: Dict[str, Any] = {}
    pooled: Dict[str, Any] = {}
    for parameter in list(inspect.signature(graph_class).parameters.values())[1:]:
        if parameter.name in pool and pool[parameter.name][1] == hints.get(parameter.name):
            pooled[parameter.name] = pool[parameter.name][0]
        if parameter.default is inspect.Parameter.empty:
            required[parameter.name] = None
    form = graph_class(source, **required)
    for name, value in pooled.items():
        setattr(form, name, value)
    form._selection_points = selection_points  # pylint: disable=protected-access
    return form


class _EditEnding(Enum):
    # How an editing session ended: by "Done", by "Cancel", by running another cell, or by running its own cell again.
    DONE = "done"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    RERUN = "rerun"


@dataclass(frozen=True)
class _KeptEditState:
    # The state of an editing session which ended because its cell was run again (whose ``source`` code was this), so
    # the session of that run continues from it: the type of the form it was editing (if any), and its pool, which holds
    # the intended arguments of that form too, and the points a pooled selection was made on.
    source: str
    form_type: Type[GraphForm] | None
    pool: _Pool
    selection_points: Any | None


# The kept state of the editing sessions which ended because their cell was run again, by the cell's id.
_KEPT_EDIT_STATES: Dict[str, _KeptEditState] = {}


class _EditSession:  # pylint: disable=too-many-instance-attributes
    # The editor of a form (or, with no form, of a graph to choose), shown until "Done" is clicked, or "Cancel", which
    # discards the editing. Its top row has the small "Cancel", "Revert", "Download" and "Done" buttons. With a ``tree``,
    # the menu of its graphs follows them. "Download" downloads the shown graph, in a format picked from a menu. The figure is hidden while there is no graph to show. Choosing a graph in the menu
    # replaces the edited form with one of the chosen graph (see ``_switched_form``). The session pools the values of
    # the arguments of the forms it leaves, so values set in one graph reach any later graph which has them, and going
    # back to a graph restores them. "Revert" goes back to the graph and the arguments the session started with (or to
    # no graph), and clears the pool.

    def __init__(  # pylint: disable=too-many-statements
        self, source: SourceWidgets, form: GraphForm | None, tree: Branch | None = None
    ) -> None:
        self._source = source
        self._original = None if form is None else (type(form), copy.deepcopy(form.arguments()))
        self._pool: _Pool = {}
        self._pooled_selection_points: Any | None = None
        # If the cell ran again while its previous editor was shown, continue from that editor's state (see
        # ``_KeptEditState``), as long as the cell's code is the same. "Revert" still goes back to the ``form``.
        self._cell_id = _current_cell_id()
        kept = None if self._cell_id is None else _KEPT_EDIT_STATES.pop(self._cell_id, None)
        if kept is not None and kept.source == _current_cell_source():
            self._pool = kept.pool
            self._pooled_selection_points = kept.selection_points
            form = (
                None
                if kept.form_type is None
                else _switched_form(kept.form_type, source, kept.pool, kept.selection_points)
            )
        self._form = form
        self._is_reverting = False
        self._done = Button(icon="check", tooltip="Done", layout=_SMALL_BUTTON_LAYOUT)
        self._done.style.text_color = _DONE_COLOR
        self._revert_button = Button(icon="undo", tooltip="Revert", layout=_SMALL_BUTTON_LAYOUT)
        self._revert_button.style.text_color = _REVERT_COLOR
        self._revert_button.on_click(self._on_revert)
        self._download_button = Button(icon="download", tooltip="Download", layout=_SMALL_BUTTON_LAYOUT)
        self._download_button.style.text_color = _DOWNLOAD_COLOR
        self._download_menu = _DownloadMenu(self._on_download_pick)
        self._download_button.on_click(self._on_download)
        self._cancel = Button(icon=_CANCEL_ICON, tooltip="Cancel", layout=_SMALL_BUTTON_LAYOUT)
        self._cancel.style.text_color = _CANCEL_COLOR
        self._busy = 0
        self._is_waiting_for_width = False
        self._errors = Output()
        self._tweaks: ListEditor[Tweak] | None = None
        self._sections: _Sections | None = None
        # The editors of the form, which may take a while to make, are made by the first poll (see ``_show_form``), so
        # the editor shows at once, with its spinner.
        self._body = VBox()
        self._is_form_due = form is not None
        # Made when there is first a graph to show, after the editor is shown (see ``_draw``), since the browser takes a
        # while to load the code of the first figure widget (see ``_plotly_loader``), and shows nothing of the editor
        # until it does.
        self._figure: _EditorFigureWidget | None = None
        self._width_watcher = _WidthWatcher()
        self._width_watcher.observe(self._on_width_change, names="width")
        # Whether a new width was reported, so the figure should be laid out at it (or measure its box) again.
        self._is_resize_due = False
        # Whether the shown graph doesn't give its width, so it is laid out at the width its box shows.
        self._is_width_automatic = False
        # Since when the figure is shown without a width from its watcher (while it is).
        self._unmeasured_since: float | None = None
        self._has_width_failed = False
        # Dragging a bar sets the figure's height (or width) by a ``Size`` tweak. Each bar has a small margin beyond it.
        self._height_bar = _DragBar(dimension="height", layout=Layout(width="100%", height="6px", margin="0 0 4px 0"))
        # The width bar never shrinks, else it would vanish when an explicit width is wider than the cell.
        self._width_bar = _DragBar(dimension="width", layout=Layout(width="6px", flex="0 0 auto", margin="0 4px 0 0"))
        for drag_bar in (self._height_bar, self._width_bar):
            drag_bar.observe(self._on_drag, names="dragged")
        # A figure widget's ``layout`` is the figure's, so it is hidden through a box around it. The box is a row of a
        # column (the figure, with its width watcher above it and its height bar below it) and the width bar. A column
        # stretches the figure (and its width watcher) to its full width. The bars fit the figure (see
        # ``_update_drag_bars``). The figure's cell and the busy overlay are stacked in the one cell of a grid, so the
        # overlay covers the figure exactly. The height bar, the same scale fitter, the figure's cell and the busy overlay
        # are in the column from the start, so they are routed to the subshell with the editor when this is shown (see
        # ``_route_to_subshell``); the figure is put in its cell when it is made. The editor is busy at once if there is a
        # form, whose editors the first poll makes.
        self._graph_attacher = _GraphAttacher(is_plotly_widget=True)
        self._figure_cell = Box(layout=Layout(grid_area="stack"))
        self._busy_overlay = _BusyOverlay(layout=Layout(grid_area="stack"))
        self._figure_stack = Box(
            [self._figure_cell, self._busy_overlay],
            layout=Layout(display="grid", grid_template_areas='"stack"', grid_template_columns="100%"),
        )
        self._figure_column = VBox(
            [self._width_watcher, self._graph_attacher, self._figure_stack, self._height_bar],
            layout=Layout(flex="1 1 auto"),
        )
        self._figure_box = HBox([self._figure_column, self._width_bar], layout=Layout(display="none"))
        self._figure_box.add_class("mw-figure-box")
        # Whether a figure is shown (rather than hidden, or only the busy overlay before there is a figure to show).
        self._is_figure_shown = False
        # The graph whose figure is shown, if any.
        self._drawn_graph: Graph | None = None
        self._show_busy(form is not None)
        toolbar: List[Widget] = [
            self._cancel,
            self._revert_button,
            self._download_button,
            self._download_menu,
            self._done,
        ]
        self._menu: GraphMenu | None = None
        visible = None if tree is None else tree.visible(source)
        if tree is not None and visible is not None and (form is None or _path_to(visible, type(form))):
            self._menu = GraphMenu(source, tree, None if form is None else type(form))
            self._menu.observe(self._on_menu_change, names="value")
            toolbar.append(self._menu)
        # The download menu floats below the toolbar, which would clip it (as every box does by default).
        self._editor = VBox(
            [HBox(toolbar, layout=Layout(overflow="visible")), self._body, self._figure_box, self._errors]
        )
        self._watch_selection()
        self._update_buttons()

    def run(self) -> Tuple[GraphForm | None, _EditEnding]:
        """
        Show the editor and block until "Done" or "Cancel" is clicked, or a cell is run, while serving its jobs. Returns
        the form the editor ended with (``None`` if no graph was chosen), and how the editor ended. Running another cell
        pauses the editor, and running its own cell again keeps its state for that run's editor (see
        ``_KeptEditState``).
        """
        _route_to_subshell(self._editor, _owned_subshell_id())
        display_in_cell(self._editor)
        jobs = _MainThreadJobs()
        is_done = threading.Event()
        ending: _EditEnding | None = None

        def end(how: _EditEnding) -> None:
            # The first way the session ends is the one which counts.
            nonlocal ending
            if ending is None:
                ending = how
            is_done.set()
            jobs.wake()

        def on_done(_button: Button) -> None:
            if self._is_complete():
                end(_EditEnding.DONE)

        def on_cancel(_button: Button) -> None:
            end(_EditEnding.CANCELLED)

        def on_cell_run(cell_id: str | None) -> None:
            end(_EditEnding.RERUN if cell_id is not None and cell_id == self._cell_id else _EditEnding.PAUSED)

        self._done.on_click(on_done)
        self._cancel.on_click(on_cancel)

        def on_poll() -> None:
            self._is_waiting_for_width = self._poll_width()
            self._update_spinner()
            if self._is_form_due:
                self._is_form_due = False
                self._show_form()
            self._update_buttons()
            self._hide_incomplete_figure()
            form = self._form
            if form is not None and form._is_redraw_due():  # pylint: disable=protected-access
                with self._showing_spinner():
                    try:
                        form._poll_redraw(self._redraw, self._drawn_graph)  # pylint: disable=protected-access
                    except Exception:  # pylint: disable=broad-except
                        with self._errors:
                            traceback.print_exc()

        with (
            _routing_new_widgets(_owned_subshell_id()),
            _reporting_callback_errors(self._errors),
            _noticing_cell_runs(on_cell_run),
        ):
            jobs.serve(is_done, on_poll)
        # Closing a box doesn't close the widgets in it, and the figure widget is the one which holds much data.
        self._editor.close()
        if self._figure is not None:
            self._figure.close()
        assert ending is not None
        if ending is _EditEnding.RERUN:
            assert self._cell_id is not None
            self._pool_form()
            _KEPT_EDIT_STATES[self._cell_id] = _KeptEditState(
                source=_current_cell_source(),
                form_type=None if self._form is None else type(self._form),
                pool=self._pool,
                selection_points=self._pooled_selection_points,
            )
        return self._form, ending

    def _hide_incomplete_figure(self) -> None:
        # Hide the figure while the form's arguments are incomplete (e.g. a cleared gene), since it shows a graph of
        # earlier arguments, which no change redraws. The pending redraw shows the figure again once they are complete.
        form = self._form
        if form is not None and not form.is_complete() and self._figure_box.layout.display != "none":
            self._draw(None)

    def _form_widgets(self, form: GraphForm) -> List[Widget]:
        # The widgets editing the arguments of the ``form``, and its tweaks. The lists among the children of the form's
        # editor, and the tweaks, are its sections, which the "Advanced" row (above the first of them) shows one at a
        # time. The section picked for the previous form stays picked, if this form has it (e.g. after a graph switch or
        # Revert).
        editor = form.editor()
        self._tweaks = form._tweaks_editor()  # pylint: disable=protected-access
        children = list(editor.children) if isinstance(editor, Box) else []
        lists = [child for child in children if isinstance(child, ListEditor)]
        picked = None if self._sections is None else self._sections.value
        self._sections = _Sections([*lists, self._tweaks], picked)
        if not lists:
            return [editor, self._sections, self._tweaks]
        first = children.index(lists[0])
        editor.children = [*children[:first], self._sections, *children[first:]]
        return [editor, self._tweaks]

    def _on_width_change(self, change: Dict) -> None:
        # The figure's box got a width (or a new one); the poll fits the figure to it.
        if change["new"] > 0:
            self._is_resize_due = True

    def _poll_width(self) -> bool:
        # If the figure's box got a new width, fit the figure to it, and let the editors of the tweaks follow the width it
        # is shown at (no graph is built for it, so nothing else tells them). If the figure is shown too long without any
        # width after the browser first drew it, report that its width watcher failed. Before that the browser may still
        # be loading plotly's widget code. Returns whether the figure is shown and still waits for its width.
        if self._is_resize_due and self._figure is not None:
            self._is_resize_due = False
            graph = None if self._form is None else self._form._kept_graph  # pylint: disable=protected-access
            if self._is_width_automatic and graph is not None:
                self._show_at_box_width(graph)
                if self._tweaks is not None:
                    self._tweaks.update_graph(graph, self._shown_width(graph))
            else:
                self._figure.layout.autosize = False
                self._figure.layout.autosize = True
            self._figure.request_draw()
            self._update_drag_bars()
        is_waiting = (
            self._figure_box.layout.display != "none" and self._width_watcher.width == 0 and not self._has_width_failed
        )
        if not is_waiting:
            self._unmeasured_since = None
            return False
        if self._figure is None or self._figure.drawn_request == 0:
            self._unmeasured_since = None
            return True
        now = time.monotonic()
        if self._unmeasured_since is None:
            self._unmeasured_since = now
        elif now - self._unmeasured_since > _WIDTH_TIMEOUT_SECONDS:
            self._has_width_failed = True
            with self._errors:
                print(
                    "The figure's width watcher reported no width, so its JavaScript didn't load in this frontend "
                    "(metacellswidgets needs an update for it). The figure may be narrower than the cell."
                )
            return False
        return True

    def _redraw(self, graph: Graph) -> None:
        # Show the redrawn ``graph``, and let the editors of the tweaks and the drag bars follow it. If the graph doesn't
        # give its width, the figure is fitted to its box.
        figure = graph.configuration.figure
        self._is_width_automatic = figure.size.width is None and figure.data_size.width is None
        self._draw(graph)
        if self._is_width_automatic:
            self._show_at_box_width(graph)
        if self._tweaks is not None:
            self._tweaks.update_graph(graph, self._shown_width(graph))
        self._update_drag_bars()

    def _shown_width(self, graph: Graph) -> int | None:
        # The width the figure of a ``graph`` which doesn't give its width is shown at: as wide as its box, but no narrower
        # than its smallest figure. It is ``None`` (the graph's own width) if the graph gives its width, or before the
        # box is measured.
        figure = graph.configuration.figure
        if figure.size.width is not None or figure.data_size.width is not None or self._width_watcher.width == 0:
            return None
        return max(self._width_watcher.width, graph.sizes.minimal.width)

    def _show_at_box_width(self, graph: Graph) -> None:
        # Draw the figure of a ``graph`` which doesn't give its width at its shown width (Plotly's autosize keeps a
        # figure widget at its default width). Only the shown figure gets this width, not the graph: the browser's
        # script keeps the graph's pixel sizes (e.g. gaps) exact at it. Before the box is measured, the figure keeps its
        # automatic width.
        shown_width = self._shown_width(graph)
        if self._figure is not None and shown_width is not None:
            self._figure.layout.width = shown_width

    def _update_drag_bars(self) -> None:
        # Fit the drag bars to the shown graph's figure. If the graph gives its width (of the figure or of the data area,
        # by a ``Size`` tweak), the figure's column is as wide as the figure (so the height bar under it is as long, and
        # the width bar is next to it). Otherwise, the column takes all the width it can, but no less than the smallest
        # figure's width. The width bar is as tall as the figure. The drags start from the figure's size (its measured
        # width, if the graph doesn't give it), and stop at the smallest figure's size.
        graph = None if self._form is None else self._form._kept_graph  # pylint: disable=protected-access
        if graph is None:
            return
        sizes = graph.sizes
        is_width_given = not self._is_width_automatic
        if is_width_given:
            self._figure_column.layout.width = f"{sizes.figure.width}px"
            self._figure_column.layout.min_width = None
            self._figure_column.layout.flex = "0 0 auto"
        else:
            self._figure_column.layout.width = None
            self._figure_column.layout.min_width = f"{sizes.minimal.width}px"
            self._figure_column.layout.flex = "1 1 auto"
        self._width_bar.layout.height = f"{sizes.figure.height}px"
        self._width_bar.start = sizes.figure.width if is_width_given else self._width_watcher.width
        self._width_bar.smallest = sizes.minimal.width
        self._height_bar.start = sizes.figure.height
        self._height_bar.smallest = sizes.minimal.height

    def _on_drag(self, change: Dict) -> None:
        # A widget callback (on the subshell thread). Setting the size changes the editors, on the main thread.
        dimension = change["owner"].dimension
        _on_main_thread(lambda: self._set_dragged_size(dimension, change["new"]))

    def _set_dragged_size(self, dimension: str, size: int) -> None:
        # Set the ``dimension`` (``"width"`` or ``"height"``) of the last ``Size`` tweak to the dragged figure ``size``,
        # adding a ``Size`` if there is none. If that ``Size`` gives the data area's size in the ``dimension``, it keeps
        # doing so, and gets the dragged size less what the shown figure spends beside its data area. If it gives the
        # size of a heatmap's cells, it keeps doing so, and gets the cell size which gives that data area's size.
        if self._tweaks is None:
            return
        graph = None if self._form is None else self._form._kept_graph  # pylint: disable=protected-access
        data_dimension = f"data_{dimension}"
        cell_dimension = f"cell_{dimension}"

        def update(current: Tweak | None) -> Tweak:
            arguments = {} if current is None else current.arguments()
            is_data_given = not isinstance(arguments.get(data_dimension, DEFAULT), DefaultValue)
            is_cell_given = not isinstance(arguments.get(cell_dimension, DEFAULT), DefaultValue)
            if graph is None or not (is_data_given or (is_cell_given and isinstance(graph, HeatmapGraph))):
                arguments[dimension] = size
                arguments[data_dimension] = DEFAULT
                arguments[cell_dimension] = DEFAULT
            else:
                sizes = graph.sizes
                data_length = size - getattr(sizes.figure, dimension) + getattr(sizes.data, dimension)
                if is_data_given:
                    arguments[data_dimension] = data_length
                else:
                    assert isinstance(graph, HeatmapGraph)
                    data_size = {"width": sizes.data.width, "height": sizes.data.height, dimension: data_length}
                    cell_size = graph.cell_size(data_size=PixelSize(data_size["width"], data_size["height"]))
                    arguments[cell_dimension] = getattr(cell_size, dimension)
            return Size(**arguments)

        self._tweaks.update_last(lambda tweak: isinstance(tweak, Size), update)

    def _is_complete(self) -> bool:
        # Whether there is a form to rewrite the cell with: one is chosen, and its arguments are complete.
        return self._form is not None and self._form.is_complete()

    def _is_original(self) -> bool:
        # Whether the session is as it started: the same graph with the same intended arguments (or no graph), and
        # nothing pooled.
        if self._pool:
            return False
        if self._original is None or self._form is None:
            return self._original is None and self._form is None
        graph_class, arguments = self._original
        return (
            type(self._form) is graph_class  # pylint: disable=unidiomatic-typecheck
            and _intended_arguments(self._form) == arguments
        )

    def _update_buttons(self) -> None:
        # "Done" needs a complete form, "Revert" a change, and "Download" a shown graph.
        self._done.disabled = not self._is_complete()
        self._revert_button.disabled = self._is_original()
        self._download_button.disabled = not self._is_figure_shown

    def _on_menu_change(self, change: Dict) -> None:
        if not self._is_reverting:
            _on_main_thread(lambda: self._switch(change["new"]))

    def _on_revert(self, _button: Button) -> None:
        _on_main_thread(self._revert)

    def _on_download(self, _button: Button) -> None:
        self._download_menu.open_menu()

    def _on_download_pick(self, download_format: str) -> None:
        # A widget callback (on the subshell thread). Rendering the file runs Julia, on the main thread.
        _on_main_thread(lambda: self._download(download_format))

    def _download(self, download_format: str) -> None:
        # Download the shown graph in the ``download_format``, named by the edited form (see ``GraphForm.file_name``).
        form = self._form
        graph = None if form is None else form._kept_graph  # pylint: disable=protected-access
        if form is None or graph is None or not self._is_figure_shown:
            return
        try:
            with self._showing_spinner():
                self._download_menu.send_file(*_downloaded_file(graph, form.file_name(), download_format))
        except Exception:  # pylint: disable=broad-except
            with self._errors:
                traceback.print_exc()

    def _revert(self) -> None:
        # Edit a form of the graph and the arguments the session started with (or no form), with an empty pool.
        try:
            self._pool = {}
            self._pooled_selection_points = None
            if self._original is None:
                self._form = None
            else:
                graph_class, arguments = self._original
                self._form = graph_class(self._source, **copy.deepcopy(arguments))
            if self._menu is not None:
                self._is_reverting = True
                try:
                    self._menu.show(None if self._form is None else type(self._form))
                finally:
                    self._is_reverting = False
            self._show_form()
        except Exception:  # pylint: disable=broad-except
            with self._errors:
                traceback.print_exc()

    def _pool_form(self) -> None:
        # Pool the values of the current form (if any), and the points its selection (if any) was made on.
        current = self._form
        if current is not None:
            _pooled(self._pool, current)
            if current._selection_arguments:  # pylint: disable=protected-access
                self._pooled_selection_points = current._selection_points  # pylint: disable=protected-access

    def _switch(self, graph_class: Type[GraphForm] | None) -> None:
        # Edit a form of the ``graph_class`` (if any) instead of the current one, whose values are pooled.
        try:
            self._pool_form()
            if graph_class is None:
                self._form = None
            else:
                self._form = _switched_form(graph_class, self._source, self._pool, self._pooled_selection_points)
            self._show_form()
        except Exception:  # pylint: disable=broad-except
            with self._errors:
                traceback.print_exc()

    def _show_form(self) -> None:
        # Show the widgets of the edited form (if any), and no figure until its graph is drawn. Making the widgets may
        # take a while, so the spinner shows first, and the old figure is hidden.
        with self._showing_spinner():
            self._draw(None)
            self._tweaks = None
            self._body.children = [] if self._form is None else self._form_widgets(self._form)
            if self._form is not None:
                self._form.request_redraw()
            self._update_buttons()

    @contextmanager
    def _showing_spinner(self) -> Iterator[None]:
        # Show the spinner during the work in this context, which may take a while. The change reaches the browser at
        # once, so the spinner shows before the work starts.
        self._busy += 1
        self._update_spinner()
        try:
            yield
        finally:
            self._busy -= 1
            self._update_spinner()

    def _update_spinner(self) -> None:
        # Show the spinner while some work is in progress, while the figure waits for its width, or while the browser
        # hasn't shown the shown figure's last change.
        is_drawing = self._figure is not None and self._is_figure_shown and not self._figure.is_drawn()
        self._show_busy(self._busy > 0 or self._is_waiting_for_width or is_drawing)

    def _show_busy(self, is_busy: bool) -> None:
        # Show the busy overlay (a large spinner over the figure's column) while the editor ``is_busy``. Before there is
        # a figure to show, the column shows only while busy, at the size the figure is expected to get, so the spinner
        # covers where the figure will be.
        self._busy_overlay.is_busy = is_busy
        if not self._is_figure_shown:
            self._figure_box.layout.display = None if is_busy else "none"
            tweaks = None if self._form is None else self._form.tweaks
            width, height = _expected_figure_size(tweaks) if is_busy else (None, None)
            self._figure_stack.layout.min_height = None if height is None else f"{height}px"
            self._figure_column.layout.width = None if width is None else f"{width}px"
            self._figure_column.layout.flex = "1 1 auto" if width is None else "0 0 auto"

    def _draw(self, graph: Graph | None) -> None:
        # Show the figure of the ``graph`` (or hide the figure, if there is no graph), and report its selections to the
        # edited form. The figure widget is made when there is first a figure to show.
        if graph is not None and self._figure is None:
            _plotly_loader()
            self._figure = _EditorFigureWidget()
            self._figure_cell.children = [self._figure]
        if self._figure is not None:
            if graph is None:
                _replace_figure(self._figure, Figure(), _DEFAULT_HEIGHT)
            else:
                _replace_figure(self._figure, _scripted_figure(graph), graph.sizes.figure.height)
            self._figure.request_draw()
        self._is_figure_shown = graph is not None
        self._drawn_graph = graph
        self._figure_box.layout.display = "none" if graph is None else None
        self._figure_stack.layout.min_height = None
        self._watch_selection()

    def _watch_selection(self) -> None:
        # Report the selections of the points of the shown figure (if any) to the edited form.
        for trace in [] if self._figure is None else self._figure.data:
            trace.on_selection(self._on_selection)
            trace.on_deselect(self._on_deselect)

    def _on_selection(self, _trace: Any, _points: Any, selector: Any) -> None:
        # Widget callbacks run on another thread than the one which runs Julia, which reading the graph does.
        form = self._form
        if form is not None:
            _on_main_thread(lambda: form._on_selection(selector))  # pylint: disable=protected-access

    def _on_deselect(self, _trace: Any, _points: Any) -> None:
        form = self._form
        if form is not None:
            form._on_deselect()  # pylint: disable=protected-access


def _replace_figure(widget: FigureWidget, figure: Figure, height: int) -> None:
    # Show the ``figure`` in the interactive figure ``widget``, replacing its traces and its layout. Replacing the layout
    # drops its ``autosize``, without which the figure takes Plotly's fixed default width instead of the cell's, so it is
    # set again. It only applies to a width or a height the figure doesn't set (e.g. by a ``Size`` tweak). It would keep
    # the height the previous figure left, so a figure which sets no height gets the given ``height``. The browser
    # merges a new layout into the shown one, so the shown one is reset first, so nothing the new figure doesn't set
    # (e.g. a title) remains.
    widget.plotly_relayout({name: None for name in widget.layout.to_plotly_json()})
    with widget.batch_update():
        widget.data = []
        widget.add_traces(list(figure.data))
        widget.layout = figure.layout
        widget.layout.autosize = True
        if figure.layout.height is None:
            widget.layout.height = height
