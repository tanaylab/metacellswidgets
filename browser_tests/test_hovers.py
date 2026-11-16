"""
Test the hovers which the browser builds.
"""

from playwright.sync_api import Page  # type: ignore

from .conftest import hover_labels
from .conftest import run_cell

# Points across the plot area, some of which may fall in the gaps between groups (which have no hover).
_FRACTIONS = [(0.1 * index_x + 0.05, 0.1 * index_y + 0.05) for index_x in range(3) for index_y in range(3)]


def test_genes_heatmap_cell_hovers(notebook: Page) -> None:
    """
    A genes heatmap's figure in a cell holds no hover text for its cells. The browser builds it, and hovering a cell
    shows its full label: its value, its gene's lines and its metacell's lines.
    """
    run_cell(
        notebook,
        "import metacellswidgets as mw\n"
        "from tests.test_genes_heatmap import _daf\n"
        "form = mw.DafWidgets(_daf()).genes_heatmap()",
    )
    cell = run_cell(notebook, "form.fig")
    notebook.wait_for_function(
        "(cell) => window.browserTests.isFirstTraceHoverBuilt(cell)", arg=cell.element_handle(), timeout=60_000
    )
    labels = [label for label in hover_labels(notebook, cell.locator(".js-plotly-plot"), _FRACTIONS) if label]
    assert labels
    for label in labels:
        assert "fold from median: " in label
        assert "gene: " in label
        assert "metacell: " in label
