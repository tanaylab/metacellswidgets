"""
The data of the compile cases (for internal use; see ``compile_cases``). Its sizes don't matter, but its types do: each
property is stored with the element type, dense or sparse layout, and sparse index type of a real metacells repository,
since Julia compiles separately for each of these. Each storage variant is a function, by its name in ``STORAGES``. It
is not part of the API, so the package does not import it.
"""

import os
from typing import Callable
from typing import Dict

import dafpy as dp
import numpy as np
import scipy.sparse as sp  # type: ignore

__all__ = ["STORAGES"]

# The entries of each axis.
GENES = ["A", "B", "C", "D", "E", "F"]
METACELLS = ["M1", "M2", "M3", "M4"]
BLOCKS = ["B1", "B2"]
TYPES = ["T1", "T2"]


def _eltype(values: np.ndarray) -> type:
    # The element type of the ``values``, as ``dafpy`` names it (it takes Python's ``bool``, rather than ``numpy``'s).
    return bool if values.dtype == np.bool_ else values.dtype.type


def _set_sparse_vector(daf: dp.DafWriter, axis: str, name: str, values: np.ndarray, *, indtype: type) -> None:
    # Store the ``values`` as a sparse vector, with the ``indtype`` indices (as a real repository has them, rather than
    # what their small size would choose).
    positions = np.flatnonzero(values)
    with daf.empty_sparse_vector(axis, name, _eltype(values), len(positions), indtype) as (nzind, nzval):
        nzind[:] = positions + 1
        nzval[:] = values[positions]


def _set_sparse_matrix(
    daf: dp.DafWriter, rows_axis: str, columns_axis: str, name: str, values: np.ndarray, *, indtype: type
) -> None:
    # Store the ``values`` as a sparse (column-major) matrix, with the ``indtype`` indices, in both layouts.
    csc = sp.csc_matrix(values)
    with daf.empty_sparse_matrix(rows_axis, columns_axis, name, _eltype(values), csc.nnz, indtype) as (
        colptr,
        rowval,
        nzval,
    ):
        colptr[:] = csc.indptr + 1
        rowval[:] = csc.indices + 1
        nzval[:] = csc.data


def _write_base(daf: dp.DafWriter, *, n_cells_dtype: str = "uint32") -> None:
    # The genes, metacells and types, as a metacells repository holds them.
    daf.add_axis("gene", GENES)
    daf.add_axis("metacell", METACELLS)
    daf.add_axis("type", TYPES)

    daf.set_vector("type", "color", np.array(["red", "blue"]))
    daf.set_vector("type", "global_flow_order", np.array([2, 1], dtype="uint32"))

    _set_sparse_vector(daf, "gene", "is_lateral", np.array([False, True, False, False, True, False]), indtype=np.uint16)
    _set_sparse_vector(
        daf, "gene", "is_excluded", np.array([False, False, False, False, False, True]), indtype=np.uint16
    )
    daf.set_vector("gene", "is_marker", np.array([True, True, True, True, False, False]))
    daf.set_vector("gene", "is_regulator", np.array([True, False, False, False, False, False]))
    daf.set_vector("gene", "is_skeleton", np.array([True, True, False, False, False, False]))
    daf.set_vector("gene", "marker_rank", np.array([1, 2, 3, 4, 2**32 - 1, 2**32 - 1], dtype="uint32"))

    daf.set_vector("metacell", "type", np.array(["T1", "T1", "T2", "T2"]))
    daf.set_vector("metacell", "n_cells", np.array([10, 20, 30, 40], dtype=n_cells_dtype))
    daf.set_vector("metacell", "total_UMIs", np.array([100, 200, 300, 400], dtype="uint32"))
    daf.set_vector("metacell", "umap_x", np.array([0, 1, 2, 3], dtype="float32"))
    daf.set_vector("metacell", "umap_y", np.array([3, 2, 1, 0], dtype="float32"))

    fractions = np.array(
        [
            [0.1, 0.2, 0.3, 0.4],
            [0.4, 0.3, 0.2, 0.1],
            [0.0, 0.1, 0.0, 0.1],
            [0.2, 0.2, 0.2, 0.2],
            [0.1, 0.1, 0.1, 0.1],
            [0.3, 0.0, 0.3, 0.0],
        ],
        dtype="float32",
        order="F",
    )
    daf.set_matrix("gene", "metacell", "linear_fraction", fractions)
    daf.set_matrix("gene", "metacell", "log_linear_fraction", np.log2(fractions + np.float32(1e-5)).astype("float32"))

    correlations = np.zeros((len(GENES), len(GENES)), dtype="float64")
    correlations[0, 1] = correlations[1, 0] = 0.8
    correlations[0, 2] = correlations[2, 0] = -0.5
    correlations[1, 3] = correlations[3, 1] = 0.3
    _set_sparse_matrix(daf, "gene", "gene", "correlation_between_markers", correlations, indtype=np.uint32)


