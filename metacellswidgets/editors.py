"""
Widgets for editing the arguments of properties and tweaks, shared by all kinds of data sources.

A kind of data source supplies the data these widgets show (e.g., its genes); the widgets don't depend on the kind.
Each widget has an observable ``value``: the editors' is the property or the tweak (or ``None`` while its arguments are
incomplete), and the pickers' is the chosen string (or ``None`` while nothing is chosen).
"""

# The editors share their private helpers, so they are in one module.
# pylint: disable=too-many-lines

import functools
from contextlib import contextmanager
from typing import Any
from typing import Callable
from typing import Dict
from typing import Generic
from typing import Iterator
from typing import List
from typing import Protocol
from typing import Sequence
from typing import Tuple
from typing import Type
from typing import TypeVar

import traitlets  # type: ignore
from dafpy.julia_import import DEFAULT
from dafpy.julia_import import DefaultValue
from ipywidgets import HTML  # type: ignore
from ipywidgets import BoundedFloatText  # type: ignore
from ipywidgets import Button  # type: ignore
from ipywidgets import Checkbox  # type: ignore
from ipywidgets import Combobox  # type: ignore
from ipywidgets import Dropdown  # type: ignore
from ipywidgets import HBox  # type: ignore
from ipywidgets import IntText  # type: ignore
from ipywidgets import Layout  # type: ignore
from ipywidgets import Text  # type: ignore
from ipywidgets import ToggleButton  # type: ignore
from ipywidgets import VBox  # type: ignore
from ipywidgets import Widget  # type: ignore
from somegraphspy import LogBase

from .common import Arguments
from .kernel import _on_main_thread
from .properties import FixedSize
from .properties import Property
from .properties import Slot
from .sources import SourceWidgets

__all__: List[str] = [
    "ArgumentsEditor",
    "AxisPicker",
    "ChoicePicker",
    "ClassPicker",
    "ComboPicker",
    "Disclosure",
    "FixedSizeEditor",
    "GeneChoices",
    "GenePicker",
    "ListEditor",
    "LogBasePicker",
    "NamePicker",
    "OnAxisChange",
    "OptionalFractionPicker",
    "Picker",
    "PickerEditor",
    "PickerRow",
    "PropertyPicker",
    "ShownProperties",
]

# The slots in which a property picker edits the look arguments of the picked property (e.g. its legend).
_LOOK_SLOTS = frozenset([Slot.COLORS, Slot.SIZES])


class GeneChoices(Protocol):  # pylint: disable=too-few-public-methods
    """
    A data source which can list its genes for picking one.
    """

    def gene_choices(self, *, markers_only: bool = False) -> List[Tuple[str, str]]:
        """
        The (label, name) of each gene which may be picked, or only of the marker genes, sorted by name, ignoring case.
        """

    def has_correlated_genes(self, gene: str) -> bool:
        """
        Whether the genes correlated with the ``gene`` can be listed: the data has the correlations between the marker
        genes, and the ``gene`` is a marker.
        """

    def correlated_gene_choices(
        self, gene: str, *, is_anti_correlated: bool = False, kept: str | None = None
    ) -> List[Tuple[str, str]]:
        """
        The (label, name) of the genes most correlated with the ``gene`` (or, if ``is_anti_correlated``, most
        anti-correlated with it), in descending absolute correlation. The label is the name, the correlation and the
        flags, e.g. ``Foo 0.789 (M R S)``. The ``kept`` gene (if any) is included even if it isn't one of them, in its
        place by its absolute correlation.
        """


class ArgumentsEditor(HBox):  # pylint: disable=too-many-ancestors,abstract-method
    """
    The base class of the widgets editing the arguments of a property or a tweak. Its ``value`` is the property or the
    tweak, ``None`` while its arguments are incomplete, or ``DEFAULT`` while it shows its default. It is ``is_blank``
    while nothing is picked at all (e.g., a class picked whose arguments are still missing is not blank). It isn't
    ``is_valid`` while it keeps an object which isn't valid in its context (e.g., a property the current axis doesn't
    have); its ``value`` is then ``None``, or ``DEFAULT`` if it shows its default instead.
    """

    value = traitlets.Any(None, allow_none=True)

    is_blank = traitlets.Bool(True)

    is_valid = traitlets.Bool(True)

    def shown(self) -> Any:
        """
        What the editor shows: its ``value``, or its default while it shows the default (and its ``value`` is
        ``DEFAULT``).
        """
        return self.value

    def intended(self) -> Any:
        """
        What the editor was given or changed to, including what isn't valid in its context. By default, this is its
        ``value``.
        """
        return self.value

    def update_graph(self, graph: Any, shown_width: int | None) -> None:  # pylint: disable=unused-argument
        """
        Called with the ``graph`` the form shows, each time it is drawn, so an editor whose starting values come from
        the graph (e.g. a tweak's size) can follow it. The ``shown_width`` is the width the figure is shown at, while
        the graph doesn't give its width (the editor shows the figure as wide as its box), or ``None`` when the shown
        width is the graph's own. This is also called when only the shown width changes (e.g. the window was resized).
        A value the user set is kept. By default, nothing changes.
        """


class Picker(HBox):  # pylint: disable=too-many-ancestors,abstract-method
    """
    The base class of the widgets picking one of some choices. Its ``value`` is the chosen string, or ``None`` while
    nothing is chosen.
    """

    value = traitlets.Any(None, allow_none=True)


