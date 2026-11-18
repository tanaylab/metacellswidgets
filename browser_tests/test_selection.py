"""
Test selecting points in the editor's figure, as a browser does it: by a box and by a lasso.
"""

from typing import Any
from typing import Dict
from typing import List

from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page

from .conftest import cell_source
from .conftest import open_editor
from .conftest import run_cell
from .conftest import wait_for_cell


def _plot_area(cell: Locator) -> Any:
    # The area of the plot of the editor's figure, where the points are.
    areas = [area.bounding_box() for area in cell.locator(".js-plotly-plot .nsewdrag").all()]
    return max((area for area in areas if area is not None), key=lambda area: area["width"] * area["height"])


def _drag(notebook: Page, points: List[Dict[str, float]]) -> None:
    # Drag the mouse through the ``points``.
    notebook.mouse.move(points[0]["x"], points[0]["y"])
    notebook.mouse.down()
    for point in points[1:]:
        notebook.mouse.move(point["x"], point["y"], steps=5)
    notebook.mouse.up()


def _select(notebook: Page, tool: str, arguments: str) -> None:
    # Open the editor of a gene-gene graph, pick the selection ``tool`` (``select`` or ``lasso``), drag around all the
    # plot, and finish. The cell then has the selection's ``arguments``, and all the points are selected. The form is
    # made in the same cell, as an edited form must be.
    index = open_editor(notebook, "form = source.gene_gene(x_gene='A', y_gene='B')\nform.edit().fig")
    cell = notebook.locator(".jp-Cell").nth(index)
    cell.locator(".js-plotly-plot").hover()
    cell.locator(f".modebar-btn[data-attr='dragmode'][data-val='{tool}']").click()
    area = _plot_area(cell)
    left, top = area["x"] + 2, area["y"] + 2
    right, bottom = area["x"] + area["width"] - 2, area["y"] + area["height"] - 2
    if tool == "select":
        _drag(notebook, [{"x": left, "y": top}, {"x": right, "y": bottom}])
    else:
        corners = [(left, top), (right, top), (right, bottom), (left, bottom), (left, top + 1)]
        _drag(notebook, [{"x": x, "y": y} for x, y in corners])
    notebook.wait_for_timeout(1000)
    n_selected = int(
        cell.locator(".js-plotly-plot").evaluate("(graph) => window.browser_tests.n_selected_points(graph)")
    )
    assert n_selected > 0
    cell.locator("button:has(i.fa-check)").click()
    wait_for_cell(notebook, index)
    assert f"{arguments}=" in cell_source(notebook, index)
    assert f"{n_selected}" in run_cell(notebook, "len(form.selected_names())").inner_text().split()


def test_box_selection(notebook: Page) -> None:
    """
    A box dragged around the points selects them all, and "Done" writes the box into the cell.
    """
    _select(notebook, "select", "selected_box")


def test_lasso_selection(notebook: Page) -> None:
    """
    A lasso drawn around the points selects them all, and "Done" writes the lasso into the cell.
    """
    _select(notebook, "lasso", "selected_lasso")
