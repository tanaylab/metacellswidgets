"""
The ``Daf`` kind of data source: a single ``Daf`` data set of metacells.
"""

from typing import Callable
from typing import Dict
from typing import List
from typing import Sequence
from typing import Tuple

import metacellsgraphspy as mg
import numpy as np
from dafpy import DafReader
from dafpy.julia_import import DEFAULT
from somegraphspy import HeatmapGraph
from somegraphspy import PointsGraph
from somegraphspy import VectorDataSinks

from .common import _name_order
from .common import implements
from .editors import FixedSizeEditor
from .editors import GenePicker
from .editors import NamePicker
from .editors import PickerEditor
from .editors import _GroupedTypesEditor
from .entries import GeneList
from .entries import InEnvironment
from .entries import InNeighborhood
from .entries import OfTypeGroups
from .entries import OfTypes
from .entries import SkeletonGenes
from .entries import TopMarkers
from .forms import Branch
from .forms import graph_menu
from .graphs import GeneGene
from .graphs import GenesHeatmap
from .properties import UMAP
from .properties import Block
from .properties import BooleanMask
from .properties import FixedSize
from .properties import FocusedType
from .properties import GeneExpression
from .properties import GlobalFlowOrder
from .properties import IsLateral
from .properties import IsMarker
from .properties import MeanCellsPerMetacell
from .properties import MeanTotalUMIsPerCell
from .properties import MeanTotalUMIsPerMetacell
from .properties import NCells
from .properties import NMetacells
from .properties import Property
from .properties import TotalUMIs
from .properties import Type
from .properties import TypeGroup
from .properties import _DEFAULT_TYPE_AXIS
from .properties import _shown_type_axis
from .sources import SourceWidgets
from .sources import graph_constructor

__all__: List[str] = [
    "DafWidgets",
]

# The flags shown after the name of a gene, in this order, and the Boolean gene property each stands for.
_GENE_FLAGS = (
    ("L", "is_lateral"),
    ("M", "is_marker"),
    ("T", "is_transcription_factor"),
    ("R", "is_regulator"),
    ("F", "is_forbidden"),
    ("S", "is_skeleton"),
)


def _gene_choice(
    names: np.ndarray, flags: Sequence[Tuple[str, np.ndarray]], index: int, correlation: float | None = None
) -> Tuple[str, str]:
    # The (label, name) of the gene at the ``index``: its name, its ``correlation`` (if any), and its flags (if any).
    name = str(names[index])
    parts = [name]
    if correlation is not None:
        parts.append(f"{correlation:.3f}")
    letters = [flag for flag, mask in flags if mask[index]]
    if letters:
        parts.append(f"({' '.join(letters)})")
    return (" ".join(parts), name)


