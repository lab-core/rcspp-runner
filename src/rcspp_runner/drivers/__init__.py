#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The drivers: one module per API of rcspp's column generation.

A driver builds the run a spec describes with the classes of the rcspp its environment holds, runs it, and hands back
plain data. Every driver has the same function::

    run(spec, instance, graph, emit) -> {"result": {...}, "solution": {...}}

``emit(line)`` is called with one dict per iteration, while the run goes on (the core line of ``iterations.jsonl``, and
the groups ``spec.record.iterations`` asks for); it is not called when the spec asks for no iteration file. ``result``
holds the fields of :data:`rcspp_runner.result.RESULT_FIELDS`. ``solution`` is ``solution.json``'s content: ``lp`` (the
last LP: its objective, the columns with a value and the duals), ``lp_missing`` (why there is none), and ``integer``
when the integer solve ran.

A driver raises :class:`rcspp_runner.result.RunError` for a spec its version cannot honour.
"""
