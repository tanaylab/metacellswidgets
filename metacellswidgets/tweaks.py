"""
Tweaks: changes to a graph after a form builds it, such as its size or its title.

A tweak is a class. Its instance holds the values of its arguments, e.g. ``Size(width=800)``. A form applies its tweaks
in order, every time it builds its graph. Registering a tweak with :py:func:`tweak` lets the editor offer it.

A tweak which changes every graph the same way defines ``apply`` in its class:

.. code-block:: python

    @mw.tweak
    class FontSize(mw.Tweak):
        def __init__(self, size: int = 14) -> None:
            self.size = size

        def apply(self, graph: sg.Graph, source: mw.SourceWidgets) -> None:
            ...

A tweak which changes only some types of graphs, or changes each type differently, implements ``apply`` for each graph
type with :py:func:`~metacellswidgets.common.implements`. Each implementation applies to its graph type and to its
subtypes. The editor offers the tweak only for graphs of these types:

.. code-block:: python

    @mw.tweak
    class Highlight(mw.Tweak):
        def __init__(self, type_name: str) -> None:
            self.type_name = type_name


    @mw.implements(Highlight.apply, sg.PointsGraph)
    def _highlight_points(self: Highlight, graph: sg.PointsGraph, source: mw.SourceWidgets) -> None:
        ...


    @mw.implements(Highlight.apply, sg.HeatmapGraph)
    def _highlight_heatmap(self: Highlight, graph: sg.HeatmapGraph, source: mw.SourceWidgets) -> None:
        ...

A tweak without arguments, such as a template which makes graphs fit a lab's style, can be a single function.
:py:func:`tweak` turns it into a tweak class with the same name. It applies to the graph type of its first parameter:

.. code-block:: python

    @mw.tweak
    def paper_figure(graph: sg.Graph, source: mw.SourceWidgets) -> None:
        graph.configuration.figure.size.width = 600
        graph.configuration.figure.size.height = 400


    form = mw.DafWidgets(daf).gene_gene(x_gene="Foxa1", y_gene="Sox2", tweaks=[paper_figure()])

A tweak with arguments also needs an editor (see :py:meth:`Tweak.editor`).
"""

# The tweaks and their editors share their private helpers, so they are in one module.
# pylint: disable=too-many-lines

import functools
import inspect
from typing import TYPE_CHECKING
from typing import Any
from typing import Callable
from typing import Dict
from typing import List
from typing import Tuple
from typing import Type
from typing import TypeVar
from typing import cast
from typing import get_type_hints
from typing import overload

from dafpy.julia_import import DEFAULT
from dafpy.julia_import import DefaultValue
from ipywidgets import HTML  # type: ignore
from ipywidgets import BoundedIntText  # type: ignore
from ipywidgets import Checkbox  # type: ignore
from ipywidgets import FloatText  # type: ignore
from ipywidgets import HBox  # type: ignore
from ipywidgets import IntText  # type: ignore
from ipywidgets import Label  # type: ignore
from ipywidgets import Layout  # type: ignore
from ipywidgets import Text  # type: ignore
from ipywidgets import Widget  # type: ignore
from somegraphspy import Graph
from somegraphspy import HeatmapGraph
from somegraphspy import HeatmapSideConfiguration
from somegraphspy import LegendConfiguration
from somegraphspy import MarginsConfiguration
from somegraphspy import MaybeFloatSize
from somegraphspy import PixelSize
from somegraphspy import PointsGraph
from somegraphspy import visit_graph_parts

from .common import Arguments
from .common import _give_own_dispatchers
from .common import implements
from .editors import ArgumentsEditor
from .editors import ChoicePicker
from .editors import ClassPicker
from .editors import _mark_default

if TYPE_CHECKING:
    from .sources import SourceWidgets

__all__: List[str] = [
    "Dendograms",
    "GroupsGaps",
    "Legends",
    "Margins",
    "Size",
    "TicksAngles",
    "Title",
    "Tweak",
    "TweakPicker",
    "registered_tweaks",
    "tweak",
]