def _write_top(daf: dp.DafWriter) -> None:
    # The blocks, as a blocks repository holds them, above the metacells.
    daf.add_axis("gene", GENES)
    daf.add_axis("metacell", METACELLS)
    daf.add_axis("block", BLOCKS)

    daf.set_vector("metacell", "block", np.array(["B1", "B1", "B2", "B2"]))
    daf.set_vector("block", "type", np.array(["T1", "T2"]))
    daf.set_vector("block", "n_metacells", np.array([2, 2], dtype="uint32"))
    daf.set_vector("block", "n_cells", np.array([30, 70], dtype="uint32"))
    daf.set_vector("block", "total_UMIs", np.array([300, 700], dtype="uint32"))

    fractions = np.array(
        [[0.1, 0.3], [0.4, 0.2], [0.0, 0.0], [0.2, 0.2], [0.1, 0.1], [0.3, 0.3]], dtype="float32", order="F"
    )
    daf.set_matrix("gene", "block", "linear_fraction", fractions)
    daf.set_matrix("gene", "block", "log_linear_fraction", np.log2(fractions + np.float32(1e-5)).astype("float32"))

    daf.set_matrix("block", "block", "is_in_neighborhood", np.array([[True, False], [False, True]], order="F"))
    is_in_environment = np.array([[True, False], [True, False], [False, True], [False, True]])
    _set_sparse_matrix(daf, "metacell", "block", "is_in_environment", is_in_environment, indtype=np.uint32)


def _files_chain(directory: str, *, n_cells_dtype: str = "uint32") -> Callable[[], dp.DafReader]:
    # Write a chain of two files repositories in the ``directory`` (the metacells, then the blocks above them), and
    # return how to open it as a user opens a repository.
    base = dp.files_daf(os.path.join(directory, "base"), "w", name="base")
    assert isinstance(base, dp.DafWriter)
    _write_base(base, n_cells_dtype=n_cells_dtype)
    top = dp.files_daf(os.path.join(directory, "top"), "w", name="top")
    assert isinstance(top, dp.DafWriter)
    _write_top(top)
    dp.set_base_daf_links(top, base)
    return lambda: dp.complete_daf(os.path.join(directory, "top"))


def files_chain(directory: str) -> Callable[[], dp.DafReader]:
    """
    The main storage: a chain of files repositories, as a user opens a metacells repository.
    """
    return _files_chain(directory)


def memory(directory: str) -> Callable[[], dp.DafReader]:  # pylint: disable=unused-argument
    """
    The same data in a single memory repository.
    """
    daf = dp.memory_daf(name="memory")
    _write_base(daf)
    daf.add_axis("block", BLOCKS)
    daf.set_vector("metacell", "block", np.array(["B1", "B1", "B2", "B2"]))
    daf.set_vector("block", "type", np.array(["T1", "T2"]))
    daf.set_vector("block", "n_metacells", np.array([2, 2], dtype="uint32"))
    daf.set_vector("block", "n_cells", np.array([30, 70], dtype="uint32"))
    daf.set_vector("block", "total_UMIs", np.array([300, 700], dtype="uint32"))
    return lambda: daf


def int8_counts(directory: str) -> Callable[[], dp.DafReader]:
    """
    The main storage, with the cell counts of the metacells as ``Int8``, which no real repository has (counts overflow
    it). Only the canary case uses it, so it compiles code no workload covers.
    """
    return _files_chain(directory, n_cells_dtype="int8")


#: The storage variants, by name. Each writes its data in a directory of its own, and returns how to open it.
STORAGES: Dict[str, Callable[[str], Callable[[], dp.DafReader]]] = {
    "files_chain": files_chain,
    "memory": memory,
    "int8_counts": int8_counts,
}
