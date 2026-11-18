"""
Test resizing the editor's figure as a browser shows it: by dragging its bars, and by the width of the window. Also
test that a heatmap's gaps keep their pixels at any width, in the editor, in a cell, and in an HTML page.
"""

from typing import Tuple

from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page

from .conftest import cell_source
from .conftest import open_editor
from .conftest import open_server_file
from .conftest import run_cell
from .conftest import wait_for_cell

# The cell which opens the editor of a gene-gene graph, whose axes keep the same scale by default.
_EDIT = "source.gene_gene(x_gene='A', y_gene='B').edit().fig"

# The cell which makes ``heatmap_source``, the widgets of the data of the genes heatmap's tests.
_HEATMAP_SOURCE = (
    "from tests.test_genes_heatmap import _daf as _heatmap_daf\nheatmap_source = mw.DafWidgets(_heatmap_daf())"
)

# A genes heatmap whose columns are grouped by type, with gaps of SomeGraphs' default 5 pixels between the groups.
_GROUPED = "heatmap_source.genes_heatmap(column_groups=mw.Type())"

# Whether a Plotly graph is drawn at least ``width`` pixels wide, and the shapes which cover its gaps are 5 pixels wide.
_HAS_EXACT_GAPS = (
    "([graph, width]) => {"  # NOT F-STRING
    " const widths = [...graph.querySelectorAll('.shapelayer path')]"
    ".map((path) => path.getBoundingClientRect().width);"
    " return graph._fullLayout.width >= width && widths.length > 0"
    " && widths.every((each) => Math.abs(each - 5) < 0.6); }"
)


def _drawn_size(cell: Locator) -> Tuple[int, int]:
    # The width and height the editor's figure is drawn at.
    width, height = cell.locator(".js-plotly-plot").evaluate(
        "(graph) => [graph._fullLayout.width, graph._fullLayout.height]"
    )
    return int(width), int(height)


def _widen_window(page: Page, graph: Locator, check: str, *args: object) -> None:
    # Widen the window of the ``page`` by 300 pixels, wait until the ``check`` function of the Plotly ``graph`` (and the
    # ``args``) is true, and restore the window.
    viewport = page.viewport_size
    assert viewport is not None
    page.set_viewport_size({"width": viewport["width"] + 300, "height": viewport["height"]})
    try:
        page.wait_for_function(check, arg=[graph.element_handle(), *args], timeout=60_000)
    finally:
        page.set_viewport_size(viewport)


def test_dragging_the_height(notebook: Page) -> None:
    """
    Dragging the bar under the figure sets the height of a ``Size`` tweak, which redraws the figure at that height, and
    "Done" writes it into the cell.
    """
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    _, height = _drawn_size(cell)
    height_bar = cell.locator("[style*='ns-resize']").bounding_box()
    assert height_bar is not None
    middle_x = height_bar["x"] + height_bar["width"] / 2
    middle_y = height_bar["y"] + height_bar["height"] / 2
    notebook.mouse.move(middle_x, middle_y)
    notebook.mouse.down()
    notebook.mouse.move(middle_x, middle_y + 100, steps=10)
    notebook.mouse.up()
    notebook.wait_for_function(
        "([graph, height]) => graph._fullLayout.height === height",
        arg=[cell.locator(".js-plotly-plot").element_handle(), height + 100],
        timeout=60_000,
    )
    cell.locator("button:has(i.fa-check)").click()
    wait_for_cell(notebook, index)
    assert f"mw.Size(height={height + 100})" in cell_source(notebook, index)


def test_width_follows_the_window(notebook: Page) -> None:
    """
    Without a ``Size`` tweak, the figure is as wide as its cell, so a wider window draws it wider.
    """
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    width, _ = _drawn_size(cell)
    _widen_window(
        notebook,
        cell.locator(".js-plotly-plot"),
        "([graph, width]) => graph._fullLayout.width >= width + 200",
        width,
    )
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)


def test_same_scale_stays_square(notebook: Page) -> None:
    """
    A gene-gene graph keeps the same scale on both axes (a unit is as many pixels on both), also after its width
    changes.
    """
    index = open_editor(notebook, _EDIT)
    cell = notebook.locator(".jp-Cell").nth(index)
    assert cell.locator(".js-plotly-plot").evaluate("(graph) => window.browser_tests.is_same_scale(graph)")
    width, _ = _drawn_size(cell)
    _widen_window(
        notebook,
        cell.locator(".js-plotly-plot"),
        "([graph, width]) => graph._fullLayout.width >= width + 200 && window.browser_tests.is_same_scale(graph)",
        width,
    )
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)


def _check_gaps_follow_the_window(page: Page, graph: Locator) -> None:
    # Check the gaps of the Plotly ``graph`` are drawn 5 pixels wide, and stay so when the ``page``'s window is wider.
    page.wait_for_function(_HAS_EXACT_GAPS, arg=[graph.element_handle(), 0], timeout=60_000)
    width = int(graph.evaluate("(graph) => graph._fullLayout.width"))
    _widen_window(page, graph, _HAS_EXACT_GAPS, width + 200)


def test_editor_gaps_follow_the_window(notebook: Page) -> None:
    """
    The gaps between the groups of a heatmap in the editor keep their pixels at any width of the window.
    """
    run_cell(notebook, _HEATMAP_SOURCE)
    index = open_editor(notebook, f"{_GROUPED}.edit().fig")
    cell = notebook.locator(".jp-Cell").nth(index)
    _check_gaps_follow_the_window(notebook, cell.locator(".js-plotly-plot"))
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)


def test_figure_gaps_follow_the_window(notebook: Page) -> None:
    """
    The gaps between the groups of a heatmap shown by a cell keep their pixels at any width of the window.
    """
    run_cell(notebook, _HEATMAP_SOURCE)
    cell = run_cell(notebook, f"{_GROUPED}.fig")
    graph = cell.locator(".js-plotly-plot")
    graph.wait_for(timeout=60_000)
    _check_gaps_follow_the_window(notebook, graph)


def test_page_gaps_follow_the_window(notebook: Page, server: str) -> None:
    """
    The gaps between the groups of a heatmap in its standalone HTML page keep their pixels at any width of the window.
    """
    run_cell(
        notebook,
        f"{_HEATMAP_SOURCE}\n" f"open('grouped_heatmap.html', 'w', encoding='utf8').write({_GROUPED}.standalone_html)",
    )
    page = open_server_file(notebook, server, "grouped_heatmap.html")
    try:
        graph = page.locator(".js-plotly-plot")
        graph.wait_for(timeout=60_000)
        _check_gaps_follow_the_window(page, graph)
    finally:
        page.close()
