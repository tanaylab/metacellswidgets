"""
Test the widgets for editing the arguments of properties and tweaks.
"""

from typing import Any
from typing import List
from typing import Tuple

from dafpy.julia_import import DEFAULT

import metacellswidgets as mw
from metacellswidgets.common import Arguments
from metacellswidgets.editors import ArgumentsEditor
from metacellswidgets.editors import AxisPicker
from metacellswidgets.editors import ChoicePicker
from metacellswidgets.editors import ComboPicker
from metacellswidgets.editors import Disclosure
from metacellswidgets.editors import GenePicker
from metacellswidgets.editors import ListEditor
from metacellswidgets.editors import NamePicker
from metacellswidgets.editors import PickerEditor
from metacellswidgets.editors import PropertyPicker
from metacellswidgets.properties import Slot

from .test_daf_widgets import _full_daf


class _Row(ArgumentsEditor):  # pylint: disable=too-many-ancestors,abstract-method
    """
    A row of a list, whose value is picked directly.
    """

    def __init__(self, current: Arguments | None) -> None:
        super().__init__()
        self.pick(current)

    def pick(self, value: Arguments | None) -> None:
        """
        Pick the ``value``, as a user would.
        """
        self.value = value
        self.is_blank = value is None


def _rows_box(editor: ListEditor) -> Any:
    """
    The box of the rows of a list editor.
    """
    return editor.children[0].children[1]


def test_list_editor() -> None:
    """
    A list editor starts with a row per object, and ends with a blank row. Its rows are hidden at first, below a
    disclosure which shows them. Each row starts with its buttons, which are disabled in the blank row, and where a row
    can't move. Picking in the blank row adds it to the list, and adds a new blank row. Rows move up and down (but not
    past either end), and are removed. Without a default, removing all of them lands on the default, an empty list, so
    the value is ``None``.
    """
    first, second, third = mw.Title(text="A"), mw.Title(text="B"), mw.Title(text="C")
    editor = ListEditor(_Row, [first, second], title="Titles")
    assert editor.value == [first, second]
    disclosure = editor.children[0].children[0]
    assert isinstance(disclosure, Disclosure)
    assert disclosure.description == "Titles"
    rows_box = _rows_box(editor)
    assert rows_box.layout.display == "none"
    disclosure.value = True
    assert rows_box.layout.display is None
    assert disclosure.icon == "caret-down"
    assert len(rows_box.children) == 3
    assert [button.tooltip for button in rows_box.children[0].children[:3]] == ["Remove", "Move up", "Move down"]
    assert [[button.disabled for button in row_box.children[:3]] for row_box in rows_box.children] == [
        [False, True, False],
        [False, False, True],
        [True, True, True],
    ]

    rows_box.children[2].children[3].pick(third)
    assert editor.value == [first, second, third]
    assert len(rows_box.children) == 4

    rows_box.children[2].children[1].click()
    assert editor.value == [first, third, second]
    rows_box.children[0].children[1].click()
    rows_box.children[2].children[2].click()
    assert editor.value == [first, third, second]

    for _ in range(3):
        rows_box.children[0].children[0].click()
    assert editor.value is None


def test_list_editor_update_last() -> None:
    """
    Updating the last object which matches replaces it in its place, and an update which matches none appends.
    """
    first, second, third = mw.Title(text="A"), mw.Title(text="B"), mw.Title(text="A")
    editor = ListEditor(_Row, [first, second, third], title="Titles")
    editor.update_last(lambda title: title.text == "A", lambda _title: mw.Title(text="C"))
    assert editor.value == [first, second, mw.Title(text="C")]
    editor.update_last(lambda title: title.text == "Z", lambda title: mw.Title(text="Z"))
    assert editor.value == [first, second, mw.Title(text="C"), mw.Title(text="Z")]


