"""
Test the tweaks.
"""

from typing import Any
from typing import List
from typing import Type

import numpy as np
import pytest
import somegraphspy as sg
from ipywidgets import IntText  # type: ignore
from ipywidgets import Widget  # type: ignore

import metacellswidgets as mw
from metacellswidgets.tweaks import _SizeEditor

from .test_daf_widgets import _full_daf


@mw.tweak
class _Width(mw.Tweak):
    """
    Set the width of every graph.
    """

    def __init__(self, width: int = 800) -> None:
        self.width = width

    def apply(self, graph: sg.Graph, source: mw.SourceWidgets) -> None:
        graph.configuration.figure.size.width = self.width

    @classmethod
    def editor(
        cls,
        source: mw.SourceWidgets,
        graph_type: Type[sg.Graph],
        graph: sg.Graph | None,
        shown_width: int | None,
        current: mw.Tweak | None,
    ) -> Widget | None:
        return Widget()


@mw.tweak
class _Heatmaps(mw.Tweak):
    """
    Change only heatmaps.
    """


@mw.implements(_Heatmaps.apply, sg.HeatmapGraph)
def _heatmaps(_self: _Heatmaps, _graph: sg.HeatmapGraph, _source: mw.SourceWidgets) -> None:
    pass


class _Unregistered(mw.Tweak):
    """
    Not registered, so never offered.
    """

    def apply(self, graph: sg.Graph, source: mw.SourceWidgets) -> None:
        pass


def _points_graph() -> sg.PointsGraph:
    # A points graph of a small data set.
    graph = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B").graph()
    assert isinstance(graph, sg.PointsGraph)
    return graph


def _heatmap_graph() -> sg.HeatmapGraph:
    # A heatmap of 3 rows and 4 columns, without gaps.
    return sg.heatmap_graph(entries=sg.MatrixValuesData(matrix=np.zeros((3, 4))))


def test_tweak_in_class() -> None:
    """
    A tweak which defines ``apply`` in its class applies to every graph.
    """
    graph = _points_graph()
    _Width(width=640).apply(graph, mw.DafWidgets(_full_daf()))
    assert graph.configuration.figure.size.width == 640
    assert _Width.applies_to(sg.PointsGraph)
    assert _Width.applies_to(sg.HeatmapGraph)


def test_tweak_per_graph_type() -> None:
    """
    A tweak which implements ``apply`` per graph type applies only to these types, and fails on any other.
    """
    assert _Heatmaps.applies_to(sg.HeatmapGraph)
    assert not _Heatmaps.applies_to(sg.PointsGraph)
    with pytest.raises(TypeError, match="_Heatmaps.apply is not implemented for: PointsGraph"):
        _Heatmaps().apply(_points_graph(), mw.DafWidgets(_full_daf()))


def test_tweak_base() -> None:
    """
    The base tweak applies to no graph, and has no editor.
    """
    assert not mw.Tweak.applies_to(sg.PointsGraph)
    assert mw.Tweak.editor(mw.DafWidgets(_full_daf()), sg.PointsGraph, _points_graph(), None, None) is None
    assert _Heatmaps.editor(mw.DafWidgets(_full_daf()), sg.PointsGraph, _points_graph(), None, None) is None
    assert isinstance(_Width.editor(mw.DafWidgets(_full_daf()), sg.PointsGraph, _points_graph(), None, None), Widget)


def test_tweak_derives_directly() -> None:
    """
    A tweak class must derive directly from ``Tweak``.
    """
    with pytest.raises(TypeError, match="must derive directly from: Tweak"):

        class _Wider(_Width):
            pass


def test_tweak_code() -> None:
    """
    A tweak is written into the code of a cell by its arguments, and compares by them.
    """
    assert _Width(width=640).code("mw.Width") == "mw.Width(width=640)"
    assert _Heatmaps().code("mw.Heatmaps") == "mw.Heatmaps()"
    assert _Width(width=640) == _Width(width=640)
    assert _Width(width=640) != _Width()


