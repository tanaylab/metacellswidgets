"""
The graphs a form can show. Each graph serves all the kinds of data sources which offer it.

The part of a graph which differs between kinds (e.g. building its base graph from the data) is a dispatched method,
which each kind implements in its own module (see :py:func:`~metacellswidgets.common.implements`).
"""

from typing import Any
from typing import Callable
from typing import Dict
from typing import List
from typing import Sequence
from typing import Tuple
from typing import cast

import metacellsgraphspy as mg
import numpy as np
from dafpy.julia_import import DEFAULT
from dafpy.julia_import import DefaultValue
from ipywidgets import HBox  # type: ignore
from ipywidgets import Label  # type: ignore
from ipywidgets import VBox  # type: ignore
from ipywidgets import Widget  # type: ignore
from metacellsgraphspy import Entries
from plotly.callbacks import BoxSelector  # type: ignore
from plotly.callbacks import LassoSelector  # type: ignore
from somegraphspy import Graph
from somegraphspy import HeatmapGraph
from somegraphspy import LogBase
from somegraphspy import PointsGraph

from .common import _safe_file_name
from .editors import _PERCENT
from .editors import AxisPicker
from .editors import ChoicePicker
from .editors import GeneChoices
from .editors import GenePicker
from .editors import ListEditor
from .editors import LogBasePicker
from .editors import OptionalFractionPicker
from .editors import PropertyPicker
from .editors import ShownProperties
from .entries import EntryFilter
from .entries import EntryFilterPicker
from .entries import GeneSelection
from .entries import GeneSelectionPicker
from .entries import TopMarkers
from .forms import GraphForm
from .properties import IsLateral
from .properties import NCells
from .properties import Property
from .properties import Slot
from .properties import Type
from .properties import _DEFAULT_TYPE_AXIS
from .selections import _box_of
from .selections import _lasso_of
from .selections import _selected_names
from .selections import _selection_data
from .sources import SourceWidgets
from .tweaks import Tweak

__all__: List[str] = [
    "GeneGene",
    "GenesHeatmap",
]

# The choices of the scales of the axes of a gene-gene graph, with their labels.
_SAME_SCALE: Tuple[Tuple[str, bool], ...] = (("Same scale", True), ("Independent scales", False))


# Fail if one of the ``hovers`` shows the same data as another one, or as one of the properties the ``side`` already
# shows (regardless of their look arguments).
def _check_hovers(hovers: Sequence[Property] | None, shown: Sequence[Property | None], side: str) -> None:
    seen = [shown_property for shown_property in shown if shown_property is not None]
    for hover in hovers or []:
        if any(hover.has_same_content(seen_property) for seen_property in seen):
            raise ValueError(f"the hover {hover!r} is already shown on the {side}")
        seen.append(hover)


# The ``axis`` of a form, or else (if it is ``DEFAULT``) the default axis of its ``graph_function``.
def _shown_axis(axis: str | DefaultValue, graph_function: Callable[..., Graph]) -> str:
    return mg.function_default(graph_function, "axis") if isinstance(axis, DefaultValue) else axis


