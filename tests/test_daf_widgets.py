"""
Test the ``Daf`` kind of data source.
"""

from typing import Any

import dafpy as dp
import numpy as np
import pytest
import somegraphspy as sg

import metacellswidgets as mw
from metacellswidgets.properties import Slot


def _full_daf() -> dp.DafWriter:
    """
    Metacells and blocks with all the data the built-in properties use.
    """
    daf = dp.memory_daf(name="full")
    daf.add_axis("gene", ["A", "B", "C", "D"])
    daf.add_axis("metacell", ["M1", "M2", "M3"])
    daf.add_axis("block", ["B1", "B2"])
    daf.add_axis("type", ["T1", "T2"])

    daf.set_vector("gene", "is_excluded", np.array([False, False, True, False]))
    daf.set_vector("gene", "is_lateral", np.array([False, True, False, False]))
    daf.set_vector("gene", "is_marker", np.array([True, False, True, True]))
    daf.set_vector("gene", "is_regulator", np.array([True, False, False, False]))

    daf.set_vector("type", "color", np.array(["red", "blue"]))
    daf.set_vector("type", "global_flow_order", np.array([2, 1], dtype="uint32"))

    daf.set_vector("metacell", "type", np.array(["T1", "T2", "T1"]))
    daf.set_vector("metacell", "block", np.array(["B1", "B1", "B2"]))
    daf.set_vector("metacell", "n_cells", np.array([10, 20, 30], dtype="uint32"))
    daf.set_vector("metacell", "total_UMIs", np.array([100, 200, 300], dtype="uint32"))
    daf.set_vector("metacell", "is_doublet", np.array([False, True, False]))
    daf.set_vector("metacell", "umap_x", np.array([0.0, 1.0, 2.0], dtype="float32"))
    daf.set_vector("metacell", "umap_y", np.array([2.0, 1.0, 0.0], dtype="float32"))

    daf.set_vector("block", "type", np.array(["T1", "T2"]))
    daf.set_vector("block", "n_cells", np.array([30, 30], dtype="uint32"))
    daf.set_vector("block", "n_metacells", np.array([2, 1], dtype="uint32"))
    daf.set_vector("block", "total_UMIs", np.array([300, 300], dtype="uint32"))

    daf.set_matrix(
        "gene",
        "metacell",
        "linear_fraction",
        np.array([[0.1, 0.2, 0.3], [0.2, 0.2, 0.2], [0.3, 0.2, 0.1], [0.4, 0.4, 0.4]], dtype="float32", order="F"),
    )
    daf.set_matrix(
        "gene",
        "block",
        "linear_fraction",
        np.array([[0.1, 0.3], [0.2, 0.2], [0.3, 0.1], [0.4, 0.4]], dtype="float32", order="F"),
    )
    return daf


def _sparse_daf() -> dp.DafWriter:
    """
    Metacells with only their cell counts.
    """
    daf = dp.memory_daf(name="sparse")
    daf.add_axis("gene", ["A", "B"])
    daf.add_axis("metacell", ["M1", "M2"])
    daf.set_vector("metacell", "n_cells", np.array([10, 20], dtype="uint32"))
    return daf


def test_registered_properties() -> None:
    """
    The properties offered for each axis.
    """
    assert set(mw.DafWidgets.registered_properties("metacell")) == {
        mw.Type,
        mw.TypeGroup,
        mw.FocusedType,
        mw.Block,
        mw.GeneExpression,
        mw.TotalUMIs,
        mw.NCells,
        mw.MeanTotalUMIsPerCell,
        mw.BooleanMask,
        mw.GlobalFlowOrder,
        mw.UMAP,
        mw.FixedSize,
    }
    assert mw.NMetacells in mw.DafWidgets.registered_properties("block")
    assert mw.Block not in mw.DafWidgets.registered_properties("block")