def test_function_tweak() -> None:
    """
    A function becomes a tweak without arguments, which applies to the graph type of its first parameter.
    """
    calls: List[Any] = []

    @mw.tweak
    def points_only(graph: sg.PointsGraph, source: mw.SourceWidgets) -> None:
        """
        Only points.
        """
        calls.append((graph, source))

    assert isinstance(points_only, type) and issubclass(points_only, mw.Tweak)
    assert points_only.__name__ == "points_only"
    assert points_only.__doc__ is not None and "Only points." in points_only.__doc__
    assert points_only().code("points_only") == "points_only()"  # pylint: disable=no-value-for-parameter
    assert points_only.applies_to(sg.PointsGraph)
    assert not points_only.applies_to(sg.HeatmapGraph)

    graph = _points_graph()
    source = mw.DafWidgets(_full_daf())
    points_only().apply(graph, source)  # pylint: disable=no-value-for-parameter
    assert calls == [(graph, source)]


def test_function_tweak_needs_a_graph_type() -> None:
    """
    A function must annotate its first parameter with a graph type.
    """

    def untyped(_graph, _source):  # type: ignore
        pass

    with pytest.raises(TypeError, match="must be annotated with a graph type"):
        mw.tweak(untyped)


def test_registered_tweaks() -> None:
    """
    The registered tweaks are offered for the graphs they apply to, in the order they were registered. Registering a
    tweak with the same name again replaces it.
    """
    assert _Width in mw.registered_tweaks(sg.PointsGraph)
    assert _Heatmaps not in mw.registered_tweaks(sg.PointsGraph)
    assert mw.registered_tweaks(sg.HeatmapGraph).index(_Width) < mw.registered_tweaks(sg.HeatmapGraph).index(_Heatmaps)
    assert _Unregistered not in mw.registered_tweaks(sg.PointsGraph)

    first = _registered_again()
    second = _registered_again()
    assert first is not second
    tweaks = mw.registered_tweaks(sg.PointsGraph)
    assert second in tweaks
    assert first not in tweaks


def _registered_again() -> type:
    # A new tweak class with the same name each time, as when a notebook cell runs again.
    @mw.tweak
    def again(_graph: sg.Graph, _source: mw.SourceWidgets) -> None:
        pass

    return again


def test_built_in_tweaks() -> None:
    """
    The built-in tweaks are offered first, for every graph.
    """
    assert mw.registered_tweaks(sg.PointsGraph)[:5] == [mw.Size, mw.Margins, mw.TicksAngles, mw.Title, mw.Legends]


def test_size() -> None:
    """
    A size sets the dimensions it gives, and leaves the others as the graph has them. Giving a dimension one way clears
    the other way. A dimension can't be given both ways.
    """
    graph = _points_graph()
    source = mw.DafWidgets(_full_daf())
    figure = graph.configuration.figure
    mw.Size(width=640).apply(graph, source)
    assert (figure.size.width, figure.size.height) == (640, None)
    mw.Size(height=480).apply(graph, source)
    assert (figure.size.width, figure.size.height) == (640, 480)
    mw.Size(data_width=500).apply(graph, source)
    assert (figure.size.width, figure.data_size.width) == (None, 500)
    assert graph.sizes.data.width == 500
    mw.Size(width=600).apply(graph, source)
    assert (figure.size.width, figure.data_size.width) == (600, None)
    assert mw.Size(data_height=300).code("mw.Size") == "mw.Size(data_height=300)"
    with pytest.raises(ValueError, match="at most one of height, data_height and cell_height may be given"):
        mw.Size(height=480, data_height=300)