def test_list_editor_hidden_rows() -> None:
    """
    A row which isn't valid is hidden and left out of the value, until it is valid again. Moving a row swaps it with the
    adjacent shown row, each with the hidden rows after it. A removed row is closed.
    """
    first, hidden, second = mw.Title(text="A"), mw.Title(text="X"), mw.Title(text="B")
    rows: List[_Row] = []

    def make_row(current: Arguments | None) -> _Row:
        row = _Row(current)
        rows.append(row)
        return row

    editor = ListEditor(make_row, [first, hidden, second], title="Titles")
    rows[1].value = None
    rows[1].is_valid = False
    rows_box = _rows_box(editor)
    assert editor.value == [first, second]
    assert len(rows_box.children) == 3

    rows_box.children[1].children[1].click()
    assert editor.value == [second, first]
    rows[1].value = hidden
    rows[1].is_valid = True
    assert editor.value == [second, first, hidden]

    assert rows[2].comm is not None
    rows_box.children[0].children[0].click()
    assert editor.value == [first, hidden]
    assert rows[2].comm is None


def test_list_editor_default() -> None:
    """
    Given ``DEFAULT``, a list editor shows the default, and its value is ``DEFAULT``. A change makes the value explicit,
    and a change back to the default makes it ``DEFAULT`` again. Given ``None``, it starts empty.
    """
    first, second = mw.Title(text="A"), mw.Title(text="B")
    editor = ListEditor(_Row, DEFAULT, default=[first], title="Titles")
    rows_box = _rows_box(editor)
    assert editor.value is DEFAULT
    assert editor.intended() is DEFAULT
    assert rows_box.children[0].children[3].value == first

    rows_box.children[0].children[3].pick(second)
    assert editor.value == [second]

    rows_box.children[0].children[3].pick(first)
    assert editor.value is DEFAULT
    assert editor.intended() is DEFAULT

    assert ListEditor(_Row, None, default=[first], title="Titles").value == []


def test_list_editor_axis_default() -> None:
    """
    A list editor following an axis shows the default of the new axis when the axis changes. A changed list keeps its
    rows, and changing it back to the default of the current axis makes its value ``DEFAULT`` again.
    """
    title_per_axis = {"metacell": mw.Title(text="M"), "block": mw.Title(text="B")}
    axis = AxisPicker(mw.DafWidgets(_full_daf()), ["metacell", "block"])
    editor = ListEditor(_Row, DEFAULT, axis=axis, default=lambda axis_name: [title_per_axis[axis_name]], title="Titles")
    rows_box = _rows_box(editor)
    assert rows_box.children[0].children[3].value == title_per_axis["metacell"]

    axis.children[0].value = "block"
    rows_box = _rows_box(editor)
    assert editor.value is DEFAULT
    assert rows_box.children[0].children[3].value == title_per_axis["block"]

    changed = mw.Title(text="X")
    rows_box.children[0].children[3].pick(changed)
    axis.children[0].value = "metacell"
    assert editor.value == [changed]

    rows_box.children[0].children[3].pick(title_per_axis["metacell"])
    assert editor.value is DEFAULT


def test_property_picker_axis_default() -> None:
    """
    A property picker following an axis shows the default of the new axis when the axis changes. A default of ``None``
    shows nothing picked, and its value is still ``DEFAULT``. Picking nothing then lands on that default.
    """
    axis = AxisPicker(mw.DafWidgets(_full_daf()), ["metacell", "block"])
    picker = PropertyPicker(
        mw.DafWidgets(_full_daf()),
        Slot.COLORS,
        axis,
        DEFAULT,
        default=lambda axis_name: mw.Type() if axis_name == "metacell" else None,
    )
    assert picker.value is DEFAULT
    assert picker.children[0].value is mw.Type

    axis.children[0].value = "block"
    assert picker.value is DEFAULT
    assert picker.children[0].value is None

    picker.children[0].value = mw.NCells
    assert picker.value == mw.NCells()
    picker.children[0].value = None
    assert picker.value is DEFAULT

    axis.children[0].value = "metacell"
    assert picker.children[0].value is mw.Type


