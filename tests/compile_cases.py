"""
The compile test's own cases, beside the package's ``CASES`` (see ``metacellswidgets.compile_cases``). The ``CANARY``
is the one case the workload must never cover, so it always compiles, which shows the test detects compiling at all.
"""

import metacellswidgets as mw
from metacellswidgets.compile_cases import CompileCase

__all__ = ["CANARY", "KNOWN_GAPS"]

#: The case the workload must never cover: sizes by cell counts stored as ``Int8``, which no repository has.
CANARY = CompileCase(
    "canary", "int8_counts", lambda source: source.gene_gene(x_gene="A", y_gene="B", sizes=mw.NCells())
)

#: The cases which still compile, until the workload covers them; it shrinks to empty. A compile shows under the first
#: case which needs it, so covering one may move a gap to a later case. The test fails if a case here stops compiling,
#: so it must then be removed.
KNOWN_GAPS = {
    "gene_gene",
    "gene_gene.blocks",
    "gene_gene.colors.block",
    "gene_gene.colors.expression",
    "gene_gene.data_range",
    "gene_gene.data_size",
    "gene_gene.hovers",
    "gene_gene.margins",
    "gene_gene.selected_box",
    "gene_gene.size",
    "gene_gene.sizes.mean_UMIs",
    "gene_gene.sizes.total_UMIs",
    "gene_gene.ticks_angles",
    "genes_heatmap",
    "genes_heatmap.blocks",
    "genes_heatmap.column_annotations",
    "genes_heatmap.dendograms",
    "genes_heatmap.gene_list",
    "genes_heatmap.groups",
    "genes_heatmap.groups_gaps",
    "genes_heatmap.in_environment",
    "genes_heatmap.in_neighborhood",
    "genes_heatmap.order",
    "genes_heatmap.row_annotations",
    "memory.gene_gene",
    "memory.genes_heatmap",
}
