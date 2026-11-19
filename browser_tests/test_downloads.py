"""
Test downloading graphs, as a browser does: the download button of a shown graph and of the editor, and the menu of the
formats.
"""

from pathlib import Path

from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page

from .conftest import open_editor
from .conftest import run_cell
from .conftest import wait_for_cell

# How long rendering and downloading a file may take (in milliseconds).
_DOWNLOAD_TIMEOUT = 120_000


def _is_on_top(entry: Locator) -> bool:
    """
    Whether the ``entry`` is what the page shows at its center, rather than hidden by whatever covers or clips it.
    """
    return bool(
        entry.evaluate(
            "(element) => {"  # NOT F-STRING
            " const box = element.getBoundingClientRect();"
            " return document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) === element;"
            " }"
        )
    )


def test_shown_graph_downloads(notebook: Page) -> None:
    """
    A shown graph's download button opens the menu of the formats. "Cancel" closes it. Picking a format downloads the
    graph's file, named by the form.
    """
    cell = run_cell(notebook, "source.gene_gene(x_gene='A', y_gene='B').fig")
    download_button = cell.locator("button[title='Download']")
    menu = cell.locator(".mw-download-menu")
    download_button.click()
    menu.wait_for(state="visible")
    menu.get_by_role("button", name="Cancel", exact=True).click()
    menu.wait_for(state="hidden")
    download_button.click()
    entry = menu.get_by_role("button", name="PNG", exact=True)
    entry.wait_for(state="visible")
    assert _is_on_top(entry)
    with notebook.expect_download(timeout=_DOWNLOAD_TIMEOUT) as download_info:
        entry.click()
    download = download_info.value
    assert download.suggested_filename == "A_vs_B.metacells.png"
    assert Path(download.path()).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    menu.wait_for(state="hidden")


def test_editor_downloads(notebook: Page) -> None:
    """
    The editor's download button opens the same menu. Picking a format downloads the shown graph's file, named by the
    edited form.
    """
    index = open_editor(notebook, "source.gene_gene(x_gene='A', y_gene='B').edit().fig")
    cell = notebook.locator(".jp-Cell").nth(index)
    cell.locator("button:has(i.fa-download):not([disabled])").click()
    menu = cell.locator(".mw-download-menu")
    entry = menu.get_by_role("button", name="HTML (standalone)", exact=True)
    entry.wait_for(state="visible")
    assert _is_on_top(entry)
    with notebook.expect_download(timeout=_DOWNLOAD_TIMEOUT) as download_info:
        entry.click()
    download = download_info.value
    assert download.suggested_filename == "A_vs_B.metacells.standalone.html"
    assert "plotly.js v4.1.1" in Path(download.path()).read_text(encoding="utf-8")
    cell.locator("button:has(i.fa-times)").click()
    wait_for_cell(notebook, index)