class DafWidgets(SourceWidgets):
    """
    Interactive graphs of a single ``Daf`` data set of metacells.
    """

    gene_gene = graph_constructor(GeneGene)
    genes_heatmap = graph_constructor(GenesHeatmap)

    #: The tree of the graphs offered, as shown in the menus.
    tree = Branch("Graphs", [GeneGene, GenesHeatmap])

    menu = graph_menu(tree)

    def __init__(self, daf: DafReader) -> None:
        self.daf = daf
        self._gene_choices: Dict[bool, List[Tuple[str, str]]] = {}
        self._boolean_vectors: Dict[str, List[str]] = {}
        self._type_axes_of_axis: Dict[str, List[str]] = {}
        self._type_group_axes_of_type_axis: Dict[str, List[str]] = {}

    def has_axis(self, axis: str) -> bool:
        return self.daf.has_axis(axis)

    def gene_choices(self, *, markers_only: bool = False) -> List[Tuple[str, str]]:
        """
        The (label, name) of each gene, sorted by name, ignoring case. Excluded genes are never included. If ``markers_only``, only the
        marker genes are included. The label is the name followed by the flags of the gene in parentheses: ``L``
        (lateral), ``M`` (marker), ``T`` (transcription factor), ``R`` (regulator), ``F`` (forbidden), ``S``
        (skeleton), e.g. ``Foxa1 (M T R)``. A gene with no flags is labeled by its name alone. A flag the data set
        doesn't have is never shown.
        """
        if markers_only not in self._gene_choices:
            names = self.daf.axis_np_vector("gene")
            is_included = ~self._gene_mask("is_excluded")
            if markers_only:
                is_included &= self._gene_mask("is_marker")
            flags = self._gene_flags()
            choices = [_gene_choice(names, flags, int(index)) for index in np.flatnonzero(is_included)]
            self._gene_choices[markers_only] = sorted(choices, key=lambda choice: _name_order(choice[1]))
        return self._gene_choices[markers_only]

    def has_correlated_genes(self, gene: str) -> bool:
        """
        Whether the data set has the correlations between its marker genes (``correlation_between_markers``), and the
        ``gene`` is a marker.
        """
        return self.daf.has_matrix("gene", "gene", "correlation_between_markers") and any(
            name == gene for _label, name in self.gene_choices(markers_only=True)
        )

    def correlated_gene_choices(
        self, gene: str, *, is_anti_correlated: bool = False, kept: str | None = None
    ) -> List[Tuple[str, str]]:
        """
        The (label, name) of the :py:obj:`~metacellsgraphspy.data_sources.MOST_CORRELATED_GENES_COUNT_FOR_GRAPHS` genes
        most correlated with the ``gene`` (or, if ``is_anti_correlated``, most anti-correlated with it), in descending
        absolute correlation. The label is the name, the correlation and the flags (as in :py:meth:`gene_choices`), e.g.
        ``Foo 0.789 (M R S)``. The ``kept`` gene (if any) is included even if it isn't one of them, in its place by its
        absolute correlation.
        """
        names = self.daf.axis_np_vector("gene")
        correlation_per_gene = mg.get_gene_markers_correlation_vector(self.daf, gene=gene)
        # The ``metacellsgraphspy`` indices are 1-based.
        indices = [
            int(index) - 1
            for index in mg.get_most_correlated_gene_indices(
                self.daf,
                gene=gene,
                genes_count=mg.MOST_CORRELATED_GENES_COUNT_FOR_GRAPHS,
                is_anti_correlated=is_anti_correlated,
            )
        ]
        if kept is not None:
            kept_index = self.daf.axis_dict("gene")[kept]
            if kept_index not in indices:
                indices.append(kept_index)
                indices.sort(key=lambda index: -abs(correlation_per_gene[index]))
        flags = self._gene_flags()
        return [_gene_choice(names, flags, index, correlation_per_gene[index]) for index in indices]

    def boolean_vectors(self, axis: str) -> List[str]:
        """
        The names of the Boolean vector properties of the ``axis``, sorted ignoring case.
        """
        if axis not in self._boolean_vectors:
            self._boolean_vectors[axis] = sorted(
                (name for name in self.daf.vectors_set(axis) if self.daf.get_np_vector(axis, name).dtype == np.bool_),
                key=_name_order,
            )
        return self._boolean_vectors[axis]

    def type_names(self, type_axis: str = "type") -> List[str]:
        """
        The names of the types of the ``type_axis``, sorted ignoring case.
        """
        return sorted((str(name) for name in self.daf.axis_np_vector(type_axis)), key=_name_order)

    def block_names(self) -> List[str]:
        """
        The names of the blocks, in the order of the block axis.
        """
        return [str(name) for name in self.daf.axis_np_vector("block")]

    def _gene_flags(self) -> List[Tuple[str, np.ndarray]]:
        # The flags of the genes which the data set has, each with its Boolean gene property.
        return [(flag, self._gene_mask(name)) for flag, name in _GENE_FLAGS if self.daf.has_vector("gene", name)]

    def _gene_mask(self, name: str) -> np.ndarray:
        # The Boolean gene property with the ``name``, or all false if the data set doesn't have it.
        if not self.daf.has_vector("gene", name):
            return np.zeros(len(self.daf.axis_np_vector("gene")), dtype="bool")
        return np.asarray(self.daf.get_np_vector("gene", name), dtype="bool")

    def type_axes(self, axis: str) -> List[str]:
        """
        The type axes of the entries of the ``axis``, sorted (see ``metacellsgraphspy.get_type_axes``), or none if the
        data set doesn't have the ``axis``.
        """
        if axis not in self._type_axes_of_axis:
            self._type_axes_of_axis[axis] = mg.get_type_axes(self.daf, axis=axis) if self.daf.has_axis(axis) else []
        return self._type_axes_of_axis[axis]

    def type_group_axes(self, type_axis: str) -> List[str]:
        """
        The axes which group the types of the ``type_axis``, sorted (see ``metacellsgraphspy.get_type_group_axes``).
        """
        if type_axis not in self._type_group_axes_of_type_axis:
            self._type_group_axes_of_type_axis[type_axis] = mg.get_type_group_axes(self.daf, type_axis=type_axis)
        return self._type_group_axes_of_type_axis[type_axis]

    def type_group_names(self, type_group_axis: str) -> List[str]:
        """
        The names of the groups of types of the ``type_group_axis``, sorted ignoring case.
        """
        return sorted((str(name) for name in self.daf.axis_np_vector(type_group_axis)), key=_name_order)

    def _grouped_type_axes(self, axis: str) -> List[str]:
        # The type axes of the entries of the ``axis`` whose types have groups.
        return [type_axis for type_axis in self.type_axes(axis) if self.type_group_axes(type_axis)]

    def _has_vectors(self, axis: str, *names: str) -> bool:
        # Whether the ``axis`` exists and has all the vectors with the ``names``.
        return self.daf.has_axis(axis) and all(self.daf.has_vector(axis, name) for name in names)


