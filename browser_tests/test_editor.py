"""
Test the editor as a browser shows it: it draws the figure, redraws it after a change, and rewrites its cell when done.
"""

from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page

from .conftest import cell_source
from .conftest import run_cell
from .conftest import start_cell
from .conftest import wait_for_cell

# The cell which opens the editor of a gene-gene graph, whose axes keep the same scale by default.
_EDIT = "source.gene_gene(x_gene='A', y_gene='B').edit().fig"


def _open_editor(notebook: Page) -> int:
    # Open the editor in a new cell, wait until it has drawn its figure, and give the cell's index.
    run_cell(
        notebook,
        "import metacellswidgets as mw\n"
        "from tests.test_daf_widgets import _full_daf\n"
        "source = mw.DafWidgets(_full_daf())",
    )
    index = start_cell(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    cell.locator(".js-plotly-plot").wait_for(timeout=600_000)
    cell.locator("button:has(i.fa-check):not([disabled])").wait_for()
    return index


def _scale_anchor(cell: Locator) -> str | None:
    # The axis the y axis of the editor's figure keeps the same scale as, if any.
    return cell.locator(".js-plotly-plot").evaluate("(graph) => graph.layout.yaxis.scaleanchor || null")


def _pick_independent_scales(notebook: Page, cell: Locator) -> None:
    # Pick the independent scales in the editor, and wait until the figure is redrawn without the same scale.
    cell.locator("select", has=notebook.locator("option", has_text="Independent scales")).select_option(
        label="Independent scales"
    )
    notebook.wait_for_function(
        "(graph) => graph.layout.yaxis.scaleanchor === undefined",
        arg=cell.locator(".js-plotly-plot").element_handle(),
        timeout=60_000,
    )


def test_done_writes_the_change(notebook: Page) -> None:
    """
    The editor draws the figure with the same scale. Picking independent scales redraws it, and "Done" writes the
    change into the cell, removing the edit call.
    """
    index = _open_editor(notebook)
    cell = notebook.locator(".jp-Cell").nth(index)
    assert _scale_anchor(cell) == "x"
    _pick_independent_scales(notebook, cell)
    cell.locator("button:has(i.fa-check)").click()
    wait_for_cell(notebook, index)
    assert cell_source(notebook, index) == "source.gene_gene(x_gene='A', y_gene='B', same_scale=False).fig"


def test_cancel_keeps_the_cell(notebook: Page) -> None:
    """
    "Cancel" ends the editor without writing the change into the cell.
    """
    index = _open_editor(notebook)
    cell = notebook.locator(".jp-Cell").nth(index)
    _pick_independent_scales(notebook, cell)
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)
    assert "same_scale" not in cell_source(notebook, index)


def test_revert_restores_the_arguments(notebook: Page) -> None:
    """
    "Revert" restores the arguments the editor opened with, so "Done" then writes no change.
    """
    index = _open_editor(notebook)
    cell = notebook.locator(".jp-Cell").nth(index)
    _pick_independent_scales(notebook, cell)
    cell.locator("button:has(i.fa-undo):not([disabled])").click()
    notebook.wait_for_function(
        "(graph) => graph.layout.yaxis.scaleanchor === 'x'",
        arg=cell.locator(".js-plotly-plot").element_handle(),
        timeout=60_000,
    )
    cell.locator("button:has(i.fa-check)").click()
    wait_for_cell(notebook, index)
    assert cell_source(notebook, index) == "source.gene_gene(x_gene='A', y_gene='B').fig"
