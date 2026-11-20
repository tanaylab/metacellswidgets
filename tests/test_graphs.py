"""
Test the graphs.
"""

from pathlib import Path

import metacellsgraphspy as mg
import numpy as np
import pytest
from dafpy.julia_import import DEFAULT
from plotly.graph_objects import Figure  # type: ignore
from somegraphspy import HtmlText
from somegraphspy import PngImage
from somegraphspy import PointsGraph
from somegraphspy import SvgImage

import metacellswidgets as mw
from metacellswidgets.editors import FixedSizeEditor
from metacellswidgets.forms import _written_arguments

from .test_anndata_widgets import _source
from .test_daf_widgets import _full_daf
from .test_daf_widgets import _sparse_daf
from .test_genes_heatmap import _hover_texts


def test_gene_gene_arguments() -> None:
    """
    The form holds its arguments, but not its data source.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", colors=mw.Type())
    assert isinstance(form, mw.GeneGene)
    assert form.arguments() == {
        "axis": DEFAULT,
        "x_gene": "A",
        "y_gene": "B",
        "log_base": DEFAULT,
        "percent": DEFAULT,
        "same_scale": DEFAULT,
        "maximum_fraction": DEFAULT,
        "colors": mw.Type(),
        "sizes": DEFAULT,
        "hovers": None,
        "selected_box": None,
        "selected_lasso": None,
        "tweaks": None,
    }


def test_gene_gene_repr() -> None:
    """
    The ``repr`` of a form writes its properties with their bare class names.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", sizes=mw.TotalUMIs())
    assert repr(form) == (
        "GeneGene(x_gene='A', y_gene='B', sizes=TotalUMIs(), hovers=None, "
        "selected_box=None, selected_lasso=None, tweaks=None)"
    )
    assert form.shown_axis() == "metacell"


def test_gene_gene_file_name() -> None:
    """
    The file name names the genes and the axis. A gene's characters which don't fit a file name become ``_``. By
    default, a graph's file name is the name of its method and the axis.
    """
    source = mw.DafWidgets(_full_daf())
    assert source.gene_gene(x_gene="A", y_gene="B").file_name() == "A_vs_B.metacells"
    assert source.gene_gene(x_gene="A", y_gene="B", axis="block").file_name() == "A_vs_B.blocks"
    assert source.gene_gene(x_gene="A/1", y_gene="B 2").file_name() == "A_1_vs_B_2.metacells"
    assert mw.GraphForm.file_name(source.gene_gene(x_gene="A", y_gene="B")) == "gene_gene.metacells"


def test_form_formats() -> None:
    """
    A form gives its graph as the JSON text of a Plotly figure, as a Plotly figure, as an HTML page, as a standalone HTML
    page, as an SVG image and as a PNG image.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    assert form.json.startswith("{")  # NOT F-STRING
    assert isinstance(form.fig, Figure)
    assert isinstance(form.html, HtmlText) and '<script src="https://cdn.plot.ly' in form.html
    assert isinstance(form.standalone_html, HtmlText) and "plotly.js v4.1.1" in form.standalone_html
    assert isinstance(form.svg, SvgImage) and form.svg.startswith("<svg")
    assert isinstance(form.png, PngImage) and form.png[:8] == b"\x89PNG\r\n\x1a\n"


def test_bare_form_shows_its_repr() -> None:
    """
    A form left as the value of a cell shows its ``repr``, not its graph, since a shown graph names its format.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    assert not hasattr(form, "_ipython_display_")
    assert not hasattr(form, "_repr_mimebundle_")


def test_gene_gene_log_base(tmp_path: Path) -> None:
    """
    The log base reaches both axes of the graph, for both kinds of data sources, and ``None`` makes them linear.
    """
    for source in (mw.DafWidgets(_full_daf()), _source(tmp_path)):
        graph = source.gene_gene(x_gene="A", y_gene="B", log_base=mw.LogBase.Log10Base).graph()
        assert graph.configuration.x_axis.scale.log_base == mw.LogBase.Log10Base
        assert graph.configuration.y_axis.scale.log_base == mw.LogBase.Log10Base
        graph = source.gene_gene(x_gene="A", y_gene="B", log_base=None).graph()
        assert graph.configuration.x_axis.scale.log_base is None