def test_properties_of_full_daf() -> None:
    """
    All the registered properties exist in the full data set, offered per slot, sorted by name.
    """
    source = mw.DafWidgets(_full_daf())
    assert source.properties(axis="metacell", slot=Slot.COLORS) == [
        mw.Block,
        mw.BooleanMask,
        mw.GeneExpression,
        mw.MeanTotalUMIsPerCell,
        mw.NCells,
        mw.TotalUMIs,
        mw.Type,
    ]
    assert source.properties(axis="metacell", slot=Slot.SIZES) == [
        mw.FixedSize,
        mw.GeneExpression,
        mw.MeanTotalUMIsPerCell,
        mw.NCells,
        mw.TotalUMIs,
    ]
    assert source.properties(axis="metacell", slot=Slot.GROUPS) == [mw.Block, mw.Type]
    assert source.properties(axis="metacell", slot=Slot.ORDER) == [mw.GlobalFlowOrder]
    assert source.properties(axis="metacell", slot=Slot.MASK) == [mw.BooleanMask]
    assert source.properties(axis="metacell", slot=Slot.COORDINATES) == [
        mw.GeneExpression,
        mw.MeanTotalUMIsPerCell,
        mw.NCells,
        mw.TotalUMIs,
        mw.UMAP,
    ]
    assert source.properties(axis="block", slot=Slot.SIZES) == [
        mw.FixedSize,
        mw.GeneExpression,
        mw.MeanCellsPerMetacell,
        mw.MeanTotalUMIsPerCell,
        mw.MeanTotalUMIsPerMetacell,
        mw.NCells,
        mw.NMetacells,
        mw.TotalUMIs,
    ]


def test_properties_of_sparse_daf() -> None:
    """
    Only the properties the data set has are offered.
    """
    source = mw.DafWidgets(_sparse_daf())
    assert source.properties(axis="metacell", slot=Slot.COLORS) == [mw.NCells]
    assert not source.properties(axis="block", slot=Slot.COLORS)


@pytest.mark.parametrize(
    "prop, axis",
    [
        (mw.Type(), "metacell"),
        (mw.Block(), "metacell"),
        (mw.GeneExpression("A"), "metacell"),
        (mw.TotalUMIs(), "metacell"),
        (mw.NCells(), "metacell"),
        (mw.MeanTotalUMIsPerCell(), "metacell"),
        (mw.BooleanMask("is_doublet"), "metacell"),
        (mw.GlobalFlowOrder(), "metacell"),
        (mw.Type(), "block"),
        (mw.GeneExpression("A"), "block"),
        (mw.NMetacells(), "block"),
        (mw.MeanCellsPerMetacell(), "block"),
        (mw.MeanTotalUMIsPerMetacell(), "block"),
    ],
)
def test_fill(prop: mw.Property, axis: str) -> None:
    """
    Each property fills the colors of a points graph with a value per entry of the axis.
    """
    daf = _full_daf()
    graph = sg.points_graph()
    sinks: Any = graph.points_colors_vector_fields()
    prop.fill(mw.DafWidgets(daf), sinks, axis)
    assert graph.data.points.colors.vector is not None
    assert len(graph.data.points.colors.vector) == len(daf.axis_np_vector(axis))
    assert graph.data.points.entities.names is not None
    assert list(graph.data.points.entities.names) == list(daf.axis_np_vector(axis))


def _types_daf() -> dp.DafWriter:
    """
    The full repository, with a second type axis of the metacells (``manual``), and the types grouped by ``system``.
    """
    daf = _full_daf()
    daf.add_axis("manual", ["P", "Q"])
    daf.set_vector("manual", "color", np.array(["green", "purple"]))
    daf.set_vector("metacell", "manual", np.array(["P", "Q", "Q"]))
    daf.set_scalar("manual_is_type", True)
    daf.add_axis("system", ["S2", "S1"])
    daf.set_vector("system", "color", np.array(["black", "white"]))
    daf.set_vector("type", "system", np.array(["S1", "S2"]))
    daf.set_scalar("system_is_type_group", True)
    return daf


