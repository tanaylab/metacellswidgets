"""
The cases the compile test runs: graphs with their options, each on a storage variant of the data (see
``compile_data``). The precompiled workloads must cover every case in ``CASES``, so none of them compiles anything. The
``CANARY`` is the one case they must never cover, so it always compiles, which shows the test detects compiling at all.

Each option is varied once from the defaults, rather than in every combination. To cover a new case (e.g. one a user's
compile report shows), add a line to ``CASES``.
"""

from dataclasses import dataclass
from typing import Any
from typing import Callable
from typing import List

import metacellswidgets as mw
from metacellswidgets.forms import GraphForm

__all__ = ["CompileCase", "CASES", "CANARY", "KNOWN_GAPS"]


@dataclass(frozen=True)
class CompileCase:
    """
    A case of the compile test: its ``name``, the ``storage`` variant of the data (a name in
    ``compile_data.STORAGES``), and how to ``make_form`` from the widgets of the data.
    """

    name: str
    storage: str
    make_form: Callable[[mw.DafWidgets], GraphForm]


def _gene_gene(**arguments: Any) -> Callable[[mw.DafWidgets], GraphForm]:
    # A gene-gene graph of the genes ``A`` and ``B``, with the other ``arguments``.
    return lambda source: source.gene_gene(x_gene="A", y_gene="B", **arguments)


def _genes_heatmap(**arguments: Any) -> Callable[[mw.DafWidgets], GraphForm]:
    # A genes heatmap, with the ``arguments``.
    return lambda source: source.genes_heatmap(**arguments)


#: The cases the workloads must cover.
CASES: List[CompileCase] = [
    # Gene-gene graphs.
    CompileCase("gene_gene", "files_chain", _gene_gene()),
    CompileCase("gene_gene.blocks", "files_chain", _gene_gene(axis="block")),
    CompileCase("gene_gene.colors.block", "files_chain", _gene_gene(colors=mw.Block())),
    CompileCase("gene_gene.colors.expression", "files_chain", _gene_gene(colors=mw.GeneExpression(gene="C"))),
    CompileCase("gene_gene.colors.none", "files_chain", _gene_gene(colors=None)),
    CompileCase("gene_gene.colors.hidden_legend", "files_chain", _gene_gene(colors=mw.Type(show_legend=False))),
    CompileCase(
        "gene_gene.colors.expression_log2",
        "files_chain",
        _gene_gene(colors=mw.GeneExpression(gene="C", log_base=mw.LogBase.Log2Base)),
    ),
    CompileCase("gene_gene.sizes.total_UMIs", "files_chain", _gene_gene(sizes=mw.TotalUMIs())),
    CompileCase("gene_gene.sizes.mean_UMIs", "files_chain", _gene_gene(sizes=mw.MeanTotalUMIsPerCell())),
    CompileCase("gene_gene.sizes.fixed", "files_chain", _gene_gene(sizes=mw.FixedSize(size=8))),
    CompileCase("gene_gene.sizes.none", "files_chain", _gene_gene(sizes=None)),
    CompileCase("gene_gene.blocks.sizes.metacells", "files_chain", _gene_gene(axis="block", sizes=mw.NMetacells())),
    CompileCase(
        "gene_gene.blocks.sizes.mean_cells", "files_chain", _gene_gene(axis="block", sizes=mw.MeanCellsPerMetacell())
    ),
    CompileCase(
        "gene_gene.blocks.sizes.mean_UMIs",
        "files_chain",
        _gene_gene(axis="block", sizes=mw.MeanTotalUMIsPerMetacell()),
    ),
    CompileCase("gene_gene.hovers", "files_chain", _gene_gene(hovers=[mw.TotalUMIs(), mw.UMAP(coordinate="x")])),
    CompileCase("gene_gene.linear", "files_chain", _gene_gene(log_base=None)),
    CompileCase("gene_gene.log2", "files_chain", _gene_gene(log_base=mw.LogBase.Log2Base)),
    CompileCase("gene_gene.fractions", "files_chain", _gene_gene(percent=False)),
    CompileCase("gene_gene.independent_scales", "files_chain", _gene_gene(same_scale=False)),
    CompileCase("gene_gene.data_range", "files_chain", _gene_gene(maximum_fraction=None)),
    CompileCase("gene_gene.selected_box", "files_chain", _gene_gene(selected_box=(0.0, 0.5, 0.0, 0.5))),
    CompileCase("gene_gene.size", "files_chain", _gene_gene(tweaks=[mw.Size(width=800, height=600)])),
    CompileCase("gene_gene.data_size", "files_chain", _gene_gene(tweaks=[mw.Size(data_width=300, data_height=300)])),
    CompileCase("gene_gene.title", "files_chain", _gene_gene(tweaks=[mw.Title(text="Title")])),
    CompileCase("gene_gene.no_legends", "files_chain", _gene_gene(tweaks=[mw.Legends(is_shown=False)])),
    CompileCase("gene_gene.margins", "files_chain", _gene_gene(tweaks=[mw.Margins(left=20, bottom=20)])),
    CompileCase("gene_gene.ticks_angles", "files_chain", _gene_gene(tweaks=[mw.TicksAngles(horizontal=45)])),
    # Genes heatmaps.
    CompileCase("genes_heatmap", "files_chain", _genes_heatmap()),
    CompileCase("genes_heatmap.blocks", "files_chain", _genes_heatmap(axis="block")),
    CompileCase("genes_heatmap.top_markers", "files_chain", _genes_heatmap(genes=mw.TopMarkers(count=3))),
    CompileCase("genes_heatmap.skeleton", "files_chain", _genes_heatmap(genes=mw.SkeletonGenes())),
    CompileCase("genes_heatmap.gene_list", "files_chain", _genes_heatmap(genes=mw.GeneList(names=["A", "C"]))),
    CompileCase("genes_heatmap.of_types", "files_chain", _genes_heatmap(entries=[mw.OfTypes(types=["T1"])])),
    CompileCase(
        "genes_heatmap.in_neighborhood", "files_chain", _genes_heatmap(entries=[mw.InNeighborhood(block="B1")])
    ),
    CompileCase("genes_heatmap.in_environment", "files_chain", _genes_heatmap(entries=[mw.InEnvironment(block="B1")])),
    CompileCase("genes_heatmap.groups", "files_chain", _genes_heatmap(column_groups=mw.Type())),
    CompileCase(
        "genes_heatmap.subgroups",
        "files_chain",
        _genes_heatmap(column_groups=mw.Type(), column_subgroups=mw.Block()),
    ),
    CompileCase("genes_heatmap.order", "files_chain", _genes_heatmap(column_order=mw.GlobalFlowOrder())),
    CompileCase(
        "genes_heatmap.row_annotations", "files_chain", _genes_heatmap(row_annotations=[mw.IsLateral(), mw.IsMarker()])
    ),
    CompileCase(
        "genes_heatmap.column_annotations",
        "files_chain",
        _genes_heatmap(column_annotations=[mw.Type(), mw.NCells(), mw.Block()]),
    ),
    CompileCase(
        "genes_heatmap.hovers",
        "files_chain",
        _genes_heatmap(row_hovers=[mw.IsMarker()], column_hovers=[mw.TotalUMIs()]),
    ),
    CompileCase(
        "genes_heatmap.groups_gaps",
        "files_chain",
        _genes_heatmap(column_groups=mw.Type(), tweaks=[mw.GroupsGaps(groups=10)]),
    ),
    CompileCase(
        "genes_heatmap.dendograms",
        "files_chain",
        _genes_heatmap(tweaks=[mw.Dendograms(rows_size=40, columns_size=40)]),
    ),
    # A repository in memory.
    CompileCase("memory.gene_gene", "memory", _gene_gene()),
    CompileCase("memory.genes_heatmap", "memory", _genes_heatmap()),
]