# A table line of the properties of a bucket: the property, its ``metacellsgraphspy`` fill, and the axes it is offered
# for.
_BucketLine = Tuple[type[Property], Callable[..., None], Tuple[str, ...]]

# The properties which are counts.
_SIZE_PROPERTIES: Sequence[_BucketLine] = (
    (TotalUMIs, mg.fill_total_UMIs, ("metacell", "block")),
    (NCells, mg.fill_n_cells, ("metacell", "block")),
    (NMetacells, mg.fill_n_metacells, ("block",)),
)

# The properties which name a category.
_CATEGORY_PROPERTIES: Sequence[_BucketLine] = ((Block, mg.fill_block, ("metacell",)),)

# The properties which are Boolean flags.
_BOOLEAN_PROPERTIES: Sequence[_BucketLine] = (
    (IsLateral, mg.fill_is_lateral, ("gene",)),
    (IsMarker, mg.fill_is_marker, ("gene",)),
)

# The other properties, which are derived or take arguments, and the axes each is offered for. Each is implemented
# below on its own.
_OTHER_PROPERTIES: Sequence[Tuple[type[Property], Tuple[str, ...]]] = (
    (Type, ("metacell", "block")),
    (TypeGroup, ("metacell", "block")),
    (FocusedType, ("metacell", "block")),
    (GeneExpression, ("metacell", "block")),
    (MeanCellsPerMetacell, ("block",)),
    (MeanTotalUMIsPerMetacell, ("block",)),
    (MeanTotalUMIsPerCell, ("metacell", "block")),
    (BooleanMask, ("metacell", "block")),
    (GlobalFlowOrder, ("metacell", "block")),
    (UMAP, ("metacell", "block")),
    (FixedSize, ("metacell", "block")),
)


def _has_vector(cls: type[Property], source: DafWidgets, axis: str) -> bool:
    return source._has_vectors(axis, cls.property_name)


def _has_category(cls: type[Property], source: DafWidgets, axis: str) -> bool:
    # The palette of a category comes from the axis of the same name (e.g., the ``type`` axis of the types).
    return source._has_vectors(axis, cls.property_name) and source.daf.has_axis(cls.property_name)


