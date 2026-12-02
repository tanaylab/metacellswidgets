"""
Run the compile test's cases (the package's ``CASES``, then the ``CANARY``) in a fresh process, with compile tracing
enabled (``METACELLS_TRACE_COMPILE``). Run it as ``python -m tests.compile_executor <directory>``. Each case builds its
graph and calls each of its ``entry_points``. Each call which compiles raises (``ErrorHandler``). It is printed as
``RAISED <case> <entry point>: <message>``. The data of each storage variant is made in the ``directory``. At the end,
this prints the compile report.
"""

import os
import sys
from typing import Dict

import dafpy as dp
from dafpy.compile_tracing import wrapped

import metacellswidgets as mw
from metacellswidgets.compile_cases import CASES
from metacellswidgets.compile_cases import CompileCase
from metacellswidgets.compile_cases import entry_points
from metacellswidgets.compile_data import STORAGES

from .compile_cases import CANARY


def _run(case: CompileCase, source: mw.DafWidgets) -> None:
    # Run every entry point of the ``case``, printing each which raised because it compiled.
    try:
        form = case.make_form(source)
        named_entry_points = entry_points(form)
    except RuntimeError as error:
        print(f"RAISED {case.name} graph: {error}", flush=True)
        return
    for name, entry_point in named_entry_points:
        if name == "editor":
            # Tracing wraps only the public functions, and the editor's own steps (making its widgets, drawing the
            # graph) are private, so what they compile would go unnoticed. This traces the whole entry point instead.
            entry_point = wrapped(entry_point)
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
