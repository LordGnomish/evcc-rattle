# How the parts fit together

Only the rules are written in Rattle. The programs around them are written in Python, in [simulator/](../simulator/).
No part opens a network connection, and no part talks to a device.

## The rules

A rule is a small function: values go in, one answer comes out. [src/lib.rt](../src/lib.rt) has these rules:

- `grid_charge_budget_w`: how much power may the battery take from the grid?
- `ev_charge_budget_w`: how much power may the car take?
- `vehicle_needs_charge`: does the car need to charge?
- `ventilation_boost_allowed`: may the ventilation run faster for comfort?
- `slot_budget_allowed`: does one step of a plan stay within the limit of the house?
- `may_refresh`: is an earlier order still valid, so that it may be sent again?

The answer zero or "no" means: ask for nothing new. It never means: switch something off.
If a rule is told that a value is too old, its answer is zero or "no".

Most rules say what they promise, in the lines that begin with `ensures`.
More rules, for reading devices, are in [src/adapters.rt](../src/adapters.rt).

## How the rules are tested

Python cannot run Rattle. So the tests turn the text of a rule into Python and try it with many values.
They compare each answer with a second version of the same rule. The translator is in
[tests/test_prototype.py](../tests/test_prototype.py). It is not the Rattle compiler: it cannot say
whether the rules compile, and it proves nothing.

The planner and the server do not use the rules. They have limits of their own, in Python.
The tests check each step of their example plans with the rule `slot_budget_allowed`.

To try the Rattle compiler, put it into a folder next to this one. [MODULE.bazel](../MODULE.bazel) says where,
and [BUILD.bazel](../BUILD.bazel) says what to build. No check here does this yet.

## The server for AI programs

[simulator/energy_mcp.py](../simulator/energy_mcp.py) is a small server. It speaks MCP, a common way to give an
AI program tools. The AI program starts the server itself. Many AI programs learn about a server from a text like this:

```json
{
  "mcpServers": {
    "evcc-rattle-demo": {
      "command": "python3",
      "args": ["-I", "/path/to/evcc-rattle/simulator/energy_mcp.py"]
    }
  }
}
```

These are the tools. They only answer questions, and they change nothing.

- `get_energy_state` shows one made-up moment in a home, for example `winter-grid`.
- `validate_plan` says whether a plan stays within the limits of that moment.
- `explain_plan` does the same and adds a sentence.
- `simulate_plan` cuts a plan down until it fits: heating comes first, then ventilation, the car and the battery.
- `get_horizon_plan` shows the plan of [the planner](horizon-planner.md).

A plan for one moment names the power in watts for the battery, the car, the heating and the ventilation:

```json
{"battery_w": 3000, "ev_w": 3500, "heat_w": 1500, "ventilation_w": 100}
```

For `winter-grid`, `validate_plan` refuses this plan. In sum it is more than the house may take.

The server can start with a file of your own:

- `--config examples/energy-config.json` replaces the made-up moments.
- `--horizon-config examples/horizon.synthetic.json` adds the tool `get_horizon_plan`.
  Leave out `-I` in this case, because with `-I` the server does not find the planner and stops.

Both files must say `"synthetic": true`, which means made-up. The server refuses them if a field is missing or unknown.
