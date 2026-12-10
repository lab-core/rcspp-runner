#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs a config with the driver of the environment's rcspp and prints what it gave as JSON.

``python tests/drive.py <instance file> <config as JSON>``: the tests run it with the interpreter of each environment,
as pytest is installed in one only.
"""

import json
import sys
from pathlib import Path

from rcspp_runner.config import parse_config
from rcspp_runner.drivers import load_driver
from rcspp_runner.graph import pricing_graph
from rcspp_runner.instance import read_solomon

path = Path(sys.argv[1])
config = parse_config({"instance": str(path), **json.loads(sys.argv[2])}, "t")
instance = read_solomon(path)
lines: list[dict] = []
outcome = load_driver().run(config, instance, pricing_graph(instance, config.graph.ng_size), lines.append)
print(json.dumps({**outcome, "lines": lines}))