class Tweak(Arguments):
    """
    The base class of all tweaks. Its instance holds the values of its arguments (see
    :py:class:`~metacellswidgets.common.Arguments`). A tweak class must derive directly from this class.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _give_own_dispatchers(cls, Tweak, ("apply", "editor"))

    def apply(self, graph: Graph, source: "SourceWidgets") -> None:  # pylint: disable=unused-argument
        """
        Change the ``graph``, which a form built from the ``source``. A tweak defines this in its class, or implements
        it for each graph type it applies to; for any other graph type, this is an error.
        """
        raise TypeError(f"{type(self).__name__}.apply is not implemented for: {type(graph).__name__}")

    def is_same_change(self, other: "Tweak | None", graph: Graph) -> bool:  # pylint: disable=unused-argument
        """
        Whether the tweak changes the ``graph`` (which the form last showed) exactly as the ``other`` tweak does, or (if
        it is ``None``) whether it doesn't change it at all. The editor doesn't redraw a graph whose tweaks only changed
        to the same changes. By default, the tweak is the same change only as an equal tweak. A tweak which can give the
        same change in several ways (e.g. a size of the figure or of its data area), or which can be left untouched,
        defines this in its class.
        """
        return self == other

    @classmethod
    def applies_to(cls, graph_type: Type[Graph]) -> bool:
        """
        Whether the tweak can change graphs of the ``graph_type``.
        """
        apply = cls.__dict__.get("apply")
        if not isinstance(apply, functools.singledispatchmethod):
            return cls is not Tweak
        return apply.dispatcher.dispatch(graph_type) is not Tweak.__dict__["apply"]

    @classmethod
    def is_offered(cls, graph: Graph | None) -> bool:  # pylint: disable=unused-argument
        """
        Whether the editor offers the tweak for the ``graph`` the form last showed, or ``None`` if it showed none yet.
        By default, it is always offered. A tweak which means something only for some graphs of a type (e.g. gaps
        between groups, for graphs with groups) defines this in its class. While a picked tweak isn't offered, its row
        is hidden, and the form leaves it out; the row comes back when the tweak is offered again.
        """
        return True

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,  # pylint: disable=unused-argument
        shown_width: int | None,  # pylint: disable=unused-argument
        current: "Tweak | None",  # pylint: disable=unused-argument
    ) -> Widget | None:
        """
        A widget for editing the tweak's arguments for the ``source``, starting from the ``current`` tweak (if any). The
        ``graph_type`` is the type of the form's graph (e.g. ``HeatmapGraph``), known even before a graph is shown. The
        ``graph`` is the form's graph as last shown, e.g. for starting a new tweak from its title, or ``None`` if no
        graph was shown yet (e.g. while the form is incomplete); the editor then starts from the tweak's own defaults.
        The ``shown_width`` is the width the figure is shown at, while the graph doesn't give its width, or ``None`` when
        the shown width is the graph's own. When the shown graph or its shown width changes, the editor's
        ``update_graph`` is called with the new ones (see
        :py:meth:`~metacellswidgets.editors.ArgumentsEditor.update_graph`). The widget's ``value`` is the tweak, or
        ``None`` while the arguments are incomplete. A tweak without arguments has no editor. A tweak whose editor
        doesn't depend on the data defines this in its class. Otherwise, it implements this for each kind of data
        source with :py:func:`~metacellswidgets.common.implements`.
        """
        return None


# The registered tweaks, by their module and qualified name, in the order they were first registered. Registering a
# tweak with the same name again (e.g. running its notebook cell again) replaces it.
_REGISTERED_TWEAKS: Dict[str, Type[Tweak]] = {}

_Tweak = TypeVar("_Tweak", bound=Type[Tweak])


@overload
def tweak(target: _Tweak) -> _Tweak: ...


@overload
def tweak(target: Callable[[Any, "SourceWidgets"], None]) -> Type[Tweak]: ...


def tweak(target: Type[Tweak] | Callable[[Any, "SourceWidgets"], None]) -> Type[Tweak]:
    """
    Register a tweak, so the editor offers it for the graphs it applies to. On a tweak class, return the class. On a
    function, return a new tweak class without arguments, with the function's name and documentation, whose ``apply``
    calls the function with the graph and the data source. It applies to the graph type the function's first parameter
    is annotated with.
    """
    if isinstance(target, type):
        tweak_class = target
    else:
        tweak_class = _function_tweak(target)
    _REGISTERED_TWEAKS[f"{tweak_class.__module__}.{tweak_class.__qualname__}"] = tweak_class
    return tweak_class


def _function_tweak(function: Callable[[Any, "SourceWidgets"], None]) -> Type[Tweak]:
    # A tweak class without arguments, which applies the function to the graph type its first parameter is annotated
    # with.
    graph_name = next(iter(inspect.signature(function).parameters))
    graph_type = get_type_hints(function).get(graph_name)
    if not isinstance(graph_type, type) or not issubclass(graph_type, Graph):
        raise TypeError(
            f"the first parameter: {graph_name} of the tweak function: {function.__qualname__} "
            "must be annotated with a graph type"
        )
    tweak_class = cast(
        Type[Tweak],
        type(
            function.__name__,
            (Tweak,),
            {"__doc__": function.__doc__, "__module__": function.__module__, "__qualname__": function.__qualname__},
        ),
    )

    @implements(tweak_class.apply, graph_type)
    def apply(_self: Tweak, graph: Graph, source: "SourceWidgets") -> None:
        function(graph, source)

    return tweak_class


def registered_tweaks(graph_type: Type[Graph]) -> List[Type[Tweak]]:
    """
    The registered tweaks which apply to the ``graph_type``, in the order they were registered.
    """
    return [tweak_class for tweak_class in _REGISTERED_TWEAKS.values() if tweak_class.applies_to(graph_type)]


class TweakPicker(ClassPicker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick a tweak of a graph of the ``graph_type``, starting with the ``current`` tweak (if any). The choices are the
    registered tweaks which apply to the graph type, and are offered for the ``graph`` the form last showed (or ``None``
    if it showed none yet); or none. Picking a tweak with arguments shows its editor, which gets the ``source``, the
    ``graph_type``, the ``graph`` and the width the figure is shown at (see
    :py:meth:`~metacellswidgets.editors.ArgumentsEditor.update_graph`, which gives it). While the picked tweak isn't
    offered for the shown graph, the picker isn't ``is_valid``.
    """

    def __init__(
        self,
        source: "SourceWidgets",
        graph_type: Type[Graph],
        graph: Graph | None,
        current: Tweak | None = None,
    ) -> None:
        super().__init__()
        self._source = source
        self._graph_type = graph_type
        self._graph = graph
        self._shown_width: int | None = None
        self._show(self._choices(), current)

    def _choices(self) -> List[Type[Tweak]]:
        # The tweaks of the graph type which are offered for the shown graph.
        return [
            tweak_class for tweak_class in registered_tweaks(self._graph_type) if tweak_class.is_offered(self._graph)
        ]

    def update_graph(self, graph: Any, shown_width: int | None) -> None:
        self._graph = graph
        self._shown_width = shown_width
        choices = self._choices()
        is_kept_offered = self._kept is None or type(self._kept) in choices
        if is_kept_offered != self.is_valid or (
            self._dropdown.value is not None and self._dropdown.value not in choices
        ):
            self._show_kept(choices)
            return
        if choices != list(self._shown_choices):
            self._set_options(choices, self._dropdown.value)
        if self._editor is not None:
            self._editor.update_graph(graph, shown_width)

    def _editor_of(self, choice: Type[Arguments], current: Arguments | None) -> ArgumentsEditor | None:
        assert issubclass(choice, Tweak)
        assert current is None or isinstance(current, Tweak)
        return choice.editor(self._source, self._graph_type, self._graph, self._shown_width, current)