class GenePicker(Picker):  # pylint: disable=too-many-ancestors,abstract-method,too-many-instance-attributes
    """
    Pick a gene of a ``source``, by typing (part of) its label, starting with the ``current`` gene (if any). A dropdown
    restricts the choices to the marker genes, or offers all the genes. It defaults to the marker genes if the source has
    any. Once it :py:meth:`correlate_with` another picker, the dropdown also offers the genes most correlated or most
    anti-correlated with the other picker's gene, while that gene has them. While the other picker shows the genes
    correlated with this picker's gene, which is then a marker, the dropdown doesn't offer all the genes. The picked
    gene is always one of the choices, so the dropdown never drops it.
    """

    # Whether the dropdown shows the genes correlated (or anti-correlated) with the other gene.
    _is_showing_correlated = traitlets.Bool(False)

    def __init__(self, source: GeneChoices, current: str | None = None) -> None:
        super().__init__()
        self._source = source
        self._name_per_label: Dict[str, str] = {}
        self._other_gene: str | None = None
        self._is_correlating = False
        self._is_other_showing_correlated = False
        # As wide as all the genes need, so it keeps its width whichever of them it offers. The browser sends any text,
        # once it is entered (``ensure_option`` would never send an emptied box), and text which isn't a gene's label is
        # no gene.
        self._labels = [label for label, _name in source.gene_choices()]
        self._combobox = Combobox(
            placeholder="Gene", ensure_option=False, continuous_update=False, layout=_combobox_layout(self._labels)
        )
        _mark_default(self._combobox, False)
        markers = source.gene_choices(markers_only=True)
        self._default_filter = "markers" if markers else "all"
        self._offered_filters = self._filter_choices()
        self._filter = ChoicePicker(self._offered_filters, DEFAULT, self._default_filter)
        self._filter.observe(self._on_filter_change, names="value")
        self.children = [self._combobox, self._filter]
        self.value = current
        self._reset_choices()
        label = None if current is None else self._label_of(current)
        self._combobox.value = "" if label is None else label
        self.value = None if label is None else current
        self._combobox.observe(self._on_combobox_change, names="value")

    def correlate_with(self, other: "GenePicker") -> None:
        """
        Offer the genes correlated (and anti-correlated) with the gene the ``other`` picker picks, while it picks a gene
        which has them. If that gene stops having them, the dropdown falls back to its default.
        """
        markers = self._source.gene_choices(markers_only=True)
        if markers and self._source.has_correlated_genes(markers[0][1]):
            # As wide as a correlation needs too, so it keeps its width whichever of the genes it offers.
            self._combobox.layout.width = _combobox_layout(self._labels, _CORRELATION_WIDTH).width
        other.observe(self._on_other_change, names="value")
        other.observe(self._on_other_filter_change, names="_is_showing_correlated")
        self._is_other_showing_correlated = other._is_showing_correlated
        self._set_other_gene(other.value)

    def _filter_choices(self) -> Tuple[Tuple[str, str], ...]:
        # The choices of the dropdown: all the genes only while the other picker doesn't show its correlated genes, and
        # the correlated genes while the other gene has them.
        choices = _GENE_FILTERS
        if self._is_other_showing_correlated:
            choices = tuple(choice for choice in choices if choice[1] != "all")
        if self._is_correlating:
            choices += _CORRELATED_GENE_FILTERS
        return choices

    def _update_filter(self) -> None:
        # Offer the choices which fit the other picker. If the shown choice is no longer offered, fall back to the
        # default, which shows its genes.
        choices = self._filter_choices()
        if choices == self._offered_filters:
            return
        self._offered_filters = choices
        is_offered = any(value == self._filter.shown() for _label, value in choices)
        self._filter.set_choices(choices, self._filter.value if is_offered else DEFAULT)

    def _on_other_change(self, change: Dict) -> None:
        _on_main_thread(functools.partial(self._set_other_gene, change["new"]))

    def _set_other_gene(self, gene: str | None) -> None:
        # Follow the gene the other picker picks: offer the correlated choices while it has them, and show the genes
        # correlated with it if those are shown.
        self._other_gene = gene
        was_showing_correlated = self._is_showing_correlated
        self._is_correlating = gene is not None and self._source.has_correlated_genes(gene)
        self._update_filter()
        if was_showing_correlated and self._is_showing_correlated:
            self._reset_filter()

    def _on_other_filter_change(self, change: Dict) -> None:
        _on_main_thread(functools.partial(self._set_is_other_showing_correlated, change["new"]))

    def _set_is_other_showing_correlated(self, is_other_showing_correlated: bool) -> None:
        # Follow whether the other picker shows the genes correlated with this picker's gene.
        self._is_other_showing_correlated = is_other_showing_correlated
        self._update_filter()

    def _is_correlated_shown(self) -> bool:
        # Whether the dropdown shows the genes correlated (or anti-correlated) with the other gene.
        return self._filter.shown() in ("correlated", "anti_correlated")

    def _reset_choices(self) -> None:
        # Fill the choices of the combobox, according to the dropdown, keeping the picked gene among them.
        picked = self.value
        if self._is_correlated_shown():
            assert self._other_gene is not None
            choices = self._source.correlated_gene_choices(
                self._other_gene, is_anti_correlated=self._filter.shown() == "anti_correlated", kept=picked
            )
        else:
            choices = self._source.gene_choices(markers_only=self._filter.shown() == "markers")
            if picked is not None and all(name != picked for _label, name in choices):
                names = {name for _label, name in choices}
                choices = [
                    choice for choice in self._source.gene_choices() if choice[1] in names or choice[1] == picked
                ]
        self._name_per_label = dict(choices)
        self._combobox.options = [label for label, _name in choices]

    def _label_of(self, name: str) -> str | None:
        # The label of the gene with the ``name``, if it is one of the choices.
        for label, label_name in self._name_per_label.items():
            if label_name == name:
                return label
        return None

    def _on_combobox_change(self, change: Dict) -> None:
        self.value = self._name_per_label.get(change["new"])

    def _on_filter_change(self, _change: Dict) -> None:
        _on_main_thread(self._reset_filter)

    def _reset_filter(self) -> None:
        # Show the choices according to the dropdown, keeping the gene if it is one of them.
        current = self.value
        self._reset_choices()
        label = None if current is None else self._label_of(current)
        self._combobox.value = "" if label is None else label
        self.value = None if label is None else current
        self._is_showing_correlated = self._is_correlated_shown()


# The log bases a picker offers, with their labels: none (a linear scale), 2 and 10.
_LOG_BASES: Tuple[Tuple[str, LogBase | None], ...] = (
    ("linear", None),
    ("log2", LogBase.Log2Base),
    ("log10", LogBase.Log10Base),
)

# The choices of showing a legend, with their labels.
_SHOW_LEGEND: Tuple[Tuple[str, bool], ...] = (("Show legend", True), ("Hide legend", False))

# The choices of showing fractions as percents, with their labels.
_PERCENT: Tuple[Tuple[str, bool], ...] = (("Percent", True), ("Fraction", False))

# The choices of coloring the groups other than the focused one, with their labels.
_COLOR_OTHER_GROUPS: Tuple[Tuple[str, bool], ...] = (("Grey other groups", False), ("Color other groups", True))

# The choices of the genes a gene picker offers, with their labels: the marker genes only, or all the genes.
_GENE_FILTERS: Tuple[Tuple[str, str], ...] = (("Markers only", "markers"), ("All genes", "all"))

# The choices of the genes a gene picker also offers while the other gene has correlated genes, with their labels: the
# most correlated or the most anti-correlated with it.
_CORRELATED_GENE_FILTERS: Tuple[Tuple[str, str], ...] = (
    ("Correlated", "correlated"),
    ("Anti correlated", "anti_correlated"),
)

# How much wider (in ``ch``) a gene label is when it shows a correlation (e.g. `` -0.789``).
_CORRELATION_WIDTH = 7

# The border of a field which shows its default, and of a field which shows another value.
_DEFAULT_BORDER = "1px dotted black"
_EXPLICIT_BORDER = "1px solid black"


def _mark_default(widget: Widget, is_default: bool) -> None:
    # Mark a value field as showing its default (a dotted border) or another value (a solid one). A field of a required
    # value, which has no default, is always marked as showing another value.
    widget.layout.border = _DEFAULT_BORDER if is_default else _EXPLICIT_BORDER


# How much wider (in ``ch``) a combobox is than its longest label. The browser shows its suggestions about as wide as
# the box, and clips them unless the box has this much room to spare (found in a browser).
_COMBOBOX_SPARE_WIDTH = 9


def _dropdown_layout() -> Layout:
    # The layout of a dropdown: as wide as its longest option (ipywidgets otherwise makes every dropdown 300 px wide).
    # Each dropdown has a layout of its own, since its border marks whether it shows its default.
    return Layout(width="max-content")


def _combobox_layout(labels: Sequence[str], extra_width: int = 0) -> Layout:
    # The layout of a combobox of the ``labels``: as wide as the longest of them (plus the ``extra_width`` they may
    # grow by), and the spare width its suggestions need. A combobox doesn't size itself to its options, unlike a
    # dropdown.
    width = max((len(label) for label in labels), default=0) + extra_width + _COMBOBOX_SPARE_WIDTH
    return Layout(width=f"{width}ch")