def test_size_of_cells() -> None:
    """
    A cell size gives a heatmap's data area the size of its shown cells. It is left out in a graph which isn't a
    heatmap, and a form of such a graph doesn't accept it.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = _heatmap_graph()
    figure = heatmap.configuration.figure
    mw.Size(width=640, cell_height=40.5).apply(heatmap, source)
    assert (figure.size.width, figure.size.height, figure.data_size.height) == (640, None, 122)
    mw.Size(cell_width=50.0).apply(heatmap, source)
    assert (figure.size.width, figure.data_size.width) == (None, 200)
    assert heatmap.sizes.data.width == 200
    assert mw.Size(cell_width=2.5).code("mw.Size") == "mw.Size(cell_width=2.5)"

    points = _points_graph()
    mw.Size(cell_width=50.0).apply(points, source)
    assert (points.configuration.figure.size.width, points.configuration.figure.data_size.width) == (None, None)

    with pytest.raises(ValueError, match="at most one of width, data_width and cell_width may be given"):
        mw.Size(width=640, cell_width=2.5)
    with pytest.raises(ValueError, match="gives a cell size to a PointsGraph, which isn't a heatmap"):
        source.gene_gene(x_gene="A", y_gene="B", tweaks=[mw.Size(cell_width=2.5)])


def test_size_editor() -> None:
    """
    A new size leaves both dimensions "auto", as the graph is. A dimension in "auto" shows a disabled "auto" text in
    place of its number, marked as the default. Picking a way shows the number, starting from the shown graph's size of
    that way.
    """
    source = mw.DafWidgets(_full_daf())
    graph = _points_graph()
    sizes = graph.sizes
    editor = mw.Size.editor(source, sg.PointsGraph, graph, None, None)
    assert editor.value == mw.Size()
    width_label, width_mode, width_field, height_label, height_mode, height_field = editor.children
    width_mode._dropdown.index = 1
    height_mode._dropdown.index = 1
    assert editor.value == mw.Size(width=sizes.figure.width, height=sizes.figure.height)
    minimal_data_width = sizes.minimal.width - sizes.figure.width + sizes.data.width
    minimal_data_height = sizes.minimal.height - sizes.figure.height + sizes.data.height
    assert width_label.value == (
        f'<span title="data: {sizes.data.width} minimum: {minimal_data_width}&#10;'  # NOT F-STRING
        f'figure: {sizes.figure.width} minimum: {sizes.minimal.width}">Width</span>'
    )
    assert height_label.value == (
        f'<span title="data: {sizes.data.height} minimum: {minimal_data_height}&#10;'  # NOT F-STRING
        f'figure: {sizes.figure.height} minimum: {sizes.minimal.height}">Height</span>'
    )
    assert mw.Size.editor(source, sg.PointsGraph, None, None, None).children[0].value == "<span>Width</span>"
    assert width_mode._dropdown.options == ("auto (default)", "figure", "data")
    width_number = width_field.children[0]
    assert width_number.layout.border == "1px solid black"
    width_mode._dropdown.index = 0
    (auto,) = width_field.children
    assert auto.disabled and auto.placeholder == "auto" and auto.layout.border == "1px dotted black"
    assert editor.value == mw.Size(height=sizes.figure.height)
    height_field.children[0].value = 300
    assert editor.value == mw.Size(height=300)
    width_mode._dropdown.index = 2
    assert width_field.children == (width_number,)
    assert editor.value == mw.Size(height=300, data_width=sizes.data.width)
    width_mode._dropdown.index = 1
    assert editor.value == mw.Size(width=sizes.figure.width, height=300)
    kept = mw.Size.editor(source, sg.PointsGraph, graph, None, mw.Size(data_height=200))
    assert kept.value == mw.Size(data_height=200)


def test_size_editor_of_cells() -> None:
    """
    In a heatmap, a dimension may also be given as the size of a cell. Its number is a fraction, and starts from the
    shown graph's cell size, so the shown size doesn't change. A cell size in the editor of a graph which isn't a heatmap
    is disabled and keeps its value, whether or not a graph was shown yet.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = _heatmap_graph()
    sizes = heatmap.sizes
    editor = mw.Size.editor(source, sg.HeatmapGraph, heatmap, None, None)
    _width_label, width_mode, width_field, *_height = editor.children
    assert width_mode._dropdown.options == ("auto (default)", "figure", "data", "cell")
    width_mode._dropdown.index = 3
    (cell_number,) = width_field.children
    cell_width = heatmap.cell_size(data_size=sg.PixelSize(sizes.data.width, sizes.data.height)).width
    assert editor.value == mw.Size(cell_width=cell_width)
    assert heatmap.data_size(cell_size=sg.MaybeFloatSize(width=cell_width)).width == sizes.data.width
    cell_number.value = 50.5
    assert editor.value == mw.Size(cell_width=50.5)
    assert not cell_number.disabled

    kept = mw.Size.editor(source, sg.HeatmapGraph, None, None, mw.Size(cell_height=2.5))
    assert kept.value == mw.Size(cell_height=2.5)
    assert not kept._height.cell_number.disabled

    for graph in (None, _points_graph()):
        points = mw.Size.editor(source, sg.PointsGraph, graph, None, mw.Size(cell_width=50.5))
        _width_label, width_mode, width_field, *_height = points.children
        assert width_mode._dropdown.options == ("auto (default)", "figure", "data", "cell")
        (cell_number,) = width_field.children
        assert cell_number.disabled
        assert points.value == mw.Size(cell_width=50.5)
        width_mode._dropdown.index = 1
        points.update_graph(_points_graph(), None)
        assert width_mode._dropdown.options == ("auto (default)", "figure", "data")

    picker = mw.TweakPicker(source, sg.PointsGraph, None, mw.Size(cell_width=50.5))
    assert picker._editor is not None
    assert picker._editor._width.cell_number.disabled