# Plotly's own default size of a figure, which a new ``Size`` starts from when there is no shown graph.
_DEFAULT_WIDTH = 700
_DEFAULT_HEIGHT = 450


# Whether all the arguments of the ``checked`` tweak are left to their defaults, which (for the tweaks which use this)
# means it doesn't change the graph.
def _is_untouched(checked: Tweak) -> bool:
    return all(isinstance(value, DefaultValue) for value in checked.arguments().values())


# The dimensions of a figure.
_SIZE_DIMENSIONS = ("width", "height")


@tweak
class Size(Tweak):
    """
    Set the size of the figure, in pixels. Each dimension gives either the size of the whole figure (``width`` and
    ``height``), the size of its data area (``data_width`` and ``data_height``), or (in a heatmap) the size of each of
    its cells (``cell_width`` and ``cell_height``, which may be fractions of a pixel). The figure's size is then derived
    from the data area's size. The data area includes the gaps between groups of entries or between sub-graphs. It
    excludes the annotations and the dendograms beside it. A heatmap's data area is derived from the cell size each time
    the graph is built, so the cells keep their size when the shown entries change.

    A dimension can't be given more than one way. A dimension given no way (all ``DEFAULT``) is left as the graph has it.
    A dimension given one way clears the other ways, so a later ``Size`` overrides an earlier one. A cell size is left out
    in a graph which isn't a heatmap, and the form of such a graph doesn't accept it in its ``tweaks``.
    """

    def __init__(  # pylint: disable=too-many-positional-arguments
        self,
        width: int | DefaultValue = DEFAULT,
        height: int | DefaultValue = DEFAULT,
        data_width: int | DefaultValue = DEFAULT,
        data_height: int | DefaultValue = DEFAULT,
        cell_width: float | DefaultValue = DEFAULT,
        cell_height: float | DefaultValue = DEFAULT,
    ) -> None:
        for dimension, ways in (
            ("width", (width, data_width, cell_width)),
            ("height", (height, data_height, cell_height)),
        ):
            if sum(not isinstance(way, DefaultValue) for way in ways) > 1:
                raise ValueError(f"at most one of {dimension}, data_{dimension} and cell_{dimension} may be given")
        self.width = width
        self.height = height
        self.data_width = data_width
        self.data_height = data_height
        self.cell_width = cell_width
        self.cell_height = cell_height

    def apply(self, graph: Graph, source: "SourceWidgets") -> None:  # pylint: disable=unused-argument
        figure = graph.configuration.figure
        cell_size_per_dimension: Dict[str, float] = {}
        for dimension in _SIZE_DIMENSIONS:
            size = getattr(self, dimension)
            data_size = getattr(self, f"data_{dimension}")
            cell_size = getattr(self, f"cell_{dimension}")
            if not isinstance(size, DefaultValue):
                setattr(figure.size, dimension, size)
                setattr(figure.data_size, dimension, None)
            elif not isinstance(data_size, DefaultValue):
                setattr(figure.data_size, dimension, data_size)
                setattr(figure.size, dimension, None)
            elif not isinstance(cell_size, DefaultValue) and isinstance(graph, HeatmapGraph):
                cell_size_per_dimension[dimension] = cell_size
        if cell_size_per_dimension:
            assert isinstance(graph, HeatmapGraph)
            cells_data_size = graph.data_size(cell_size=MaybeFloatSize(**cell_size_per_dimension))
            for dimension in cell_size_per_dimension:
                setattr(figure.data_size, dimension, getattr(cells_data_size, dimension))
                setattr(figure.size, dimension, None)

    def is_same_change(self, other: Tweak | None, graph: Graph) -> bool:
        if other is None:
            other = Size()
        if not isinstance(other, Size):
            return False
        return all(
            self._figure_length(dimension, graph) == other._figure_length(dimension, graph)
            for dimension in _SIZE_DIMENSIONS
        )

    def _figure_length(self, dimension: str, graph: Graph) -> int | None:
        # The length of the ``dimension`` of the figure which this gives the ``graph`` (which the form last showed), or
        # ``None`` if it leaves the dimension as the graph has it. A size of the data area (given, or derived from a cell
        # size) adds what the graph spends beside its data area, which doesn't depend on the figure's size.
        size = getattr(self, dimension)
        if not isinstance(size, DefaultValue):
            return size
        data_size = getattr(self, f"data_{dimension}")
        cell_size = getattr(self, f"cell_{dimension}")
        if isinstance(data_size, DefaultValue):
            if isinstance(cell_size, DefaultValue) or not isinstance(graph, HeatmapGraph):
                return None
            data_size = getattr(graph.data_size(cell_size=MaybeFloatSize(**{dimension: cell_size})), dimension)
        sizes = graph.sizes
        return data_size + getattr(sizes.figure, dimension) - getattr(sizes.data, dimension)

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],
        graph: Graph | None,
        shown_width: int | None,
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, Size)
        return _SizeEditor(graph_type, graph, shown_width, current)


