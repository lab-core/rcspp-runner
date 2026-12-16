# The run file

One YAML file describes exactly one run: a vehicle routing problem with time windows (a Solomon instance), solved by
column generation with the settings the file gives. [examples/run.yaml](../examples/run.yaml) shows every key with a
valid value, each commented with its default. This document says what each key means. The file names no version of
rcspp: the environment the runner is started in decides which one runs it (see [usage.md](usage.md)), so the same file
runs on either. Only `instance` is required.

A matrix ([usage.md](usage.md)) makes many run files from a base run and a few axes; every key below can be a base value
or an axis. What a run writes is described in [output.md](output.md).

**What is refused.** A file that is not a run is refused before anything runs, with the path of the key: an unknown key
(`pricing.stages[1].algoritm`), a duplicate key, a value of the wrong kind or out of range, an unknown solver, start or
iteration group. The command exits with 2 and writes no folder. A run the file describes well but that the rcspp of the
environment cannot honour (a stage key it does not have, a solver that is not installed) is refused when it is built:
the folder exists, with `outcome: refused` and the reason in `error`, and the command exits with 2.

## The problem

The model is the set-partitioning master of the vehicle routing problem with time windows, whatever the keys:

- **The pricing graph** has the depot as source (node 0) and, as sink, the depot again numbered after the last customer,
  and the customers 1 to n between. A route is a path from the source to the sink. The resources are the cost (the
  distance), the time (travel plus the service at each customer left, within each customer's window) and the load
  (within the vehicle's capacity). The instance's numbers are used as they are (distances are Euclidean and not
  rounded).
- **The master** has one row `= 1` for each customer (row `i - 1` for customer `i`) and one column for each route. It
  starts with one route for each customer, from the depot to the customer and back, priced as the graph prices it.

## name and instance

| Key        | Default        | Meaning                                                                                      |
| ---------- | -------------- | -------------------------------------------------------------------------------------------- |
| `name`     | the file's name | the run's label, the first part of its folder's name; letters, digits, dots, dashes and underscores, not starting with one. It is not part of `config_digest`, so two runs that ask the same question under two names have one digest |
| `instance` | required       | a Solomon instance by name (`C101_25`) or the path of a file                                 |

A name is looked up as `instances/<name>.txt` in the submodules under `external/`, and the first file that is not an
unpulled git LFS pointer is read, so that both environments read the same file. A path is used as it is. The file is
Solomon's format: a title line, a line with the number of vehicles and the capacity, then one line of seven numbers for
each customer (number, x, y, demand, ready time, due time, service time), the depot first. A suffix (`C101_25`) names a
smaller instance, usually the first customers of the full one: read the file when it matters. An instance that is an
unpulled LFS pointer is an error that says to run `git lfs pull` in that submodule.

## graph

| Key             | Default | Meaning                                                                                       |
| --------------- | ------- | --------------------------------------------------------------------------------------------- |
| `graph.ng_size` | 0       | the size of the ng-route neighbourhoods                                                       |

With `ng_size: 0` nothing keeps a route from visiting a customer twice: the LP is the weakest, and the pricing the
cheapest. With `ng_size: k`, a route may not visit a customer again while it remembers it, and forgets it on reaching a
customer outside that customer's neighbourhood: the customer itself and its `k - 1` nearest customers. A larger `k` gives
a stronger LP (a larger bound) and a harder pricing.

## master

| Key              | Default   | Meaning                                                                                       |
| ---------------- | --------- | --------------------------------------------------------------------------------------------- |
| `master.solver`  | `highspy` | the LP solver: `highspy` or `gurobipy`                                                        |
| `master.threads` | 1         | the solver's threads                                                                          |
| `master.options` | none      | solver options, a mapping passed to the solver as it is: HiGHS's `setOptionValue` or Gurobi's `setParam`; a name or a value the solver refuses refuses the run |

`gurobipy` has to be installed in the environment (the setup installs HiGHS only) and needs a licence.

## pricing

`pricing.stages` is a list of stages, in order (default: one `simple` stage). A pricing call goes through the stages and
**stops at the first one that finds columns, proves there are none, or runs out of time**; a later stage runs only when
the earlier ones found nothing. The loop ends `Optimal` only when a stage that proves its result (an exact search) finds
no column with a negative reduced cost, so **a run needs an exact stage, last, to prove its LP**: a heuristic that finds
nothing proves nothing. Heuristic stages first and an exact one last is the usual shape.

A stage is a mapping. `algorithm` is required, and every other key is a parameter of the stage:

| Key                                    | Meaning                                                                          |
| -------------------------------------- | -------------------------------------------------------------------------------- |
| `algorithm`                            | one of `simple`, `pushing`, `pulling`, `greedy`, `tabu`, `astar`, `bound_guided_greedy`, `dominance_dive`, `dominance_tabu`, `dominance_improving_tabu` |
| `direction`                            | `forward`, `backward` or `bidirectional` (the algorithm's own default when absent) |
| `bucket_width`, `bucket_resource_pos`, `sort_resource_pos` | bucket parameters, below                                       |
| any other key                          | a field of the engine's `AlgorithmParams`, such as `max_solutions`, `max_iterations`, `timeout_s`, `half_way_point`, `critical_resource_index`, `tabu_tenure`, `seed`, `prune_by_incumbent`; a name that is not one refuses the run |

**The algorithms.** `simple`, `pushing`, `pulling` and `astar` are exact (a result that is not cut short is a proof);
`greedy`, `bound_guided_greedy` and `tabu` are heuristics (fast, no proof); `dominance_dive` is exact only with no
budget; `dominance_tabu` and `dominance_improving_tabu` are tabu searches with dominance within each episode (more
columns per episode). A tabu stage needs a finite `max_iterations` (its number of episodes). rcspp's documentation
(`docs/advanced/algorithms.md` in the submodule) describes each.

**`max_solutions`** stops a search once that many solutions exist, and so caps the columns a call returns: with no cap an
exact stage returns every path with a negative reduced cost, which on a large instance can fill the machine's memory.
Give every exact stage a cap (1000 is a usual one) and every heuristic a small one (20).

**Bidirectional search** searches forward from the depot and backward from the sink, each direction stopping half-way
along one resource, and joins the halves. `critical_resource_index` is the resource that acts as the clock (the position
in the graph: 0 is the cost, **1 is the time**, 2 the load, so 1 here), and `half_way_point` is the value of the clock
where the two meet: the clock's range is taken as `[0, 2H]`, so **half the depot's closing time** is the usual value (618
for C1 instances, whose depot closes at 1236). `half_way_point: 0` turns the bound off, which runs slower than a forward
search.

**Buckets.** A stage with any of `bucket_width`, `bucket_resource_pos` or `sort_resource_pos` partitions its labels in
buckets of `bucket_width` along the resource at position `bucket_resource_pos`, and sorts within a bucket by the resource
at `sort_resource_pos`, to speed the dominance checks up when a node holds many labels. The positions are those of the
graph (0 the cost, 1 the time, 2 the load); the width is in the resource's units (time units here). A width near a
thirtieth of `half_way_point` gives about thirty buckets in each half.

```yaml
pricing:
  stages:
    - {algorithm: tabu, max_solutions: 20, max_iterations: 1000}
    - algorithm: simple
      direction: bidirectional
      bucket_width: 20
      bucket_resource_pos: 1
      half_way_point: 618
      critical_resource_index: 1
      max_solutions: 1000
```

## start

`start` says how the master starts. The only way is `single-customer`: one route to each customer, so the master is
feasible from the first iteration. (Another version of rcspp may have others; the runner refuses a start it does not
know.)

## limits

| Key                     | Default  | Meaning                                                                                   |
| ----------------------- | -------- | ----------------------------------------------------------------------------------------- |
| `limits.max_iterations` | no limit | the most iterations of the loop                                                           |
| `limits.timeout_s`      | no limit | the run's time limit, in seconds                                                          |

The library stops the run at a limit and reports it as the `status` (`IterationLimit`, `TimeLimit`): the run has finished
and its totals are those of what it did. The time limit reaches into a pricing call (a call is cut when the limit passes),
but a bidirectional search runs its join after a stop, which can take a little longer. A batch's
`--timeout` is a kill for a run that hangs, above this limit.

## reduced_cost_tolerance and solve_integer

| Key                      | Default | Meaning                                                                                      |
| ------------------------ | ------- | -------------------------------------------------------------------------------------------- |
| `reduced_cost_tolerance` | 1e-9    | a column improves the LP when its reduced cost is below minus this                           |
| `solve_integer`          | false   | whether the master is solved once more with integer columns after the loop                   |

The integer solve takes every column the loop generated and asks the solver for the best integer combination: an upper
bound on the problem, with the `gap` against the LP value. It can take long on a large master.

## record

| Key                     | Default | Meaning                                                                                      |
| ----------------------- | ------- | -------------------------------------------------------------------------------------------- |
| `record.iterations`     | `[]`    | what each line of `iterations.jsonl` holds beyond its core fields: a list of groups among `times`, `pricers`, `duals`; `[]` for the core fields only; `false` for no file |
| `record.solution`       | true    | whether `solution.json` is written                                                           |
| `record.process`        | true    | whether the process's peak memory and processor time are recorded in `result.json`           |
| `record.log_frequency`  | 10      | a log line every this many iterations; 0 logs nothing                                        |

Each group costs file size: `times` a few numbers a line, `pricers` a stage entry for each stage tried, `duals` one
number for each customer. A run that records neither the iterations nor the solution
(`record.iterations: false` and `record.solution: false`) sets no per-iteration hook, which leaves its timing the least
disturbed. See [output.md](output.md) for what the files hold.
