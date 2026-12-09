#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs a file with the rcspp of the environment and prints the folder and the outcome.

``python tests/run_in_env.py <run file> <runs folder>``: the tests run it with the interpreter of each environment, as
pytest is installed in one only.
"""

import json
import sys
from pathlib import Path

from rcspp_runner.run import run_file

folder, outcome = run_file(Path(sys.argv[1]), Path(sys.argv[2]))
print(json.dumps({"folder": str(folder), "outcome": outcome}))
