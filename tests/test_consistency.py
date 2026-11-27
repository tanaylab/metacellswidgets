"""
Test that each kind of data source implements every property it registers, and every graph it offers.
"""

from typing import List
from typing import Tuple
from typing import Type

import pytest

import metacellswidgets as mw
from metacellswidgets.properties import _has_content_arguments

_KINDS: List[Type[mw.SourceWidgets]] = [mw.DafWidgets, mw.AnnDataWidgets]


def _registrations() -> List[Tuple[Type[mw.SourceWidgets], str, Type[mw.Property]]]:
    """
    Each (kind, axis, property) registered by the kinds.
    """
    return [
        (kind, axis, property_class)
        for kind in _KINDS
        for axis in kind.registered_axes()
        for property_class in kind.registered_properties(axis)
    ]


def _offerings() -> List[Tuple[Type[mw.SourceWidgets], str, Type[mw.GraphForm]]]:
    """
    Each (kind, method name, graph) offered by the kinds.
    """
    return [(kind, name, graph_class) for kind in _KINDS for name, graph_class in kind.offered_graphs().items()]


def _is_implemented(owner: type, method: str, kind: Type[mw.SourceWidgets]) -> bool:
    """
    Whether the ``kind`` has an implementation of its own of the dispatched ``method`` of the ``owner`` class. A method
    the class defines itself, rather than dispatches, implements it for every kind.
    """
    dispatcher = getattr(owner.__dict__[method], "dispatcher", None)
    if dispatcher is None:
        return True
    return dispatcher.dispatch(kind) is not dispatcher.dispatch(object)


def _has_arguments(property_class: Type[mw.Property]) -> bool:
    """
    Whether the ``property_class`` takes any arguments other than look arguments (which need no editor of their own).
    """
    return _has_content_arguments(property_class)


@pytest.mark.parametrize("kind, axis, property_class", _registrations())
def test_properties_are_implemented(kind: Type[mw.SourceWidgets], axis: str, property_class: Type[mw.Property]) -> None:
    """
    A registered property has the implementations the kind needs. A property with arguments has an editor, unless the
    kind says it has nothing to edit (e.g. the ``Type`` of an ``AnnData``, which has a single type axis).
    """
    assert axis
    assert _is_implemented(property_class, "exists", kind)
    assert _is_implemented(property_class, "fill", kind)
    if _has_arguments(property_class):
        assert _is_implemented(property_class, "editor", kind) or _is_implemented(property_class, "has_editor", kind)


@pytest.mark.parametrize("kind, name, graph_class", _offerings())
def test_graphs_are_implemented(kind: Type[mw.SourceWidgets], name: str, graph_class: Type[mw.GraphForm]) -> None:
    """
    An offered graph has the implementations the kind needs.
    """
    assert name
    assert _is_implemented(graph_class, "exists", kind)
    assert _is_implemented(graph_class, "base_graph", kind)


@pytest.mark.parametrize("kind", _KINDS)
def test_trees(kind: Type[mw.SourceWidgets]) -> None:
    """
    Each graph appears at most once in the tree of a kind, and is offered by the kind as a method.
    """
    leaves = getattr(kind, "tree").leaves()
    assert len(set(leaves)) == len(leaves)
    assert set(leaves) <= set(kind.offered_graphs().values())


def test_not_vacuous() -> None:
    """
    The checks have something to check.
    """
    assert _has_arguments(mw.GeneExpression)
    assert not _has_arguments(mw.Block)
    assert _has_arguments(mw.Type)
    assert mw.DafWidgets.offered_graphs() == {"gene_gene": mw.GeneGene, "genes_heatmap": mw.GenesHeatmap}
    assert mw.AnnDataWidgets.offered_graphs() == {"gene_gene": mw.GeneGene, "genes_heatmap": mw.GenesHeatmap}
