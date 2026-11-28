"""
Test the genes heatmap form.
"""

from pathlib import Path
from typing import Any
from typing import List

import dafpy as dp
import numpy as np
import pandas as pd
import pytest
from anndata import AnnData  # type: ignore
from dafpy.julia_import import DEFAULT
from plotly.graph_objects import Figure  # type: ignore
from somegraphspy import HeatmapGraph
from somegraphspy.julia_import import _from_julia
from somegraphspy.julia_import import jl

import metacellswidgets as mw
from metacellswidgets import forms
from metacellswidgets.editors import ListEditor

from .test_daf_widgets import _full_daf


def _list(values: Any) -> List[Any]:
    """
    A graph field as a list, once it is known to be filled.
    """
    assert values is not None
    return list(values)


def _hover_texts(entities: Any) -> Any:
    """
    The hover text of each of the ``entities``, joined from their hover lines.
    """
    return _from_julia(jl.SomeGraphs.Common.hover_lines_texts(entities.jl_obj.hover_lines))


def _daf() -> dp.DafWriter:
    """
    The full data set, with the log fractions the folds are computed from, and marker ranks.
    """
    daf = _full_daf()
    daf.set_vector("gene", "marker_rank", np.array([1, 2, 3, np.iinfo(np.uint32).max], dtype="uint32"))
    daf.set_matrix(
        "gene",
        "metacell",
        "log_linear_fraction",
        np.array([[1.0, 2.0, 3.0], [2.0, 2.0, 2.0], [3.0, 2.0, 1.0], [0.0, 0.0, 0.0]], dtype="float32", order="F"),
    )
    return daf


def test_defaults() -> None:
    """
    Left out, the genes are the strongest markers, all the entries are shown, and each side has its default annotations.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap()
    assert form.default_row_annotations() == [mw.IsLateral()]
    assert form.default_column_annotations() == [mw.Type()]
    graph = form.graph()
    assert isinstance(graph, HeatmapGraph)
    assert mw.GenesHeatmap.graph_type is HeatmapGraph
    assert _list(graph.data.rows.entities.names) == ["A", "B", "C"]
    assert _list(graph.data.columns.entities.names) == ["M1", "M2", "M3"]
    assert [annotation.colors.title for annotation in graph.data.rows.annotations] == ["is_lateral"]
    assert [annotation.colors.title for annotation in graph.data.columns.annotations] == ["type"]


def test_explicit() -> None:
    """
    Explicit genes, filters and annotations are used exactly, an empty list of annotations included.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap(
        genes=mw.GeneList(names=["C", "A"]),
        entries=[mw.OfTypes(types=["T1"])],
        row_annotations=[],
        column_annotations=[mw.Block()],
    )
    graph = form.graph()
    assert _list(graph.data.rows.entities.names) == ["C", "A"]
    assert _list(graph.data.columns.entities.names) == ["M1", "M3"]
    assert not graph.data.rows.annotations
    assert [annotation.colors.title for annotation in graph.data.columns.annotations] == ["block"]


def test_file_names() -> None:
    """
    The file name names the selection of the genes, each filter of the entries, and the axis.
    """
    source = mw.DafWidgets(_daf())
    assert source.genes_heatmap().file_name() == "top_100_markers_heatmap.metacells"
    assert (
        source.genes_heatmap(genes=mw.TopMarkers(count=7), axis="block").file_name() == "top_7_markers_heatmap.blocks"
    )
    assert source.genes_heatmap(genes=mw.SkeletonGenes()).file_name() == "skeleton_genes_heatmap.metacells"
    assert source.genes_heatmap(genes=mw.GeneList(names=["C", "A"])).file_name() == "listed_genes_heatmap.metacells"
    assert (
        source.genes_heatmap(
            entries=[mw.OfTypes(types=["T1"]), mw.InNeighborhood(block="B1"), mw.InEnvironment(block="B2")]
        ).file_name()
        == "top_100_markers_heatmap_of_T1_in_neighborhood_B1_in_environment_B2.metacells"
    )
    assert (
        source.genes_heatmap(entries=[mw.OfTypes(types=["T1", "T2"])]).file_name()
        == "top_100_markers_heatmap_of_T1_T2.metacells"
    )
    assert (
        source.genes_heatmap(entries=[mw.OfTypes(types=["T1", "T2", "T3"])]).file_name()
        == "top_100_markers_heatmap_of_3_types.metacells"
    )
    assert (
        source.genes_heatmap(entries=[mw.OfTypes(types=["T 1/a"])]).file_name()
        == "top_100_markers_heatmap_of_T_1_a.metacells"
    )


def test_column_annotations_read_top_to_bottom() -> None:
    """
    The column annotations are filled in reverse, since their strips are drawn upward from the first, so they read top
    to bottom in the order of the list. The row annotations are filled in order, as their strips read left to right.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap(
        row_annotations=[mw.IsLateral(), mw.IsMarker()], column_annotations=[mw.Type(), mw.Block()]
    )
    graph = form.graph()
    assert [annotation.colors.title for annotation in graph.data.rows.annotations] == ["is_lateral", "is_marker"]
    assert [annotation.colors.title for annotation in graph.data.columns.annotations] == ["block", "type"]


def test_hovers() -> None:
    """
    Hover properties add lines to the hovers of their side, without annotating it.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap(
        row_annotations=[], column_annotations=[], row_hovers=[mw.IsMarker()], column_hovers=[mw.Block()]
    )
    graph = form.graph()
    assert not graph.data.rows.annotations
    assert not graph.data.columns.annotations
    assert all("marker: " in hover for hover in _list(_hover_texts(graph.data.rows.entities)))
    assert all("block: " in hover for hover in _list(_hover_texts(graph.data.columns.entities)))