#: The case the workloads must never cover: sizes by cell counts stored as ``Int8``, which no repository has.
CANARY = CompileCase("canary", "int8_counts", _gene_gene(sizes=mw.NCells()))

#: The cases which still compile, until the workloads cover them; it shrinks to empty. A compile shows under the first
#: case which needs it, so covering one may move a gap to a later case. The test fails if a case here stops compiling,
#: so it must then be removed.
KNOWN_GAPS = {
    "gene_gene",
    "gene_gene.blocks",
    "gene_gene.blocks.sizes.mean_cells",
    "gene_gene.blocks.sizes.mean_UMIs",
    "gene_gene.blocks.sizes.metacells",
    "gene_gene.colors.block",
    "gene_gene.colors.expression",
    "gene_gene.colors.expression_log2",
    "gene_gene.colors.hidden_legend",
    "gene_gene.colors.none",
    "gene_gene.data_range",
    "gene_gene.data_size",
    "gene_gene.fractions",
    "gene_gene.hovers",
    "gene_gene.independent_scales",
    "gene_gene.linear",
    "gene_gene.log2",
    "gene_gene.margins",
    "gene_gene.no_legends",
    "gene_gene.selected_box",
    "gene_gene.size",
    "gene_gene.sizes.fixed",
    "gene_gene.sizes.mean_UMIs",
    "gene_gene.sizes.none",
    "gene_gene.sizes.total_UMIs",
    "gene_gene.ticks_angles",
    "gene_gene.title",
    "genes_heatmap",
    "genes_heatmap.blocks",
    "genes_heatmap.column_annotations",
    "genes_heatmap.dendograms",
    "genes_heatmap.gene_list",
    "genes_heatmap.groups",
    "genes_heatmap.groups_gaps",
    "genes_heatmap.hovers",
    "genes_heatmap.in_environment",
    "genes_heatmap.of_types",
    "genes_heatmap.order",
    "genes_heatmap.row_annotations",
    "genes_heatmap.subgroups",
    "memory.gene_gene",
    "memory.genes_heatmap",
}
