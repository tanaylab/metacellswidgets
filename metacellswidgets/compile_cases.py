"""
The cases of the compile test (for internal use): graphs with their options, each on a storage variant of the data (see
``compile_data``). The workload runs every case in ``CASES``, calling each of its ``entry_points``, so the code they
compile is cached. The compile test runs the same cases, and checks that none of them compiles anything. It is not part
of the API, so the package does not import it.

Each option is varied once from the defaults, rather than in every combination. To cover a new case (e.g. one a user's
compile report shows), add a line to ``CASES``.
"""

from dataclasses import dataclass
from typing import Any
from typing import Callable
from typing import List
from typing import Tuple

from somegraphspy import LogBase

from .daf_widgets import DafWidgets
from .entries import GeneList
from .entries import InEnvironment
from .entries import InNeighborhood
from .entries import OfTypes
from .entries import SkeletonGenes
from .entries import TopMarkers
from .forms import GraphForm
from .forms import _EditSession
from .properties import UMAP
from .properties import Block
from .properties import FixedSize
from .properties import GeneExpression
from .properties import GlobalFlowOrder
from .properties import IsLateral
from .properties import IsMarker
from .properties import MeanCellsPerMetacell
from .properties import MeanTotalUMIsPerCell
from .properties import MeanTotalUMIsPerMetacell
from .properties import NCells
from .properties import NMetacells
from .properties import TotalUMIs
from .properties import Type
from .tweaks import Dendograms
from .tweaks import GroupsGaps
from .tweaks import Legends
from .tweaks import Margins
from .tweaks import Size
from .tweaks import TicksAngles
from .tweaks import Title

__all__ = ["CompileCase", "CASES", "entry_points"]


@dataclass(frozen=True)
class CompileCase:
    """
    A case of the compile test: its ``name``, the ``storage`` variant of the data (a name in
    ``compile_data.STORAGES``), and how to ``make_form`` from the widgets of the data.
    """

    name: str
    storage: str
    make_form: Callable[[DafWidgets], GraphForm]


def _gene_gene(**arguments: Any) -> Callable[[DafWidgets], GraphForm]:
    # A gene-gene graph of the genes ``A`` and ``B``, with the other ``arguments``.
    return lambda source: source.gene_gene(x_gene="A", y_gene="B", **arguments)


def _genes_heatmap(**arguments: Any) -> Callable[[DafWidgets], GraphForm]:
    # A genes heatmap, with the ``arguments``.
    return lambda source: source.genes_heatmap(**arguments)


