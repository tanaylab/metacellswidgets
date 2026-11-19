"""
Run the compile test's cases (see ``compile_cases``), as ``python -m tests.compile_executor <directory>``, in a fresh
process with compile tracing enabled (``METACELLS_TRACE_COMPILE``). Each case calls every entry point into Julia a user
reaches, in a script or in a notebook: building the graph, each format of it, its file name, and drawing it in an editor.
Each call which compiles raises (``ErrorHandler``), and is printed as ``RAISED <case> <entry point>: <message>``. The
data of each storage variant is made in the ``directory``. At the end, this prints the compile report.
"""

import os
import sys
from typing import Callable
from typing import Dict
from typing import List
from typing import Tuple

import dafpy as dp

import metacellswidgets as mw
from metacellswidgets.forms import GraphForm
from metacellswidgets.forms import _EditSession

from .compile_cases import CANARY
from .compile_cases import CASES
from .compile_cases import CompileCase
from .compile_data import STORAGES


def _draw_in_editor(form: GraphForm) -> None:
    # Draw the form's graph in an editor, as the browser shows it (without a kernel, as the editing tests do).
    session = _EditSession(form.source, form)
    session._show_form()  # pylint: disable=protected-access
    form._poll_redraw(session._redraw)  # pylint: disable=protected-access


def _entry_points(form: GraphForm) -> List[Tuple[str, Callable[[], object]]]:
    # Every entry point into Julia a user reaches for the ``form``, by name. The graph is built once, as each format of
    # a shown graph converts the graph the form kept.
    graph = form.graph()
    return [
        ("fig", lambda: graph.fig),
        ("scripted_json", lambda: graph.scripted_json),
        ("svg", lambda: graph.svg),
        ("png", lambda: graph.png),
        ("html", lambda: graph.html),
        ("standalone_html", lambda: graph.standalone_html),
        ("file_name", form.file_name),
        ("editor", lambda: _draw_in_editor(form)),
    ]


def _run(case: CompileCase, source: mw.DafWidgets) -> None:
    # Run every entry point of the ``case``, printing each which raised because it compiled.
    try:
        form = case.make_form(source)
        entry_points = _entry_points(form)
    except RuntimeError as error:
        print(f"RAISED {case.name} graph: {error}", flush=True)
        return
    for name, entry_point in entry_points:
        try:
            entry_point()
        except RuntimeError as error:
            print(f"RAISED {case.name} {name}: {error}", flush=True)


def main(directory: str) -> None:
    """
    Run all the cases, then the canary, then print the compile report.
    """
    source_of_storage: Dict[str, mw.DafWidgets] = {}
    for case in [*CASES, CANARY]:
        print(f"CASE {case.name}", flush=True)
        source = source_of_storage.get(case.storage)
        if source is None:
            # Writing the data isn't what a user does here, so what it compiles is ignored. Opening it is.
            storage_directory = os.path.join(directory, case.storage)
            os.makedirs(storage_directory)
            dp.compile_handler(dp.AbnormalHandler.IgnoreHandler)
            open_daf = STORAGES[case.storage](storage_directory)
            dp.compile_handler(dp.AbnormalHandler.ErrorHandler)
            try:
                source = mw.DafWidgets(open_daf())
            except RuntimeError as error:
                # The error came after opening it, so open it again (now compiled) to run the cases on it.
                print(f"RAISED {case.name} open: {error}", flush=True)
                source = mw.DafWidgets(open_daf())
            source_of_storage[case.storage] = source
        _run(case, source)
    dp.compile_report()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m tests.compile_executor <directory>")
    main(sys.argv[1])