def test_gene_gene_scale(tmp_path: Path) -> None:
    """
    By default both axes have the same scale, from 0 to the maximum fraction, for both kinds of data sources. Each may
    be changed on its own, and a ``None`` maximum fraction makes the axes cover the data.
    """
    for source in (mw.DafWidgets(_full_daf()), _source(tmp_path)):
        graph = source.gene_gene(x_gene="A", y_gene="B").graph()
        assert graph.configuration.same_scale
        assert graph.configuration.x_axis.scale.minimum == 0
        assert graph.configuration.y_axis.scale.maximum == np.float32(mg.MAXIMUM_GENE_FRACTION_FOR_GRAPHS)
        graph = source.gene_gene(x_gene="A", y_gene="B", same_scale=False, maximum_fraction=0.5).graph()
        assert not graph.configuration.same_scale
        assert graph.configuration.x_axis.scale.maximum == 0.5
        graph = source.gene_gene(x_gene="A", y_gene="B", maximum_fraction=None).graph()
        assert graph.configuration.same_scale
        assert graph.configuration.y_axis.scale.maximum is None


def test_gene_gene_fixed_size(tmp_path: Path) -> None:
    """
    A fixed size shows every point with the same size, for both kinds of data sources. Its editor starts at the size of
    points which aren't sized by data, and a size below one is incomplete.
    """
    for source in (mw.DafWidgets(_full_daf()), _source(tmp_path)):
        form = source.gene_gene(x_gene="A", y_gene="B", sizes=mw.FixedSize(8))
        graph = form.graph()
        assert graph.configuration.points.sizes.fixed == 8
        assert graph.data.points.sizes.vector is None
        assert "sizes=FixedSize(size=8)" in repr(form)

    assert mw.FixedSize().size == 12
    editor = FixedSizeEditor(None)
    assert editor.value == mw.FixedSize()
    editor._size.value = 12
    assert editor.value == mw.FixedSize(12)
    editor._size.value = 0
    assert editor.value is None


def test_gene_gene_percent(tmp_path: Path) -> None:
    """
    By default both axes show the fractions as percents, for both kinds of data sources; ``False`` shows fractions.
    """
    for source in (mw.DafWidgets(_full_daf()), _source(tmp_path)):
        graph = source.gene_gene(x_gene="A", y_gene="B").graph()
        assert graph.configuration.x_axis.scale.percent
        assert graph.configuration.y_axis.title == "B percent"
        graph = source.gene_gene(x_gene="A", y_gene="B", percent=False).graph()
        assert not graph.configuration.x_axis.scale.percent
        assert graph.configuration.y_axis.title == "B fraction"


def test_written_arguments() -> None:
    """
    The code of a cell leaves out a ``None`` which is its parameter's default, but writes a ``None`` which means
    something else (a linear ``log_base``).
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", log_base=None)
    written = _written_arguments(form)
    assert written["log_base"] is None
    assert "hovers" not in written


def test_gene_gene_tweaks() -> None:
    """
    The tweaks change the graph after it is built, in order, and are written into the code of the cell.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(
        x_gene="A", y_gene="B", tweaks=[mw.Size(width=600), mw.Size(width=640), mw.Title(text="Genes")]
    )
    graph = form.graph()
    assert graph.configuration.figure.size.width == 640
    assert graph.data.figure_title == "Genes"
    assert repr(form).endswith("tweaks=[Size(width=600), Size(width=640), Title(text='Genes')])")


def test_gene_gene_equality() -> None:
    """
    Forms are equal when they have the same data source and the same arguments.
    """
    source = mw.DafWidgets(_full_daf())
    form = source.gene_gene(x_gene="A", y_gene="B", colors=mw.Type())
    assert form == source.gene_gene(x_gene="A", y_gene="B", colors=mw.Type())
    assert form != source.gene_gene(x_gene="A", y_gene="B")
    assert form != mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", colors=mw.Type())


def test_gene_gene_of_daf() -> None:
    """
    The graph of a ``Daf`` data set, with its points colored and sized.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", colors=mw.Type(), sizes=mw.NCells())
    graph = form.graph()
    assert isinstance(graph, PointsGraph)
    assert mw.GeneGene.graph_type is PointsGraph
    assert graph.data.x.vector is not None
    assert list(np.asarray(graph.data.x.vector)) == [np.float32(0.1), np.float32(0.2), np.float32(0.3)]
    assert graph.data.points.colors.vector is not None
    assert list(graph.data.points.colors.vector) == ["T1", "T2", "T1"]
    assert graph.data.points.sizes.vector is not None
    assert len(graph.data.points.sizes.vector) == 3


def test_gene_gene_hovers() -> None:
    """
    Hover properties add lines to the hover of each point, without coloring or sizing it.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B", colors=None, hovers=[mw.Type()])
    graph = form.graph()
    assert graph.data.points.colors.vector is None
    assert all("type: " in hover for hover in _hover_texts(graph.data.points.entities))