#: The cases the workload covers.
CASES: List[CompileCase] = [
    # Gene-gene graphs.
    CompileCase("gene_gene", "files_chain", _gene_gene()),
    CompileCase("gene_gene.blocks", "files_chain", _gene_gene(axis="block")),
    CompileCase("gene_gene.colors.block", "files_chain", _gene_gene(colors=Block())),
    CompileCase("gene_gene.colors.expression", "files_chain", _gene_gene(colors=GeneExpression(gene="C"))),
    CompileCase("gene_gene.colors.none", "files_chain", _gene_gene(colors=None)),
    CompileCase("gene_gene.colors.hidden_legend", "files_chain", _gene_gene(colors=Type(show_legend=False))),
    CompileCase(
        "gene_gene.colors.expression_log2",
        "files_chain",
        _gene_gene(colors=GeneExpression(gene="C", log_base=LogBase.Log2Base)),
    ),
    CompileCase("gene_gene.sizes.total_UMIs", "files_chain", _gene_gene(sizes=TotalUMIs())),
    CompileCase("gene_gene.sizes.mean_UMIs", "files_chain", _gene_gene(sizes=MeanTotalUMIsPerCell())),
    CompileCase("gene_gene.sizes.fixed", "files_chain", _gene_gene(sizes=FixedSize(size=8))),
    CompileCase("gene_gene.sizes.none", "files_chain", _gene_gene(sizes=None)),
    CompileCase("gene_gene.blocks.sizes.metacells", "files_chain", _gene_gene(axis="block", sizes=NMetacells())),
    CompileCase(
        "gene_gene.blocks.sizes.mean_cells", "files_chain", _gene_gene(axis="block", sizes=MeanCellsPerMetacell())
    ),
    CompileCase(
        "gene_gene.blocks.sizes.mean_UMIs",
        "files_chain",
        _gene_gene(axis="block", sizes=MeanTotalUMIsPerMetacell()),
    ),
    CompileCase("gene_gene.hovers", "files_chain", _gene_gene(hovers=[TotalUMIs(), UMAP(coordinate="x")])),
    CompileCase("gene_gene.linear", "files_chain", _gene_gene(log_base=None)),
    CompileCase("gene_gene.log2", "files_chain", _gene_gene(log_base=LogBase.Log2Base)),
    CompileCase("gene_gene.fractions", "files_chain", _gene_gene(percent=False)),
    CompileCase("gene_gene.independent_scales", "files_chain", _gene_gene(same_scale=False)),
    CompileCase("gene_gene.data_range", "files_chain", _gene_gene(maximum_fraction=None)),
    CompileCase("gene_gene.selected_box", "files_chain", _gene_gene(selected_box=(0.0, 0.5, 0.0, 0.5))),
    CompileCase("gene_gene.size", "files_chain", _gene_gene(tweaks=[Size(width=800, height=600)])),
    CompileCase("gene_gene.data_size", "files_chain", _gene_gene(tweaks=[Size(data_width=300, data_height=300)])),
    CompileCase("gene_gene.title", "files_chain", _gene_gene(tweaks=[Title(text="Title")])),
    CompileCase("gene_gene.no_legends", "files_chain", _gene_gene(tweaks=[Legends(is_shown=False)])),
    CompileCase("gene_gene.margins", "files_chain", _gene_gene(tweaks=[Margins(left=20, bottom=20)])),
    CompileCase("gene_gene.ticks_angles", "files_chain", _gene_gene(tweaks=[TicksAngles(horizontal=45)])),
    # Genes heatmaps.
    CompileCase("genes_heatmap", "files_chain", _genes_heatmap()),
    CompileCase("genes_heatmap.blocks", "files_chain", _genes_heatmap(axis="block")),
    CompileCase("genes_heatmap.top_markers", "files_chain", _genes_heatmap(genes=TopMarkers(count=3))),
    CompileCase("genes_heatmap.skeleton", "files_chain", _genes_heatmap(genes=SkeletonGenes())),
    CompileCase("genes_heatmap.gene_list", "files_chain", _genes_heatmap(genes=GeneList(names=["A", "C"]))),
    CompileCase("genes_heatmap.of_types", "files_chain", _genes_heatmap(entries=[OfTypes(types=["T1"])])),
    CompileCase("genes_heatmap.in_neighborhood", "files_chain", _genes_heatmap(entries=[InNeighborhood(block="B1")])),
    CompileCase("genes_heatmap.in_environment", "files_chain", _genes_heatmap(entries=[InEnvironment(block="B1")])),
    CompileCase("genes_heatmap.groups", "files_chain", _genes_heatmap(column_groups=Type())),
    CompileCase(
        "genes_heatmap.subgroups",
        "files_chain",
        _genes_heatmap(column_groups=Type(), column_subgroups=Block()),
    ),
    CompileCase("genes_heatmap.order", "files_chain", _genes_heatmap(column_order=GlobalFlowOrder())),
    CompileCase(
        "genes_heatmap.row_annotations", "files_chain", _genes_heatmap(row_annotations=[IsLateral(), IsMarker()])
    ),
    CompileCase(
        "genes_heatmap.column_annotations",
        "files_chain",
        _genes_heatmap(column_annotations=[Type(), NCells(), Block()]),
    ),
    CompileCase(
        "genes_heatmap.hovers",
        "files_chain",
        _genes_heatmap(row_hovers=[IsMarker()], column_hovers=[TotalUMIs()]),
    ),
    CompileCase(
        "genes_heatmap.groups_gaps",
        "files_chain",
        _genes_heatmap(column_groups=Type(), tweaks=[GroupsGaps(groups=10)]),
    ),
    CompileCase(
        "genes_heatmap.dendograms",
        "files_chain",
        _genes_heatmap(tweaks=[Dendograms(rows_size=40, columns_size=40)]),
    ),
    # A repository in memory.
    CompileCase("memory.gene_gene", "memory", _gene_gene()),
    CompileCase("memory.genes_heatmap", "memory", _genes_heatmap()),
]


def entry_points(form: GraphForm) -> List[Tuple[str, Callable[[], object]]]:
    """
    Every entry point into Julia a user reaches for the ``form``, by name: each format of its graph, its file name, and
    drawing it in an editor. This builds the graph once, as each format of a shown graph converts the graph the form
    kept.
    """
    graph = form.graph()
    return [
        ("fig", lambda: graph.fig),
        ("scripted_json", lambda: graph.scripted_json),
        ("svg", lambda: graph.svg),
        ("png", lambda: graph.png),
        ("html", lambda: graph.html),
        ("standalone_html", lambda: graph.standalone_html),
        ("file_name", form.file_name),
        ("editor", lambda: _draw_in_editor(form)),
    ]


def _draw_in_editor(form: GraphForm) -> None:
    # Draw the form's graph in an editor, as the browser shows it (without a kernel, as the editing tests do).
    session = _EditSession(form.source, form)
    session._show_form()  # pylint: disable=protected-access
    form._poll_redraw(session._redraw)  # pylint: disable=protected-access