class _OptionalNumber:
    # The checkbox and the field of a number which may be left to its default (such as an angle of ``TicksAngles``). The
    # number is given while the checkbox is checked, and the field is then the number, between the ``minimum`` and the
    # ``maximum`` (if any). While it isn't, the field is a disabled text marked as the default, which says "auto", and
    # the hidden number follows the ``start``, from which it starts when the checkbox is checked.

    def __init__(
        self,
        description: str,
        value: int | DefaultValue,
        start: int,
        *,
        minimum: int | None = None,
        maximum: int | None = None,
    ) -> None:
        is_given = isinstance(value, int)
        self.checkbox = Checkbox(value=is_given, indent=False, layout=Layout(width="auto"))
        self.label = Label(description)
        number_value = value if is_given else start
        assert (minimum is None) == (maximum is None)
        if minimum is None:
            self.number = IntText(value=number_value, layout=Layout(width="6em"))
        else:
            self.number = BoundedIntText(
                value=number_value,
                min=minimum,
                max=maximum,
                layout=Layout(width="6em"),
            )
        _mark_default(self.number, False)
        self._auto = Text(placeholder="auto", disabled=True, layout=Layout(width="6em"))
        _mark_default(self._auto, True)
        self.field = HBox()
        self._show_field()
        self.checkbox.observe(self._on_checkbox_change, names="value")

    def _on_checkbox_change(self, _change: Dict) -> None:
        self._show_field()

    def _show_field(self) -> None:
        # Show the number while the dimension is given, and the "auto" text otherwise.
        self.field.children = [self.number if self.checkbox.value else self._auto]

    def set_start(self, start: int) -> None:  # pylint: disable=missing-function-docstring
        # Follow the ``start`` in the number, unless the dimension is given.
        if not self.checkbox.value:
            self.number.value = start

    @property
    def value(self) -> int | DefaultValue:  # pylint: disable=missing-function-docstring
        # The dimension, or ``DEFAULT`` if it isn't given.
        return int(self.number.value) if self.checkbox.value else DEFAULT


# The ways a dimension of a ``Size`` may be given: not at all, as the size of the whole figure, or as the size of its
# data area.
_SIZE_MODES = (("auto", "auto"), ("figure", "figure"), ("data", "data"))

# The ways a dimension of the ``Size`` of a heatmap may be given: also as the size of each of its cells.
_HEATMAP_SIZE_MODES = _SIZE_MODES + (("cell", "cell"),)


# The ways the dimension of a ``Size`` may be given, while it is given the ``mode`` way and the editor shows the
# ``graph``: a cell size is offered for a heatmap, and kept while it is given.
def _size_modes(graph: Graph | None, mode: str | DefaultValue) -> Tuple[Tuple[str, str], ...]:
    return _HEATMAP_SIZE_MODES if isinstance(graph, HeatmapGraph) or mode == "cell" else _SIZE_MODES


# The numbers from which the ``dimension`` (``"width"`` or ``"height"``) of a ``Size`` starts, by the way it is given:
# the sizes of the figure, of the data area, and (in a heatmap) of each cell of the shown ``graph``, as it is shown. A
# figure shown at a ``shown_width`` other than its graph's width has its data area wider by the difference, since the
# margins, the annotations and the gaps keep their pixel sizes. Without a graph, the figure and the data area are
# Plotly's default size, and there is no cell size.
def _size_starts(graph: Graph | None, dimension: str, shown_width: int | None) -> Dict[str, float]:
    if graph is None:
        default_size = _DEFAULT_WIDTH if dimension == "width" else _DEFAULT_HEIGHT
        return {"figure": default_size, "data": default_size}
    sizes = graph.sizes
    figure_width = sizes.figure.width if shown_width is None else shown_width
    data_width = sizes.data.width + figure_width - sizes.figure.width
    starts: Dict[str, float]
    if dimension == "width":
        starts = {"figure": figure_width, "data": data_width}
    else:
        starts = {"figure": sizes.figure.height, "data": sizes.data.height}
    if isinstance(graph, HeatmapGraph):
        cell_size = graph.cell_size(data_size=PixelSize(data_width, sizes.data.height))
        starts["cell"] = getattr(cell_size, dimension)
    return starts