def test_size_editor_of_a_shown_width() -> None:
    """
    A size starts from the figure as it is shown. A figure shown wider than its graph's width has a data area wider by
    the difference, and wider cells. The height is the graph's own.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = _heatmap_graph()
    sizes = heatmap.sizes
    editor = mw.Size.editor(source, sg.HeatmapGraph, heatmap, 900, None)
    width_label, width_mode, width_field, _height_label, height_mode, height_field = editor.children
    data_width = sizes.data.width + 900 - sizes.figure.width
    cell_width = heatmap.cell_size(data_size=sg.PixelSize(data_width, sizes.data.height)).width
    minimal_data_size = sg.PixelSize(
        sizes.minimal.width - sizes.figure.width + sizes.data.width,
        sizes.minimal.height - sizes.figure.height + sizes.data.height,
    )
    minimal_cell_width = heatmap.cell_size(data_size=minimal_data_size).width
    assert minimal_cell_width < cell_width
    assert width_label.value == (
        f'<span title="data: {data_width} minimum: {minimal_data_size.width}&#10;'  # NOT F-STRING
        f"figure: 900 minimum: {sizes.minimal.width}&#10;"
        f'cell: {cell_width:.3g} minimum: {minimal_cell_width:.3g}">Width</span>'
    )
    width_mode._dropdown.index = 1
    assert width_field.children[0].value == 900
    width_mode._dropdown.index = 2
    assert width_field.children[0].value == data_width
    width_mode._dropdown.index = 3
    assert width_field.children[0].value == cell_width
    height_mode._dropdown.index = 1
    assert height_field.children[0].value == sizes.figure.height

    width_mode._dropdown.index = 0
    editor.update_graph(heatmap, 1000)
    width_mode._dropdown.index = 1
    assert width_field.children[0].value == 1000


def test_is_same_change() -> None:
    """
    A tweak is the same change as an equal one. A size is also the same change as a size of the figure, its data area or
    its cells which gives the graph the same figure. An untouched built-in tweak (but a title) changes nothing.
    """
    heatmap = _heatmap_graph()
    sizes = heatmap.sizes
    cell_width = heatmap.cell_size(data_size=sg.PixelSize(sizes.data.width, sizes.data.height)).width
    figure_width = mw.Size(width=sizes.figure.width)
    assert figure_width.is_same_change(mw.Size(data_width=sizes.data.width), heatmap)
    assert figure_width.is_same_change(mw.Size(cell_width=cell_width), heatmap)
    assert not figure_width.is_same_change(mw.Size(width=sizes.figure.width + 1), heatmap)
    assert not figure_width.is_same_change(mw.Size(height=sizes.figure.height), heatmap)
    assert not figure_width.is_same_change(None, heatmap)
    assert not figure_width.is_same_change(mw.Margins(), heatmap)
    assert mw.Size().is_same_change(None, heatmap)
    assert mw.Size(cell_width=2.5).is_same_change(None, _points_graph())

    for untouched in (mw.Size(), mw.Margins(), mw.TicksAngles(), mw.GroupsGaps(), mw.Dendograms(), mw.Legends()):
        assert untouched.is_same_change(None, heatmap)
    assert not mw.Margins(left=20).is_same_change(None, heatmap)
    assert mw.Margins(left=20).is_same_change(mw.Margins(left=20), heatmap)
    assert not mw.Margins(left=20).is_same_change(mw.Margins(left=30), heatmap)
    assert not mw.Legends(is_shown=False).is_same_change(None, heatmap)
    assert not mw.Title(text="Genes").is_same_change(None, heatmap)
    assert mw.Title(text="Genes").is_same_change(mw.Title(text="Genes"), heatmap)
    assert not _Width().is_same_change(None, heatmap)
    assert _Width().is_same_change(_Width(), heatmap)


def test_margins() -> None:
    """
    Margins set the sides they give, and leave the others as the graph has them.
    """
    graph = _points_graph()
    mw.Margins(left=30, top=5).apply(graph, mw.DafWidgets(_full_daf()))
    margins = graph.configuration.figure.margins
    assert (margins.left, margins.bottom, margins.right, margins.top) == (30, 10, 10, 5)
    assert mw.Margins(left=30).code("mw.Margins") == "mw.Margins(left=30)"


def test_margins_editor() -> None:
    """
    A new margins shows the default of each side, marked as the default, and the tooltips give it. A side changed to
    another number is given; changed back to the default, it is the default again.
    """
    source = mw.DafWidgets(_full_daf())
    editor = mw.Margins.editor(source, sg.PointsGraph, _points_graph(), None, None)
    assert editor.value == mw.Margins()
    left_label, left_number, _bottom_label, _bottom_number, _right_label, _right_number, top_label, _top_number = (
        editor.children
    )
    assert left_label.value == '<span title="default: 10">Left</span>'
    assert top_label.value == '<span title="default: 10">Top</span>'
    assert left_number.value == 10 and left_number.layout.border == "1px dotted black"
    left_number.value = 25
    assert editor.value == mw.Margins(left=25)
    assert left_number.layout.border == "1px solid black"
    left_number.value = 10
    assert editor.value == mw.Margins()
    kept = mw.Margins.editor(source, sg.PointsGraph, _points_graph(), None, mw.Margins(right=40))
    assert kept.value == mw.Margins(right=40)


def test_ticks_angles() -> None:
    """
    Ticks angles rotate the tick labels of the axis of each screen direction which they give: the x and y axes of
    points, and the columns and rows of a heatmap.
    """
    source = mw.DafWidgets(_full_daf())
    points = _points_graph()
    mw.TicksAngles(horizontal=45).apply(points, source)
    assert points.configuration.x_axis.ticks_angle == 45
    assert points.configuration.y_axis.ticks_angle is None
    heatmap = sg.heatmap_graph()
    mw.TicksAngles(horizontal=-45, vertical=30).apply(heatmap, source)
    assert heatmap.configuration.columns.ticks_angle == -45
    assert heatmap.configuration.rows.ticks_angle == 30
    assert mw.TicksAngles(vertical=30).code("mw.TicksAngles") == "mw.TicksAngles(vertical=30)"


def test_ticks_angles_editor() -> None:
    """
    New ticks angles give neither angle. Checking one shows the angle which looks like the graph's labels, between -90
    and 90.
    """
    source = mw.DafWidgets(_full_daf())
    editor = mw.TicksAngles.editor(source, sg.PointsGraph, _points_graph(), None, None)
    assert editor.value == mw.TicksAngles()
    horizontal_checkbox, horizontal_label, horizontal_field, vertical_checkbox, vertical_label, vertical_field = (
        editor.children
    )
    assert (horizontal_label.value, vertical_label.value) == ("Horizontal", "Vertical")
    (auto,) = horizontal_field.children
    assert auto.disabled and auto.placeholder == "auto" and auto.layout.border == "1px dotted black"
    vertical_checkbox.value = True
    (vertical_number,) = vertical_field.children
    assert vertical_number.value == 90 and (vertical_number.min, vertical_number.max) == (-90, 90)
    assert editor.value == mw.TicksAngles(vertical=90)
    horizontal_checkbox.value = True
    horizontal_field.children[0].value = 45
    assert editor.value == mw.TicksAngles(horizontal=45, vertical=90)
    angles = mw.TicksAngles(horizontal=-30)
    assert mw.TicksAngles.editor(source, sg.PointsGraph, _points_graph(), None, angles).value == angles


def test_groups_gaps() -> None:
    """
    Groups gaps set the gaps of the columns of a heatmap which they give. The subgroups gap is set only while the
    columns have subgroups.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = sg.heatmap_graph()
    columns = heatmap.configuration.columns
    mw.GroupsGaps(groups=2, subgroups=1).apply(heatmap, source)
    assert (columns.groups_gap, columns.subgroups_gap) == (2, 0)
    heatmap.data.columns.arrangement.subgroups.vector = ["P", "Q"]
    mw.GroupsGaps(subgroups=1).apply(heatmap, source)
    assert columns.subgroups_gap == 1
    assert not mw.GroupsGaps.applies_to(sg.PointsGraph)
    assert mw.GroupsGaps(groups=0).code("mw.GroupsGaps") == "mw.GroupsGaps(groups=0)"


