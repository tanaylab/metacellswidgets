"""
Test that every change of an editor redraws the graph.
"""

# pylint: disable=protected-access

from typing import Any
from typing import Callable

import metacellswidgets as mw
from metacellswidgets.forms import GraphForm

from .test_daf_widgets import _full_daf
from .test_genes_heatmap import _daf


def _redraws(form: GraphForm, change: Callable[[], Any]) -> bool:
    # Whether the ``change`` of an editor of the ``form`` requests a redraw (of a complete form).
    form._is_dirty = False
    change()
    return form._is_redraw_due()


def _editing(form: GraphForm) -> GraphForm:
    # The ``form``, with its editors and its tweaks editor.
    form.editor()
    form._tweaks_editor()
    return form


def _pick_another(picker: Any) -> None:
    # Pick another class in the dropdown of the ``picker`` (a ``ClassPicker``) than the one it shows.
    dropdown = picker._dropdown
    dropdown.value = next(value for _label, value in dropdown.options if value is not None and value != dropdown.value)


def _pick_next(dropdown: Any) -> None:
    # Pick the next entry of a plain ``dropdown``.
    dropdown.index = (dropdown.index + 1) % len(dropdown.options)


def _type_gene(gene_picker: Any, *, other_than: Any = ()) -> None:
    # Type the label of a gene (other than the ``other_than`` ones) into the combobox of the ``gene_picker``.
    gene_picker._combobox.value = next(
        label for label, name in gene_picker._name_per_label.items() if name not in other_than
    )


def test_gene_gene_arguments_redraw() -> None:
    """
    A change of each argument of the gene-gene graph redraws it.
    """
    form = _editing(mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B"))
    bound = form._bound
    assert _redraws(form, lambda: _type_gene(bound["x_gene"], other_than=("A", "B")))
    assert _redraws(form, lambda: _type_gene(bound["y_gene"], other_than=(bound["x_gene"].value, "B")))
    assert _redraws(form, lambda: _pick_next(bound["log_base"]._dropdown))
    assert _redraws(form, lambda: _pick_next(bound["percent"]._dropdown))
    assert _redraws(form, lambda: _pick_next(bound["same_scale"]._dropdown))
    assert _redraws(form, lambda: setattr(bound["maximum_fraction"]._fraction, "value", 0.005))
    assert _redraws(form, lambda: setattr(bound["maximum_fraction"]._checkbox, "value", False))
    assert _redraws(form, lambda: _pick_another(bound["colors"]))
    assert _redraws(form, lambda: _pick_next(bound["colors"]._look_box.children[0]._dropdown))
    assert _redraws(form, lambda: setattr(bound["sizes"]._dropdown, "value", None))
    assert _redraws(form, lambda: _pick_next(bound["axis"]._dropdown))


def test_property_with_arguments_redraws() -> None:
    """
    Picking a property with arguments redraws once its arguments are given in its editor.
    """
    form = _editing(mw.DafWidgets(_full_daf()).gene_gene(x_gene="A", y_gene="B"))
    colors = form._bound["colors"]
    colors._dropdown.value = mw.GeneExpression
    assert _redraws(form, lambda: _type_gene(colors._editor.children[0]))


def test_list_changes_redraw() -> None:
    """
    Adding, moving and removing a row of a list redraws, whether or not it showed its default.
    """
    form = _editing(mw.DafWidgets(_daf()).genes_heatmap())
    bound = form._bound
    rows: Any = bound["row_annotations"]
    assert _redraws(form, lambda: setattr(rows._blank_row._dropdown, "value", mw.IsMarker))
    assert _redraws(form, rows._row_boxes[1].children[1].click)
    assert _redraws(form, rows._row_boxes[0].children[0].click)
    columns: Any = bound["column_annotations"]
    assert _redraws(form, lambda: _pick_another(columns._row_boxes[0].children[3]))
    assert _redraws(form, lambda: setattr(bound["row_hovers"]._blank_row._dropdown, "value", mw.IsMarker))
    assert _redraws(form, lambda: setattr(bound["column_hovers"]._blank_row._dropdown, "value", mw.Type))


def test_genes_heatmap_arguments_redraw() -> None:
    """
    A change of each argument of the genes heatmap redraws it, including the arguments of a nested list.
    """
    form = _editing(mw.DafWidgets(_daf()).genes_heatmap())
    bound = form._bound
    genes = bound["genes"]
    assert _redraws(form, lambda: setattr(genes._editor._count, "value", 1))
    genes._dropdown.value = mw.GeneList
    names: Any = genes._editor._names
    assert _redraws(form, lambda: _type_gene(names._blank_row.children[0]))
    assert _redraws(form, lambda: _pick_another(bound["column_groups"]))
    assert _redraws(form, lambda: _pick_another(bound["column_subgroups"]))

    entries: Any = bound["entries"]
    entries._blank_row._dropdown.value = mw.OfTypes
    types: Any = entries._rows[0]._editor._names_editor
    combobox = types._blank_row.children[0]._combobox
    assert _redraws(form, lambda: setattr(combobox, "value", combobox.options[0]))


def test_tweaks_redraw() -> None:
    """
    Adding a tweak, and changing each field of each built-in tweak's editor, redraws.
    """
    form = _editing(mw.DafWidgets(_daf()).genes_heatmap(column_groups=mw.Type()))
    tweaks: Any = form._bound["tweaks"]

    def add(tweak_class: type) -> Any:
        assert _redraws(form, lambda: setattr(tweaks._blank_row._dropdown, "value", tweak_class)), tweak_class
        return tweaks._rows[-1]._editor

    size = add(mw.Size)
    assert _redraws(form, lambda: _pick_next(size._width.mode._dropdown))
    assert _redraws(form, lambda: setattr(size._width.number, "value", 640))
    assert _redraws(form, lambda: _pick_next(size._height.mode._dropdown))
    margins = add(mw.Margins)
    assert _redraws(form, lambda: setattr(margins._number_per_name["left"], "value", 30))
    ticks_angles = add(mw.TicksAngles)
    assert _redraws(form, lambda: setattr(ticks_angles._horizontal.checkbox, "value", True))
    title = add(mw.Title)
    assert _redraws(form, lambda: setattr(title._text, "value", "Genes"))
    legends = add(mw.Legends)
    assert _redraws(form, lambda: _pick_next(legends._is_shown._dropdown))
    dendograms = add(mw.Dendograms)
    assert _redraws(form, lambda: setattr(dendograms._number_per_name["rows_size"], "value", 40))
    groups_gaps = add(mw.GroupsGaps)
    assert _redraws(form, lambda: setattr(groups_gaps._number_per_name["groups"], "value", 7))