class ChoicePicker(HBox):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick one of the ``choices``, each a (label, value), from a dropdown. The ``value`` starts as the ``current`` value.
    The entry whose value is the ``default`` says so (e.g. "log10 (default)"). While the ``value`` is ``DEFAULT``, the
    dropdown shows that entry. Picking it sets ``DEFAULT``, and picking another sets its value. A picker of a required
    value has no ``default``, so no entry says so. The dropdown's border is dotted while it shows the default (whether
    the ``value`` is ``DEFAULT`` or equal to the default), and solid otherwise.
    """

    value = traitlets.Any(DEFAULT, allow_none=True)

    def __init__(self, choices: Sequence[Tuple[str, Any]], current: Any, default: Any = None) -> None:
        super().__init__()
        self._values = [value for _label, value in choices]
        self._default = default
        self._is_updating = False
        self.value = current
        self._dropdown = Dropdown(
            options=self._labels(choices), index=self._values.index(self.shown()), layout=_dropdown_layout()
        )
        self.children = [self._dropdown]
        self._update_border()
        self._dropdown.observe(self._on_dropdown_change, names="index")

    def shown(self) -> Any:
        """
        The value the picker shows: its ``value``, or the ``default`` while the ``value`` is ``DEFAULT``.
        """
        return self._default if isinstance(self.value, DefaultValue) else self.value

    def set_choices(self, choices: Sequence[Tuple[str, Any]], current: Any) -> None:
        """
        Offer the ``choices`` instead, showing the ``current`` value (``DEFAULT`` for the default). The same dropdown
        shows them, so nothing is replaced in the frontend.
        """
        self._values = [value for _label, value in choices]
        shown = self._default if isinstance(current, DefaultValue) else current
        self._is_updating = True
        try:
            self._dropdown.options = self._labels(choices)
            self._dropdown.index = self._values.index(shown)
        finally:
            self._is_updating = False
        self.value = current
        self._update_border()

    def _labels(self, choices: Sequence[Tuple[str, Any]]) -> List[str]:
        # The labels of the dropdown's entries, the default's saying so.
        return [f"{label} (default)" if value == self._default else label for label, value in choices]

    def _on_dropdown_change(self, change: Dict) -> None:
        # The border changes before the value, whose observers may take a while.
        if self._is_updating:
            return
        value = self._values[change["new"]]
        _mark_default(self._dropdown, value == self._default)
        self.value = DEFAULT if value == self._default else value

    def _update_border(self) -> None:
        _mark_default(self._dropdown, self.shown() == self._default)


class LogBasePicker(ChoicePicker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick a log base: linear (``None``), log2 or log10, starting with the ``current`` one, marking the ``default`` (see
    :py:class:`ChoicePicker`).
    """

    def __init__(self, current: LogBase | None | DefaultValue, default: LogBase | None) -> None:
        super().__init__(_LOG_BASES, current, default)


class OptionalFractionPicker(HBox):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick a fraction (between 0 and 1), or ``None``, starting with the ``current`` one. The fraction is given while the
    checkbox is checked. Then the field is the fraction, and a fraction equal to the ``default`` sets ``DEFAULT``. While
    the checkbox isn't checked, the ``value`` is ``None``, and the field is a disabled text which says "auto". The
    ``description`` labels the field, and its tooltip gives the default. The field's border is dotted while it shows
    the default, and solid otherwise.
    """

    value = traitlets.Any(DEFAULT, allow_none=True)

    def __init__(self, description: str, current: float | None | DefaultValue, default: float) -> None:
        super().__init__()
        self._default = default
        self.value = current
        shown = default if isinstance(current, DefaultValue) else current
        self._checkbox = Checkbox(value=shown is not None, indent=False, layout=Layout(width="auto"))
        self._fraction = BoundedFloatText(
            value=default if shown is None else shown, min=0, max=1, layout=Layout(width="6em")
        )
        self._auto = Text(placeholder="auto", disabled=True, layout=Layout(width="6em"))
        _mark_default(self._auto, False)
        self._field = HBox()
        # The frontend shows no tooltip of a ``Label``, only an HTML ``title``, so the label has it.
        label = HTML(f'<span title="default: {default}">{description}</span>')  # NOT F-STRING
        self.children = [self._checkbox, label, self._field]
        self._show_field()
        self._checkbox.observe(self._on_change, names="value")
        self._fraction.observe(self._on_change, names="value")

    def _on_change(self, _change: Dict) -> None:
        # The border changes before the value, whose observers may take a while.
        self._show_field()
        if not self._checkbox.value:
            self.value = None
        else:
            fraction = float(self._fraction.value)
            self.value = DEFAULT if fraction == self._default else fraction

    def _show_field(self) -> None:
        # Show the fraction while it is given, and the "auto" text otherwise.
        self._field.children = [self._fraction if self._checkbox.value else self._auto]
        _mark_default(self._fraction, float(self._fraction.value) == self._default)


class FixedSizeEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Edit a :py:class:`~metacellswidgets.properties.FixedSize`, starting from the ``current`` one (if any): its size in
    pixels. A size below one is incomplete. The label's tooltip gives the default size.
    """

    def __init__(self, current: FixedSize | None) -> None:
        super().__init__()
        self._default_size = FixedSize().size
        self._size = IntText(value=self._default_size if current is None else current.size, layout=Layout(width="6em"))
        # The frontend shows no tooltip of a ``Label`` or of an ``IntText``, only an HTML ``title``, so the label has it.
        self.children = [HTML(f'<span title="default: {self._default_size}">Size</span>'), self._size]  # NOT F-STRING
        self._update_value()
        self._size.observe(self._on_change, names="value")

    def _on_change(self, _change: Dict) -> None:
        self._update_value()

    def _update_value(self) -> None:
        # The border changes before the value, whose observers may take a while.
        size = int(self._size.value)
        _mark_default(self._size, size == self._default_size)
        self.value = FixedSize(size) if size > 0 else None
        self.is_blank = False