class _SizeDimension:  # pylint: disable=too-many-instance-attributes
    # The label, the dropdown and the field of the ``dimension`` (``"width"`` or ``"height"``) of a ``Size``. The label's
    # hover gives the shown graph's data and figure sizes in the dimension. The dropdown picks the way the dimension is
    # given ("auto", "figure", "data", or "cell" in a heatmap). While it is given, the field is the number, which is a
    # fraction for a cell. Otherwise, the field is a disabled text marked as the default, which says "auto". Picking a
    # way sets the number to the way's start, so the shown size doesn't change. A cell size is disabled in a graph of the
    # ``graph_type`` which isn't a heatmap, which leaves it out.

    def __init__(  # pylint: disable=too-many-positional-arguments
        self,
        dimension: str,
        size: int | DefaultValue,
        data_size: int | DefaultValue,
        cell_size: float | DefaultValue,
        graph_type: Type[Graph],
        graph: Graph | None,
        shown_width: int | None,
    ) -> None:
        self._dimension = dimension
        self._starts = _size_starts(graph, dimension, shown_width)
        self._is_cell_left_out = not issubclass(graph_type, HeatmapGraph)
        mode: str | DefaultValue = DEFAULT
        number = self._starts["figure"]
        cell_number = self._starts.get("cell", 0.0)
        if not isinstance(size, DefaultValue):
            mode, number = "figure", size
        elif not isinstance(data_size, DefaultValue):
            mode, number = "data", data_size
        elif not isinstance(cell_size, DefaultValue):
            mode, cell_number = "cell", cell_size
        self.label = HTML()
        self._show_label(graph)
        self.mode = ChoicePicker(_size_modes(graph, mode), mode, "auto")
        self.number = IntText(value=number, layout=Layout(width="6em"))
        _mark_default(self.number, False)
        self.cell_number = FloatText(value=cell_number, layout=Layout(width="6em"))
        _mark_default(self.cell_number, False)
        self._auto = Text(placeholder="auto", disabled=True, layout=Layout(width="6em"))
        _mark_default(self._auto, True)
        self.field = HBox()
        self._show_field()
        self.mode.observe(self._on_mode_change, names="value")

    def _on_mode_change(self, _change: Dict) -> None:
        mode = self.mode.value
        if mode == "cell":
            if "cell" in self._starts:
                self.cell_number.value = self._starts["cell"]
        elif not isinstance(mode, DefaultValue):
            self.number.value = self._starts[mode]
        self._show_field()

    def _show_field(self) -> None:
        # Show the number (or the cell's number) while the dimension is given, and the "auto" text otherwise.
        mode = self.mode.value
        if isinstance(mode, DefaultValue):
            field = self._auto
        elif mode == "cell":
            field = self.cell_number
        else:
            field = self.number
        self.field.children = [field]
        self.cell_number.disabled = self._is_cell_left_out

    def _show_label(self, graph: Graph | None) -> None:
        # The dimension's name. Its hover gives the data and figure sizes of the shown ``graph`` (if any), as shown, each
        # with its minimum, and (in a heatmap) the size of a cell, with the minimum which gives the minimal data area.
        # The data area's minimum is the figure's less what the graph spends beside its data area, which doesn't depend
        # on the figure's size.
        name = self._dimension.capitalize()
        if graph is None:
            self.label.value = f"<span>{name}</span>"
        else:
            sizes = graph.sizes
            minimal_data_size = PixelSize(
                sizes.minimal.width - sizes.figure.width + sizes.data.width,
                sizes.minimal.height - sizes.figure.height + sizes.data.height,
            )
            lines = [
                f"data: {int(self._starts['data'])} minimum: {getattr(minimal_data_size, self._dimension)}",
                f"figure: {int(self._starts['figure'])} minimum: {getattr(sizes.minimal, self._dimension)}",
            ]
            if isinstance(graph, HeatmapGraph):
                minimal_cell_size = getattr(graph.cell_size(data_size=minimal_data_size), self._dimension)
                lines.append(f"cell: {self._starts['cell']:.3g} minimum: {minimal_cell_size:.3g}")
            hover = "&#10;".join(lines)
            self.label.value = f'<span title="{hover}">{name}</span>'  # NOT F-STRING

    def update_graph(  # pylint: disable=missing-function-docstring
        self,
        graph: Graph | None,
        shown_width: int | None,
    ) -> None:
        # Follow the newly shown ``graph`` and the width it is shown at: the numbers from which the ways start, the ways
        # offered, and the label's hover.
        self._starts = _size_starts(graph, self._dimension, shown_width)
        self.mode.set_choices(_size_modes(graph, self.mode.value), self.mode.value)
        self._show_field()
        self._show_label(graph)

    def given_size(self, mode: str) -> int | DefaultValue:  # pylint: disable=missing-function-docstring
        # The number if the dimension is given the ``mode`` way (``"figure"`` or ``"data"``), and ``DEFAULT`` otherwise.
        return int(self.number.value) if self.mode.value == mode else DEFAULT

    def given_cell_size(self) -> float | DefaultValue:  # pylint: disable=missing-function-docstring
        # The cell's number if the dimension is given as the size of a cell, and ``DEFAULT`` otherwise.
        return float(self.cell_number.value) if self.mode.value == "cell" else DEFAULT


