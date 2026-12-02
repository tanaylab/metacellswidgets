"""
Selections of entries: which entries each side of a graph shows, such as the genes of the rows of a heatmap and the
metacells of its columns.

A gene selection (e.g., ``TopMarkers(count=100)``) picks the genes. An entry filter (e.g., ``OfTypes(types=["T1"])``)
picks some of the entries of an axis; a list of filters picks the entries which pass all of them. Like a property,
each holds the values of its arguments, so a form can write it back into the code of its cell. Whether a data source
has it, and its value, are implemented separately for each kind of data source. Each is a thin wrapper over a data
source of ``metacellsgraphspy`` (e.g., ``get_is_in_categories_vector``), so a graph shown with them is the same as a
script calling these data sources.
"""

from typing import Any
from typing import Callable
from typing import Dict
from typing import List
from typing import Protocol
from typing import Sequence
from typing import Type
from typing import cast

import metacellsgraphspy as mg
import numpy as np
from dafpy.julia_import import DEFAULT
from dafpy.julia_import import DefaultValue
from ipywidgets import HTML  # type: ignore
from ipywidgets import IntText  # type: ignore
from ipywidgets import Layout  # type: ignore
from ipywidgets import Widget  # type: ignore

from .common import Arguments
from .common import _give_own_dispatchers
from .common import _snake_case
from .editors import ArgumentsEditor
from .editors import AxisPicker
from .editors import ClassPicker
from .editors import ComboPicker
from .editors import GeneChoices
from .editors import GenePicker
from .editors import ListEditor
from .editors import NamePicker
from .editors import PickerEditor
from .editors import PickerRow
from .editors import _mark_default
from .editors import _only_or
from .properties import _given_type_axis
from .properties import _shown_type_axis
from .sources import SourceWidgets

__all__: List[str] = [
    "BlockNames",
    "EntryFilter",
    "EntryFilterPicker",
    "GeneList",
    "GeneSelection",
    "GeneSelectionPicker",
    "InEnvironment",
    "InNeighborhood",
    "OfTypeGroups",
    "OfTypes",
    "SkeletonGenes",
    "TopMarkers",
    "TypeNames",
]


class TypeNames(Protocol):  # pylint: disable=too-few-public-methods
    """
    A data source which can list the names of its types, for picking some of them.
    """

    def type_names(self, type_axis: str = "type") -> List[str]:
        """
        The names of the types of the ``type_axis``, sorted ignoring case.
        """


class BlockNames(Protocol):  # pylint: disable=too-few-public-methods
    """
    A data source which can list the names of its blocks, for picking one of them.
    """

    def block_names(self) -> List[str]:
        """
        The names of the blocks, in the order of the block axis.
        """


