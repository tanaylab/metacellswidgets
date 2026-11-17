"""
Test how shown graphs and editors interact with their cells, as a browser shows them: the "Edit" button of a shown graph,
and running another cell while an editor is open.
"""

from playwright.sync_api import Page  # type: ignore

from .conftest import cell_source
from .conftest import open_editor
from .conftest import pick_independent_scales
from .conftest import run_cell
from .conftest import start_cell
from .conftest import wait_for_cell

# The cell which shows a gene-gene graph.
_SHOW = "source.gene_gene(x_gene='A', y_gene='B').fig"


def test_edit_button_edits_the_graph(notebook: Page) -> None:
    """
    A shown graph has an "Edit" button, which adds the edit call to its cell, and runs it, opening the editor.
    """
    index = start_cell(notebook, _SHOW)
    cell = wait_for_cell(notebook, index)
    cell.locator("button[title='Edit']").click()
    cell.locator("button:has(i.fa-check):not([disabled])").wait_for(timeout=600_000)
    assert cell_source(notebook, index) == "source.gene_gene(x_gene='A', y_gene='B').edit().fig"
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)


def test_running_another_cell_pauses_the_editor(notebook: Page) -> None:
    """
    Running another cell while an editor is open pauses the editor: its cell keeps the edit call, with the arguments
    changed so far, and the other cell runs.
    """
    index = open_editor(notebook, "source.gene_gene(x_gene='A', y_gene='B').edit().fig")
    pick_independent_scales(notebook, notebook.locator(".jp-Cell").nth(index))
    other = start_cell(notebook, "paused = 'yes'")
    wait_for_cell(notebook, index)
    wait_for_cell(notebook, other)
    assert cell_source(notebook, index) == "source.gene_gene(x_gene='A', y_gene='B', same_scale=False).edit().fig"
    assert "yes" in run_cell(notebook, "paused").inner_text()
