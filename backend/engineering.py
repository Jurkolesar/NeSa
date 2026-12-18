"""Illustrative substation proxies at the ten mock tower coordinates."""

import itertools

import networkx as nx
from fastapi import HTTPException

from backend.pipeline import towers

SUPPLY = "T-003"
RING_AND_SPUR = [1, 7, 4, 5, 10, 9, 3, 6, 2, 8, 7]
LINKS = {
    f"L{i:02}": (f"T-{left:03}", f"T-{right:03}")
    for i, (left, right) in enumerate([*itertools.pairwise(RING_AND_SPUR), (8, 3)], 1)
}


def grid(section: str | None = None):
    if section is not None and section not in LINKS:
        raise HTTPException(404, "Unknown line section")
    network = nx.Graph()
    network.add_nodes_from(towers)
    network.add_edges_from(LINKS.values())
    if section:
        network.remove_edge(*LINKS[section])
    isolated = sorted(set(towers) - nx.node_connected_component(network, SUPPLY))
    return {
        "sources": [SUPPLY],
        "links": [{"id": key, "ends": ends} for key, ends in LINKS.items()],
        "removed": section,
        "isolated": isolated,
        "connected": not isolated,
    }