class _Genes:
    """
    A source of three genes, two of them markers, with the correlations between the markers.
    """

    def gene_choices(self, *, markers_only: bool = False) -> List[Tuple[str, str]]:
        """
        The genes, with their flags.
        """
        choices = [("A (M)", "A"), ("B", "B"), ("C (M T)", "C")]
        return [choice for choice in choices if not markers_only or "M" in choice[0]]

    def has_correlated_genes(self, gene: str) -> bool:
        """
        Whether the gene is a marker.
        """
        return gene in ("A", "C")

    def correlated_gene_choices(
        self, gene: str, *, is_anti_correlated: bool = False, kept: str | None = None
    ) -> List[Tuple[str, str]]:
        """
        The other marker, correlated with the gene, or none if anti-correlated, and the kept gene at the end.
        """
        other = "C" if gene == "A" else "A"
        choices = [] if is_anti_correlated else [(f"{other} 0.500 (M)", other)]
        if kept is not None and all(name != kept for _label, name in choices):
            choices.append((f"{kept} 0.000", kept))
        return choices


def test_gene_picker() -> None:
    """
    Picking a gene by its label gives its name. The choices start restricted to the markers, since the source has some.
    """
    picker = GenePicker(_Genes())
    assert picker.value is None
    assert picker._filter.shown() == "markers"
    assert picker._filter._dropdown.label == "Markers only (default)"
    assert list(picker._combobox.options) == ["A (M)", "C (M T)"]

    picker._filter._dropdown.index = 1
    assert list(picker._combobox.options) == ["A (M)", "B", "C (M T)"]

    picker._combobox.value = "C (M T)"
    assert picker.value == "C"

    picker._combobox.value = ""
    assert picker.value is None


def test_cleared_combobox_reaches_the_picker() -> None:
    """
    The browser sends any text a picker's combobox gets (once it is entered), so emptying it clears the picked value.
    Text which isn't one of the choices picks nothing.
    """
    gene_picker = GenePicker(_Genes(), "C")
    names_picker = ComboPicker(["B1", "B2"], "B1", placeholder="Block")
    for picker in (gene_picker, names_picker):
        assert not picker._combobox.ensure_option
        assert not picker._combobox.continuous_update
        picker._combobox.value = "no such choice"
        assert picker.value is None
    names_picker._combobox.value = "B2"
    assert names_picker.value == "B2"


def test_gene_picker_current() -> None:
    """
    The picker starts with the current gene, which is one of the choices even if it isn't a marker.
    """
    picker = GenePicker(_Genes(), "B")
    assert picker.value == "B"
    assert picker._combobox.value == "B"
    assert list(picker._combobox.options) == ["A (M)", "B", "C (M T)"]


def test_gene_picker_markers_only() -> None:
    """
    Restricting to markers keeps the picked gene, marker or not, and drops the other genes which aren't markers.
    """
    picker = GenePicker(_Genes(), "C")
    picker._filter._dropdown.index = 1
    picker._filter._dropdown.index = 0
    assert list(picker._combobox.options) == ["A (M)", "C (M T)"]
    assert picker.value == "C"

    picker = GenePicker(_Genes(), "B")
    picker._filter._dropdown.index = 1
    picker._filter._dropdown.index = 0
    assert picker.value == "B"
    assert picker._combobox.value == "B"


def test_gene_picker_without_markers() -> None:
    """
    With no marker genes, the choices start unrestricted.
    """

    class NoMarkers:  # pylint: disable=too-few-public-methods
        """
        A source of genes, none of them a marker.
        """

        def gene_choices(self, *, markers_only: bool = False) -> List[Tuple[str, str]]:
            """
            The genes, if not restricted to the markers.
            """
            return [] if markers_only else [("A", "A"), ("B", "B")]

        def has_correlated_genes(self, gene: str) -> bool:  # pylint: disable=unused-argument
            """
            Never, since no gene is a marker.
            """
            return False

        def correlated_gene_choices(  # pylint: disable=unused-argument
            self, gene: str, *, is_anti_correlated: bool = False, kept: str | None = None
        ) -> List[Tuple[str, str]]:
            """
            None, since no gene is a marker.
            """
            return []

    picker = GenePicker(NoMarkers())
    assert picker._filter.shown() == "all"
    assert picker._filter._dropdown.label == "All genes (default)"
    assert list(picker._combobox.options) == ["A", "B"]