def test_type_axes() -> None:
    """
    The type axes of each axis, and the groups of the types. Only a choice of type axes needs an editor of the type.
    """
    source = mw.DafWidgets(_full_daf())
    assert source.type_axes("metacell") == ["type"]
    assert not mw.Type.has_editor(source, "metacell")
    assert not mw.TypeGroup.exists(source, "metacell")
    assert not mw.FocusedType.exists(source, "metacell")

    source = mw.DafWidgets(_types_daf())
    assert source.type_axes("metacell") == ["manual", "type"]
    assert source.type_axes("block") == ["type"]
    assert source.type_group_axes("type") == ["system"]
    assert source.type_group_axes("manual") == []
    assert source.type_group_names("system") == ["S1", "S2"]
    assert mw.Type.has_editor(source, "metacell")
    assert not mw.Type.has_editor(source, "block")
    assert mw.TypeGroup.exists(source, "metacell")
    assert mw.FocusedType.exists(source, "block")


def test_type_editors() -> None:
    """
    A type editor starts with the default type axis. A single type axis or group axis is picked without a choice, but
    the focused group must be picked.
    """
    source = mw.DafWidgets(_types_daf())
    assert mw.Type("type") == mw.Type()
    editor = mw.Type.editor(source, "metacell", None)
    assert editor is not None
    assert editor.value == mw.Type()
    editor = mw.Type.editor(source, "metacell", mw.Type("manual"))
    assert editor is not None
    assert editor.value == mw.Type("manual")
    assert mw.Type.editor(source, "block", None) is None

    editor = mw.TypeGroup.editor(source, "metacell", None)
    assert editor is not None
    assert editor.value == mw.TypeGroup("system")

    editor = mw.FocusedType.editor(source, "metacell", None)
    assert editor is not None
    assert editor.value is None
    editor = mw.FocusedType.editor(source, "metacell", mw.FocusedType("system", "S1"))
    assert editor is not None
    assert editor.value == mw.FocusedType("system", "S1")

    assert mw.FocusedType.look_default("color_other_groups") is False
    focused = mw.FocusedType("system", "S1", color_other_groups=True)
    assert focused.look_arguments() == {"color_other_groups": True}
    assert focused.has_same_content(mw.FocusedType("system", "S1"))


@pytest.mark.parametrize(
    "prop, values",
    [
        (mw.Type("manual"), ["P", "Q", "Q"]),
        (mw.TypeGroup("system"), ["S1", "S2", "S1"]),
        (mw.FocusedType("system", "S1"), ["T1", "S2", "T1"]),
    ],
)
def test_fill_types(prop: mw.Property, values: Any) -> None:
    """
    The type properties fill the types of a type axis, their groups, or the types focused on one group.
    """
    graph = sg.points_graph()
    sinks: Any = graph.points_colors_vector_fields()
    prop.fill(mw.DafWidgets(_types_daf()), sinks, "metacell")
    assert graph.data.points.colors.vector is not None
    assert list(graph.data.points.colors.vector) == values


def test_gene_choices() -> None:
    """
    Excluded genes are never offered, the flags follow each name in parentheses, and the genes are sorted by name,
    ignoring case. So are the types and the Boolean vectors.
    """
    source = mw.DafWidgets(_full_daf())
    assert source.gene_choices() == [("A (M R)", "A"), ("B (L)", "B"), ("D (M)", "D")]
    assert source.gene_choices(markers_only=True) == [("A (M R)", "A"), ("D (M)", "D")]
    assert mw.DafWidgets(_sparse_daf()).gene_choices() == [("A", "A"), ("B", "B")]

    daf = dp.memory_daf(name="unsorted")
    daf.add_axis("gene", ["C", "a", "B"])
    daf.set_vector("gene", "is_marker", np.array([True, False, True]))
    daf.set_vector("gene", "Y_flag", np.array([False, False, True]))
    daf.add_axis("type", ["T", "s", "R"])
    source = mw.DafWidgets(daf)
    assert source.gene_choices() == [("a", "a"), ("B (M)", "B"), ("C (M)", "C")]
    assert source.boolean_vectors("gene") == ["is_marker", "Y_flag"]
    assert source.type_names() == ["R", "s", "T"]