def test_groups_gaps_editor() -> None:
    """
    New groups gaps show the defaults of a heatmap side, a number of pixels for each gap, each marked as the default.
    The subgroups gap shows only while the columns have subgroups. A gap changed to 0 (no gap) is given; a number
    changed back to its default is the default again.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = sg.heatmap_graph()
    editor = mw.GroupsGaps.editor(source, sg.HeatmapGraph, heatmap, None, None)
    assert editor.value == mw.GroupsGaps()
    groups_label, groups_number, subgroups_label, subgroups_number = editor.children
    assert groups_label.value == '<span title="default: 5">Groups</span>'
    assert isinstance(groups_number, IntText)
    assert subgroups_number.value == 0 and subgroups_number.layout.border == "1px dotted black"
    assert subgroups_label.layout.display == "none" and subgroups_number.layout.display == "none"
    heatmap.data.columns.arrangement.subgroups.vector = ["P", "Q"]
    editor.update_graph(heatmap, None)
    assert subgroups_label.layout.display is None and subgroups_number.layout.display is None
    groups_number.value = 0
    assert editor.value == mw.GroupsGaps(groups=0)
    groups_number.value = 5
    assert editor.value == mw.GroupsGaps()
    gaps = mw.GroupsGaps(subgroups=2)
    assert mw.GroupsGaps.editor(source, sg.HeatmapGraph, sg.heatmap_graph(), None, gaps).value == gaps


def test_dendograms() -> None:
    """
    Dendograms set the size of the dendogram of each side of a heatmap which they give, and leave the other side as the
    graph has it.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = sg.heatmap_graph()
    mw.Dendograms(columns_size=40).apply(heatmap, source)
    assert heatmap.configuration.rows.dendogram_size == 0
    assert heatmap.configuration.columns.dendogram_size == 40
    assert not mw.Dendograms.applies_to(sg.PointsGraph)
    assert mw.Dendograms(rows_size=80).code("mw.Dendograms") == "mw.Dendograms(rows_size=80)"


