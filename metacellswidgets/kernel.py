"""
Let an editor block its cell while its widgets keep working.

A form's editor blocks the cell that edits it until the user clicks "Done". Five things make that work:

* The editor's widgets are routed to a kernel subshell this module owns. The subshell's thread handles their messages
  while the cell blocks the main thread. ``ipykernel`` would otherwise send them to the main shell, where they would
  wait behind the blocked cell.

* Julia only runs on the main thread, which started it. A Julia call from another thread can hang, e.g. when Julia
  needs every thread to stop for garbage collection. So widget callbacks hand Julia work to the blocked cell, which
  runs it and returns the result.

* ``juliacall``'s IPython extension flushes Julia's output after every comm message, on whatever thread handles it. That
  flush never returns on a subshell thread, so it is wrapped to only run on the main thread. This happens when this
  module is imported.

* ``ipywidgets`` shows an exception raised in a widget callback by IPython's ``showtraceback``. While the editor is
  shown, these exceptions go to its error area instead, next to its graph.

* A request to run a cell waits behind the blocked cell. So the editor notices such a request as it arrives, and ends,
  which lets the cell run.

All of this uses internals of ``ipykernel`` 7, which is why the package requires ``ipykernel>=7.3,<8``.
"""

import queue
import threading
import traceback
from contextlib import contextmanager
from typing import Any
from typing import Callable
from typing import Dict
from typing import Iterator
from typing import List
from typing import TypeVar

from dafpy.julia_import import jl
from IPython import get_ipython
from ipywidgets import Widget  # type: ignore

__all__: List[str] = []

T = TypeVar("T")


def _wrap_julia_flush_hook() -> None:
    # Replace ``juliacall``'s ``post_execute`` hook with one which only flushes on the main thread. Does nothing outside
    # IPython, or if the ``juliacall`` extension wasn't loaded.
    shell = get_ipython()
    if shell is None or not hasattr(jl.PythonCall, "_ipython"):
        return
    flush_stdio = jl.PythonCall._ipython._flush_stdio  # pylint: disable=protected-access
    if flush_stdio not in shell.events.callbacks["post_execute"]:
        return

    def flush_stdio_on_main_thread() -> None:
        if threading.current_thread() is threading.main_thread():
            flush_stdio()

    shell.events.unregister("post_execute", flush_stdio)
    shell.events.register("post_execute", flush_stdio_on_main_thread)


_wrap_julia_flush_hook()

_OWNED_SUBSHELL_ID: str | None = None


def _owned_subshell_id() -> str:
    # The id of the kernel subshell this module owns, created on first use. Subshells are created on the shell channel
    # thread, so the creation is scheduled there.
    global _OWNED_SUBSHELL_ID  # pylint: disable=global-statement
    if _OWNED_SUBSHELL_ID is None:
        manager = get_ipython().kernel.shell_channel_thread.manager
        created: Dict[str, Any] = {}
        is_created = threading.Event()

        def create() -> None:
            try:
                created["id"] = manager._create_subshell()  # pylint: disable=protected-access
            except BaseException as error:  # pylint: disable=broad-except
                created["error"] = error
            is_created.set()

        manager._shell_channel_io_loop.add_callback(create)  # pylint: disable=protected-access
        if not is_created.wait(10):
            raise RuntimeError("timed out creating a kernel subshell")
        if "error" in created:
            raise created["error"]
        _OWNED_SUBSHELL_ID = created["id"]
    return _OWNED_SUBSHELL_ID


def _route_to_subshell(widget: Any, subshell_id: str) -> None:
    # Route the frontend messages of the widget, and of all the widgets it contains, to the subshell. A widget without a
    # comm yet is skipped; it is routed when it gets one (see ``_routing_new_widgets``).
    if widget.comm is not None:
        widget.comm._reply_subshell_for = lambda _data, _default: subshell_id  # pylint: disable=protected-access
    for child in getattr(widget, "children", ()):
        _route_to_subshell(child, subshell_id)


@contextmanager
def _routing_new_widgets(subshell_id: str) -> Iterator[None]:
    # Route the frontend messages of every widget constructed in this context to the subshell. An editor creates widgets
    # while its cell blocks (e.g. the editor of a property picked from a list), whose messages would otherwise wait for
    # the blocked cell. ``ipywidgets`` has a single construction callback; any previous one is called too, and restored.
    previous = Widget._widget_construction_callback  # pylint: disable=protected-access

    def route(widget: Any) -> None:
        if previous is not None:
            previous(widget)
        # A widget may be constructed before its comm is opened. It is routed once it has one.
        if widget.comm is not None:
            _route_to_subshell(widget, subshell_id)
        else:
            widget.observe(lambda _change: _route_to_subshell(widget, subshell_id), names="comm")

    Widget.on_widget_constructed(route)
    try:
        yield
    finally:
        Widget.on_widget_constructed(previous)