def test_correlated_gene_choices() -> None:
    """
    The genes correlated with a marker are offered only if the data set has the correlations, in descending absolute
    correlation, labeled by their correlation and flags. A kept gene is placed by its absolute correlation.
    """
    assert not mw.DafWidgets(_full_daf()).has_correlated_genes("A")

    daf = dp.memory_daf(name="correlated")
    daf.add_axis("gene", ["A", "B", "C", "D", "E"])
    daf.set_vector("gene", "is_marker", np.array([True, True, True, True, False]))
    correlations = np.eye(5, dtype="float32")
    for index, correlation in ((1, 0.9), (2, -0.7), (3, 0.2)):
        correlations[0, index] = correlations[index, 0] = correlation
    daf.set_matrix("gene", "gene", "correlation_between_markers", np.asfortranarray(correlations))
    source = mw.DafWidgets(daf)

    assert source.has_correlated_genes("A")
    assert not source.has_correlated_genes("E")
    assert source.correlated_gene_choices("A") == [("B 0.900 (M)", "B"), ("D 0.200 (M)", "D")]
    assert source.correlated_gene_choices("A", is_anti_correlated=True) == [("C -0.700 (M)", "C")]
    assert source.correlated_gene_choices("A", is_anti_correlated=True, kept="B") == [
        ("B 0.900 (M)", "B"),
        ("C -0.700 (M)", "C"),
    ]
    assert source.correlated_gene_choices("A", kept="E") == [
        ("B 0.900 (M)", "B"),
        ("D 0.200 (M)", "D"),
        ("E 0.000", "E"),
    ]


def test_editors() -> None:
    """
    The properties with arguments have editors, starting with the current property; the others have none.
    """
    source = mw.DafWidgets(_full_daf())

    editor = mw.GeneExpression.editor(source, "metacell", mw.GeneExpression("D"))
    assert editor is not None
    assert editor.value == mw.GeneExpression("D")

    editor = mw.BooleanMask.editor(source, "metacell", None)
    assert editor is not None
    assert editor.value is None
    editor = mw.BooleanMask.editor(source, "metacell", mw.BooleanMask("is_doublet"))
    assert editor is not None
    assert editor.value == mw.BooleanMask("is_doublet")

    assert mw.Type.editor(source, "metacell", None) is None


def test_boolean_vectors() -> None:
    """
    The Boolean vectors of an axis are found by their element type.
    """
    source = mw.DafWidgets(_full_daf())
    assert source.boolean_vectors("metacell") == ["is_doublet"]
    assert not source.boolean_vectors("block")


def test_gene_flags() -> None:
    """
    The lateral and marker flags are offered for the genes, as colors or as a mask, and fill as Booleans.
    """
    source = mw.DafWidgets(_full_daf())
    assert source.properties(axis="gene", slot=Slot.COLORS) == [mw.IsLateral, mw.IsMarker]
    assert source.properties(axis="gene", slot=Slot.MASK) == [mw.IsLateral, mw.IsMarker]
    assert mw.IsLateral not in source.properties(axis="metacell", slot=Slot.COLORS)
    assert not mw.IsMarker.exists(mw.DafWidgets(_sparse_daf()), "gene")
    heatmap = sg.heatmap_graph()
    sinks: Any = heatmap.rows_annotations_colors_vector_fields(heatmap.add_rows_annotation())
    mw.IsMarker().fill(source, sinks, "gene")
    flags = heatmap.data.rows.annotations[0].values.vector
    assert flags is not None
    assert list(flags) == ["true", "false", "true", "true"]


def test_umap() -> None:
    """
    The UMAP fills a coordinate along an axis without ticks, and its editor picks the coordinate.
    """
    source = mw.DafWidgets(_full_daf())
    assert not mw.UMAP.exists(source, "block")
    graph = sg.points_graph()
    sinks: Any = graph.x_axis_vector_fields()
    mw.UMAP("y").fill(source, sinks, "metacell")
    assert graph.data.x.vector is not None
    assert list(graph.data.x.vector) == [2.0, 1.0, 0.0]
    assert not graph.configuration.x_axis.show_ticks

    editor = mw.UMAP.editor(source, "metacell", mw.UMAP("x"))
    assert editor is not None
    assert editor.value == mw.UMAP("x")