def test_dendograms_editor() -> None:
    """
    New dendograms show the default of a heatmap side, 0 pixels (no dendogram), marked as the default. A size changed to
    another number is given; changed back to 0, it is the default again.
    """
    source = mw.DafWidgets(_full_daf())
    heatmap = sg.heatmap_graph()
    editor = mw.Dendograms.editor(source, sg.HeatmapGraph, heatmap, None, None)
    assert editor.value == mw.Dendograms()
    rows_label, rows_number, columns_label, columns_number = editor.children
    assert rows_label.value == '<span title="default: 0">Rows size</span>'
    assert columns_label.value == '<span title="default: 0">Columns size</span>'
    assert isinstance(rows_number, IntText)
    assert columns_number.value == 0 and columns_number.layout.border == "1px dotted black"
    rows_number.value = 60
    assert editor.value == mw.Dendograms(rows_size=60)
    assert rows_number.layout.border == "1px solid black"
    rows_number.value = 0
    assert editor.value == mw.Dendograms()
    dendograms = mw.Dendograms(columns_size=50)
    assert mw.Dendograms.editor(source, sg.HeatmapGraph, heatmap, None, dendograms).value == dendograms


def test_groups_gaps_offered() -> None:
    """
    Groups gaps are offered only while the columns of the shown heatmap are grouped, or before any graph was shown. A
    picked groups gaps tweak isn't valid while the columns aren't grouped, and keeps its value until they are again.
    """
    source = mw.DafWidgets(_full_daf())
    ungrouped = sg.heatmap_graph()
    grouped = sg.heatmap_graph()
    grouped.data.columns.arrangement.groups.vector = ["A", "B"]
    assert mw.GroupsGaps.is_offered(None)
    assert not mw.GroupsGaps.is_offered(ungrouped)
    assert mw.GroupsGaps.is_offered(grouped)

    picker = mw.TweakPicker(source, sg.HeatmapGraph, ungrouped)
    assert mw.GroupsGaps not in [choice for _label, choice in picker.children[0].options]
    picker.update_graph(grouped, None)
    assert mw.GroupsGaps in [choice for _label, choice in picker.children[0].options]

    gaps = mw.GroupsGaps(groups=2)
    kept = mw.TweakPicker(source, sg.HeatmapGraph, grouped, gaps)
    assert kept.is_valid and kept.value == gaps
    kept.update_graph(ungrouped, None)
    assert not kept.is_valid and kept.value is None
    kept.update_graph(grouped, None)
    assert kept.is_valid and kept.value == gaps