class _SizeEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a ``Size``: for each of the width and the height, the way it is given and the number. A new ``Size``
    # leaves both "auto", as the graph is, until a dimension is given.

    def __init__(
        self,
        graph_type: Type[Graph],
        graph: Graph | None,
        shown_width: int | None,
        current: Size | None,
    ) -> None:
        super().__init__()
        if current is None:
            current = Size()
        self._width = _SizeDimension(
            "width", current.width, current.data_width, current.cell_width, graph_type, graph, shown_width
        )
        self._height = _SizeDimension(
            "height", current.height, current.data_height, current.cell_height, graph_type, graph, shown_width
        )
        self.children = [
            self._width.label,
            self._width.mode,
            self._width.field,
            self._height.label,
            self._height.mode,
            self._height.field,
        ]
        self._update_value()
        for dimension in (self._width, self._height):
            dimension.mode.observe(self._on_change, names="value")
            dimension.number.observe(self._on_change, names="value")
            dimension.cell_number.observe(self._on_change, names="value")

    def update_graph(self, graph: Any, shown_width: int | None) -> None:
        self._width.update_graph(graph, shown_width)
        self._height.update_graph(graph, shown_width)

    def _on_change(self, _change: Dict) -> None:
        self._update_value()

    def _update_value(self) -> None:
        self.value = Size(
            width=self._width.given_size("figure"),
            height=self._height.given_size("figure"),
            data_width=self._width.given_size("data"),
            data_height=self._height.given_size("data"),
            cell_width=self._width.given_cell_size(),
            cell_height=self._height.given_cell_size(),
        )


@tweak
class Margins(Tweak):
    """
    Set the margins of the figure, in pixels. Each is the space beyond what lies on its side of the plot's area (the tick
    labels, the titles and the side panel). A margin which is ``DEFAULT`` is left as the graph has it.
    """

    def __init__(
        self,
        left: int | DefaultValue = DEFAULT,
        bottom: int | DefaultValue = DEFAULT,
        right: int | DefaultValue = DEFAULT,
        top: int | DefaultValue = DEFAULT,
    ) -> None:
        self.left = left
        self.bottom = bottom
        self.right = right
        self.top = top

    def apply(self, graph: Graph, source: "SourceWidgets") -> None:  # pylint: disable=unused-argument
        margins = graph.configuration.figure.margins
        for side in _MARGINS_SIDES:
            value = getattr(self, side)
            if not isinstance(value, DefaultValue):
                setattr(margins, side, value)

    def is_same_change(self, other: Tweak | None, graph: Graph) -> bool:
        return _is_untouched(self) if other is None else self == other

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,  # pylint: disable=unused-argument
        shown_width: int | None,  # pylint: disable=unused-argument
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, Margins)
        default_margins = MarginsConfiguration()
        return _NumbersEditor(
            Margins,
            Margins() if current is None else current,
            {side: getattr(default_margins, side) for side in _MARGINS_SIDES},
        )


# The sides of the margins, in the order of their fields.
_MARGINS_SIDES = ("left", "bottom", "right", "top")


class _NumbersEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a tweak whose arguments are integers (such as a ``Margins``): a number for each argument, in the order
    # of the ``default_per_name``, which shows the default while the argument is ``DEFAULT``. A number which is the
    # default is ``DEFAULT``. The tooltips give the default.

    def __init__(self, tweak_class: Type[Tweak], current: Tweak, default_per_name: Dict[str, int]) -> None:
        super().__init__()
        self._tweak_class = tweak_class
        self._default_per_name = default_per_name
        self._number_per_name: Dict[str, IntText] = {}
        self._label_per_name: Dict[str, HTML] = {}
        children: List[Widget] = []
        for name, default in default_per_name.items():
            value = getattr(current, name)
            number = IntText(value=default if isinstance(value, DefaultValue) else value, layout=Layout(width="6em"))
            number.observe(self._on_change, names="value")
            self._number_per_name[name] = number
            # The frontend shows no tooltip of a ``Label`` or of an ``IntText``, only an HTML ``title``, so the label
            # has it.
            label_text = name.replace("_", " ").capitalize()
            label = HTML(f'<span title="default: {default}">{label_text}</span>')  # NOT F-STRING
            self._label_per_name[name] = label
            children.append(label)
            children.append(number)
        self.children = children
        self._update_value()

    def _show_number(self, name: str, is_shown: bool) -> None:
        # Show or hide the number of the ``name`` argument, with its label. A hidden number keeps its value.
        display = None if is_shown else "none"
        self._label_per_name[name].layout.display = display
        self._number_per_name[name].layout.display = display

    def _on_change(self, _change: Dict) -> None:
        self._update_value()

    def _update_value(self) -> None:
        values: Dict[str, int | DefaultValue] = {}
        for name, number in self._number_per_name.items():
            number_value = int(number.value)
            is_default = number_value == self._default_per_name[name]
            _mark_default(number, is_default)
            values[name] = DEFAULT if is_default else number_value
        self.value = self._tweak_class(**values)


@tweak
class TicksAngles(Tweak):
    """
    Rotate the tick labels of the ``horizontal`` and the ``vertical`` axes of the graph, in degrees relative to the axis,
    between -90 and 90: 0 keeps the labels parallel to the axis, and ±90 stands them perpendicular to it, positive being
    clockwise. The titles of the annotations beside the tick labels are rotated with them. An angle which is ``DEFAULT``
    is left as the graph has it.
    """

    def __init__(self, horizontal: int | DefaultValue = DEFAULT, vertical: int | DefaultValue = DEFAULT) -> None:
        self.horizontal = horizontal
        self.vertical = vertical

    def is_same_change(self, other: Tweak | None, graph: Graph) -> bool:
        return _is_untouched(self) if other is None else self == other

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,
        shown_width: int | None,  # pylint: disable=unused-argument
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, TicksAngles)
        return _TicksAnglesEditor(graph, current)