class GeneSelection(Arguments):
    """
    The base class of the selections of genes. Its instance holds the values of its arguments (see
    :py:class:`~metacellswidgets.common.Arguments`). A selection class must derive directly from this class.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _give_own_dispatchers(cls, GeneSelection, ("exists", "genes"))

    @classmethod
    def exists(cls, source: SourceWidgets) -> bool:  # pylint: disable=unused-argument
        """
        Whether the ``source`` has the data of the selection. Each kind of data source implements this for the
        selections it supports; for any other, the selection does not exist.
        """
        return False

    @classmethod
    def editor(
        cls, source: SourceWidgets, current: "GeneSelection | None"  # pylint: disable=unused-argument
    ) -> Widget | None:
        """
        A widget for editing the selection's arguments, starting from the ``current`` selection (if any). Its ``value``
        is the selection, or ``None`` while the arguments are incomplete. A selection without arguments has no editor.
        """
        return None

    def genes(self, source: SourceWidgets) -> mg.Entries:
        """
        The selected genes of the ``source``, to pass as the ``genes`` of a data source. Each kind of data source
        implements this for the selections it supports; for any other, this is an error.
        """
        raise TypeError(f"{type(self).__name__}.genes is not implemented for: {type(source).__name__}")

    def file_name_part(self) -> str:
        """
        The part of the file name of a graph which names the selection (see
        :py:meth:`~metacellswidgets.forms.GraphForm.file_name`). By default it is the name of the class in snake case
        (e.g. ``skeleton_genes``). A selection may override this to include its arguments.
        """
        return _snake_case(type(self).__name__)


class EntryFilter(Arguments):
    """
    The base class of the filters of the entries of an axis. Its instance holds the values of its arguments (see
    :py:class:`~metacellswidgets.common.Arguments`). A filter class must derive directly from this class.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        _give_own_dispatchers(cls, EntryFilter, ("exists", "mask"))

    @classmethod
    def exists(cls, source: SourceWidgets, axis: str) -> bool:  # pylint: disable=unused-argument
        """
        Whether the ``source`` has the data of the filter for the entries of the ``axis``. Each kind of data source
        implements this for the filters it supports; for any other, the filter does not exist.
        """
        return False

    @classmethod
    def editor(
        cls, source: SourceWidgets, axis: str, current: "EntryFilter | None"  # pylint: disable=unused-argument
    ) -> Widget | None:
        """
        A widget for editing the filter's arguments for the entries of the ``axis`` of the ``source``, starting from the
        ``current`` filter (if any). Its ``value`` is the filter, or ``None`` while the arguments are incomplete. A
        filter without arguments has no editor.
        """
        return None

    def mask(self, source: SourceWidgets, axis: str) -> np.ndarray:
        """
        Whether each entry of the ``axis`` of the ``source`` passes the filter, to combine with other filters (by
        ``&``) and pass as the ``entries`` of a data source. Each kind of data source implements this for the filters
        it supports; for any other, this is an error.
        """
        raise TypeError(f"{type(self).__name__}.mask is not implemented for: {type(source).__name__}")

    def on_axis(self, source: SourceWidgets, axis: str) -> "EntryFilter | None":
        """
        What the filter becomes for the entries of another ``axis`` of the ``source``: by default, itself if it exists
        there, and nothing otherwise.
        """
        return self if type(self).exists(source, axis) else None

    def file_name_part(self) -> str:
        """
        The part of the file name of a graph which names the filter (see
        :py:meth:`~metacellswidgets.forms.GraphForm.file_name`). By default it is the name of the class in snake case.
        A filter may override this to include its arguments (e.g. ``in_neighborhood_B12``).
        """
        return _snake_case(type(self).__name__)


class TopMarkers(GeneSelection):
    """
    The ``count`` strongest marker genes. This is the default selection of the genes.
    """

    def __init__(self, count: int = mg.TOP_MARKERS_COUNT_FOR_GRAPHS) -> None:
        self.count = count

    def file_name_part(self) -> str:
        return f"top_{self.count}_markers"

    @classmethod
    def editor(cls, source: SourceWidgets, current: GeneSelection | None) -> Widget:
        assert current is None or isinstance(current, TopMarkers)
        return _CountEditor(TopMarkers() if current is None else current)


class _CountEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a ``TopMarkers``: the number of genes. A number below one is incomplete. The tooltip gives the default.

    def __init__(self, current: TopMarkers) -> None:
        super().__init__()
        self._default_count = TopMarkers().count
        self._count = IntText(value=current.count, layout=Layout(width="6em"))
        # The frontend shows no tooltip of a ``Label`` or of an ``IntText``, only an HTML ``title``, so the label has it.
        self.children = [
            HTML(f'<span title="default: {self._default_count}">Count</span>'),  # NOT F-STRING
            self._count,
        ]
        self._update_value()
        self._count.observe(self._on_change, names="value")

    def _on_change(self, _change: Dict) -> None:
        self._update_value()

    def _update_value(self) -> None:
        # The border changes before the value, whose observers may take a while.
        count = int(self._count.value)
        _mark_default(self._count, count == self._default_count)
        self.value = TopMarkers(count) if count > 0 else None
        self.is_blank = False


class SkeletonGenes(GeneSelection):
    """
    The skeleton genes, which the blocks were computed from.
    """