# The implementation of ``fill`` for a table line, which calls the line's ``fill`` function, with the look arguments of
# the property.
def _line_fill(fill: Callable[..., None]) -> Callable[[Property, DafWidgets, VectorDataSinks, str], None]:
    def fill_line(self: Property, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
        fill(sinks, source.daf, axis=axis, **self.look_arguments())

    return fill_line


for _property_class, _fill, _axes in (*_SIZE_PROPERTIES, *_BOOLEAN_PROPERTIES):
    implements(_property_class.exists, DafWidgets)(_has_vector)
    implements(_property_class.fill, DafWidgets)(_line_fill(_fill))

for _property_class, _fill, _axes in _CATEGORY_PROPERTIES:
    implements(_property_class.exists, DafWidgets)(_has_category)
    implements(_property_class.fill, DafWidgets)(_line_fill(_fill))


@implements(Type.exists, DafWidgets)
def _has_type(_cls: type, source: DafWidgets, axis: str) -> bool:
    return len(source.type_axes(axis)) > 0


@implements(Type.has_editor, DafWidgets)
def _type_has_editor(_cls: type, source: DafWidgets, axis: str) -> bool:
    # Only a data set whose only type axis is the default one has nothing to pick.
    return source.type_axes(axis) != [_DEFAULT_TYPE_AXIS]


@implements(Type.fill, DafWidgets)
def _fill_type(self: Type, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_category(sinks, source.daf, axis=axis, property=_shown_type_axis(self.type_axis), **self.look_arguments())


@implements(Type.editor, DafWidgets)
def _type_editor(cls: type, source: DafWidgets, axis: str, current: Type | None) -> PickerEditor | None:
    if not Type.has_editor(source, axis):
        return None
    type_axis = _shown_type_axis(DEFAULT if current is None else current.type_axis)
    return PickerEditor(NamePicker(source.type_axes(axis), type_axis), cls)


@implements(TypeGroup.exists, DafWidgets)
def _has_type_group(_cls: type, source: DafWidgets, axis: str) -> bool:
    return len(source._grouped_type_axes(axis)) > 0


@implements(TypeGroup.fill, DafWidgets)
def _fill_type_group(self: TypeGroup, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_category(
        sinks,
        source.daf,
        axis=axis,
        property=self.group_axis,
        via=[_shown_type_axis(self.type_axis)],
        **self.look_arguments(),
    )


@implements(TypeGroup.editor, DafWidgets)
def _type_group_editor(_cls: type, source: DafWidgets, axis: str, current: TypeGroup | None) -> _GroupedTypesEditor:
    return _GroupedTypesEditor(
        type_axes=source._grouped_type_axes(axis),
        group_axes_of=source.type_group_axes,
        group_names_of=None,
        build=lambda type_axis, group_axis, _group: TypeGroup(group_axis, type_axis),
        type_axis=_shown_type_axis(DEFAULT if current is None else current.type_axis),
        group_axis=None if current is None else current.group_axis,
        group=None,
    )


@implements(FocusedType.exists, DafWidgets)
def _has_focused_type(_cls: type, source: DafWidgets, axis: str) -> bool:
    return len(source._grouped_type_axes(axis)) > 0


@implements(FocusedType.fill, DafWidgets)
def _fill_focused_type(self: FocusedType, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_focused_type(
        sinks,
        source.daf,
        axis=axis,
        type_axis=_shown_type_axis(self.type_axis),
        group_axis=self.group_axis,
        group=self.group,
        **self.look_arguments(),
    )


@implements(FocusedType.editor, DafWidgets)
def _focused_type_editor(
    _cls: type, source: DafWidgets, axis: str, current: FocusedType | None
) -> _GroupedTypesEditor:
    return _GroupedTypesEditor(
        type_axes=source._grouped_type_axes(axis),
        group_axes_of=source.type_group_axes,
        group_names_of=source.type_group_names,
        build=lambda type_axis, group_axis, group: FocusedType(group_axis, str(group), type_axis),
        type_axis=_shown_type_axis(DEFAULT if current is None else current.type_axis),
        group_axis=None if current is None else current.group_axis,
        group=None if current is None else current.group,
    )


@implements(GeneExpression.exists, DafWidgets)
def _has_gene_expression(_cls: type, source: DafWidgets, axis: str) -> bool:
    return (
        source.daf.has_axis(axis)
        and source.daf.has_axis("gene")
        and source.daf.has_matrix("gene", axis, "linear_fraction")
    )


@implements(GeneExpression.fill, DafWidgets)
def _fill_gene_expression(self: GeneExpression, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_gene_expression(sinks, source.daf, axis=axis, gene=self.gene, **self.look_arguments())


@implements(GeneExpression.editor, DafWidgets)
def _gene_expression_editor(_cls: type, source: DafWidgets, _axis: str, current: GeneExpression | None) -> PickerEditor:
    return PickerEditor(GenePicker(source, None if current is None else current.gene), GeneExpression)


@implements(FixedSize.editor, DafWidgets)
def _fixed_size_editor(_cls: type, _source: DafWidgets, _axis: str, current: FixedSize | None) -> FixedSizeEditor:
    return FixedSizeEditor(current)


@implements(MeanCellsPerMetacell.exists, DafWidgets)
def _has_mean_cells_per_metacell(_cls: type, source: DafWidgets, axis: str) -> bool:
    return source._has_vectors(axis, "n_cells", "n_metacells")


@implements(MeanCellsPerMetacell.fill, DafWidgets)
def _fill_mean_cells_per_metacell(
    self: MeanCellsPerMetacell, source: DafWidgets, sinks: VectorDataSinks, axis: str
) -> None:
    mg.fill_mean_cells_per_metacell(sinks, source.daf, axis=axis, **self.look_arguments())


@implements(MeanTotalUMIsPerMetacell.exists, DafWidgets)
def _has_mean_total_umis_per_metacell(_cls: type, source: DafWidgets, axis: str) -> bool:
    return source._has_vectors(axis, "total_UMIs", "n_metacells")


@implements(MeanTotalUMIsPerMetacell.fill, DafWidgets)
def _fill_mean_total_umis_per_metacell(
    self: MeanTotalUMIsPerMetacell, source: DafWidgets, sinks: VectorDataSinks, axis: str
) -> None:
    mg.fill_mean_total_UMIs_per_metacell(sinks, source.daf, axis=axis, **self.look_arguments())


@implements(MeanTotalUMIsPerCell.exists, DafWidgets)
def _has_mean_total_umis_per_cell(_cls: type, source: DafWidgets, axis: str) -> bool:
    return source._has_vectors(axis, "total_UMIs", "n_cells")


@implements(MeanTotalUMIsPerCell.fill, DafWidgets)
def _fill_mean_total_umis_per_cell(
    self: MeanTotalUMIsPerCell, source: DafWidgets, sinks: VectorDataSinks, axis: str
) -> None:
    mg.fill_mean_total_UMIs_per_cell(sinks, source.daf, axis=axis, **self.look_arguments())


@implements(BooleanMask.exists, DafWidgets)
def _has_boolean_mask(_cls: type, source: DafWidgets, axis: str) -> bool:
    return source.daf.has_axis(axis) and len(source.boolean_vectors(axis)) > 0


@implements(BooleanMask.fill, DafWidgets)
def _fill_boolean_mask(self: BooleanMask, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_boolean(sinks, source.daf, axis=axis, property=self.name, **self.look_arguments())


@implements(BooleanMask.editor, DafWidgets)
def _boolean_mask_editor(_cls: type, source: DafWidgets, axis: str, current: BooleanMask | None) -> PickerEditor:
    current_name = None if current is None else current.name
    return PickerEditor(NamePicker(source.boolean_vectors(axis), current_name), BooleanMask)


@implements(GlobalFlowOrder.exists, DafWidgets)
def _has_global_flow_order(_cls: type, source: DafWidgets, axis: str) -> bool:
    # The flow order is computed for the default type axis only.
    return _DEFAULT_TYPE_AXIS in source.type_axes(axis) and source._has_vectors(_DEFAULT_TYPE_AXIS, "global_flow_order")


@implements(GlobalFlowOrder.fill, DafWidgets)
def _fill_global_flow_order(_self: GlobalFlowOrder, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_global_flow_order(sinks, source.daf, axis=axis)


@implements(UMAP.exists, DafWidgets)
def _has_umap(_cls: type, source: DafWidgets, axis: str) -> bool:
    return source._has_vectors(axis, "umap_x", "umap_y")


@implements(UMAP.fill, DafWidgets)
def _fill_umap(self: UMAP, source: DafWidgets, sinks: VectorDataSinks, axis: str) -> None:
    mg.fill_umap(sinks, source.daf, axis=axis, coordinate=self.coordinate)


@implements(UMAP.editor, DafWidgets)
def _umap_editor(_cls: type, _source: DafWidgets, _axis: str, current: UMAP | None) -> PickerEditor:
    return PickerEditor(NamePicker(["x", "y"], None if current is None else current.coordinate), UMAP)


@implements(GeneGene.exists, DafWidgets)
def _has_gene_gene(_cls: type, source: DafWidgets) -> bool:
    return any(GeneExpression.exists(source, axis) for axis in ("metacell", "block"))


@implements(GeneGene.base_graph, DafWidgets)
def _gene_gene_base_graph(self: GeneGene, source: DafWidgets) -> PointsGraph:
    assert self.x_gene is not None and self.y_gene is not None
    return mg.gene_gene_graph(
        source.daf,
        axis=self.axis,
        x_gene=self.x_gene,
        y_gene=self.y_gene,
        log_base=self.log_base,
        percent=self.percent,
        same_scale=self.same_scale,
        maximum_fraction=self.maximum_fraction,
    )


@implements(GenesHeatmap.exists, DafWidgets)
def _has_genes_heatmap(_cls: type, source: DafWidgets) -> bool:
    return source.daf.has_axis("gene") and any(
        source.daf.has_axis(axis) and source.daf.has_matrix("gene", axis, "log_linear_fraction")
        for axis in ("metacell", "block")
    )


@implements(GenesHeatmap.base_graph, DafWidgets)
def _genes_heatmap_base_graph(self: GenesHeatmap, source: DafWidgets) -> HeatmapGraph:
    return mg.genes_heatmap_graph(
        source.daf, axis=self.axis, genes=self.selected_genes(), entries=self.selected_entries()
    )


@implements(TopMarkers.exists, DafWidgets)
def _has_top_markers(_cls: type, source: DafWidgets) -> bool:
    return source._has_vectors("gene", "marker_rank")


@implements(TopMarkers.genes, DafWidgets)
def _top_markers_genes(self: TopMarkers, source: DafWidgets) -> mg.Entries:
    return mg.get_top_marker_gene_indices(source.daf, markers_count=self.count)


@implements(SkeletonGenes.exists, DafWidgets)
def _has_skeleton_genes(_cls: type, source: DafWidgets) -> bool:
    return source._has_vectors("gene", "is_skeleton")


@implements(SkeletonGenes.genes, DafWidgets)
def _skeleton_genes_genes(_self: SkeletonGenes, source: DafWidgets) -> mg.Entries:
    return mg.get_skeleton_gene_indices(source.daf)


@implements(GeneList.exists, DafWidgets)
def _has_gene_list(_cls: type, source: DafWidgets) -> bool:
    return source.daf.has_axis("gene")


@implements(GeneList.genes, DafWidgets)
def _gene_list_genes(self: GeneList, _source: DafWidgets) -> mg.Entries:
    return self.names


@implements(OfTypes.exists, DafWidgets)
def _has_of_types(_cls: type, source: DafWidgets, axis: str) -> bool:
    return len(source.type_axes(axis)) > 0


@implements(OfTypes.mask, DafWidgets)
def _of_types_mask(self: OfTypes, source: DafWidgets, axis: str) -> np.ndarray:
    return mg.get_is_in_categories_vector(
        source.daf, axis=axis, property=_shown_type_axis(self.type_axis), categories=self.types
    )


@implements(OfTypeGroups.exists, DafWidgets)
def _has_of_type_groups(_cls: type, source: DafWidgets, axis: str) -> bool:
    return len(source._grouped_type_axes(axis)) > 0


@implements(OfTypeGroups.mask, DafWidgets)
def _of_type_groups_mask(self: OfTypeGroups, source: DafWidgets, axis: str) -> np.ndarray:
    return mg.get_is_in_categories_vector(
        source.daf,
        axis=axis,
        property=self.group_axis,
        via=[_shown_type_axis(self.type_axis)],
        categories=self.groups,
    )


@implements(InNeighborhood.exists, DafWidgets)
def _has_in_neighborhood(_cls: type, source: DafWidgets, axis: str) -> bool:
    return (
        source.daf.has_axis("block")
        and source.daf.has_matrix("block", "block", "is_in_neighborhood")
        and (axis == "block" or source._has_vectors(axis, "block"))
    )


@implements(InNeighborhood.mask, DafWidgets)
def _in_neighborhood_mask(self: InNeighborhood, source: DafWidgets, axis: str) -> np.ndarray:
    return mg.get_is_in_neighborhood_vector(source.daf, axis=axis, block=self.block)


@implements(InEnvironment.exists, DafWidgets)
def _has_in_environment(_cls: type, source: DafWidgets, axis: str) -> bool:
    return (
        axis == "metacell"
        and source.daf.has_axis("metacell")
        and source.daf.has_axis("block")
        and source.daf.has_matrix("metacell", "block", "is_in_environment")
    )


@implements(InEnvironment.mask, DafWidgets)
def _in_environment_mask(self: InEnvironment, source: DafWidgets, axis: str) -> np.ndarray:
    return mg.get_is_in_environment_vector(source.daf, axis=axis, block=self.block)


for _property_class, _fill, _axes in (*_SIZE_PROPERTIES, *_CATEGORY_PROPERTIES, *_BOOLEAN_PROPERTIES):
    for _axis in _axes:
        DafWidgets.register_properties(axis=_axis, properties=[_property_class])

for _property_class, _axes in _OTHER_PROPERTIES:
    for _axis in _axes:
        DafWidgets.register_properties(axis=_axis, properties=[_property_class])