@implements(TicksAngles.apply, PointsGraph)
def _points_ticks_angles(
    self: TicksAngles,
    graph: PointsGraph,
    source: "SourceWidgets",  # pylint: disable=unused-argument
) -> None:
    _set_ticks_angle(graph.configuration.x_axis, self.horizontal)
    _set_ticks_angle(graph.configuration.y_axis, self.vertical)


@implements(TicksAngles.apply, HeatmapGraph)
def _heatmap_ticks_angles(
    self: TicksAngles,
    graph: HeatmapGraph,
    source: "SourceWidgets",  # pylint: disable=unused-argument
) -> None:
    _set_ticks_angle(graph.configuration.columns, self.horizontal)
    _set_ticks_angle(graph.configuration.rows, self.vertical)


def _set_ticks_angle(configuration: Any, angle: int | DefaultValue) -> None:
    # Set the ``ticks_angle`` of the ``configuration`` of an axis or of a heatmap side, unless the angle is ``DEFAULT``.
    if not isinstance(angle, DefaultValue):
        configuration.ticks_angle = angle


# The angles which show the tick labels horizontally, as an unset angle does: parallel to a horizontal axis, and
# perpendicular to a vertical one.
_HORIZONTAL_LABELS_ANGLES = (0, 90)


def _start_ticks_angles(graph: Graph | None) -> Tuple[int, int]:
    # The angles of the horizontal and vertical axes of the ``graph``, from which a ``TicksAngles`` starts. An angle the
    # graph doesn't set is the one which looks the same.
    if isinstance(graph, PointsGraph):
        angles = (graph.configuration.x_axis.ticks_angle, graph.configuration.y_axis.ticks_angle)
    elif isinstance(graph, HeatmapGraph):
        angles = (graph.configuration.columns.ticks_angle, graph.configuration.rows.ticks_angle)
    else:
        angles = (None, None)
    horizontal, vertical = (
        default if angle is None else int(angle) for angle, default in zip(angles, _HORIZONTAL_LABELS_ANGLES)
    )
    return horizontal, vertical


class _TicksAnglesEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a ``TicksAngles``: a checkbox and a number for each of the horizontal and the vertical axes. An
    # angle which isn't given follows the shown graph.

    def __init__(self, graph: Graph | None, current: TicksAngles | None) -> None:
        super().__init__()
        start_horizontal, start_vertical = _start_ticks_angles(graph)
        self._horizontal = _OptionalNumber(
            "Horizontal",
            DEFAULT if current is None else current.horizontal,
            start_horizontal,
            minimum=-90,
            maximum=90,
        )
        self._vertical = _OptionalNumber(
            "Vertical",
            DEFAULT if current is None else current.vertical,
            start_vertical,
            minimum=-90,
            maximum=90,
        )
        self.children = [
            self._horizontal.checkbox,
            self._horizontal.label,
            self._horizontal.field,
            self._vertical.checkbox,
            self._vertical.label,
            self._vertical.field,
        ]
        self._update_value()
        for angle in (self._horizontal, self._vertical):
            angle.checkbox.observe(self._on_change, names="value")
            angle.number.observe(self._on_change, names="value")

    def update_graph(self, graph: Any, shown_width: int | None) -> None:
        start_horizontal, start_vertical = _start_ticks_angles(graph)
        self._horizontal.set_start(start_horizontal)
        self._vertical.set_start(start_vertical)

    def _on_change(self, _change: Dict) -> None:
        self._update_value()

    def _update_value(self) -> None:
        self.value = TicksAngles(horizontal=self._horizontal.value, vertical=self._vertical.value)


@tweak
class GroupsGaps(Tweak):
    """
    Set the gaps between the groups of the columns of a heatmap, and between their subgroups, in pixels (0 is no gap).
    A value which is ``DEFAULT`` is left as the graph has it. The ``subgroups`` gap applies only while the columns have
    subgroups. The editor offers this only while the columns are grouped, and shows the ``subgroups`` gap only while
    they are subgrouped.
    """

    def __init__(self, groups: int | DefaultValue = DEFAULT, subgroups: int | DefaultValue = DEFAULT) -> None:
        self.groups = groups
        self.subgroups = subgroups

    def is_same_change(self, other: Tweak | None, graph: Graph) -> bool:
        return _is_untouched(self) if other is None else self == other

    @classmethod
    def is_offered(cls, graph: Graph | None) -> bool:
        return not isinstance(graph, HeatmapGraph) or graph.data.columns.arrangement.groups.vector is not None

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,
        shown_width: int | None,  # pylint: disable=unused-argument
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, GroupsGaps)
        return _GroupsGapsEditor(graph, GroupsGaps() if current is None else current)