class GeneList(GeneSelection):
    """
    The genes with the ``names``, in this order.
    """

    def __init__(self, names: Sequence[str]) -> None:
        self.names = list(names)

    def file_name_part(self) -> str:
        return "listed_genes"

    @classmethod
    def editor(cls, source: SourceWidgets, current: GeneSelection | None) -> Widget:
        assert current is None or isinstance(current, GeneList)
        genes = cast(GeneChoices, source)
        return _NamesEditor(
            lambda name: PickerRow(GenePicker(genes, name)),
            None if current is None else current.names,
            GeneList,
            title="Genes",
        )


class _NamesEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    # The editor of a selection or a filter whose argument is a list of names: a list of rows, each picking a name. An
    # empty list is incomplete.

    def __init__(
        self,
        make_row: Callable[[str | None], ArgumentsEditor],
        current: Sequence[str] | None,
        build: Callable[[List[str]], Arguments],
        *,
        title: str,
    ) -> None:
        super().__init__()
        self._build = build
        self._names = ListEditor(make_row, list(current or []), title=title)
        self.children = [self._names]
        self._update_value()
        self._names.observe(self._on_change, names="value")

    def _on_change(self, _change: Dict) -> None:
        self._update_value()

    def _update_value(self) -> None:
        names = self._names.value or []
        self.value = self._build(names) if names else None
        self.is_blank = False


class OfTypes(EntryFilter):
    """
    The entries whose type is one of the ``types`` of the ``type_axis`` (see ``metacellsgraphspy.get_type_axes``), by
    default the ``type`` axis.
    """

    def __init__(self, types: Sequence[str], type_axis: str | DefaultValue = DEFAULT) -> None:
        self.types = list(types)
        self.type_axis = _given_type_axis(type_axis)

    def file_name_part(self) -> str:
        return _names_file_name_part(self.types, "types")

    @classmethod
    def editor(cls, source: SourceWidgets, axis: str, current: EntryFilter | None) -> Widget:
        assert current is None or isinstance(current, OfTypes)
        type_names = cast(TypeNames, source).type_names
        return _TypeNamesEditor(
            type_axes=source.type_axes(axis),
            group_axes_of=None,
            names_of=type_names,
            build=lambda type_axis, _group_axis, names: OfTypes(names, type_axis),
            type_axis=_shown_type_axis(DEFAULT if current is None else current.type_axis),
            group_axis=None,
            names=None if current is None else current.types,
            title="Types",
        )


class OfTypeGroups(EntryFilter):
    """
    The entries whose type is in one of the ``groups`` of the ``group_axis``, which groups the types of the
    ``type_axis`` (see ``metacellsgraphspy.get_type_group_axes``), by default the ``type`` axis.
    """

    def __init__(self, groups: Sequence[str], group_axis: str, type_axis: str | DefaultValue = DEFAULT) -> None:
        self.groups = list(groups)
        self.group_axis = group_axis
        self.type_axis = _given_type_axis(type_axis)

    def file_name_part(self) -> str:
        return _names_file_name_part(self.groups, self.group_axis)

    @classmethod
    def editor(cls, source: SourceWidgets, axis: str, current: EntryFilter | None) -> Widget:
        assert current is None or isinstance(current, OfTypeGroups)
        return _TypeNamesEditor(
            type_axes=[type_axis for type_axis in source.type_axes(axis) if source.type_group_axes(type_axis)],
            group_axes_of=source.type_group_axes,
            names_of=source.type_group_names,
            build=lambda type_axis, group_axis, names: OfTypeGroups(names, str(group_axis), type_axis),
            type_axis=_shown_type_axis(DEFAULT if current is None else current.type_axis),
            group_axis=None if current is None else current.group_axis,
            names=None if current is None else current.groups,
            title="Type groups",
        )


def _names_file_name_part(names: Sequence[str], counted: str) -> str:
    # The part of a file name naming the filter of the entries by the ``names``: up to two are named; more are counted,
    # as ``of_<count>_<counted>``.
    if len(names) <= 2:
        return "of_" + "_".join(names)
    return f"of_{len(names)}_{counted}"


