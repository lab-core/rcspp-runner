#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The pricing graph of a vehicle routing problem with time windows.

The graph is built the same way whichever rcspp the environment holds: ``rcspp.graph`` and ``rcspp.presets`` are
the same in every version the runner supports.
"""

from rcspp import presets
from rcspp.graph import ResourceGraph

from rcspp_runner.instance import Instance, distance


def get_sink(instance: Instance) -> int:
    """The sink's node: the depot again, as the end of a route, numbered after the last customer."""
    return len(instance.customers)


def ng_neighborhoods(instance: Instance, ng_size: int) -> dict[int, set[int]]:
    """Each customer's ``ng_size`` nearest customers: itself, then the ``ng_size - 1`` nearest others (ties by
    number); the depot and the sink none.

    The customer comes first even when others share its spot: the engine adds it to its neighbourhood anyway, which
    would then hold one customer too many.
    """
    neighborhoods: dict[int, set[int]] = {instance.depot.number: set(), get_sink(instance): set()}

    for customer in instance.customers[1:]:
        others = sorted(
            (distance(customer, other), other.number) for other in instance.customers[1:] if other is not customer
        )
        nearest = {number for _, number in others[: ng_size - 1]}
        neighborhoods[customer.number] = {customer.number, *nearest}

    return neighborhoods


def starting_costs(instance: Instance, graph: ResourceGraph) -> list[float]:
    """The cost of each customer's starting route, depot to customer and back: its two arcs' costs in `graph`, so that
    it costs what a route found by pricing would. Each route is assumed feasible: the customer's demand within the
    capacity, the customer reached before its window closes, and the depot again before it closes. Every instance in
    ``instances/`` meets this; nothing checks it."""
    end = get_sink(instance)
    return [
        graph.get_arcs(0, customer.number)[0].cost + graph.get_arcs(customer.number, end)[0].cost
        for customer in instance.customers[1:]
    ]


def pricing_graph(instance: Instance, ng_size: int = 0) -> ResourceGraph:
    """A route is a path from the depot (node 0) to the sink, through customers 1 to n.

    Resources: the cost; the time, within each customer's window (travel plus the service at the customer left); and
    the load, within the instance's capacity. Without ``ng_size``, nothing keeps a route from visiting a customer
    twice. With it, a route may not visit a customer again while it remembers it, and forgets it on reaching a
    customer outside the customer's ``ng_size`` neighbourhood.

    The master has one row per customer, row ``i - 1`` for customer ``i``: an arc out of a customer covers its row.
    """
    depot = instance.depot
    sink = get_sink(instance)
    windows = {customer.number: (customer.ready_time, customer.due_time) for customer in instance.customers}

    # The route is back at the depot before it closes.
    windows[sink] = windows[depot.number]

    # The resources: the cost first.
    graph = ResourceGraph()
    presets.add_cost_resource(graph)
    presets.add_window_resource(graph, "real", windows)
    presets.add_capacity_resource(graph, "real", instance.capacity)

    if ng_size > 0:
        presets.add_ng_path_resource(graph, "bitset", ng_neighborhoods(instance, ng_size))

    # The nodes.
    graph.add_node(depot.number, source=True)

    for customer in instance.customers[1:]:
        graph.add_node(customer.number)

    graph.add_node(sink, sink=True)

    # The arcs: from the depot or a customer to every other customer, and from every customer to the sink. The
    # depot's arcs cover no row.
    for origin in instance.customers:
        rows = [] if origin is depot else [(origin.number - 1, 1.0)]
        destinations = [(customer.number, customer) for customer in instance.customers[1:]]

        if origin is not depot:
            destinations.append((sink, depot))

        for node, destination in destinations:
            if destination is origin:
                continue

            length = distance(origin, destination)
            consumption: list[float | set[int]] = [length, origin.service_time + length, destination.demand]

            # The ng memory is read from the arc's ends: its value on the arc is empty.
            if ng_size > 0:
                consumption.append(set())

            graph.add_arc(tuple(consumption), origin.number, node, length, rows)

    return graph