class _GroupsGapsEditor(_NumbersEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a ``GroupsGaps``: a number for each gap, which shows the default of a heatmap side. It shows the
    # subgroups gap only while the shown graph's columns have subgroups.

    def __init__(self, graph: Graph | None, current: GroupsGaps) -> None:
        default_side = HeatmapSideConfiguration()
        super().__init__(
            GroupsGaps,
            current,
            {"groups": default_side.groups_gap, "subgroups": default_side.subgroups_gap},
        )
        self.update_graph(graph, None)

    def update_graph(self, graph: Any, shown_width: int | None) -> None:
        self._show_number(
            "subgroups",
            not isinstance(graph, HeatmapGraph) or graph.data.columns.arrangement.subgroups.vector is not None,
        )


@implements(GroupsGaps.apply, HeatmapGraph)
def _heatmap_groups_gaps(
    self: GroupsGaps,
    graph: HeatmapGraph,
    source: "SourceWidgets",  # pylint: disable=unused-argument
) -> None:
    columns = graph.configuration.columns
    if not isinstance(self.groups, DefaultValue):
        columns.groups_gap = self.groups
    # A subgroups gap without subgroups is an error, so it waits until the columns have them.
    if not isinstance(self.subgroups, DefaultValue) and graph.data.columns.arrangement.subgroups.vector is not None:
        columns.subgroups_gap = self.subgroups


@tweak
class Dendograms(Tweak):
    """
    Show the dendograms of the rows and of the columns of a heatmap, as wide (for the rows) or as tall (for the columns)
    as the ``rows_size`` and the ``columns_size``, in pixels (0 is no dendogram). A size which is ``DEFAULT`` is left as
    the graph has it.
    """

    def __init__(self, rows_size: int | DefaultValue = DEFAULT, columns_size: int | DefaultValue = DEFAULT) -> None:
        self.rows_size = rows_size
        self.columns_size = columns_size

    def is_same_change(self, other: Tweak | None, graph: Graph) -> bool:
        return _is_untouched(self) if other is None else self == other

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,  # pylint: disable=unused-argument
        shown_width: int | None,  # pylint: disable=unused-argument
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, Dendograms)
        default_side = HeatmapSideConfiguration()
        return _NumbersEditor(
            Dendograms,
            Dendograms() if current is None else current,
            {"rows_size": default_side.dendogram_size, "columns_size": default_side.dendogram_size},
        )


@implements(Dendograms.apply, HeatmapGraph)
def _heatmap_dendograms(
    self: Dendograms,
    graph: HeatmapGraph,
    source: "SourceWidgets",  # pylint: disable=unused-argument
) -> None:
    if not isinstance(self.rows_size, DefaultValue):
        graph.configuration.rows.dendogram_size = self.rows_size
    if not isinstance(self.columns_size, DefaultValue):
        graph.configuration.columns.dendogram_size = self.columns_size


@tweak
class Title(Tweak):
    """
    Set the title of the figure to the ``text``, or remove the title if it is ``None``.
    """

    def __init__(self, text: str | None) -> None:
        self.text = text

    def apply(self, graph: Graph, source: "SourceWidgets") -> None:  # pylint: disable=unused-argument
        graph.data.figure_title = self.text

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,
        shown_width: int | None,  # pylint: disable=unused-argument
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, Title)
        if current is not None:
            return _TitleEditor(current.text)
        return _TitleEditor(None if graph is None else graph.data.figure_title)


class _TitleEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a ``Title``: a text box, which starts with the ``text``. An empty box removes the title, and its
    # placeholder says so. The text is required, so it has no default.

    def __init__(self, text: str | None) -> None:
        super().__init__()
        self._text = Text(value="" if text is None else text, placeholder="(No title)", layout=Layout(width="20em"))
        _mark_default(self._text, False)
        self.children = [self._text]
        self.value = Title(text=text or None)
        self._text.observe(self._on_text_change, names="value")

    def _on_text_change(self, change: Dict) -> None:
        self.value = Title(text=change["new"] or None)


@tweak
class Legends(Tweak):
    """
    Show the legends of the graph as they are (if ``is_shown``, the default), or hide them all.
    """

    def __init__(self, is_shown: bool | DefaultValue = DEFAULT) -> None:
        self.is_shown = is_shown

    def apply(self, graph: Graph, source: "SourceWidgets") -> None:  # pylint: disable=unused-argument
        if self.is_shown is False:
            visit_graph_parts(_hide_legend, graph)

    def is_same_change(self, other: Tweak | None, graph: Graph) -> bool:
        return _is_untouched(self) if other is None else self == other

    @classmethod
    def editor(
        cls,
        source: "SourceWidgets",  # pylint: disable=unused-argument
        graph_type: Type[Graph],  # pylint: disable=unused-argument
        graph: Graph | None,  # pylint: disable=unused-argument
        shown_width: int | None,  # pylint: disable=unused-argument
        current: Tweak | None,
    ) -> ArgumentsEditor:
        assert current is None or isinstance(current, Legends)
        return _LegendsEditor(DEFAULT if current is None else current.is_shown)


def _hide_legend(part: Any) -> None:
    # Hide the legend of a part of a graph, if it has one. This also clears the legend's width, height, column and order,
    # which are only valid for a shown legend. A part has a legend if its class declares one; asking the part itself
    # would make Julia raise and format an error for each part without one.
    if "legend" in getattr(type(part), "__annotations__", {}):
        part.legend = LegendConfiguration()


class _LegendsEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a ``Legends``: a choice of showing the legends (the default) or hiding them.

    def __init__(self, is_shown: bool | DefaultValue) -> None:
        super().__init__()
        self._is_shown = ChoicePicker((("Show legends", True), ("Hide legends", False)), is_shown, True)
        self.children = [self._is_shown]
        self.value = Legends(is_shown=is_shown)
        self._is_shown.observe(self._on_is_shown_change, names="value")

    def _on_is_shown_change(self, change: Dict) -> None:
        self.value = Legends(is_shown=change["new"])