def test_title() -> None:
    """
    A title sets the title of the figure, or removes it.
    """
    graph = _points_graph()
    source = mw.DafWidgets(_full_daf())
    mw.Title(text="Genes").apply(graph, source)
    assert graph.data.figure_title == "Genes"
    mw.Title(text=None).apply(graph, source)
    assert graph.data.figure_title is None


def test_title_editor() -> None:
    """
    A new title starts from the title of the graph. An empty box removes the title.
    """
    graph = _points_graph()
    graph.data.figure_title = "Default"
    editor = mw.Title.editor(mw.DafWidgets(_full_daf()), sg.PointsGraph, graph, None, None)
    assert editor.value == mw.Title(text="Default")
    editor.children[0].value = ""
    assert editor.value == mw.Title(text=None)


def test_legends() -> None:
    """
    Hiding the legends hides all of them, including the legend of the lines of a lines graph, and clears their other
    settings. Showing them leaves them as they are.
    """
    source = mw.DafWidgets(_full_daf())
    graph = _points_graph()
    graph.configuration.points.colors.legend = sg.LegendConfiguration(show=True, column=2)
    mw.Legends(is_shown=True).apply(graph, source)
    assert graph.configuration.points.colors.legend.show
    assert graph.configuration.points.colors.legend.column == 2
    mw.Legends(is_shown=False).apply(graph, source)
    assert not graph.configuration.points.colors.legend.show
    assert graph.configuration.points.colors.legend.column is None

    lines = sg.lines_graph()
    lines.configuration.legend.show = True
    mw.Legends(is_shown=False).apply(lines, source)
    assert not lines.configuration.legend.show


def test_legends_editor() -> None:
    """
    A new legends tweak shows the legends (the default), until "Hide legends" is picked.
    """
    editor = mw.Legends.editor(mw.DafWidgets(_full_daf()), sg.PointsGraph, _points_graph(), None, None)
    assert editor.value == mw.Legends()
    assert repr(editor.value) == "Legends()"
    is_shown = editor.children[0]
    assert is_shown._dropdown.options == ("Show legends (default)", "Hide legends")
    is_shown._dropdown.index = 1
    assert editor.value == mw.Legends(is_shown=False)


def test_tweak_picker() -> None:
    """
    A tweak picker offers the tweaks of the graph type, the built-in ones first, after an empty choice. Picking one
    shows its editor, which starts from the graph, if there is one. A tweak which doesn't apply to the graph type isn't
    valid.
    """
    source = mw.DafWidgets(_full_daf())
    graph = _points_graph()
    graph.configuration.figure.size.width = 600
    picker = mw.TweakPicker(source, sg.PointsGraph, graph)
    assert picker.value is None
    dropdown = picker.children[0]
    labels = [label for label, _choice in dropdown.options]
    assert labels[:6] == ["", "Size", "Margins", "TicksAngles", "Title", "Legends"]
    dropdown.value = mw.Size
    assert picker.value == mw.Size()
    assert mw.TweakPicker(source, sg.PointsGraph, graph, mw.Title(text="Genes")).value == mw.Title(text="Genes")

    no_graph = mw.TweakPicker(source, sg.PointsGraph, None)
    no_graph.children[0].value = mw.Size
    assert no_graph.value == mw.Size()

    other_type = mw.TweakPicker(source, sg.PointsGraph, graph, _Heatmaps())
    assert other_type.value is None
    assert not other_type.is_valid


def test_size_follows_the_graph() -> None:
    """
    A dimension of a size which isn't given starts from the shown graph once it is given. A given one is kept.
    """
    picker = mw.TweakPicker(mw.DafWidgets(_full_daf()), sg.PointsGraph, None, mw.Size(width=640))
    graph = _points_graph()
    graph.configuration.figure.size.width = 500
    graph.configuration.figure.size.height = 300
    picker.update_graph(graph, None)
    editor = picker._editor  # pylint: disable=protected-access
    assert isinstance(editor, _SizeEditor)
    assert editor._width.number.value == 640  # pylint: disable=protected-access
    assert picker.value == mw.Size(width=640)
    editor._height.mode._dropdown.index = 1  # pylint: disable=protected-access
    assert picker.value == mw.Size(width=640, height=300)