class NamePicker(Picker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick one of some ``names``, starting with the ``current`` one (if any, and if it is one of them).
    """

    def __init__(self, names: Sequence[str], current: str | None = None) -> None:
        super().__init__()
        is_current = current is not None and current in names
        self._dropdown = Dropdown(options=list(names), value=current if is_current else None, layout=_dropdown_layout())
        _mark_default(self._dropdown, False)
        self.children = [self._dropdown]
        self.value = current if is_current else None
        self._dropdown.observe(self._on_dropdown_change, names="value")

    def _on_dropdown_change(self, change: Dict) -> None:
        self.value = change["new"]


class ComboPicker(Picker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick one of some ``names`` by typing (part of) it, starting with the ``current`` one (if any, and if it is one of
    them). This suits many names (e.g., the blocks), where a dropdown would be too long. The ``placeholder`` says what
    is picked.
    """

    def __init__(self, names: Sequence[str], current: str | None = None, *, placeholder: str) -> None:
        super().__init__()
        is_current = current is not None and current in names
        self._names = frozenset(names)
        # The browser sends any text, once it is entered (``ensure_option`` would never send an emptied box), and text
        # which isn't one of the ``names`` is no name.
        self._combobox = Combobox(
            options=list(names),
            value=current if is_current else "",
            placeholder=placeholder,
            ensure_option=False,
            continuous_update=False,
            layout=_combobox_layout(names),
        )
        _mark_default(self._combobox, False)
        self.children = [self._combobox]
        self.value = current if is_current else None
        self._combobox.observe(self._on_combobox_change, names="value")

    def _on_combobox_change(self, change: Dict) -> None:
        self.value = change["new"] if change["new"] in self._names else None


class PickerRow(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    """
    A row of a :py:class:`ListEditor` of names, picked by a ``picker``. Its ``value`` is the picked name.
    """

    def __init__(self, picker: Picker) -> None:
        super().__init__()
        self.children = [picker]
        self.value = picker.value
        self.is_blank = picker.value is None
        picker.observe(self._on_picker_change, names="value")

    def _on_picker_change(self, change: Dict) -> None:
        self.value = change["new"]
        self.is_blank = change["new"] is None


class PickerEditor(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Edit an object with a single argument (e.g., a property or an entry filter), picked by a ``picker``. The ``build``
    function makes the object from the picked string.
    """

    def __init__(self, picker: Picker, build: Callable[[str], Arguments]) -> None:
        super().__init__()
        self._build = build
        self.children = [picker]
        self.value = None if picker.value is None else build(picker.value)
        self.is_blank = picker.value is None
        picker.observe(self._on_picker_change, names="value")

    def _on_picker_change(self, change: Dict) -> None:
        self.value = None if change["new"] is None else self._build(change["new"])
        self.is_blank = change["new"] is None


def _only_or(names: Sequence[str], current: str | None) -> str | None:
    # The ``current`` name if it is one of the ``names``, else the only one of the ``names`` (if there is just one).
    if current in names:
        return current
    if len(names) == 1:
        return names[0]
    return None


class _GroupedTypesEditor(
    ArgumentsEditor
):  # pylint: disable=too-many-ancestors,abstract-method,too-many-instance-attributes
    # Edit a property of the types and their groups: a type axis of the ``type_axes``, one of the ``group_axes_of`` it,
    # and, given ``group_names_of``, one of the names of the group axis. Each starts with its current one (if any). A
    # choice is shown only if it has several options, and a single option is picked. The ``build`` function makes the
    # property from the picked type axis, group axis and group name (``None`` without ``group_names_of``).

    def __init__(
        self,
        *,
        type_axes: Sequence[str],
        group_axes_of: Callable[[str], Sequence[str]],
        group_names_of: Callable[[str], Sequence[str]] | None,
        build: Callable[[str, str, str | None], Arguments],
        type_axis: str | None,
        group_axis: str | None,
        group: str | None,
    ) -> None:
        super().__init__()
        self._type_axes = type_axes
        self._group_axes_of = group_axes_of
        self._group_names_of = group_names_of
        self._build = build
        self._type_axis_picker = NamePicker(type_axes, _only_or(type_axes, type_axis))
        self._type_axis_picker.observe(self._on_type_axis_change, names="value")
        self._group_axes: Sequence[str] = ()
        self._group_axis_picker: NamePicker | None = None
        self._group_picker: ComboPicker | None = None
        self._show_group_axes(group_axis, group)

    def _show_group_axes(self, group_axis: str | None, group: str | None) -> None:
        # Offer the group axes of the picked type axis, starting with the ``group_axis`` (if it is one of them).
        if self._group_axis_picker is not None:
            self._group_axis_picker.unobserve(self._on_group_axis_change, names="value")
        type_axis = self._type_axis_picker.value
        self._group_axes = () if type_axis is None else self._group_axes_of(type_axis)
        self._group_axis_picker = NamePicker(self._group_axes, _only_or(self._group_axes, group_axis))
        self._group_axis_picker.observe(self._on_group_axis_change, names="value")
        self._show_groups(group)

    def _show_groups(self, group: str | None) -> None:
        # Offer the names of the picked group axis (if this edits a group), starting with the ``group`` (if it is one of
        # them).
        if self._group_picker is not None:
            self._group_picker.unobserve(self._on_group_change, names="value")
            self._group_picker = None
        group_axis = None if self._group_axis_picker is None else self._group_axis_picker.value
        if self._group_names_of is not None and group_axis is not None:
            self._group_picker = ComboPicker(self._group_names_of(group_axis), group, placeholder=group_axis)
            self._group_picker.observe(self._on_group_change, names="value")
        self._update()

    def _update(self) -> None:
        # Show the choices which have several options, and make the property once everything is picked.
        assert self._group_axis_picker is not None
        children: List[Widget] = []
        if len(self._type_axes) > 1:
            children.append(self._type_axis_picker)
        if len(self._group_axes) > 1:
            children.append(self._group_axis_picker)
        if self._group_picker is not None:
            children.append(self._group_picker)
        self.children = children
        type_axis = self._type_axis_picker.value
        group_axis = self._group_axis_picker.value
        group = None if self._group_picker is None else self._group_picker.value
        if type_axis is None or group_axis is None or (self._group_names_of is not None and group is None):
            self.value = None
        else:
            self.value = self._build(type_axis, group_axis, group)
        self.is_blank = self.value is None

    def _on_type_axis_change(self, _change: Dict) -> None:
        assert self._group_axis_picker is not None
        group = None if self._group_picker is None else self._group_picker.value
        self._show_group_axes(self._group_axis_picker.value, group)

    def _on_group_axis_change(self, _change: Dict) -> None:
        group = None if self._group_picker is None else self._group_picker.value
        self._show_groups(group)

    def _on_group_change(self, _change: Dict) -> None:
        self._update()


class AxisPicker(ChoicePicker):  # pylint: disable=too-many-ancestors,abstract-method
    """
    Pick one of the ``allowed`` axes which the ``source`` has, starting with the ``current`` one, marking the
    ``default`` axis (see :py:class:`ChoicePicker`). The ``value`` is ``DEFAULT`` while the picker shows the default.
    The ``axis`` is the name of the shown axis, which the editors of the entries of the axis follow. A ``current`` axis
    the source doesn't have (or, for ``DEFAULT``, a ``default`` it doesn't have) gives way to the first axis it has.
    """

    axis = traitlets.Unicode()

    def __init__(
        self,
        source: SourceWidgets,
        allowed: Sequence[str],
        current: str | DefaultValue | None = None,
        default: str | None = None,
    ) -> None:
        axes = [axis for axis in allowed if source.has_axis(axis)]
        shown = default if isinstance(current, DefaultValue) else current
        if shown not in axes:
            current = axes[0]
        super().__init__([(axis, axis) for axis in axes], current, default)
        self.axis = self.shown()
        self.observe(self._on_value_change, names="value")

    def _on_value_change(self, _change: Dict) -> None:
        self.axis = self.shown()


#: Decides which property a slot holds when the axis it follows changes, given the old axis, the new axis and the
#: current property. Returning a property which doesn't exist for the new axis empties the slot.
OnAxisChange = Callable[[str, str, Property | None], Property | None]


class ClassPicker(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method,too-many-instance-attributes
    """
    The base class of the widgets picking one of some classes of properties or of tweaks, and editing the arguments of
    the picked one. The choices start with none. Picking a class whose objects have arguments shows its editor to the
    right of the choice. The ``value`` is the object, or ``None`` while nothing is picked or its arguments are
    incomplete.

    A picker may have a ``default`` object, which may be ``None`` (e.g. no colors where the data has no types). While it
    shows the ``default`` (picked, with its arguments, or nothing picked for ``None``), its ``value`` is ``DEFAULT``. It
    shows the ``default`` while it was given ``DEFAULT`` and wasn't changed, and after any change which lands on the
    ``default``. So changing it back to the ``default`` is how to return to it. A picker without a ``default`` has no
    ``DEFAULT``: nothing picked is ``None``.

    The picker keeps the object it was given or changed to. An object isn't valid if it isn't one of the choices (e.g.,
    after the axis changed), or if its arguments aren't valid. While the kept object isn't valid, the picker isn't
    ``is_valid``: it shows the ``default`` (its ``value`` is then ``DEFAULT``), or, without a ``default``, nothing (its
    ``value`` is then ``None``). Any change replaces the kept object.

    A picker may be for the entries of an ``axis``, which may be an :py:class:`AxisPicker` to follow. The ``default``
    may then be a function giving the default object for an axis. When the followed axis changes, the choices change
    with it. A picker showing its default shows the default of the new axis. A changed picker shows what its kept object
    becomes on the new axis, if that is valid. When the axis changes back, it shows the kept object again.

    A subclass makes its widget, then calls ``_show`` with its choices and the object it starts with. It implements
    ``_editor_of``, which makes the editor of a choice. A subclass which follows an axis also implements ``_choices``,
    which gives the choices for the current axis, and may implement ``_on_axis``, which says what the object becomes on
    the new axis.
    """

    def __init__(
        self,
        *,
        axis: None | str | AxisPicker = None,
        default: None | Arguments | Callable[[str], Arguments | None] = None,
    ) -> None:
        super().__init__(layout=Layout(align_items="flex-start"))
        self._axis: str | None = axis.axis if isinstance(axis, AxisPicker) else axis
        self._given_default = default
        self._shown_choices: Sequence[Type[Arguments]] = ()
        self._kept: None | Arguments | DefaultValue = None
        self._kept_axis: str | None = None
        # Whether the ``value`` is being changed by the user, so each new value is kept (see ``_keeping_changes``).
        self._is_keeping = False
        self._is_default = False
        self._is_updating = False
        self._editor: ArgumentsEditor | None = None
        self._dropdown = Dropdown(layout=_dropdown_layout())
        self._editor_box = HBox(layout=Layout(flex="1 1 auto"))
        self.children = [self._dropdown, self._editor_box]
        self._dropdown.observe(self._on_dropdown_change, names="value")
        self._axis_picker = axis if isinstance(axis, AxisPicker) else None
        if self._axis_picker is not None:
            self._axis_picker.observe(self._on_axis_picker_change, names="axis")

    def close(self) -> None:
        if self._axis_picker is not None:
            self._axis_picker.unobserve(self._on_axis_picker_change, names="axis")
        super().close()

    def _editor_of(self, choice: Type[Arguments], current: Arguments | None) -> ArgumentsEditor | None:
        # The editor of the arguments of the ``choice``, starting with the ``current`` object (if any); or ``None`` if
        # the choice has no arguments. Each subclass implements this.
        raise NotImplementedError(f"{type(self).__name__}._editor_of")

    def _choices(self) -> Sequence[Type[Arguments]]:
        # The choices for the current axis. Each subclass which follows an axis implements this.
        raise NotImplementedError(f"{type(self).__name__}._choices")

    def _on_axis(  # pylint: disable=unused-argument
        self, old_axis: str, new_axis: str, current: Arguments | None
    ) -> Arguments | None:
        # What the ``current`` object becomes when the axis changes from the ``old_axis`` to the ``new_axis``. By
        # default, it stays as it is.
        return current

    def _default(self) -> Arguments | None:
        # The default object for the current axis.
        if callable(self._given_default):
            assert self._axis is not None
            return self._given_default(self._axis)
        return self._given_default

    def shown(self) -> Arguments | None:
        if self._is_default:
            return self._default()
        return self.value

    def intended(self) -> None | Arguments | DefaultValue:
        return self._kept

    def _set_options(self, choices: Sequence[Type[Arguments]], choice: Type[Arguments] | None) -> None:
        # Offer the ``choices`` (after the empty one), with the ``choice`` picked, without touching its editor.
        assert choice is None or choice in choices
        self._shown_choices = choices
        self._is_updating = True
        try:
            self._dropdown.options = [("", None)] + [(each_choice.__name__, each_choice) for each_choice in choices]
            self._dropdown.value = choice
        finally:
            self._is_updating = False

    def _show(self, choices: Sequence[Type[Arguments]], current: None | Arguments | DefaultValue) -> None:
        # Show the ``choices``, keeping the ``current`` object (if any), or ``DEFAULT`` for the default.
        self._kept = current
        self._kept_axis = self._axis
        self._show_kept(choices)

    def _show_kept(self, choices: Sequence[Type[Arguments]]) -> None:
        # Show the ``choices``, with what the kept object becomes on the current axis picked, if it is valid.
        shown = None if isinstance(self._kept, DefaultValue) else self._kept
        if shown is not None and self._kept_axis != self._axis:
            assert self._kept_axis is not None and self._axis is not None
            shown = self._on_axis(self._kept_axis, self._axis, shown)
        self._display(choices, shown, is_default_allowed=self._kept is not None)
        self.is_valid = not isinstance(self._kept, Arguments) or (not self._is_default and self.value is not None)

    @contextmanager
    def _keeping_changes(self) -> Iterator[None]:
        # Within this context the user changes the ``value``, so each new value is kept as the intended one before the
        # value's observers see it (e.g., a list, which reads the intended values of its rows).
        self._is_keeping = True
        try:
            yield
        finally:
            self._is_keeping = False

    def _display(
        self, choices: Sequence[Type[Arguments]], current: Arguments | None, *, is_default_allowed: bool = True
    ) -> None:
        # Show the ``choices``, with the ``current`` object picked if it is one of them and its arguments are valid.
        # Otherwise, show the default (if it ``is_default_allowed`` and is one of them), or nothing.
        choice = None if current is None else type(current)
        if choice not in choices:
            current = None
            choice = None
        default = self._default()
        is_default_shown = self._given_default is not None if default is None else type(default) in choices
        self._is_default = is_default_allowed and current is None and is_default_shown
        if self._is_default and default is not None:
            current = default
            choice = type(default)
        self._set_options(choices, choice)
        self._pick(choice, current)
        if not self._is_default and current is not None and self.value is None:
            self._display(choices, None, is_default_allowed=is_default_allowed)

    def _pick(self, choice: Type[Arguments] | None, current: Arguments | None) -> None:
        # Pick the ``choice``, starting its editor (if it has one) with the ``current`` object.
        if self._editor is not None:
            self._editor.unobserve(self._on_editor_change, names="value")
            self._editor = None
        self.is_blank = choice is None
        if choice is None:
            self._editor_box.children = []
            self._set_value(None)
            return
        editor = self._editor_of(choice, current)
        if editor is None:
            self._editor_box.children = []
            self._set_value(choice())
        else:
            self._editor = editor
            self._editor_box.children = [editor]
            self._set_value(editor.value)
            editor.observe(self._on_editor_change, names="value")

    def _set_value(self, picked: Arguments | None) -> None:
        # The ``value`` is the ``picked`` object, unless the default is shown and wasn't changed. The border changes before
        # the value, whose observers may take a while. Without a given default, the default is to pick nothing (e.g. no
        # colors). A value the user changed is kept (see ``_keeping_changes``) first.
        default = self._default()
        shown = default if self._is_default else picked
        _mark_default(self._dropdown, self._dropdown.value is None if default is None else shown == default)
        value = DEFAULT if self._is_default else picked
        if self._is_keeping:
            self._kept = value
            self._kept_axis = self._axis
            self.is_valid = True
        self.value = value

    def _normalize(self) -> None:
        # After a change, show the default if the change landed on it, so the ``value`` is ``DEFAULT``. An incomplete
        # object (a ``value`` of ``None`` with a class picked) is never the default.
        if self._is_default or self._given_default is None:
            return
        default = self._default()
        if (self.value is not None and self.value == default) or (default is None and self._dropdown.value is None):
            self._is_default = True
            self._set_value(self.value)

    def _on_dropdown_change(self, change: Dict) -> None:
        if not self._is_updating:
            self._is_default = False

            def pick() -> None:
                with self._keeping_changes():
                    self._pick(change["new"], None)
                    self._normalize()

            _on_main_thread(pick)

    def _on_editor_change(self, change: Dict) -> None:
        self._is_default = False
        with self._keeping_changes():
            self._set_value(change["new"])
            self._normalize()

    def _on_axis_picker_change(self, change: Dict) -> None:
        self._axis = change["new"]
        _on_main_thread(lambda: self._show_kept(self._choices()))


class PropertyPicker(ClassPicker):  # pylint: disable=too-many-ancestors,abstract-method,too-many-instance-attributes
    """
    Pick a property of the ``source`` for a ``slot``, for the entries of the ``axis``, starting with the ``current``
    property (if any). The choices are the properties registered for the source's kind and the axis, which suit the
    slot, and which the source has; or none, leaving the slot empty. Picking a property with arguments shows its editor
    to the right of the choice.

    The ``axis`` may be an :py:class:`AxisPicker` to follow (see :py:class:`ClassPicker`), and the ``default`` may then
    be a function of the axis. An ``on_axis_change`` function may decide which property the slot holds when the axis
    changes.

    A picker of a hover may be given the ``shown`` properties of its side (see :py:class:`ShownProperties`). Its choices
    then leave out the properties without arguments which the side already shows, other than its own pick. They follow
    the ``shown`` properties as these change. A pick which another editor of the side comes to show isn't valid (see
    :py:class:`ClassPicker`), until that editor no longer shows it.

    In a colors or a sizes slot, the picker also edits the look arguments of the picked property: whether to show its
    legend, for a property shown on a log scale, its log base, for a fraction, whether it is shown as a percent, and for
    the types focused on one group, whether the other groups have their own colors (see :py:class:`ChoicePicker`).
    While a look argument
    is ``DEFAULT``, its widget
    shows the default of the property's data source (see :py:meth:`Property.look_default`). Changing a widget sets the
    argument.
    """

    def __init__(
        self,
        source: SourceWidgets,
        slot: Slot,
        axis: str | AxisPicker,
        current: None | Property | DefaultValue = None,
        *,
        default: None | Property | Callable[[str], Property | None] = None,
        on_axis_change: OnAxisChange | None = None,
        shown: "ShownProperties | None" = None,
    ) -> None:
        super().__init__(axis=axis, default=default)
        self._source = source
        self._slot = slot
        self._on_axis_change = on_axis_change
        self._shown_properties = shown
        self._look: Dict[str, Any] = current.look_arguments() if isinstance(current, Property) else {}
        self._look_box = HBox()
        self.children = [*self.children, self._look_box]
        self._show(self._choices(), current)
        if shown is not None:
            shown.observe(self._on_shown_change, names="version")

    def _pick(self, choice: Type[Arguments] | None, current: Arguments | None) -> None:
        super()._pick(choice, current)
        widgets: List[Widget] = []
        if choice is not None and self._slot in _LOOK_SLOTS:
            assert issubclass(choice, Property)
            look_arguments = choice._look_arguments  # pylint: disable=protected-access
            if "show_legend" in look_arguments:
                show_legend = ChoicePicker(
                    _SHOW_LEGEND, self._look.get("show_legend", DEFAULT), choice.look_default("show_legend")
                )
                show_legend.observe(functools.partial(self._on_look_change, "show_legend"), names="value")
                widgets.append(show_legend)
            if "log_base" in look_arguments:
                log_base = LogBasePicker(self._look.get("log_base", DEFAULT), choice.look_default("log_base"))
                log_base.observe(functools.partial(self._on_look_change, "log_base"), names="value")
                widgets.append(log_base)
            if "percent" in look_arguments:
                percent = ChoicePicker(_PERCENT, self._look.get("percent", DEFAULT), choice.look_default("percent"))
                percent.observe(functools.partial(self._on_look_change, "percent"), names="value")
                widgets.append(percent)
            if "color_other_groups" in look_arguments:
                color_other_groups = ChoicePicker(
                    _COLOR_OTHER_GROUPS,
                    self._look.get("color_other_groups", DEFAULT),
                    choice.look_default("color_other_groups"),
                )
                color_other_groups.observe(functools.partial(self._on_look_change, "color_other_groups"), names="value")
                widgets.append(color_other_groups)
        self._look_box.children = widgets

    def _on_look_change(self, name: str, change: Dict) -> None:
        _on_main_thread(lambda: self._set_look(name, change["new"]))

    def _set_look(self, name: str, value: Any) -> None:
        # Set the look argument with the ``name`` to the ``value``, in a copy of the shown property, which becomes the
        # picker's value (so changing the look of a shown default makes it the value, unless it lands on the default).
        self._look[name] = value
        shown = self.shown()
        if isinstance(shown, Property):
            self._is_default = False
            with self._keeping_changes():
                self._set_value(type(shown)(**shown.arguments()))
                self._normalize()

    def _set_value(self, picked: Arguments | None) -> None:
        # The picked property takes the picker's values of the look arguments its class has, since the editors of the
        # properties make them without any.
        if isinstance(picked, Property):
            for name, value in self._look.items():
                if name in picked._look_arguments:  # pylint: disable=protected-access
                    setattr(picked, name, value)
        super()._set_value(picked)

    def _choices(self) -> List[Type[Property]]:
        # The properties which may be picked for the current axis, other than the ones the side already shows.
        assert self._axis is not None
        choices = self._source.properties(axis=self._axis, slot=self._slot)
        if self._shown_properties is None:
            return choices
        # The picker's own value is one of the shown properties. Only this object is left out, so an equal property
        # which another editor shows still covers it. A property with nothing to edit has only one object, which is
        # left out if the side shows it.
        covered = [shown for shown in self._shown_properties.properties() if shown is not self.value]
        return [
            choice
            for choice in choices
            if choice.has_editor(self._source, self._axis)
            or not any(shown.has_same_content(choice()) for shown in covered)
        ]

    def _on_shown_change(self, _change: Dict) -> None:
        choices = self._choices()
        if self._kept is not None and (type(self._kept) in choices) != self.is_valid:
            _on_main_thread(lambda: self._show_kept(self._choices()))
        elif choices != list(self._shown_choices):
            self._set_options(choices, self._dropdown.value)

    def close(self) -> None:
        if self._shown_properties is not None:
            self._shown_properties.unobserve(self._on_shown_change, names="version")
        super().close()

    def _editor_of(self, choice: Type[Arguments], current: Arguments | None) -> ArgumentsEditor | None:
        assert issubclass(choice, Property)
        assert current is None or isinstance(current, Property)
        assert self._axis is not None
        return choice.editor(self._source, self._axis, current)

    def _on_axis(self, old_axis: str, new_axis: str, current: Arguments | None) -> Arguments | None:
        assert current is None or isinstance(current, Property)
        if self._on_axis_change is None:
            return current
        return self._on_axis_change(old_axis, new_axis, current)


class Disclosure(ToggleButton):  # pylint: disable=too-many-ancestors,abstract-method
    """
    A toggle button named ``title``, which shows the ``content`` while it is pressed and hides it otherwise. Its
    ``value`` is whether the content is shown (``is_shown`` at first). Its icon points down while the content is shown,
    and right while it is hidden, as the triangles of collapsible sections do. The caller places the ``content`` (e.g.
    below the button, or in a row of its own).
    """

    def __init__(self, title: str, content: Widget, *, is_shown: bool = False) -> None:
        super().__init__(description=title, value=is_shown, icon=_disclosure_icon(is_shown))
        self._content = content
        content.layout.display = None if is_shown else "none"
        self.observe(self._on_value_change, names="value")

    def _on_value_change(self, change: Dict) -> None:
        self.icon = _disclosure_icon(change["new"])
        self._content.layout.display = None if change["new"] else "none"


def _disclosure_icon(is_shown: bool) -> str:
    # The icon of a disclosure: pointing down while its content is shown, and right while it is hidden.
    return "caret-down" if is_shown else "caret-right"


# The layout of the small buttons: those of each row of a list editor, and those of the top row of a form's editor.
_SMALL_BUTTON_LAYOUT = Layout(width="2.5em")


def _row_buttons(*, is_disabled: bool = False) -> List[Button]:
    # The buttons of a row of a list editor, to remove the row, to move it up, and to move it down.
    buttons = [
        Button(description="\N{MULTIPLICATION X}", tooltip="Remove", layout=_SMALL_BUTTON_LAYOUT),  # NOT F-STRING
        Button(description="\N{UPWARDS ARROW}", tooltip="Move up", layout=_SMALL_BUTTON_LAYOUT),  # NOT F-STRING
        Button(description="\N{DOWNWARDS ARROW}", tooltip="Move down", layout=_SMALL_BUTTON_LAYOUT),  # NOT F-STRING
    ]
    for button in buttons:
        button.disabled = is_disabled
    return buttons


# The type of the objects of the list of a ``ListEditor``: the same for its rows, its ``current`` and its ``default``.
_Item = TypeVar("_Item", bound=Arguments | str)


class ListEditor(  # pylint: disable=too-many-ancestors,abstract-method,too-many-instance-attributes
    ArgumentsEditor, Generic[_Item]
):
    """
    Edit a list of objects (e.g., properties, tweaks, or names), a row per object. The rows are below a
    :py:class:`Disclosure` named ``title``, which shows or hides them (hidden at first). Each row is a picker made by
    ``make_row``, which gets the object the row starts with, or ``None`` for a blank row. The list always ends with a
    blank row; picking something in it makes it a row of the list, and appends a new blank row. Each row of the list
    starts with buttons to remove it, or to move it up or down.

    A row which isn't ``is_valid`` (see :py:class:`ArgumentsEditor`) is hidden, and its object is left out of the
    ``value``. It is shown again in its place once it is valid. Moving a row up or down swaps it with the adjacent shown
    row. The hidden rows after each of the two move with it. A removed row is closed.

    The list starts with a row per object of the ``current`` list. A list with a ``default`` may be given ``DEFAULT``
    instead. It then shows the ``default`` list, and its ``value`` is ``DEFAULT``. A list without a ``default`` may be
    given ``None``, for an empty list whose ``value`` is ``None``. A list with a ``default`` which is given ``None``
    starts empty. Otherwise, the ``value`` is the list of the values of the rows, leaving out the rows without one (so
    it may be empty). A change which lands on the ``default`` list (or, without a ``default``, on an empty list) makes the
    ``value`` ``DEFAULT`` (or ``None``) again. So changing the list back is how to return to its default.

    The list may be of the entries of an ``axis``, which may be an :py:class:`AxisPicker` to follow. The ``default`` may
    then be a function giving the default list for an axis. When the followed axis changes, a list showing its default
    shows the default of the new axis. A changed list keeps its rows, each following the axis by itself (if its
    ``make_row`` gives it the axis picker).
    """

    def __init__(
        self,
        make_row: Callable[[_Item | None], ArgumentsEditor],
        current: None | DefaultValue | Sequence[_Item] = None,
        *,
        axis: None | str | AxisPicker = None,
        default: None | Sequence[_Item] | Callable[[str], Sequence[_Item]] = None,
        title: str,
    ) -> None:
        super().__init__()
        self.title = title
        self._make_row = make_row
        self._axis: str | None = axis.axis if isinstance(axis, AxisPicker) else axis
        self._given_default = default
        self._is_default = isinstance(current, DefaultValue) or (current is None and default is None)
        self._rows: List[ArgumentsEditor] = []
        self._row_boxes: List[HBox] = []
        self._blank_row: ArgumentsEditor | None = None
        self._blank_row_box: HBox | None = None
        self._blank_row_buttons = _row_buttons(is_disabled=True)
        self._rows_box = VBox()
        self.children = [VBox([Disclosure(title, self._rows_box), self._rows_box])]
        # The list observes the axis before its rows do, so it replaces the rows of a shown default before they follow
        # the new axis (which would count as a change).
        if isinstance(axis, AxisPicker):
            axis.observe(self._on_axis_picker_change, names="axis")
        self._fill(self._default() if isinstance(current, DefaultValue) else current)

    def _drop_head(self) -> None:
        # Remove the head (the disclosure named ``title``), and always show the rows. Whoever took the list shows or
        # hides it instead (e.g., the "Advanced" dropdown of a form's editor).
        self._rows_box.layout.display = None
        self.children = [self._rows_box]

    def _default(self) -> Sequence[_Item] | None:
        # The default list for the current axis.
        if callable(self._given_default):
            assert self._axis is not None
            return self._given_default(self._axis)
        return self._given_default

    def _untouched_value(self) -> DefaultValue | None:
        # The value of the list while it wasn't changed: ``DEFAULT`` for the default list, or ``None`` if it has none.
        return None if self._given_default is None else DEFAULT

    def shown(self) -> List[_Item]:
        return self._values()

    def intended(self) -> None | DefaultValue | List[_Item]:
        if self._is_default:
            return self._untouched_value()
        intended_items = [row.intended() for row in self._rows]
        return [item for item in intended_items if item is not None]

    def _values(self) -> List[_Item]:
        # The objects of the shown rows which have one.
        return [row.value for row in self._rows if row.is_valid and row.value is not None]

    def update_graph(self, graph: Any, shown_width: int | None) -> None:
        for row in self._rows:
            row.update_graph(graph, shown_width)
        if self._blank_row is not None:
            self._blank_row.update_graph(graph, shown_width)

    def _fill(self, items: Sequence[_Item] | None) -> None:
        # Show a row per object of the ``items``, and then a blank row, closing the rows they replace.
        replaced_rows = list(self._rows)
        for row in replaced_rows:
            self._unobserve_row(row)
        if self._blank_row is not None:
            self._blank_row.unobserve(self._on_blank_row_change, names="is_blank")
            replaced_rows.append(self._blank_row)
        self._rows = []
        self._row_boxes = []
        for item in items or []:
            self._insert(self._make_row(item), len(self._rows))
        self._new_blank_row()
        self._update()
        for row in replaced_rows:
            row.close()

    def _new_blank_row(self) -> None:
        # Make the blank row at the end of the list, which becomes a row of the list once something is picked in it. Its
        # buttons are disabled.
        self._blank_row = self._make_row(None)
        self._blank_row.observe(self._on_blank_row_change, names="is_blank")
        if self._blank_row_box is not None:
            self._blank_row_box.close()
        self._blank_row_box = HBox([*self._blank_row_buttons, self._blank_row], layout=Layout(align_items="flex-start"))

    def update_last(self, is_item: Callable[[_Item], bool], update: Callable[[_Item | None], _Item]) -> None:
        """
        Replace the last shown object for which ``is_item`` holds by ``update`` of it, or, if there is none, append
        ``update`` of ``None``. The row of the new object shows it, as if the user had picked it.
        """
        for index in reversed(range(len(self._rows))):
            row = self._rows[index]
            if row.is_valid and row.value is not None and is_item(row.value):
                updated = update(row.value)
                self._remove(row)
                self._insert(self._make_row(updated), index)
                break
        else:
            self._insert(self._make_row(update(None)), len(self._rows))
        self._normalize()
        self._update()

    def _insert(self, row: ArgumentsEditor, index: int) -> None:
        # Insert the ``row`` at the ``index``, after its buttons.
        remove, move_up, move_down = _row_buttons()
        remove.on_click(lambda _button: self._remove(row))
        move_up.on_click(lambda _button: self._move(row, -1))
        move_down.on_click(lambda _button: self._move(row, 1))
        row.observe(self._on_row_change, names="value")
        row.observe(self._on_row_is_valid_change, names="is_valid")
        self._rows.insert(index, row)
        self._row_boxes.insert(index, HBox([remove, move_up, move_down, row], layout=Layout(align_items="flex-start")))

    def _unobserve_row(self, row: ArgumentsEditor) -> None:
        row.unobserve(self._on_row_change, names="value")
        row.unobserve(self._on_row_is_valid_change, names="is_valid")

    def _move(self, row: ArgumentsEditor, offset: int) -> None:
        # Swap the ``row`` with the adjacent shown row before it (an ``offset`` of -1) or after it (1), unless there is
        # none. Each of the two moves with the hidden rows after it.
        shown_indices = [index for index, each_row in enumerate(self._rows) if each_row.is_valid]
        position = shown_indices.index(self._rows.index(row))
        first_position = min(position, position + offset)
        if 0 <= first_position and first_position + 1 < len(shown_indices):
            first_start, second_start = shown_indices[first_position], shown_indices[first_position + 1]
            second_end = len(self._rows)
            if first_position + 2 < len(shown_indices):
                second_end = shown_indices[first_position + 2]
            order = [
                *range(first_start),
                *range(second_start, second_end),
                *range(first_start, second_start),
                *range(second_end, len(self._rows)),
            ]
            self._rows = [self._rows[index] for index in order]
            self._row_boxes = [self._row_boxes[index] for index in order]
            self._normalize()
            self._update()

    def _remove(self, row: ArgumentsEditor) -> None:
        index = self._rows.index(row)
        self._unobserve_row(row)
        del self._rows[index]
        del self._row_boxes[index]
        self._normalize()
        self._update()
        row.close()

    def _on_blank_row_change(self, change: Dict) -> None:
        if not change["new"]:
            _on_main_thread(self._adopt_blank_row)

    def _adopt_blank_row(self) -> None:
        # Make the blank row, in which something was picked, a row of the list, and add a new blank row.
        row = self._blank_row
        assert row is not None
        row.unobserve(self._on_blank_row_change, names="is_blank")
        self._insert(row, len(self._rows))
        self._new_blank_row()
        self._normalize()
        self._update()

    def _on_row_change(self, _change: Dict) -> None:
        self._normalize()
        self._update()

    def _on_row_is_valid_change(self, _change: Dict) -> None:
        self._update()

    def _normalize(self) -> None:
        # After a change, show the default if the change landed on it, so the ``value`` is ``DEFAULT`` (or, without a
        # default, ``None`` for an empty list). The intended objects of the rows count, those of hidden rows included.
        intended_items = [item for item in (row.intended() for row in self._rows) if item is not None]
        default = self._default()
        self._is_default = not intended_items if default is None else intended_items == list(default)

    def _on_axis_picker_change(self, change: Dict) -> None:
        self._axis = change["new"]
        if self._is_default:
            _on_main_thread(lambda: self._fill(self._default()))

    def _update(self) -> None:
        # Show the valid rows in their order, then the blank row, and set the value from them. The first shown row can't
        # move up, and the last can't move down.
        shown_row_boxes = [row_box for row, row_box in zip(self._rows, self._row_boxes) if row.is_valid]
        for position, row_box in enumerate(shown_row_boxes):
            row_box.children[1].disabled = position == 0
            row_box.children[2].disabled = position == len(shown_row_boxes) - 1
        self._rows_box.children = [*shown_row_boxes, self._blank_row_box]
        if self._is_default:
            self.value = self._untouched_value()
        else:
            self.value = self._values()


class ShownProperties(traitlets.HasTraits):
    """
    The properties a side of a graph already shows: those of its editors (e.g., its annotations, or the colors and the
    sizes of its points), and those of its ``hovers`` list. Each editor counts with what it shows, its default
    included. The pickers of the hovers are given this, so they don't offer what the side already shows.

    No shown hover duplicates the properties of the editors. When an editor comes to show a property which is also a
    hover, the hover is hidden (see :py:class:`PropertyPicker`), until the editor no longer shows it.

    It is made before the hovers list (whose pickers are given it), and then told to ``watch`` the editors, the list,
    and the axis they follow.
    """

    #: Bumped whenever the shown properties may have changed.
    version = traitlets.Int(0)

    def __init__(self) -> None:
        super().__init__()
        self._editors: List[ArgumentsEditor] = []
        self._hovers: ListEditor[Property] | None = None

    def watch(
        self,
        editors: Sequence[ArgumentsEditor],
        hovers: ListEditor[Property] | None,
        axis: AxisPicker | None = None,
    ) -> None:
        """
        Observe the ``editors``, the ``hovers`` list (if any), and the ``axis`` (if any). With no list, this serves a
        single picker which mustn't repeat what the ``editors`` show (e.g., subgroups which mustn't be the groups).
        """
        self._editors = list(editors)
        self._hovers = hovers
        for editor in [*self._editors, *([] if hovers is None else [hovers])]:
            editor.observe(self._on_change, names="value")
        if axis is not None:
            axis.observe(self._on_change, names="axis")
        self._on_change({})

    def properties(self) -> List[Property]:
        """
        The properties shown by the editors and the hovers.
        """
        hovers: List[Property] = [] if self._hovers is None else self._hovers.shown()
        return [*self._editors_properties(), *hovers]

    def _editors_properties(self) -> List[Property]:
        # The properties shown by the editors (each shows a property, a list of them, or nothing).
        properties: List[Property] = []
        for editor in self._editors:
            shown = editor.shown()
            if isinstance(shown, Property):
                properties.append(shown)
            elif shown is not None:
                properties.extend(shown)
        return properties

    def _on_change(self, _change: Dict) -> None:
        self.version += 1
