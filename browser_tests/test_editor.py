"""
Test the editor as a browser shows it: it draws the figure, redraws it after a change, and rewrites its cell when done.
"""

from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page

from .conftest import cell_source
from .conftest import open_editor
from .conftest import pick_independent_scales
from .conftest import wait_for_cell

# The cell which opens the editor of a gene-gene graph, whose axes keep the same scale by default.
_EDIT = "source.gene_gene(x_gene='A', y_gene='B').edit().fig"


def _scale_anchor(cell: Locator) -> str | None:
    # The axis the y axis of the editor's figure keeps the same scale as, if any.
    return cell.locator(".js-plotly-plot").evaluate("(graph) => graph.layout.yaxis.scaleanchor || null")


def test_done_writes_the_change(notebook: Page) -> None:
    """
    The editor draws the figure with the same scale. Picking independent scales redraws it, and "Done" writes the
    change into the cell, removing the edit call.
    """
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    assert _scale_anchor(cell) == "x"
    pick_independent_scales(notebook, cell)
    cell.locator("button:has(i.fa-check)").click()
    wait_for_cell(notebook, index)
    assert cell_source(notebook, index) == "source.gene_gene(x_gene='A', y_gene='B', same_scale=False).fig"


def test_figure_sends_no_deltas(notebook: Page) -> None:
    """
    The editor's figure reports its draws, but never sends plotly's deltas (the figure's data and layout, as the browser
    completed them) back to the kernel: for a large figure such a message exceeds the server's limit and is dropped, and
    then no later message of the figure arrives.
    """
    notebook.evaluate("() => window.browser_tests.record_sent_updates()")
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    notebook.wait_for_function(
        "() => window.browser_tests.sent_update_names().includes('drawn_request')", timeout=60_000
    )
    names = notebook.evaluate("() => window.browser_tests.sent_update_names()")
    assert not [name for name in names if name.startswith("_js2py_") and name.endswith(("Delta", "Deltas"))]
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)


def test_cancel_keeps_the_cell(notebook: Page) -> None:
    """
    "Cancel" ends the editor without writing the change into the cell.
    """
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    pick_independent_scales(notebook, cell)
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)
    assert "same_scale" not in cell_source(notebook, index)


def test_revert_restores_the_arguments(notebook: Page) -> None:
    """
    "Revert" restores the arguments the editor opened with, so "Done" then writes no change.
    """
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    pick_independent_scales(notebook, cell)
    cell.locator("button:has(i.fa-undo):not([disabled])").click()
    notebook.wait_for_function(
        "(graph) => graph.layout.yaxis.scaleanchor === 'x'",
        arg=cell.locator(".js-plotly-plot").element_handle(),
        timeout=60_000,
    )
    cell.locator("button:has(i.fa-check)").click()
    wait_for_cell(notebook, index)
    assert cell_source(notebook, index) == "source.gene_gene(x_gene='A', y_gene='B').fig"