class GeneGene(GraphForm):  # pylint: disable=too-many-instance-attributes
    """
    The expression of ``x_gene`` against ``y_gene``, a point per entry of the ``axis`` (left out, the default of
    ``gene_gene_graph`` of ``metacellsgraphspy``, which is the metacells), on log scale. Both axes use the ``log_base``
    (left out, the default of ``gene_gene_graph``, which is 10), or are linear if it is ``None``. They show the
    fractions as percents if ``percent`` (left out, the default of ``gene_gene_graph``, which is ``True``). If
    ``same_scale``
    (left out, the default of ``gene_gene_graph``, which is ``True``), one unit has the same length on both axes. Both
    axes go from 0 to the ``maximum_fraction`` (left out, the default of ``gene_gene_graph``, which is 0.01), or cover
    the data if it is ``None``. The points are colored
    by the ``colors`` property (left out, see :py:meth:`default_colors`), and sized by the ``sizes`` property (left
    out, see :py:meth:`default_sizes`); either is ``None`` for none. The ``hovers`` properties add lines to the hover
    of each point (left out, there are none).

    Some of the points may be selected, by the ``selected_box`` (the minimal X, maximal X, minimal Y and maximal Y) or
    the ``selected_lasso`` (its vertices), in the units of the data (e.g. gene fractions). At most one of them may be
    given. :py:meth:`selected_names` gives the names of the selected entries.
    """

    graph_type = PointsGraph
    _selection_arguments = frozenset(["selected_box", "selected_lasso"])

    def __init__(
        self,
        source: SourceWidgets,
        *,
        axis: str | DefaultValue = DEFAULT,
        x_gene: str,
        y_gene: str,
        log_base: LogBase | None | DefaultValue = DEFAULT,
        percent: bool | DefaultValue = DEFAULT,
        same_scale: bool | DefaultValue = DEFAULT,
        maximum_fraction: float | None | DefaultValue = DEFAULT,
        colors: Property | None | DefaultValue = DEFAULT,
        sizes: Property | None | DefaultValue = DEFAULT,
        hovers: Sequence[Property] | None = None,
        selected_box: Tuple[float, float, float, float] | None = None,
        selected_lasso: Sequence[Tuple[float, float]] | None = None,
        tweaks: Sequence[Tweak] | None = None,
    ) -> None:
        super().__init__(source, tweaks)
        self.axis = axis
        # While editing, a gene may not be picked yet.
        self.x_gene: str | None = x_gene
        self.y_gene: str | None = y_gene
        self.log_base = log_base
        self.percent = percent
        self.same_scale = same_scale
        self.maximum_fraction = maximum_fraction
        self.colors = colors
        self.sizes = sizes
        self.hovers = None if hovers is None else list(hovers)
        _check_hovers(self.hovers, [self._colors(), self._sizes()], "points")
        if selected_box is not None and selected_lasso is not None:
            raise ValueError("at most one of selected_box and selected_lasso may be given")
        self.selected_box: Tuple[float, float, float, float] | None = (
            None if selected_box is None else (selected_box[0], selected_box[1], selected_box[2], selected_box[3])
        )
        self.selected_lasso: List[Tuple[float, float]] | None = None if selected_lasso is None else list(selected_lasso)

    def selected_names(self) -> List[str]:
        """
        The names of the entries whose points are inside the selection (``selected_box`` or ``selected_lasso``), in the
        order of the points, or an empty list if there is no selection. This uses the graph last shown, unless an
        argument other than the selection changed since, and then it builds the graph again.
        """
        if self.selected_box is None and self.selected_lasso is None:
            return []
        graph = self._selection_graph()
        assert isinstance(graph, PointsGraph)
        return _selected_names(graph, self.selected_box, self.selected_lasso)

    def _on_selection(self, selector: Any) -> None:
        graph = self._kept_graph
        if not isinstance(graph, PointsGraph):
            return
        if isinstance(selector, BoxSelector):
            self.selected_box = _box_of(graph, selector.xrange, selector.yrange)
            self.selected_lasso = None
        elif isinstance(selector, LassoSelector):
            self.selected_lasso = _lasso_of(graph, selector.xs, selector.ys)
            self.selected_box = None

    def _on_deselect(self) -> None:
        self.selected_box = None
        self.selected_lasso = None

    def _colors(self) -> Property | None:
        # The colors of the points: the given ones, or else the default ones.
        return self.default_colors() if isinstance(self.colors, DefaultValue) else self.colors

    def _sizes(self) -> Property | None:
        # The sizes of the points: the given ones, or else the default ones.
        return self.default_sizes() if isinstance(self.sizes, DefaultValue) else self.sizes

    def default_colors(self, axis: str | DefaultValue = DEFAULT) -> Property | None:
        """
        The colors of the points when ``colors`` is left out: the type of each entry, if the data has the ``type`` type
        axis. The entries are of the ``axis`` (by default, the form's).
        """
        axis = self.shown_axis() if isinstance(axis, DefaultValue) else axis
        return Type() if _DEFAULT_TYPE_AXIS in self.source.type_axes(axis) else None

    def default_sizes(self, axis: str | DefaultValue = DEFAULT) -> Property | None:
        """
        The sizes of the points when ``sizes`` is left out: the number of cells of each entry, if the data has it. The
        entries are of the ``axis`` (by default, the form's).
        """
        axis = self.shown_axis() if isinstance(axis, DefaultValue) else axis
        return NCells() if NCells.exists(self.source, axis) else None

    def shown_axis(self) -> str:
        """
        The ``axis``, or the default axis if it is left out.
        """
        return _shown_axis(self.axis, mg.gene_gene_graph)

    def file_name(self) -> str:
        """
        The name of a file holding the graph: the genes and the axis (e.g. ``Foxa2_vs_Eomes.metacells``), without the
        suffix of its format.
        """
        return _safe_file_name(f"{self.x_gene}_vs_{self.y_gene}" + self._axis_file_name_part())

    def editor(self) -> Widget:
        # Every kind of data source offering this graph has genes to pick from.
        genes = cast(GeneChoices, self.source)
        axis = AxisPicker(
            self.source, ["metacell", "block"], self.axis, mg.function_default(mg.gene_gene_graph, "axis")
        )
        x_gene = GenePicker(genes, self.x_gene)
        y_gene = GenePicker(genes, self.y_gene)
        x_gene.correlate_with(y_gene)
        y_gene.correlate_with(x_gene)
        log_base = LogBasePicker(self.log_base, mg.function_default(mg.gene_gene_graph, "log_base"))
        percent = ChoicePicker(_PERCENT, self.percent, mg.function_default(mg.gene_gene_graph, "percent"))
        same_scale = ChoicePicker(_SAME_SCALE, self.same_scale, mg.function_default(mg.gene_gene_graph, "same_scale"))
        maximum_fraction = OptionalFractionPicker(
            "Max", self.maximum_fraction, mg.function_default(mg.gene_gene_graph, "maximum_fraction")
        )
        colors = PropertyPicker(self.source, Slot.COLORS, axis, self.colors, default=self.default_colors)
        sizes = PropertyPicker(self.source, Slot.SIZES, axis, self.sizes, default=self.default_sizes)
        points_shown = ShownProperties()
        hovers: ListEditor[Property] = ListEditor(
            lambda current: PropertyPicker(self.source, Slot.HOVERS, axis, current, shown=points_shown),
            self.hovers,
            title="Hovers",
        )
        points_shown.watch([colors, sizes], hovers, axis)
        self.bind(
            axis=axis,
            x_gene=x_gene,
            y_gene=y_gene,
            log_base=log_base,
            percent=percent,
            same_scale=same_scale,
            maximum_fraction=maximum_fraction,
            colors=colors,
            sizes=sizes,
            hovers=hovers,
        )
        return VBox(
            [
                HBox([Label("Axis"), axis, Label("X"), x_gene, Label("Y"), y_gene]),
                HBox([Label("Log"), log_base, percent, same_scale, maximum_fraction]),
                HBox([Label("Colors"), colors]),
                HBox([Label("Sizes"), sizes]),
                hovers,
            ]
        )

    def fill_slots(self, graph: Graph) -> None:
        assert isinstance(graph, PointsGraph)
        axis = self.shown_axis()
        colors = self._colors()
        if colors is not None:
            colors.fill(self.source, graph.points_colors_vector_fields(), axis)
        sizes = self._sizes()
        if sizes is not None:
            sizes.fill(self.source, graph.points_sizes_vector_fields(), axis)
        for hover_property in self.hovers or []:
            hover_property.fill(self.source, graph.points_entities(), axis)
        if self.selected_box is not None or self.selected_lasso is not None:
            graph.data.selection = _selection_data(self.selected_box, self.selected_lasso)


