"""
The fixtures of the browser tests: one JupyterLab server, one headless browser and one notebook, shared by all the
tests of a run, so the kernel (and its Julia) starts once. Each test runs its own cells in the notebook, and checks what
the browser shows.

These need, beside the ``test`` dependencies, Playwright's Chromium (``playwright install chromium``). Where the system
lacks the libraries it uses (e.g. ``libatk-bridge-2.0.so.0``, ``libgbm.so.1``), they are installed in the active conda
environment (``conda install -c conda-forge at-spi2-atk libgbm``), whose ``lib`` the browser is given.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any
from typing import Iterator

import pytest
from playwright.sync_api import Locator  # type: ignore
from playwright.sync_api import Page
from playwright.sync_api import sync_playwright

# The token of the server, which the tests pass in their requests.
_TOKEN = "browser-tests"

# The checkout, which the kernel imports ``metacellswidgets`` and the test builders (``tests``) from.
_CHECKOUT = Path(__file__).parent.parent

# How long to wait for anything which involves the kernel (its first cell starts Julia), in milliseconds.
_TIMEOUT = 600_000

# Requests to the local server, never through a proxy which the environment may name for other addresses.
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture(name="server", scope="session")
def server_fixture(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """
    A JupyterLab server on a free port, whose notebooks are in a temporary directory, and whose kernels import this
    checkout. It exposes the JupyterLab application to the page, so the tests can run commands.
    """
    root = tmp_path_factory.mktemp("notebooks")
    port = _free_port()
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join([str(_CHECKOUT), os.environ.get("PYTHONPATH", "")]))
    with open(root / "server.log", "w", encoding="utf8") as log:
        server = subprocess.Popen(  # pylint: disable=consider-using-with
            [
                sys.executable,
                "-m",
                "jupyterlab",
                "--no-browser",
                "--ip=127.0.0.1",
                f"--port={port}",
                f"--ServerApp.token={_TOKEN}",
                f"--ServerApp.root_dir={root}",
                "--LabApp.expose_app_in_browser=True",
            ],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 120
    while True:
        try:
            status = urllib.request.Request(f"{url}/api/status", headers={"Authorization": f"token {_TOKEN}"})
            with _LOCAL.open(status, timeout=5):
                break
        except OSError:
            assert time.monotonic() < deadline, f"the server didn't start (see {root / 'server.log'})"
            time.sleep(1)
    yield url
    server.terminate()
    server.wait(timeout=60)


@pytest.fixture(name="page", scope="session")
def page_fixture() -> Iterator[Page]:
    """
    A page of a headless browser, given the ``lib`` of the active environment (see above).
    """
    library_path = os.pathsep.join([str(Path(sys.prefix) / "lib"), os.environ.get("LD_LIBRARY_PATH", "")])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(env=dict(os.environ, LD_LIBRARY_PATH=library_path))
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        page.add_init_script(path=str(Path(__file__).parent / "notebook.js"))
        yield page
        browser.close()


@pytest.fixture(name="notebook", scope="session")
def notebook_fixture(server: str, page: Page) -> Page:
    """
    An empty notebook open in the ``page``, whose kernel is idle.
    """
    notebook = {
        "cells": [],
        "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}},
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    request = urllib.request.Request(
        f"{server}/api/contents/tests.ipynb",
        data=json.dumps({"type": "notebook", "content": notebook}).encode("utf8"),
        method="PUT",
        headers={"Content-Type": "application/json", "Authorization": f"token {_TOKEN}"},
    )
    with _LOCAL.open(request, timeout=30):
        pass
    page.goto(f"{server}/lab/tree/tests.ipynb?token={_TOKEN}")
    page.wait_for_function("() => window.browserTests.isKernelIdle()", timeout=_TIMEOUT)
    return page


def run_cell(notebook: Page, source: str) -> Locator:
    """
    Append a cell with the ``source`` code to the ``notebook``, run it, wait until the kernel is done with it, and return
    the cell (whose outputs may still be drawn by the browser).
    """
    index = start_cell(notebook, source)
    return wait_for_cell(notebook, index)


def start_cell(notebook: Page, source: str) -> int:
    """
    Append a cell with the ``source`` code to the ``notebook``, and start running it, without waiting for it (e.g. it
    opens an editor, which runs until it is done). Give its index, for :py:func:`wait_for_cell`.
    """
    return int(notebook.evaluate("(source) => window.browserTests.runCell(source)", source))


def wait_for_cell(notebook: Page, index: int) -> Locator:
    """
    Wait until the kernel is done with the cell at the ``index`` of the ``notebook``, check it didn't fail, and return
    it.
    """
    notebook.wait_for_function("(index) => window.browserTests.isCellDone(index)", arg=index, timeout=_TIMEOUT)
    cell = notebook.locator(".jp-Cell").nth(index)
    errors = cell.locator(".jp-OutputArea-output[data-mime-type*='error']")
    assert errors.count() == 0, f"the cell failed:\n{errors.first.inner_text()}"
    return cell


def cell_source(notebook: Page, index: int) -> str:
    """
    The code of the cell at the ``index`` of the ``notebook``, as it is now (e.g. after an editor rewrote it).
    """
    return str(notebook.evaluate("(index) => window.browserTests.cellSource(index)", index))


def hover_labels(notebook: Page, graph: Locator, fractions: Any) -> Iterator[str]:
    """
    Hover the largest plot area of a Plotly ``graph`` at each of the ``fractions`` (pairs of fractions of its width and
    height), and give the text of the hover label shown at each (empty if none).
    """
    # The mouse moves within the page as shown, so the graph is scrolled into it first.
    graph.scroll_into_view_if_needed()
    areas = [area.bounding_box() for area in graph.locator(".nsewdrag").all()]
    area = max((area for area in areas if area is not None), key=lambda area: area["width"] * area["height"])
    for fraction_x, fraction_y in fractions:
        notebook.mouse.move(0, 0)
        notebook.wait_for_timeout(200)
        notebook.mouse.move(area["x"] + area["width"] * fraction_x, area["y"] + area["height"] * fraction_y, steps=5)
        notebook.wait_for_timeout(500)
        yield "".join(graph.locator("g.hovertext").evaluate_all("nodes => nodes.map((node) => node.textContent)"))
