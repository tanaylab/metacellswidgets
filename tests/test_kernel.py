"""
Test letting an editor block its cell while its widgets keep working.

The jobs queue is tested in this process. The rest needs a real kernel, which is started for these tests, with this
checkout first in its ``PYTHONPATH``. Messages are sent to it the way a browser does, but without naming any subshell,
so only the routing done by the package can deliver them to its subshell.
"""

import os
import re
import sys
import threading
import time
from typing import Any
from typing import Callable
from typing import Dict
from typing import Iterator
from typing import List
from typing import Tuple

import pytest
from jupyter_client.manager import KernelManager  # type: ignore

from metacellswidgets.kernel import _MainThreadJobs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_main_thread_jobs_run_on_the_main_thread() -> None:
    """
    A job handed from another thread runs on the main thread, and its result comes back.
    """
    jobs = _MainThreadJobs()
    is_done = threading.Event()
    results: Dict[str, Any] = {}

    def other_thread() -> None:
        results["value"] = jobs.run(lambda: threading.current_thread().name)
        is_done.set()
        jobs.wake()

    threading.Thread(target=other_thread).start()
    jobs.serve(is_done)
    assert results["value"] == "MainThread"


def test_main_thread_jobs_pass_errors_back() -> None:
    """
    An error raised by a job is raised in the thread which handed it.
    """
    jobs = _MainThreadJobs()
    is_done = threading.Event()
    results: Dict[str, Any] = {}

    def fail() -> None:
        raise ValueError("job failed")

    def other_thread() -> None:
        try:
            jobs.run(fail)
        except ValueError as error:
            results["error"] = str(error)
        is_done.set()
        jobs.wake()

    threading.Thread(target=other_thread).start()
    jobs.serve(is_done)
    assert results["error"] == "job failed"


def test_main_thread_jobs_run_directly_on_the_main_thread() -> None:
    """
    A job handed on the main thread runs at once, with no ``serve``.
    """
    assert _MainThreadJobs().run(lambda: 1 + 1) == 2