class GenesHeatmap(GraphForm):  # pylint: disable=too-many-instance-attributes
    """
    The expression of the ``genes`` in each of the ``entries`` of the ``axis``, as the fold factor of each gene from
    its median across the entries. The rows (the genes) and the columns (the entries) may be annotated by properties.

    Left out, the ``axis`` is the default of ``genes_heatmap_graph`` of ``metacellsgraphspy`` (the metacells), the
    ``genes`` are the strongest markers (:py:class:`~metacellswidgets.entries.TopMarkers`), the
    ``entries`` are all of them, and each side's annotations are its defaults: whether each gene is lateral, and the
    type of each entry, each only if the data has it. These are what ``add_genes_heatmap_default_rows_annotations``
    and ``add_genes_heatmap_default_columns_annotations`` of ``metacellsgraphspy`` add.

    An annotation also adds a line to the hover of each cell. The ``row_hovers`` and ``column_hovers`` properties add
    more lines, without annotating (left out, there are none).

    The columns may be grouped by the ``column_groups`` property (e.g. the type), and the groups subgrouped by the
    ``column_subgroups`` property (e.g. the block), which must differ from it and is used only with it. Grouping keeps
    the clustering within each group, and puts gaps between the groups. Left out, the columns are ungrouped.

    The columns may be ordered by the ``column_order`` property (e.g. the global flow order). The clustered columns are
    moved as close to this order as the groups allow. Left out, the clustering alone orders the columns.
    """

    graph_type = HeatmapGraph

    def __init__(
        self,
        source: SourceWidgets,
        *,
        axis: str | DefaultValue = DEFAULT,
        genes: GeneSelection | DefaultValue = DEFAULT,
        entries: Sequence[EntryFilter] | None = None,
        column_groups: Property | None = None,
        column_subgroups: Property | None = None,
        column_order: Property | None = None,
        row_annotations: Sequence[Property] | DefaultValue = DEFAULT,
        column_annotations: Sequence[Property] | DefaultValue = DEFAULT,
        row_hovers: Sequence[Property] | None = None,
        column_hovers: Sequence[Property] | None = None,
        tweaks: Sequence[Tweak] | None = None,
    ) -> None:
        super().__init__(source, tweaks)
        self.axis = axis
        self.genes = genes
        self.entries = None if entries is None else list(entries)
        if (
            column_groups is not None
            and column_subgroups is not None
            and column_groups.has_same_content(column_subgroups)
        ):
            raise ValueError(f"the column subgroups {column_subgroups!r} are the same as the column groups")
        self.column_groups = column_groups
        self.column_subgroups = column_subgroups
        self.column_order = column_order
        self.row_annotations = row_annotations if isinstance(row_annotations, DefaultValue) else list(row_annotations)
        self.column_annotations = (
            column_annotations if isinstance(column_annotations, DefaultValue) else list(column_annotations)
        )
        self.row_hovers = None if row_hovers is None else list(row_hovers)
        self.column_hovers = None if column_hovers is None else list(column_hovers)
        _check_hovers(self.row_hovers, self._row_annotations(), "rows")
        _check_hovers(self.column_hovers, self._column_annotations(), "columns")

    def _row_annotations(self) -> List[Property]:
        # The annotations of the rows: the given ones, or else the default ones.
        if isinstance(self.row_annotations, DefaultValue):
            return self.default_row_annotations()
        return self.row_annotations

    def _column_annotations(self) -> List[Property]:
        # The annotations of the columns: the given ones, or else the default ones.
        if isinstance(self.column_annotations, DefaultValue):
            return self.default_column_annotations()
        return self.column_annotations

    def default_row_annotations(self) -> List[Property]:
        """
        The annotations of the rows (the genes) when ``row_annotations`` is left out: whether each gene is lateral, if
        the data has it.
        """
        return [property_class() for property_class in (IsLateral,) if property_class.exists(self.source, "gene")]

    def default_column_annotations(self, axis: str | DefaultValue = DEFAULT) -> List[Property]:
        """
        The annotations of the columns (the entries) when ``column_annotations`` is left out: the type of each entry,
        if the data has the ``type`` type axis. The entries are of the ``axis`` (by default, the form's).
        """
        axis = self.shown_axis() if isinstance(axis, DefaultValue) else axis
        return [Type()] if _DEFAULT_TYPE_AXIS in self.source.type_axes(axis) else []

    def shown_axis(self) -> str:
        """
        The ``axis``, or the default axis if it is left out.
        """
        return _shown_axis(self.axis, mg.genes_heatmap_graph)

    def file_name(self) -> str:
        """
        The name of a file holding the graph: the selection of the genes, the filters of the entries, and the axis (e.g.
        ``top_100_markers_heatmap_in_neighborhood_B12.blocks``), without the suffix of its format.
        """
        genes = TopMarkers() if isinstance(self.genes, DefaultValue) else self.genes
        parts = [genes.file_name_part(), "heatmap"] + [
            entry_filter.file_name_part() for entry_filter in self.entries or []
        ]
        return _safe_file_name("_".join(parts) + self._axis_file_name_part())

    def selected_genes(self) -> Entries:
        """
        The genes the ``genes`` select (by default, the strongest markers).
        """
        return (TopMarkers() if isinstance(self.genes, DefaultValue) else self.genes).genes(self.source)

    def selected_entries(self) -> np.ndarray | None:
        """
        The mask of the entries which pass all the ``entries`` filters, or ``None`` for all of them.
        """
        mask: np.ndarray | None = None
        for entry_filter in self.entries or []:
            filter_mask = entry_filter.mask(self.source, self.shown_axis())
            mask = filter_mask if mask is None else mask & filter_mask
        return mask

    def editor(self) -> Widget:
        axis = AxisPicker(
            self.source, ["metacell", "block"], self.axis, mg.function_default(mg.genes_heatmap_graph, "axis")
        )
        genes = GeneSelectionPicker(self.source, self.genes)
        entries: ListEditor[EntryFilter] = ListEditor(
            lambda current: EntryFilterPicker(self.source, axis, current), self.entries, title="Filters"
        )
        column_groups = PropertyPicker(self.source, Slot.GROUPS, axis, self.column_groups)
        groups_shown = ShownProperties()
        column_subgroups = PropertyPicker(self.source, Slot.GROUPS, axis, self.column_subgroups, shown=groups_shown)
        groups_shown.watch([column_groups], None, axis)
        subgroups_label = Label("then by")

        # Subgroups are offered only while the columns are grouped.
        def show_subgroups(_change: Dict | None = None) -> None:
            display = None if column_groups.value is not None else "none"
            subgroups_label.layout.display = display
            column_subgroups.layout.display = display

        column_groups.observe(show_subgroups, names="value")
        show_subgroups()
        column_order = PropertyPicker(self.source, Slot.ORDER, axis, self.column_order)
        row_annotations: ListEditor[Property] = ListEditor(
            lambda current: PropertyPicker(self.source, Slot.COLORS, "gene", current),
            self.row_annotations,
            default=self.default_row_annotations(),
            title="Row annotations",
        )
        column_annotations: ListEditor[Property] = ListEditor(
            lambda current: PropertyPicker(self.source, Slot.COLORS, axis, current),
            self.column_annotations,
            axis=axis,
            default=self.default_column_annotations,
            title="Column annotations",
        )
        rows_shown = ShownProperties()
        row_hovers: ListEditor[Property] = ListEditor(
            lambda current: PropertyPicker(self.source, Slot.HOVERS, "gene", current, shown=rows_shown),
            self.row_hovers,
            title="Row hovers",
        )
        rows_shown.watch([row_annotations], row_hovers)
        columns_shown = ShownProperties()
        column_hovers: ListEditor[Property] = ListEditor(
            lambda current: PropertyPicker(self.source, Slot.HOVERS, axis, current, shown=columns_shown),
            self.column_hovers,
            title="Column hovers",
        )
        columns_shown.watch([column_annotations], column_hovers, axis)
        self.bind(
            axis=axis,
            genes=genes,
            entries=entries,
            column_groups=column_groups,
            column_subgroups=column_subgroups,
            column_order=column_order,
            row_annotations=row_annotations,
            column_annotations=column_annotations,
            row_hovers=row_hovers,
            column_hovers=column_hovers,
        )
        return VBox(
            [
                HBox([Label("Axis"), axis, Label("Genes"), genes]),
                HBox(
                    [
                        Label("Group columns by"),
                        column_groups,
                        subgroups_label,
                        column_subgroups,
                        Label("Order columns by"),
                        column_order,
                    ]
                ),
                entries,
                row_annotations,
                column_annotations,
                row_hovers,
                column_hovers,
            ]
        )

    def fill_slots(self, graph: Graph) -> None:
        assert isinstance(graph, HeatmapGraph)
        for row_property in self._row_annotations():
            row_property.fill(
                self.source, graph.rows_annotations_colors_vector_fields(graph.add_rows_annotation()), "gene"
            )
        axis = self.shown_axis()
        if self.column_groups is not None:
            self.column_groups.fill(self.source, graph.columns_groups_vector_data_fields(), axis)
            if self.column_subgroups is not None:
                self.column_subgroups.fill(self.source, graph.columns_subgroups_vector_data_fields(), axis)
        if self.column_order is not None:
            self.column_order.fill(self.source, graph.columns_order_by_vector_data_fields(), axis)
        # The strips below the heatmap are drawn upward from the first, so they are filled in reverse, to read top to
        # bottom in the order of the list.
        for column_property in reversed(self._column_annotations()):
            column_property.fill(
                self.source, graph.columns_annotations_colors_vector_fields(graph.add_columns_annotation()), axis
            )
        for row_hover_property in self.row_hovers or []:
            row_hover_property.fill(self.source, graph.rows_entities(), "gene")
        for column_hover_property in self.column_hovers or []:
            column_hover_property.fill(self.source, graph.columns_entities(), axis)
