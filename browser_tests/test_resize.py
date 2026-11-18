"""
Test resizing the editor's figure as a browser shows it: by dragging its bars, and by the width of the window.
"""

from typing import Tuple

from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page

from .conftest import cell_source
from .conftest import open_editor
from .conftest import wait_for_cell

# The cell which opens the editor of a gene-gene graph, whose axes keep the same scale by default.
_EDIT = "source.gene_gene(x_gene='A', y_gene='B').edit().fig"


def _drawn_size(cell: Locator) -> Tuple[int, int]:
    # The width and height the editor's figure is drawn at.
    width, height = cell.locator(".js-plotly-plot").evaluate(
        "(graph) => [graph._fullLayout.width, graph._fullLayout.height]"
    )
    return int(width), int(height)


def _widen_window(notebook: Page, cell: Locator, check: str, *args: object) -> None:
    # Widen the window by 300 pixels, wait until the ``check`` function of the graph (and the ``args``) is true, and
    # restore the window.
    viewport = notebook.viewport_size
    assert viewport is not None
    notebook.set_viewport_size({"width": viewport["width"] + 300, "height": viewport["height"]})
    try:
        notebook.wait_for_function(check, arg=[cell.locator(".js-plotly-plot").element_handle(), *args], timeout=60_000)
    finally:
        notebook.set_viewport_size(viewport)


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
    _widen_window(notebook, cell, "([graph, width]) => graph._fullLayout.width >= width + 200", width)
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
        cell,
        "([graph, width]) => graph._fullLayout.width >= width + 200 && window.browser_tests.is_same_scale(graph)",
        width,
    )
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)