@pytest.fixture(name="kernel", scope="module")
def kernel_fixture(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Tuple[Any, Any]]:
    """
    A kernel running this Python, which sees this checkout, and a client connected to it. They talk over local (IPC)
    sockets in a temporary directory, since the kernel warns about unencrypted TCP.
    """
    sockets = tmp_path_factory.mktemp("kernel") / "sockets"
    manager = KernelManager(kernel_name="python3", transport="ipc", ip=str(sockets))
    kernel_spec = manager.kernel_spec
    assert kernel_spec is not None
    kernel_spec.argv = [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"]  # NOT F-STRING
    environment = dict(os.environ)
    environment["PYTHONPATH"] = ROOT + os.pathsep + environment.get("PYTHONPATH", "")
    manager.start_kernel(env=environment)
    client = manager.client()
    client.start_channels()
    client.wait_for_ready(timeout=60)
    try:
        yield manager, client
    finally:
        client.stop_channels()
        manager.shutdown_kernel(now=True)


def _execute(client: Any, code: str, timeout: float = 300) -> str:
    # Run the code in the kernel, wait for it to finish, and return what it printed.
    message_id = client.execute(code)
    return _outputs(client, message_id, timeout)


def _outputs(client: Any, message_id: str, timeout: float) -> str:
    # What the execution printed, once the kernel is idle again. Raise if it failed.
    texts = []
    deadline = time.time() + timeout
    while True:
        message = client.get_iopub_msg(timeout=max(deadline - time.time(), 0.1))
        if message["parent_header"].get("msg_id") != message_id:
            continue
        kind = message["msg_type"]
        if kind == "stream":
            texts.append(message["content"]["text"])
        elif kind == "error":
            raise AssertionError(message["content"]["ename"] + ": " + message["content"]["evalue"])
        elif kind == "status" and message["content"]["execution_state"] == "idle":
            return "".join(texts)


def test_import_wraps_the_julia_flush_hook(kernel: Tuple[Any, Any]) -> None:
    """
    Importing the package replaces ``juliacall``'s raw flush hook.
    """
    _, client = kernel
    output = _execute(
        client,
        "import metacellswidgets\n"
        "from dafpy.julia_import import jl\n"
        "print(hasattr(jl.PythonCall, '_ipython'))\n"
        "print(jl.PythonCall._ipython._flush_stdio in get_ipython().events.callbacks['post_execute'])\n",
    )
    # Starting Julia prints its own messages first.
    assert output.split()[-2:] == ["True", "False"]


def test_widget_messages_reach_a_blocked_cell(kernel: Tuple[Any, Any]) -> None:
    """
    While a cell blocks serving jobs, a click is handled on the owned subshell, and its job runs on the main thread.
    """
    _, client = kernel
    model_id = _execute(
        client,
        "import threading\n"
        "import ipywidgets\n"
        "from metacellswidgets.kernel import _MainThreadJobs, _owned_subshell_id, _route_to_subshell\n"
        "button = ipywidgets.Button()\n"
        "jobs = _MainThreadJobs()\n"
        "is_done = threading.Event()\n"
        "threads = {}\n"  # NOT F-STRING
        "def on_click(_button):\n"
        "    threads['callback'] = threading.current_thread().name\n"
        "    threads['job'] = jobs.run(lambda: threading.current_thread().name)\n"
        "    is_done.set()\n"
        "    jobs.wake()\n"
        "button.on_click(on_click)\n"
        "_route_to_subshell(button, _owned_subshell_id())\n"
        "print(button.model_id)\n",
    ).strip()

    message_id = client.execute("jobs.serve(is_done)\nprint(threads['callback'], threads['job'])\n")
    time.sleep(1)
    click = client.session.msg(
        "comm_msg", {"comm_id": model_id, "data": {"method": "custom", "content": {"event": "click"}}}
    )
    client.shell_channel.send(click)

    callback_thread, job_thread = _outputs(client, message_id, timeout=60).split()
    assert callback_thread.startswith("subshell-")
    assert job_thread == "MainThread"


def test_callback_errors_are_reported(kernel: Tuple[Any, Any]) -> None:
    """
    While reporting, an exception raised in a widget callback is shown in the given output.
    """
    _, client = kernel
    model_id = _execute(
        client,
        "import threading\n"
        "import ipywidgets\n"
        "from metacellswidgets.kernel import _MainThreadJobs, _owned_subshell_id, _reporting_callback_errors\n"
        "from metacellswidgets.kernel import _route_to_subshell\n"
        "output = ipywidgets.Output()\n"
        "text = ipywidgets.Text()\n"
        "jobs = _MainThreadJobs()\n"
        "is_done = threading.Event()\n"
        "def fail(_change):\n"
        "    raise ValueError('callback failed')\n"
        "text.observe(fail, names='value')\n"
        "_route_to_subshell(text, _owned_subshell_id())\n"
        "print(text.model_id)\n",
    ).strip()

    # Serving ends once the output shows the exception, so it is reported before the reporting stops.
    message_id = client.execute(
        "with _reporting_callback_errors(output):\n"
        "    jobs.serve(is_done, lambda: is_done.set() if output.outputs else None)\n"
        "print('callback failed' in ''.join(entry.get('text', '') for entry in output.outputs))\n"
    )
    time.sleep(1)
    _send_state(client, {"comm_id": model_id}, {"value": "x"})
    assert _outputs(client, message_id, timeout=60).split()[-1] == "True"


def _is_gene_picker(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the combobox of a gene picker.
    return state.get("_model_name") == "ComboboxModel" and state.get("placeholder") == "Gene"


def _is_done_button(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the "Done" button.
    return state.get("_model_name") == "ButtonModel" and state.get("tooltip") == "Done"


def _is_class_choice(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the dropdown of a picker of a property or of a tweak. It is opened with no options,
    # which are set right after (unlike the axis picker's dropdown).
    return state.get("_model_name") == "DropdownModel" and not state.get("_options_labels")


# The latest state of each widget the kernel opened, by its comm id, as the browser knows it.
_STATE_PER_COMM_ID: Dict[str, Dict[str, Any]] = {}

# The messages ``_choose`` read while it waited for options, kept (in order) for ``_opened_widgets``.
_KEPT_MESSAGES: List[Dict[str, Any]] = []


def _track(message: Dict[str, Any]) -> None:
    # Keep the state of a widget the ``message`` opens, or the changes of a widget's state it sends.
    content = message["content"]
    if message["msg_type"] == "comm_open":
        _STATE_PER_COMM_ID[content["comm_id"]] = dict(content["data"].get("state", {}))
    elif message["msg_type"] == "comm_msg" and content["data"].get("method") == "update":
        _STATE_PER_COMM_ID.setdefault(content["comm_id"], {}).update(content["data"].get("state", {}))


def _opened_widgets(
    client: Any, is_wanted: Callable[[Dict[str, Any]], bool], count: int, timeout: float = 300
) -> List[Dict[str, Any]]:
    # The states (with their comm ids) of the next ``count`` widgets the kernel opens which are wanted, in the order they
    # are opened. Widgets an editor creates while its cell blocks are opened by the main thread on behalf of a widget
    # message, so the message which opened them isn't checked.
    widgets: List[Dict[str, Any]] = []
    deadline = time.time() + timeout
    while len(widgets) < count:
        if _KEPT_MESSAGES:
            message = _KEPT_MESSAGES.pop(0)
        else:
            message = client.get_iopub_msg(timeout=max(deadline - time.time(), 0.1))
            _track(message)
        if message["msg_type"] == "error":
            raise AssertionError(message["content"]["ename"] + ": " + message["content"]["evalue"])
        if message["msg_type"] == "comm_open":
            state = message["content"]["data"].get("state", {})
            if is_wanted(state):
                widgets.append(dict(state, comm_id=message["content"]["comm_id"]))
    return widgets


def _send_state(client: Any, widget: Dict[str, Any], state: Dict[str, Any]) -> None:
    # Change the state of a widget, as the browser does.
    message = {"comm_id": widget["comm_id"], "data": {"method": "update", "state": state, "buffer_paths": []}}
    client.shell_channel.send(client.session.msg("comm_msg", message))
    time.sleep(1)


def _choose(client: Any, widget: Dict[str, Any], label: str, timeout: float = 300) -> None:
    # Pick the option of a dropdown with the ``label``, as the browser does (by sending its index). A dropdown may be
    # opened without its options, which are set right after, so this waits until it has the option.
    deadline = time.time() + timeout
    while True:
        labels = list(_STATE_PER_COMM_ID.get(widget["comm_id"], {}).get("_options_labels") or [])
        if label in labels:
            break
        message = client.get_iopub_msg(timeout=max(deadline - time.time(), 0.1))
        _track(message)
        _KEPT_MESSAGES.append(message)
    _send_state(client, widget, {"index": labels.index(label)})


# Makes a small ``daf`` of the expression of three genes in two metacells, for the interactive forms to show. The marker
# ranks and the log fractions are for the genes heatmap.
_DAF_SETUP = (
    "import numpy as np\n"
    "import dafpy as dp\n"
    "import metacellswidgets as mw\n"
    "daf = dp.memory_daf(name='genes')\n"
    "daf.add_axis('gene', ['A', 'B', 'D'])\n"
    "daf.add_axis('metacell', ['M1', 'M2'])\n"
    "daf.set_vector('gene', 'marker_rank', np.array([1, 2, 3], dtype='uint32'))\n"
    "daf.set_matrix('gene', 'metacell', 'linear_fraction', "
    "np.array([[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]], dtype='float32', order='F'))\n"
    "daf.set_matrix('gene', 'metacell', 'log_linear_fraction', "
    "np.array([[-3.0, -2.0], [-1.5, -1.0], [-0.5, -0.2]], dtype='float32', order='F'))\n"
)


def _click(client: Any, widget: Dict[str, Any]) -> None:
    # Click a button, as the browser does.
    message = {"comm_id": widget["comm_id"], "data": {"method": "custom", "content": {"event": "click"}}}
    client.shell_channel.send(client.session.msg("comm_msg", message))


def _rewritten_text(client: Any, message_id: str) -> str:
    # The code the execution rewrote its cell to, once it is done.
    deadline = time.time() + 120
    while True:
        reply = client.get_shell_msg(timeout=max(deadline - time.time(), 0.1))
        if reply["parent_header"].get("msg_id") == message_id:
            break
    assert reply["content"]["status"] == "ok"
    payloads = [payload for payload in reply["content"]["payload"] if payload["source"] == "set_next_input"]
    assert payloads[-1]["replace"]
    return payloads[-1]["text"]


def test_edit_rewrites_the_cell(kernel: Tuple[Any, Any]) -> None:
    """
    Editing a form blocks its cell; after editing a gene, coloring by the expression of another gene (whose picker is
    created while the cell blocks), and clicking "Done", the cell is rewritten with the edited arguments, keeping the
    receiver of the form's call and the format after the edit call.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').edit().fig\n"
    message_id = client.execute(cell)
    widgets = _opened_widgets(
        client, lambda state: _is_done_button(state) or _is_gene_picker(state) or _is_class_choice(state), 5
    )
    done = next(widget for widget in widgets if _is_done_button(widget))
    _x_gene, y_gene = [widget for widget in widgets if _is_gene_picker(widget)]
    colors, _sizes = [widget for widget in widgets if _is_class_choice(widget)]

    time.sleep(1)
    _send_state(client, y_gene, {"value": "D"})
    _choose(client, colors, "GeneExpression")
    colors_gene = _opened_widgets(client, _is_gene_picker, 1)[0]
    _send_state(client, colors_gene, {"value": "D"})
    _click(client, done)
    edit_button = _opened_widgets(client, _is_edit_button, 1)[0]
    rewritten = _rewritten_text(client, message_id)
    assert rewritten == ("mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='D', colors=mw.GeneExpression(gene='D')).fig")
    # The graph shown after editing has an "Edit" button, which expects the rewritten cell, and adds the edit call back.
    assert edit_button["expected"] == rewritten
    assert edit_button["replacement"] == rewritten.replace(").fig", ").edit().fig")


def _is_graph_buttons(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the buttons of a shown graph.
    return "is_editable" in state and "expected" in state and "replacement" in state


def _is_edit_button(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the buttons of a shown graph which include the "Edit" button.
    return _is_graph_buttons(state) and state["is_editable"]


def _is_graph_attacher(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of a graph attacher.
    return "function some_graphs_attach(graph, plotly" in str(state.get("_esm", ""))


def test_shown_graph_has_an_edit_button(kernel: Tuple[Any, Any]) -> None:
    """
    A graph shown as the value of a cell has an "Edit" button, which expects the cell's code and adds an edit call after
    the form's call. It also has a graph attacher.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "form = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B')\nform.fig"
    client.execute(cell)
    widgets = _opened_widgets(client, lambda state: _is_edit_button(state) or _is_graph_attacher(state), 2)
    edit_button = next(widget for widget in widgets if _is_edit_button(widget))
    assert edit_button["expected"] == cell
    assert edit_button["replacement"] == cell.replace("y_gene='B')", "y_gene='B').edit()")
    assert any(_is_graph_attacher(widget) for widget in widgets)


def test_cancelled_edit_reruns_the_cell(kernel: Tuple[Any, Any]) -> None:
    """
    After "Cancel", the cell keeps its edit call, so the "Edit" button of the graph shown after it runs the cell as it
    is.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').edit().fig"
    client.execute(cell)
    cancel = _opened_widgets(client, _is_cancel_button, 1)[0]
    time.sleep(1)
    _click(client, cancel)
    edit_button = _opened_widgets(client, _is_edit_button, 1)[0]
    assert edit_button["expected"] == cell
    assert edit_button["replacement"] == cell


def _execute_cell(client: Any, code: str, cell_id: str) -> str:
    # Run the code as the notebook's cell with the ``cell_id``, which JupyterLab gives in the metadata of the request to
    # run it. Returns the request's message id.
    content = {
        "code": code,
        "silent": False,
        "store_history": True,
        "user_expressions": {},
        "allow_stdin": False,
        "stop_on_error": True,
    }
    message = client.session.msg("execute_request", content, metadata={"cellId": cell_id})
    client.shell_channel.send(message)
    return message["header"]["msg_id"]


@pytest.mark.parametrize(
    "y_gene_value, rewritten_y_gene, shown_type",
    [("D", "'D'", "_EditableFigure"), ("", "None", "Paused")],
)
def test_running_another_cell_pauses_the_editor(
    kernel: Tuple[Any, Any], y_gene_value: str, rewritten_y_gene: str, shown_type: str
) -> None:
    """
    Running another cell while an editor is shown pauses the editor: its cell is rewritten to edit the form as it was,
    keeping the edit call and the format (a missing gene is written as ``None``). Its value is the graph's figure if
    the form is complete, or else a ``Paused``, so the cell doesn't fail. Then the other cell runs.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').edit().fig\n"
    message_id = _execute_cell(client, cell, "paused-cell")
    widgets = _opened_widgets(client, lambda state: _is_done_button(state) or _is_gene_picker(state), 3)
    _x_gene, y_gene = [widget for widget in widgets if _is_gene_picker(widget)]
    time.sleep(1)
    _send_state(client, y_gene, {"value": y_gene_value})
    other_id = _execute_cell(client, "print('other cell')\n", "other-cell")
    assert _rewritten_text(client, message_id) == (
        f"mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene={rewritten_y_gene}).edit().fig"
    )
    assert _outputs(client, other_id, timeout=120).strip() == "other cell"
    assert _execute(client, "print(type(_).__name__)\n").strip() == shown_type


def test_rerunning_the_cell_keeps_the_editor(kernel: Tuple[Any, Any]) -> None:
    """
    Running the editor's own cell again ends the editor, and the editor of the new run continues from its state (here,
    the edited gene).
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').edit().fig\n"
    _execute_cell(client, cell, "rerun-cell")
    widgets = _opened_widgets(client, lambda state: _is_done_button(state) or _is_gene_picker(state), 3)
    _x_gene, y_gene = [widget for widget in widgets if _is_gene_picker(widget)]
    time.sleep(1)
    _send_state(client, y_gene, {"value": "D"})
    rerun_id = _execute_cell(client, cell, "rerun-cell")
    done = _opened_widgets(client, _is_done_button, 1)[0]
    time.sleep(1)
    _click(client, done)
    assert _rewritten_text(client, rerun_id) == "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='D').fig"


def test_cell_magic_is_kept_by_the_rewrite(kernel: Tuple[Any, Any]) -> None:
    """
    Editing a form in a cell run by the ``%%time`` magic rewrites the rest of the cell, and keeps the magic.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "%%time\nform = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B')\nform.edit()\n"
    message_id = client.execute(cell)
    done = _opened_widgets(client, _is_done_button, 1)[0]
    time.sleep(1)
    _click(client, done)
    assert _rewritten_text(client, message_id) == (
        "%%time\nform = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B')\nform"
    )


@pytest.mark.parametrize(
    "cell, error",
    [
        (
            "%%timeit -n1 -r1\nmw.DafWidgets(daf).menu()\n",
            "can't be used in a cell run by the %%timeit magic, because that magic runs the cell more than once",
        ),
        (
            "%%prun -q\nmw.DafWidgets(daf).menu()\n",
            "can't be used in a cell run by the %%prun magic, which isn't supported",
        ),
        ("%time mw.DafWidgets(daf).menu()\n", "can't be created inside the %time line magic"),
    ],
)
def test_unsupported_magics_are_named(kernel: Tuple[Any, Any], cell: str, error: str) -> None:
    """
    Editing a form, or a menu, under a magic which prevents rewriting the cell is an error which names the magic.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)
    with pytest.raises(AssertionError, match=re.escape(error)):
        _execute(client, cell)


def test_showing_a_graph_works_under_any_magic(kernel: Tuple[Any, Any]) -> None:
    """
    Showing a form's graph doesn't rewrite the cell, so it works under any magic.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)
    _execute(client, "%%timeit -n1 -r1\nmw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').fig\n")


def _is_graph_menu(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the dropdown of the first level of the menu of the graphs.
    return state.get("_model_name") == "DropdownModel" and list(state.get("_options_labels") or [])[:2] == [
        "",
        "GeneGene",
    ]


def test_menu_rewrites_the_cell(kernel: Tuple[Any, Any]) -> None:
    """
    A menu blocks its cell; after choosing a graph (whose editor is created while the cell blocks), picking its genes,
    and clicking "Done", the menu call is rewritten into the chosen graph's call, keeping the format after it.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    message_id = client.execute("mw.DafWidgets(daf).menu().fig\n")
    widgets = _opened_widgets(client, lambda state: _is_done_button(state) or _is_graph_menu(state), 2)
    done = next(widget for widget in widgets if _is_done_button(widget))
    menu = next(widget for widget in widgets if _is_graph_menu(widget))

    time.sleep(1)
    _choose(client, menu, "GeneGene")
    genes = _opened_widgets(client, _is_gene_picker, 2)
    x_gene, y_gene = genes[0], genes[1]
    _send_state(client, x_gene, {"value": "A"})
    _send_state(client, y_gene, {"value": "D"})
    _click(client, done)
    edit_button = _opened_widgets(client, _is_edit_button, 1)[0]
    rewritten = _rewritten_text(client, message_id)
    assert rewritten == ("mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='D').fig")
    # The chosen graph, shown after the menu, has an "Edit" button which edits it.
    assert edit_button["expected"] == rewritten
    assert edit_button["replacement"] == "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='D').edit().fig"


def test_graph_of_another_cell_has_no_edit_button(kernel: Tuple[Any, Any]) -> None:
    """
    A graph of a form created in another cell has no "Edit" button, since editing can't rewrite that cell. It still has
    the download button, and a graph attacher.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)
    _execute(client, "form = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B')\n")

    message_id = client.execute("form.fig\n")
    opened: List[Dict[str, Any]] = []
    while True:
        message = client.get_iopub_msg(timeout=300)
        if message["msg_type"] == "comm_open":
            opened.append(message["content"]["data"].get("state", {}))
        if message["msg_type"] == "status" and message["content"]["execution_state"] == "idle":
            if message["parent_header"].get("msg_id") == message_id:
                break
    assert not [state for state in opened if _is_edit_button(state)]
    assert [state for state in opened if _is_graph_buttons(state)]
    assert [state for state in opened if _is_graph_attacher(state)]


def _is_download_menu(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the menu of the formats to download a graph in.
    return "is_open" in state and "entries" in state


def test_shown_graph_downloads(kernel: Tuple[Any, Any]) -> None:
    """
    Picking a format in the download menu of a shown graph sends the graph's file back to the browser: its name, and
    its bytes as a buffer.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    client.execute("mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').fig")
    menu = _opened_widgets(client, _is_download_menu, 1)[0]
    pick = {"comm_id": menu["comm_id"], "data": {"method": "custom", "content": {"format": "png"}}}
    client.shell_channel.send(client.session.msg("comm_msg", pick))
    deadline = time.time() + 300
    while True:
        message = client.get_iopub_msg(timeout=max(deadline - time.time(), 0.1))
        if message["msg_type"] == "error":
            raise AssertionError("\n".join(message["content"]["traceback"]))
        content = message["content"]
        if (
            message["msg_type"] == "comm_msg"
            and content["comm_id"] == menu["comm_id"]
            and content["data"].get("method") == "custom"
        ):
            break
    assert content["data"]["content"] == {"file_name": "A_vs_B.metacells.png"}
    assert bytes(message["buffers"][0])[:8] == b"\x89PNG\r\n\x1a\n"


def _is_cancel_button(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the "Cancel" button.
    return state.get("_model_name") == "ButtonModel" and state.get("tooltip") == "Cancel"


def _error(client: Any, message_id: str) -> Dict[str, Any]:
    # The content of the error the execution ended with.
    deadline = time.time() + 120
    while True:
        message = client.get_iopub_msg(timeout=max(deadline - time.time(), 0.1))
        if message["msg_type"] == "error" and message["parent_header"].get("msg_id") == message_id:
            return message["content"]


def test_menu_cancel_shows_only_a_message(kernel: Tuple[Any, Any]) -> None:
    """
    Clicking "Cancel" in a menu leaves no form to show, so it ends the cell with an error which shows only its message.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    message_id = client.execute("mw.DafWidgets(daf).menu().fig\n")
    cancel = _opened_widgets(client, _is_cancel_button, 1)[0]
    time.sleep(1)
    _click(client, cancel)
    error = _error(client, message_id)
    assert error["ename"] == "Cancelled"
    assert error["traceback"] == ["The menu was cancelled."]


def test_menu_switches_the_graph(kernel: Tuple[Any, Any]) -> None:
    """
    In a form's editor, choosing another graph in the menu of its top row and clicking "Done" rewrites the form call
    into the chosen graph's, on the same receiver, keeping the arguments they share.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "form = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B')\nform.edit()\n"
    message_id = client.execute(cell)
    widgets = _opened_widgets(client, lambda state: _is_done_button(state) or _is_graph_menu(state), 2)
    done = next(widget for widget in widgets if _is_done_button(widget))
    menu = next(widget for widget in widgets if _is_graph_menu(widget))

    time.sleep(1)
    _choose(client, menu, "GenesHeatmap")
    time.sleep(2)
    _click(client, done)
    assert _rewritten_text(client, message_id) == ("form = mw.DafWidgets(daf).genes_heatmap()\nform")


def test_pausing_without_a_graph_shows_the_menu(kernel: Tuple[Any, Any]) -> None:
    """
    Running another cell while a form's editor has no graph chosen in its menu rewrites the form call into the menu of
    the same receiver, dropping the edit call and keeping the format. Its value is a ``Paused``.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B').edit().fig\n"
    message_id = _execute_cell(client, cell, "unchosen-cell")
    menu = _opened_widgets(client, _is_graph_menu, 1)[0]
    time.sleep(1)
    _choose(client, menu, "")
    time.sleep(2)
    other_id = _execute_cell(client, "print('other cell')\n", "other-cell")
    assert _rewritten_text(client, message_id) == "mw.DafWidgets(daf).menu().fig"
    assert _outputs(client, other_id, timeout=120).strip() == "other cell"
    assert _execute(client, "print(type(_).__name__)\n").strip() == "Paused"


def _is_show_legends(state: Dict[str, Any]) -> bool:
    # Whether the widget state is of the dropdown of a legends tweak ("Show legends" or "Hide legends").
    labels = state.get("_options_labels") or [""]
    return state.get("_model_name") == "DropdownModel" and labels[0].startswith("Show legends")


def test_edited_tweaks_rewrite_the_cell(kernel: Tuple[Any, Any]) -> None:
    """
    Picking a tweak in the blank row of the tweaks while editing (whose editor is created while the cell blocks), and
    clicking "Done", writes the tweak into the cell.
    """
    _, client = kernel
    _execute(client, _DAF_SETUP)

    cell = "form = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B')\nform.edit()\n"
    message_id = client.execute(cell)
    # The class choices are those of the colors, the sizes, the blank row of the hovers, and the blank row of the
    # tweaks, in this order.
    widgets = _opened_widgets(client, lambda state: _is_done_button(state) or _is_class_choice(state), 5)
    done = next(widget for widget in widgets if _is_done_button(widget))
    tweak_choice = [widget for widget in widgets if _is_class_choice(widget)][3]

    time.sleep(1)
    _choose(client, tweak_choice, "Legends")
    show_legends = _opened_widgets(client, _is_show_legends, 1)[0]
    _choose(client, show_legends, "Hide legends")
    _click(client, done)
    assert _rewritten_text(client, message_id) == (
        "form = mw.DafWidgets(daf).gene_gene(x_gene='A', y_gene='B', " "tweaks=[mw.Legends(is_shown=False)])\n" "form"
    )