def test_scripted_fig(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    In a notebook, the figure of a heatmap holds no hover text for its cells, but what the browser builds it from. Using
    it otherwise (e.g. as JSON) gives the full figure, while a copy of it stays scripted. Outside a notebook, the figure
    is the full one.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap()
    assert form.fig.data[0].text is not None

    monkeypatch.setattr(forms, "_is_in_notebook", lambda: True)
    monkeypatch.setattr(forms, "_IS_SPINNER_CLEANUP_REGISTERED", True)
    figure = form.fig
    assert figure.data[0].text is None
    assert "some_graphs_hovers" in figure.data[0].meta
    assert '"text"' in figure.to_json()
    assert Figure(figure).data[0].text is None


def test_hovers_are_new() -> None:
    """
    A hover which the annotations of its side already show, the default ones included, is an error.
    """
    source = mw.DafWidgets(_daf())
    with pytest.raises(ValueError):
        source.genes_heatmap(column_hovers=[mw.Type()])
    with pytest.raises(ValueError):
        source.genes_heatmap(row_annotations=[mw.IsMarker()], row_hovers=[mw.IsMarker()])
    assert source.genes_heatmap(column_annotations=[], column_hovers=[mw.Type()]).column_hovers == [mw.Type()]


def test_groups() -> None:
    """
    The columns are grouped by the ``column_groups`` property, and the groups subgrouped by the ``column_subgroups``
    property, which must differ from it. Left out, they are ungrouped. The editor offers subgroups only while the
    columns are grouped, and never by the groups' property.
    """
    source = mw.DafWidgets(_daf())
    graph = source.genes_heatmap().graph()
    assert graph.data.columns.arrangement.groups.vector is None
    graph = source.genes_heatmap(column_groups=mw.Type(), column_subgroups=mw.Block()).graph()
    assert graph.data.columns.arrangement.groups.vector is not None
    assert graph.data.columns.arrangement.subgroups.vector is not None
    with pytest.raises(ValueError):
        source.genes_heatmap(column_groups=mw.Type(), column_subgroups=mw.Type())

    form = source.genes_heatmap()
    _label, groups, _then_by, subgroups, _order_label, order = form.editor().children[1].children
    assert subgroups.layout.display == "none"
    groups.value = mw.Type()
    assert subgroups.layout.display is None
    assert mw.Type not in subgroups._choices()
    assert mw.Block in subgroups._choices()
    assert mw.GlobalFlowOrder not in groups._choices()
    assert order._choices() == [mw.GlobalFlowOrder]


def test_order() -> None:
    """
    The columns are ordered by the ``column_order`` property, apart from their grouping. Left out, they aren't.
    """
    source = mw.DafWidgets(_daf())
    graph = source.genes_heatmap().graph()
    assert graph.data.columns.arrangement.order_by.vector is None
    graph = source.genes_heatmap(column_groups=mw.Block(), column_order=mw.GlobalFlowOrder()).graph()
    assert list(graph.data.columns.arrangement.order_by.vector) == [2, 1, 2]
    assert graph.data.columns.arrangement.groups.vector is not None


def test_editor() -> None:
    """
    The editor builds, and an untouched default leaves its argument ``DEFAULT``.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap()
    assert form.editor() is not None
    assert form.genes is DEFAULT
    assert form.row_annotations is DEFAULT
    assert form.column_annotations is DEFAULT
    assert mw.GenesHeatmap in mw.DafWidgets.tree.leaves()


def test_adding_to_a_default_list_redraws() -> None:
    """
    Picking an annotation in the blank row of a list which shows its default makes the list the default and the new
    annotation, so the graph is redrawn.
    """
    form = mw.DafWidgets(_daf()).genes_heatmap()
    editor = form.editor()
    rows = next(
        child for child in editor.children if isinstance(child, ListEditor) and child.title == "Row annotations"
    )
    blank = rows._blank_row
    assert isinstance(blank, mw.PropertyPicker)
    blank._dropdown.value = mw.IsMarker
    assert form.row_annotations == [mw.IsLateral(), mw.IsMarker()]
    assert form._is_redraw_due()


def test_anndata(tmp_path: Path) -> None:
    """
    An ``AnnData`` shows the heatmap of its metacells, with its default annotations.
    """
    adata = AnnData(
        X=np.array([[0.1, 0.3], [0.2, 0.2], [0.3, 0.1]], dtype="float32"),
        obs=pd.DataFrame({"cell_type": ["T1", "T2", "T1"]}, index=["M1", "M2", "M3"]),
        var=pd.DataFrame({"marker_gene": [True, True], "lateral_gene": [False, True]}, index=["A", "B"]),
    )
    type_colors_csv = tmp_path / "type_colors.csv"
    type_colors_csv.write_text("type,color\nT1,red\nT2,blue\n")
    source = mw.AnnDataWidgets(adata, type_property="cell_type", type_colors_csv=str(type_colors_csv))
    graph = source.genes_heatmap(entries=[mw.OfTypes(types=["T1"])]).graph()
    assert _list(graph.data.columns.entities.names) == ["M1", "M3"]
    assert [annotation.colors.title for annotation in graph.data.rows.annotations] == ["is_lateral"]
    assert [annotation.colors.title for annotation in graph.data.columns.annotations] == ["type"]
