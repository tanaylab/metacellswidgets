"""
Make the calls of a typical session (for internal use).

The Julia package ``MetacellsWidgetsPy`` runs this while it is precompiled, so the code these calls compile is cached,
and a session does not compile it again. It is not part of the API, so the package does not import it.
"""

import os
from tempfile import TemporaryDirectory
from typing import Dict

import numpy as np
import pandas as pd
import somegraphspy as sg
from anndata import AnnData  # type: ignore

from .anndata_widgets import AnnDataWidgets
from .compile_cases import CASES
from .compile_cases import entry_points
from .compile_data import STORAGES
from .daf_widgets import DafWidgets
from .forms import GraphForm

__all__ = ["run_workload"]


def run_workload() -> None:
    """
    Make the calls of a typical session: every compile case (see ``compile_cases``), and showing each graph form of a
    small ``AnnData`` with its editor (for internal use).
    """
    with TemporaryDirectory() as directory:
        _run_daf_workload(directory)
        _run_anndata_workload(directory)
    sg.jl.SomeGraphs.Common.stop_kaleido()


def _show(form: GraphForm) -> None:
    # What showing a form's figure does, and what editing it adds.
    _ = form.graph().fig
    form.editor()


def _run_daf_workload(directory: str) -> None:
    # Every entry point of every compile case, each on its storage variant of the data, opened as a notebook opens it.
    source_of_storage: Dict[str, DafWidgets] = {}
    for case in CASES:
        source = source_of_storage.get(case.storage)
        if source is None:
            storage_directory = os.path.join(directory, case.storage)
            os.makedirs(storage_directory)
            source = DafWidgets(STORAGES[case.storage](storage_directory)())
            source_of_storage[case.storage] = source
        for _name, entry_point in entry_points(case.make_form(source)):
            entry_point()


def _run_anndata_workload(directory: str) -> None:
    # A metacells ``AnnData`` in the Python metacells layout, with a metacell of no type.
    adata = AnnData(
        X=np.array(
            [[0.1, 0.4, 0.0, 0.2], [0.2, 0.3, 0.1, 0.2], [0.3, 0.2, 0.0, 0.2], [0.4, 0.1, 0.1, 0.2]], dtype="float32"
        ),
        obs=pd.DataFrame(
            {
                "cell_type": pd.Categorical(["T1", "T1", "T2", None]),
                "total_umis": np.array([100, 200, 300, 400], dtype="float32"),
                "grouped": np.array([10, 20, 30, 40], dtype="int32"),
                "x": np.array([0, 1, 2, 3], dtype="float32"),
                "y": np.array([3, 2, 1, 0], dtype="float32"),
            },
            index=["M1", "M2", "M3", "M4"],
        ),
        var=pd.DataFrame(
            {
                "lateral_gene": [False, True, False, False],
                "excluded_gene": [False, False, False, True],
                "marker_gene": [True, True, True, False],
            },
            index=["A", "B", "C", "D"],
        ),
    )
    type_colors_csv = os.path.join(directory, "type_colors.csv")
    with open(type_colors_csv, "w", encoding="utf8") as file:
        file.write("type,color\nT1,red\nT2,blue\n")

    source = AnnDataWidgets(adata, type_property="cell_type", type_colors_csv=type_colors_csv)
    _show(source.gene_gene(x_gene="A", y_gene="B"))
    _show(source.genes_heatmap())
