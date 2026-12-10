#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The instance reader, the instance finder and the pricing graph."""

from pathlib import Path

import pytest

from rcspp_runner.graph import get_sink, ng_neighborhoods, pricing_graph
from rcspp_runner.instance import file_digest, find_instance, read_solomon

SOLOMON = """C101

VEHICLE
NUMBER     CAPACITY
  25         200

CUSTOMER
CUST NO.  XCOORD.   YCOORD.    DEMAND   READY TIME  DUE DATE   SERVICE   TIME

    0      40         50          0          0       1236          0
    1      45         68         10        912        967         90
    2      45         70         30        825        870         90
    3      42         66         10        65         146         90
"""


def write(folder: Path, name: str, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_read_solomon(tmp_path):
    instance = read_solomon(write(tmp_path, "C101_3.txt", SOLOMON))

    assert instance.name == "C101_3"
    assert instance.vehicles == 25
    assert instance.capacity == 200.0
    assert [customer.number for customer in instance.customers] == [0, 1, 2, 3]
    assert instance.depot.due_time == 1236.0
    assert instance.customers[2].demand == 30.0


def test_read_solomon_refuses_a_file_that_is_not_one(tmp_path):
    with pytest.raises(ValueError, match="no vehicle line or no customers"):
        read_solomon(write(tmp_path, "empty.txt", "C101\n"))

    with pytest.raises(ValueError, match="numbered 0, 1, 2"):
        read_solomon(write(tmp_path, "gap.txt", SOLOMON.replace("    2      45", "    5      45")))


def test_find_instance_by_name_skips_a_pointer(tmp_path):
    pointer = "version https://git-lfs.github.com/config/v1\noid sha256:00\nsize 1\n"
    write(tmp_path / "external" / "rcspp-1" / "instances", "C101_3.txt", pointer)
    real = write(tmp_path / "external" / "rcspp-2" / "instances", "C101_3.txt", SOLOMON)

    assert find_instance("C101_3", tmp_path) == real
    assert find_instance("C101_3.txt", tmp_path) == real


def test_find_instance_by_path(tmp_path):
    path = write(tmp_path, "mine.txt", SOLOMON)

    assert find_instance(str(path), tmp_path / "elsewhere") == path


def test_find_instance_says_where_it_looked(tmp_path):
    with pytest.raises(FileNotFoundError, match="no C101_3.txt in"):
        find_instance("C101_3", tmp_path)

    write(
        tmp_path / "external" / "rcspp-1" / "instances", "C101_3.txt", "version https://git-lfs.github.com/config/v1\n"
    )

    with pytest.raises(FileNotFoundError, match="LFS pointer"):
        find_instance("C101_3", tmp_path)


def test_file_digest_follows_the_bytes(tmp_path):
    first = write(tmp_path, "a.txt", SOLOMON)
    second = write(tmp_path, "b.txt", SOLOMON)
    third = write(tmp_path, "c.txt", SOLOMON + " ")

    assert file_digest(first) == file_digest(second)
    assert file_digest(first) != file_digest(third)


def test_ng_neighborhoods(tmp_path):
    instance = read_solomon(write(tmp_path, "C101_3.txt", SOLOMON))
    neighborhoods = ng_neighborhoods(instance, 2)

    assert neighborhoods[0] == set()
    assert neighborhoods[get_sink(instance)] == set()
    # Customers 1 and 2 are two apart; customer 3 is farther from both.
    assert neighborhoods[1] == {1, 2}
    assert neighborhoods[2] == {2, 1}
    assert neighborhoods[3] == {3, 1}


def test_pricing_graph_has_every_arc(tmp_path):
    instance = read_solomon(write(tmp_path, "C101_3.txt", SOLOMON))
    graph = pricing_graph(instance)
    end = get_sink(instance)

    # The depot to each customer, each customer to every other and to the sink; none from the depot to the sink.
    assert len(graph.get_arcs(0, 1)) == 1
    assert len(graph.get_arcs(1, 2)) == 1
    assert len(graph.get_arcs(2, end)) == 1
    assert len(graph.get_arcs(0, end)) == 0
    assert len(graph.get_arcs(1, 1)) == 0
    assert graph.get_arcs(0, 1)[0].cost == pytest.approx(((45 - 40) ** 2 + (68 - 50) ** 2) ** 0.5)
    # An arc out of customer i covers row i - 1; the depot's cover none.
    assert [(row.index, row.coefficient) for row in graph.get_arcs(2, 3)[0].rows] == [(1, 1.0)]
    assert graph.get_arcs(2, end)[0].rows[0].index == 1
    assert len(graph.get_arcs(0, 2)[0].rows) == 0


def test_pricing_graph_with_ng_routes_builds(tmp_path):
    instance = read_solomon(write(tmp_path, "C101_3.txt", SOLOMON))

    assert len(pricing_graph(instance, ng_size=2).get_arcs(1, 2)) == 1