class _TypeNamesEditor(
    ArgumentsEditor
):  # pylint: disable=too-many-ancestors,abstract-method,too-many-instance-attributes
    # The editor of a filter of the entries by the names of their types, or of the groups of their types: a type axis of
    # the ``type_axes``, given ``group_axes_of``, one of the group axes of it, and a list of the names of the group axis
    # (or of the type axis). Each starts with its current one (if any). An axis is shown only if it has several options,
    # and a single option is picked. Changing an axis keeps the picked names the new axis has. The ``build`` function
    # makes the filter from the picked type axis, group axis (``None`` without ``group_axes_of``) and names. An empty
    # list is incomplete.

    def __init__(
        self,
        *,
        type_axes: Sequence[str],
        group_axes_of: Callable[[str], Sequence[str]] | None,
        names_of: Callable[[str], Sequence[str]],
        build: Callable[[str, str | None, List[str]], Arguments],
        type_axis: str | None,
        group_axis: str | None,
        names: Sequence[str] | None,
        title: str,
    ) -> None:
        super().__init__()
        self._type_axes = type_axes
        self._group_axes_of = group_axes_of
        self._names_of = names_of
        self._build = build
        self._title = title
        self._names = list(names or [])
        self._type_axis_picker = NamePicker(type_axes, _only_or(type_axes, type_axis))
        self._type_axis_picker.observe(self._on_type_axis_change, names="value")
        self._group_axes: Sequence[str] = ()
        self._group_axis_picker: NamePicker | None = None
        self._names_editor: ListEditor | None = None
        self._show_group_axes(group_axis)

    def _show_group_axes(self, group_axis: str | None) -> None:
        # Offer the group axes of the picked type axis (if this filters by groups), starting with the ``group_axis`` (if
        # it is one of them).
        if self._group_axis_picker is not None:
            self._group_axis_picker.unobserve(self._on_group_axis_change, names="value")
            self._group_axis_picker = None
        type_axis = self._type_axis_picker.value
        if self._group_axes_of is not None:
            self._group_axes = () if type_axis is None else self._group_axes_of(type_axis)
            self._group_axis_picker = NamePicker(self._group_axes, _only_or(self._group_axes, group_axis))
            self._group_axis_picker.observe(self._on_group_axis_change, names="value")
        self._show_names()

    def _show_names(self) -> None:
        # Offer the names of the picked axis, keeping the picked names it has.
        if self._names_editor is not None:
            self._names_editor.unobserve(self._on_names_change, names="value")
            self._names_editor = None
        names_axis = self._type_axis_picker.value
        if self._group_axis_picker is not None:
            names_axis = self._group_axis_picker.value
        if names_axis is not None:
            options = list(self._names_of(names_axis))
            self._names = [name for name in self._names if name in options]
            self._names_editor = ListEditor(
                lambda name: PickerRow(ComboPicker(options, name, placeholder=names_axis)),
                list(self._names),
                title=self._title,
            )
            self._names_editor.observe(self._on_names_change, names="value")
        self._update()

    def _update(self) -> None:
        # Show the axes which have several options and the list of names, and make the filter once a name is picked.
        children: List[Widget] = []
        if len(self._type_axes) > 1:
            children.append(self._type_axis_picker)
        if self._group_axis_picker is not None and len(self._group_axes) > 1:
            children.append(self._group_axis_picker)
        if self._names_editor is not None:
            children.append(self._names_editor)
        self.children = children
        type_axis = self._type_axis_picker.value
        group_axis = None if self._group_axis_picker is None else self._group_axis_picker.value
        if type_axis is None or not self._names or (self._group_axes_of is not None and group_axis is None):
            self.value = None
        else:
            self.value = self._build(type_axis, group_axis, list(self._names))
        self.is_blank = False

    def _on_type_axis_change(self, _change: Dict) -> None:
        group_axis = None if self._group_axis_picker is None else self._group_axis_picker.value
        self._show_group_axes(group_axis)

    def _on_group_axis_change(self, _change: Dict) -> None:
        self._show_names()

    def _on_names_change(self, _change: Dict) -> None:
        assert self._names_editor is not None
        self._names = list(self._names_editor.value or [])
        self._update()