@contextmanager
def _reporting_callback_errors(output: Any) -> Iterator[None]:
    # Show the exceptions of widget callbacks in the ``output`` (e.g. the error area of an editor), where the user sees
    # them. ``ipywidgets`` catches an exception raised while handling a frontend message, and shows it by IPython's
    # ``showtraceback``, which this replaces on the shell. The replacement runs inside that ``except``, so the exception
    # is still the current one. On exit, the shell's own ``showtraceback`` (or a previous replacement) is restored.
    shell = get_ipython()
    previous = shell.__dict__.get("showtraceback")

    def show_traceback(*_args: Any, **_kwargs: Any) -> None:
        output.append_stderr(traceback.format_exc())

    shell.showtraceback = show_traceback
    try:
        yield
    finally:
        if previous is None:
            del shell.showtraceback
        else:
            shell.showtraceback = previous


@contextmanager
def _noticing_cell_runs(on_cell_run: Callable[[str | None], None]) -> Iterator[None]:
    # Call ``on_cell_run`` with the cell's id (see ``_current_cell_id``) for each request to run a cell which arrives in
    # this context. Such a request waits behind a blocked cell, so this lets the blocked cell notice it. ``ipykernel``'s
    # shell channel thread reads the header of every request as it arrives, by the kernel session's ``deserialize``,
    # which this wraps; a request to run a cell is an ``execute_request`` to the main shell (with no subshell). The
    # callback runs on that thread. On exit, the session's own ``deserialize`` (or a previous wrapper) is restored. Does
    # nothing outside a kernel.
    kernel = getattr(get_ipython(), "kernel", None)
    if kernel is None:
        yield
        return
    session = kernel.session
    previous = session.__dict__.get("deserialize")
    deserialize = session.deserialize

    def noticing_deserialize(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        message = deserialize(*args, **kwargs)
        header = message["header"]
        if (
            threading.current_thread() is kernel.shell_channel_thread
            and header.get("msg_type") == "execute_request"
            and header.get("subshell_id") is None
        ):
            on_cell_run((message.get("metadata") or {}).get("cellId"))
        return message

    session.deserialize = noticing_deserialize
    try:
        yield
    finally:
        if previous is None:
            del session.deserialize
        else:
            session.deserialize = previous


# pylint: disable=missing-function-docstring


class _MainThreadJobs:
    # Jobs handed to the main thread while it blocks in ``serve``.

    def __init__(self) -> None:
        self._jobs: "queue.Queue[Callable[[], None]]" = queue.Queue()

    def run(self, job: Callable[[], T]) -> T:
        # Run the job on the main thread and return its result. On the main thread, run it directly. On any other
        # thread, hand it to ``serve`` and wait for it to finish.
        if threading.current_thread() is threading.main_thread():
            return job()
        result: Dict[str, Any] = {}
        is_finished = threading.Event()

        def run_job() -> None:
            try:
                result["value"] = job()
            except BaseException as error:  # pylint: disable=broad-except
                result["error"] = error
            is_finished.set()

        self._jobs.put(run_job)
        is_finished.wait()
        if "error" in result:
            raise result["error"]
        return result["value"]

    def wake(self) -> None:
        # Make ``serve`` check its condition now, rather than at its next poll.
        self._jobs.put(lambda: None)

    def serve(self, is_done: threading.Event, on_poll: Callable[[], None] | None = None) -> None:
        # Run handed jobs on the main thread until ``is_done`` is set. Call ``on_poll`` between jobs, about every 0.1
        # seconds. While serving, these are the jobs ``_on_main_thread`` hands work to.
        global _SERVING_JOBS  # pylint: disable=global-statement
        assert threading.current_thread() is threading.main_thread()
        _SERVING_JOBS = self
        try:
            while not is_done.is_set():
                if on_poll is not None:
                    on_poll()
                try:
                    job = self._jobs.get(timeout=0.1)
                except queue.Empty:
                    continue
                job()
        finally:
            _SERVING_JOBS = None


# pylint: enable=missing-function-docstring

_SERVING_JOBS: _MainThreadJobs | None = None


def _on_main_thread(function: Callable[[], T]) -> T:
    # Run the function on the main thread and return its result. A widget callback which may call Julia (e.g. through a
    # data source) runs its work through this, since widget callbacks may run on a subshell thread: an editor routes its
    # widgets to one, and ``ipykernel`` routes a widget's messages to the subshell its last message came from. While an
    # editor serves its jobs, the editor runs the function. Otherwise, the main thread's event loop runs it once the main
    # thread is idle (e.g. after the running cell), while this waits. On the main thread (e.g. in tests), or outside a
    # kernel, it runs directly.
    shell = get_ipython()
    if threading.current_thread() is threading.main_thread() or shell is None or not hasattr(shell, "kernel"):
        return function()
    jobs = _SERVING_JOBS
    if jobs is not None:
        return jobs.run(function)
    outcome: Dict[str, Any] = {}
    is_done = threading.Event()

    def run() -> None:
        try:
            outcome["result"] = function()
        except BaseException as error:  # pylint: disable=broad-except
            outcome["error"] = error
        is_done.set()

    shell.kernel.io_loop.add_callback(run)
    is_done.wait()
    if "error" in outcome:
        raise outcome["error"]
    return outcome["result"]