def test_gene_gene_hovers_are_new() -> None:
    """
    A hover which the colors, the sizes (given or default), or another hover already show is an error. While editing,
    the hovers offer only what the points don't already show. A hover which the colors come to show is hidden, until
    the colors show something else.
    """
    source = mw.DafWidgets(_full_daf())
    with pytest.raises(ValueError):
        source.gene_gene(x_gene="A", y_gene="B", colors=mw.Type(), hovers=[mw.Type()])
    with pytest.raises(ValueError):
        source.gene_gene(x_gene="A", y_gene="B", colors=None, hovers=[mw.Type(), mw.Type()])
    with pytest.raises(ValueError):
        source.gene_gene(x_gene="A", y_gene="B", hovers=[mw.Type()])

    form = source.gene_gene(x_gene="A", y_gene="B", colors=None, hovers=[mw.Type()])
    editor = form.editor()
    colors = editor.children[2].children[1]
    hovers = editor.children[4]
    hover_rows = hovers.children[0].children[1].children
    blank_row = hover_rows[-1].children[3]
    assert mw.Type not in [choice for _label, choice in blank_row.children[0].options]
    assert mw.Type in [choice for _label, choice in hover_rows[0].children[3].children[0].options]

    colors.children[0].value = mw.Type
    assert form.colors is DEFAULT
    assert form.hovers == []
    assert mw.Type not in [choice for _label, choice in blank_row.children[0].options]

    colors.children[0].value = mw.Block
    assert form.colors == mw.Block()
    assert form.hovers == [mw.Type()]


def test_gene_gene_of_blocks() -> None:
    """
    The graph of the blocks of a ``Daf`` data set.
    """
    graph = mw.DafWidgets(_full_daf()).gene_gene(axis="block", x_gene="A", y_gene="B").graph()
    assert graph.data.points.entities.names is not None
    assert list(graph.data.points.entities.names) == ["B1", "B2"]


def test_gene_gene_of_anndata(tmp_path: Path) -> None:
    """
    The graph of an ``AnnData``, with its points colored.
    """
    graph = _source(tmp_path).gene_gene(x_gene="A", y_gene="B", colors=mw.Type()).graph()
    assert graph.data.points.colors.vector is not None
    assert list(graph.data.points.colors.vector) == ["T1", "T2", "T1"]


def test_gene_gene_defaults(tmp_path: Path) -> None:
    """
    Left out, the points are colored by their type and sized by their number of cells, if the data has these, for both
    kinds of data sources. The editor shows these defaults, and leaves the arguments ``DEFAULT``.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    assert (form.default_colors(), form.default_sizes()) == (mw.Type(), mw.NCells())
    graph = form.graph()
    assert graph.data.points.colors.vector is not None
    assert list(graph.data.points.colors.vector) == ["T1", "T2", "T1"]
    assert graph.data.points.sizes.vector is not None
    editor = form.editor()
    assert editor.children[2].children[1].children[0].value is mw.Type
    assert editor.children[3].children[1].children[0].value is mw.NCells
    assert (form.colors, form.sizes) == (DEFAULT, DEFAULT)

    form = mw.DafWidgets(_sparse_daf()).gene_gene(x_gene="A", y_gene="B")
    assert (form.default_colors(), form.default_sizes()) == (None, mw.NCells())

    source = _source(tmp_path)
    form = source.gene_gene(x_gene="A", y_gene="B")
    assert (form.default_colors(), form.default_sizes()) == (mw.Type(), None)
    source.adata.obs["grouped"] = [10, 20, 30]
    assert form.default_sizes() == mw.NCells()
    sizes = form.graph().data.points.sizes.vector
    assert sizes is not None
    assert list(sizes) == [10, 20, 30]


def test_gene_gene_exists(tmp_path: Path) -> None:
    """
    The graph exists for a data source with the expression of genes.
    """
    assert mw.GeneGene.exists(mw.DafWidgets(_full_daf()))
    assert not mw.GeneGene.exists(mw.DafWidgets(_sparse_daf()))
    assert mw.GeneGene.exists(_source(tmp_path))


def test_edit_needs_a_cell() -> None:
    """
    Editing a form rewrites the cell which created it, so outside a notebook cell it is an error.
    """
    form = mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B")
    with pytest.raises(RuntimeError, match="created and edited in the same cell"):
        form.edit()
