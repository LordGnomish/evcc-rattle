"""Exercise the stdio process and the reference simulator; no external services."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))
from energy_mcp import SNAPSHOTS, LOADS, simulate, validate

ALL = dict.fromkeys(LOADS, 3000)


class PolicyTest(unittest.TestCase):
    def test_grid_island_expired_and_holds(self):
        for name in ("island", "stale", "grid-limit", "owner-hold"):
            s = SNAPSHOTS[name]
            self.assertFalse(validate(s, ALL)["valid_for_simulation"])
            self.assertEqual(simulate(s, ALL)["total_w"], 0)

    def test_allocation_invariant(self):
        count = 0
        for s, values in itertools.product(SNAPSHOTS.values(),
                                          itertools.product((0, 100, 1500, 3000, 5000, 100000), repeat=4)):
            plan = simulate(s, dict(zip(LOADS, values)))
            self.assertTrue(plan["valid_for_simulation"])
            self.assertFalse(plan["hardware_authorization"])
            self.assertLessEqual(plan["total_w"], s.headroom_w)
            for k, wanted in zip(LOADS, values):
                self.assertLessEqual(plan["proposal_w"][k], min(wanted, plan["device_caps_w"][k]))
            count += 1
        print(f"Shared allocation scenarios: {count}")

    def test_caps_and_overcommit(self):
        for name, key in (("no-savings", "battery_w"), ("full-battery", "battery_w"),
                          ("unknown-vehicle", "ev_w"), ("comfort-unknown", "heat_w"),
                          ("comfort-unknown", "ventilation_w")):
            self.assertEqual(simulate(SNAPSHOTS[name], ALL)["proposal_w"][key], 0)
        s = SNAPSHOTS["winter-grid"]
        p = {"battery_w": 3000, "ev_w": 3500, "heat_w": 1500, "ventilation_w": 100}
        self.assertIn("SITE_HEADROOM", validate(s, p)["violations"])

    def test_strict_power_types(self):
        s = SNAPSHOTS["winter-grid"]
        for invalid in (-1, True, 1.0, "100", 100001):
            with self.assertRaises(ValueError):
                simulate(s, {**ALL, "battery_w": invalid})
        with self.assertRaises(ValueError):
            validate(s, {**ALL, "write_register": 1})


def request(rid, method, params=None):
    return {"jsonrpc": "2.0", "id": rid, "method": method,
            "params": {} if params is None else params}


def wire(messages):
    data = "\n".join(json.dumps(m) if not isinstance(m, str) else m for m in messages) + "\n"
    process = subprocess.run([sys.executable, "-I", str(ROOT / "simulator/energy_mcp.py")],
                             input=data, text=True, capture_output=True, timeout=10, check=True)
    if process.stderr:
        raise AssertionError(process.stderr)
    return [json.loads(line) for line in process.stdout.splitlines()]


class WireTest(unittest.TestCase):
    def test_stdio_lifecycle_and_all_four_tools(self):
        init = request(1, "initialize", {"protocolVersion": "2025-11-25",
                                       "clientInfo": {"name": "test", "version": "1"}, "capabilities": {}})
        args = {"snapshot_id": "winter-grid", "proposal": ALL}
        responses = wire([
            request(0, "tools/list"), init,
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request(2, "tools/list"),
            request(3, "tools/call", {"name": "get_energy_state", "arguments": {"snapshot_id": "winter-grid"}}),
            request(4, "tools/call", {"name": "simulate_plan", "arguments": args}),
            request(5, "tools/call", {"name": "validate_plan", "arguments": args}),
            request(6, "tools/call", {"name": "explain_plan", "arguments": args}),
            request(7, "tools/call", {"name": "apply_plan", "arguments": args}),
            request(8, "tools/call", {"name": "validate_plan", "arguments": {**args, "proposal": {**ALL, "ev_w": True}}}),
            request(9, "tools/call", {"name": "get_energy_state", "arguments": {"snapshot_id": "/etc/passwd"}}),
            '{"jsonrpc":"2.0","id":10,"id":11,"method":"ping"}',
            request(12, "ping"),
        ])
        self.assertEqual(responses[0]["error"]["code"], -32000)
        self.assertEqual(responses[1]["result"]["protocolVersion"], "2025-11-25")
        tools = responses[2]["result"]["tools"]
        self.assertEqual(len(tools), 4)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        self.assertTrue(responses[3]["result"]["structuredContent"]["synthetic"])
        self.assertTrue(responses[4]["result"]["structuredContent"]["valid_for_simulation"])
        self.assertFalse(responses[5]["result"]["structuredContent"]["valid_for_simulation"])
        self.assertIn("explanation", responses[6]["result"]["structuredContent"])
        self.assertEqual(responses[7]["error"]["code"], -32602)
        self.assertTrue(responses[8]["result"]["isError"])
        self.assertTrue(responses[9]["result"]["isError"])
        self.assertEqual(responses[10]["error"]["code"], -32700)
        self.assertEqual(responses[11]["result"], {})

    def test_oversized_input_closes(self):
        self.assertEqual(wire(["x" * 32769, request(1, "ping")]), [])


if __name__ == "__main__":
    unittest.main()