def test_gene_picker_correlate_with() -> None:
    """
    A picker which correlates with another offers the genes correlated with the other gene while it is a marker, in
    their order, keeping the picked gene. Meanwhile, the other picker doesn't offer all the genes, falling back to its
    default if it showed them. When the other gene isn't a marker, the correlated choices go, and the picker falls back
    to its default choices. An unconnected picker never offers them.
    """
    other = GenePicker(_Genes(), "A")
    picker = GenePicker(_Genes(), "B")
    assert list(picker._filter._dropdown.options) == ["Markers only (default)", "All genes"]
    width = picker._combobox.layout.width
    dropdown = picker._filter._dropdown

    picker.correlate_with(other)
    other.correlate_with(picker)
    assert picker._filter._dropdown is dropdown
    assert list(picker._filter._dropdown.options) == [
        "Markers only (default)",
        "All genes",
        "Correlated",
        "Anti correlated",
    ]
    assert list(other._filter._dropdown.options) == ["Markers only (default)", "All genes"]
    assert picker._combobox.layout.width != width

    other._filter._dropdown.index = 1
    picker._filter._dropdown.index = 2
    assert list(picker._combobox.options) == ["C 0.500 (M)", "B 0.000"]
    assert picker.value == "B"
    assert picker._combobox.value == "B 0.000"
    assert list(other._filter._dropdown.options) == ["Markers only (default)"]
    assert other._filter.shown() == "markers"
    assert list(other._combobox.options) == ["A (M)", "C (M T)"]

    other._combobox.value = "C (M T)"
    assert list(picker._combobox.options) == ["A 0.500 (M)", "B 0.000"]

    picker._filter._dropdown.index = 3
    assert list(picker._combobox.options) == ["B 0.000"]

    other._combobox.value = ""
    assert list(picker._filter._dropdown.options) == ["Markers only (default)", "All genes"]
    assert picker._filter.shown() == "markers"
    assert list(picker._combobox.options) == ["A (M)", "B", "C (M T)"]
    assert picker.value == "B"
    assert picker._combobox.value == "B"
    assert list(other._filter._dropdown.options) == ["Markers only (default)", "All genes"]


def test_choice_picker_set_choices() -> None:
    """
    New choices are shown by the same dropdown, with the given value, which notifies its observers only if it changed.
    """
    picker = ChoicePicker((("One", 1), ("Two", 2)), 2, 1)
    values: List[Any] = []
    picker.observe(lambda change: values.append(change["new"]), names="value")
    dropdown = picker._dropdown

    picker.set_choices((("One", 1), ("Two", 2), ("Three", 3)), 2)
    assert picker._dropdown is dropdown
    assert picker._dropdown.options == ("One (default)", "Two", "Three")
    assert picker._dropdown.label == "Two"
    assert not values

    picker.set_choices((("One", 1), ("Three", 3)), DEFAULT)
    assert picker._dropdown.label == "One (default)"
    assert values == [DEFAULT]
    assert picker._dropdown.layout.border == "1px dotted black"


def test_name_picker() -> None:
    """
    Picking a name gives it; a current name which isn't one of the names is ignored.
    """
    picker = NamePicker(["is_doublet", "is_outlier"], "is_outlier")
    assert picker.value == "is_outlier"
    picker._dropdown.value = "is_doublet"
    assert picker.value == "is_doublet"

    assert NamePicker(["is_doublet"], "is_missing").value is None


def test_argument_editor() -> None:
    """
    The editor's value is the property built from the picked argument.
    """
    picker = GenePicker(_Genes())
    editor = PickerEditor(picker, mw.GeneExpression)
    assert editor.value is None

    picker._combobox.value = "A (M)"
    assert editor.value == mw.GeneExpression("A")

    picker._combobox.value = ""
    assert editor.value is None

    assert PickerEditor(GenePicker(_Genes(), "B"), mw.GeneExpression).value == mw.GeneExpression("B")
