#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs a spec with the driver of the environment's rcspp and prints what it gave as JSON.

``python tests/drive.py <instance file> <spec as JSON>``: the tests run it with the interpreter of each environment, as
pytest is installed in one only.
"""

import json
import sys
from pathlib import Path

from rcspp_runner.drivers import load_driver
from rcspp_runner.graph import pricing_graph
from rcspp_runner.instance import read_solomon
from rcspp_runner.spec import parse_spec

path = Path(sys.argv[1])
spec = parse_spec({"instance": str(path), **json.loads(sys.argv[2])}, "t")
instance = read_solomon(path)
lines: list[dict] = []
outcome = load_driver().run(spec, instance, pricing_graph(instance, spec.graph.ng_size), lines.append)
print(json.dumps({**outcome, "lines": lines}))