class InNeighborhood(EntryFilter):
    """
    The entries in the neighborhood of the ``block``: its blocks, or the metacells of its blocks.
    """

    def __init__(self, block: str) -> None:
        self.block = block

    def file_name_part(self) -> str:
        return f"in_neighborhood_{self.block}"

    @classmethod
    def editor(cls, source: SourceWidgets, _axis: str, current: EntryFilter | None) -> Widget:
        assert current is None or isinstance(current, InNeighborhood)
        block_names = cast(BlockNames, source).block_names()
        return PickerEditor(
            ComboPicker(block_names, None if current is None else current.block, placeholder="Block"), InNeighborhood
        )


class InEnvironment(EntryFilter):
    """
    The metacells in the environment of the ``block``. On the block axis, this becomes the neighborhood of the
    ``block`` (see :py:class:`InNeighborhood`), since an environment is a set of metacells.
    """

    def __init__(self, block: str) -> None:
        self.block = block

    def file_name_part(self) -> str:
        return f"in_environment_{self.block}"

    @classmethod
    def editor(cls, source: SourceWidgets, _axis: str, current: EntryFilter | None) -> Widget:
        assert current is None or isinstance(current, InEnvironment)
        block_names = cast(BlockNames, source).block_names()
        return PickerEditor(
            ComboPicker(block_names, None if current is None else current.block, placeholder="Block"), InEnvironment
        )

    def on_axis(self, source: SourceWidgets, axis: str) -> EntryFilter | None:
        if axis == "block":
            return InNeighborhood(self.block).on_axis(source, axis)
        return super().on_axis(source, axis)


# The selections of genes and the filters of entries, in the order they are offered.
_GENE_SELECTIONS: Sequence[Type[GeneSelection]] = (GeneList, SkeletonGenes, TopMarkers)
_ENTRY_FILTERS: Sequence[Type[EntryFilter]] = (InEnvironment, InNeighborhood, OfTypeGroups, OfTypes)


class GeneSelectionPicker(ClassPicker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick a selection of the genes of the ``source``, starting with the ``current`` one. The choices are the selections
    the source has. While the ``current`` one is ``DEFAULT`` and nothing is picked, the default
    (:py:class:`TopMarkers`) is shown, and the ``value`` is ``DEFAULT``.
    """

    def __init__(self, source: SourceWidgets, current: None | GeneSelection | DefaultValue = DEFAULT) -> None:
        super().__init__(default=TopMarkers())
        self._source = source
        self._show([choice for choice in _GENE_SELECTIONS if choice.exists(source)], current)

    def _editor_of(self, choice: Type[Arguments], current: Arguments | None) -> ArgumentsEditor | None:
        assert issubclass(choice, GeneSelection)
        assert current is None or isinstance(current, GeneSelection)
        return choice.editor(self._source, current)


class EntryFilterPicker(ClassPicker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick a filter of the entries of the ``axis`` of the ``source``, starting with the ``current`` one (if any). The
    choices are the filters the source has for the axis. The ``axis`` may be an :py:class:`AxisPicker` to follow. When
    its axis changes, the filter becomes what :py:meth:`EntryFilter.on_axis` says (e.g., an environment becomes a
    neighborhood on the block axis).
    """

    def __init__(self, source: SourceWidgets, axis: str | AxisPicker, current: EntryFilter | None = None) -> None:
        super().__init__(axis=axis)
        self._source = source
        self._show(self._choices(), current)

    def _choices(self) -> List[Type[EntryFilter]]:
        # The filters which may be picked for the current axis.
        assert self._axis is not None
        return [choice for choice in _ENTRY_FILTERS if choice.exists(self._source, self._axis)]

    def _editor_of(self, choice: Type[Arguments], current: Arguments | None) -> ArgumentsEditor | None:
        assert issubclass(choice, EntryFilter)
        assert current is None or isinstance(current, EntryFilter)
        assert self._axis is not None
        return choice.editor(self._source, self._axis, current)

    def _on_axis(  # pylint: disable=unused-argument
        self, old_axis: str, new_axis: str, current: Arguments | None
    ) -> Arguments | None:
        assert current is None or isinstance(current, EntryFilter)
        if current is None:
            return None
        return current.on_axis(self._source, new_axis)
