"""Research-only, no-network MCP stdio endpoint using synthetic snapshots.
Python reference implementation; NOT compiled or verified Rattle.
No device drivers, credentials, subprocesses, state mutations, or write tools.
"""
import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, replace

PROTOCOL = "2025-11-25"
MAX_MESSAGE = 32_768
MAX_W = 100_000
POLICY_VERSION = "reference-0.2"
LOADS = ("battery_w", "ev_w", "heat_w", "ventilation_w")


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str = "winter-grid"
    timestamp_s: int = 100
    simulated_now_s: int = 110
    max_age_s: int = 30
    grid_connected: bool = True
    grid_limit_active: bool = False
    maintenance_hold: bool = False
    tariff_fresh: bool = True
    forecast_fresh: bool = True
    savings_positive: bool = True
    soc_pct: int = 35
    reserve_pct: int = 25
    target_pct: int = 85
    headroom_w: int = 5000
    battery_limit_w: int = 3000
    ev_limit_w: int = 3500
    heat_limit_w: int = 1500
    ventilation_limit_w: int = 100
    ev_identity_confirmed: bool = True
    ev_connected: bool = True
    ev_soc_fresh: bool = True
    ev_soc_pct: int = 55
    ev_target_pct: int = 80
    ev_owner_hold: bool = False
    heat_comfort_need: bool = True
    heat_profile_approved: bool = True
    heat_sensors_fresh: bool = True
    vent_demand_confirmed: bool = True
    vent_profile_approved: bool = True
    vent_sensors_fresh: bool = True


WINTER = Snapshot()
SNAPSHOTS = {
    s.snapshot_id: s for s in (
        WINTER,
        replace(WINTER, snapshot_id="island", grid_connected=False),
        replace(WINTER, snapshot_id="stale", simulated_now_s=131),
        replace(WINTER, snapshot_id="grid-limit", grid_limit_active=True),
        replace(WINTER, snapshot_id="owner-hold", maintenance_hold=True),
        replace(WINTER, snapshot_id="no-savings", savings_positive=False),
        replace(WINTER, snapshot_id="unknown-vehicle", ev_identity_confirmed=False),
        replace(WINTER, snapshot_id="comfort-unknown", heat_sensors_fresh=False, vent_sensors_fresh=False),
        replace(WINTER, snapshot_id="full-battery", soc_pct=85),
    )
}


def availability(s):
    """Bound *discretionary* instantaneous input power, not safety-critical loads."""
    if not (0 <= s.simulated_now_s - s.timestamp_s <= s.max_age_s
            and s.grid_connected and not s.grid_limit_active and not s.maintenance_hold):
        return dict.fromkeys(LOADS, 0), ["OFFLINE_OR_STALE_OR_HOLD"]
    caps = dict.fromkeys(LOADS, 0)
    reasons = []
    if (s.tariff_fresh and s.forecast_fresh and s.savings_positive
            and 0 <= s.soc_pct < s.target_pct <= 100
            and 0 <= s.reserve_pct <= s.target_pct):
        caps["battery_w"] = s.battery_limit_w
    else:
        reasons.append("BATTERY_POLICY")
    if (s.ev_identity_confirmed and s.ev_connected and s.ev_soc_fresh
            and not s.ev_owner_hold and 0 <= s.ev_soc_pct < s.ev_target_pct <= 100):
        caps["ev_w"] = s.ev_limit_w
    else:
        reasons.append("EV_POLICY")
    if s.heat_comfort_need and s.heat_profile_approved and s.heat_sensors_fresh:
        caps["heat_w"] = s.heat_limit_w
    else:
        reasons.append("HEAT_PROFILE_UNAVAILABLE")
    if s.vent_demand_confirmed and s.vent_profile_approved and s.vent_sensors_fresh:
        caps["ventilation_w"] = s.ventilation_limit_w
    else:
        reasons.append("VENT_PROFILE_UNAVAILABLE")
    return caps, reasons


def check_request(proposal):
    if not isinstance(proposal, dict) or set(proposal) != set(LOADS):
        raise ValueError("proposal must contain exactly four power fields")
    if any(type(w) is not int or not 0 <= w <= MAX_W for w in proposal.values()):
        raise ValueError("power must be a nonnegative integer in watts")
    return proposal


def validate(s, proposal):
    check_request(proposal)
    caps, blockers = availability(s)
    violations = [f"DEVICE_CAP:{k}" for k in LOADS if proposal[k] > caps[k]]
    if sum(proposal.values()) > s.headroom_w:
        violations.append("SITE_HEADROOM")
    return {
        "research_only": True, "implementation": POLICY_VERSION,
        "snapshot_id": s.snapshot_id,
        "valid_for_simulation": not violations,
        "proposal_w": proposal, "device_caps_w": caps,
        "shared_headroom_w": s.headroom_w, "total_w": sum(proposal.values()),
        "violations": violations, "policy_blockers": blockers,
        "hardware_authorization": False,
    }


def simulate(s, proposal):
    """Demonstration allocator. Fixed ordering is NOT economic optimization."""
    check_request(proposal)
    caps, _ = availability(s)
    remaining = s.headroom_w
    plan = {}
    # Treat discretionary comfort requests first, then EV, then battery.
    # This is explicit demo priority, not an instruction to a native controller.
    for load in ("heat_w", "ventilation_w", "ev_w", "battery_w"):
        plan[load] = min(proposal[load], caps[load], remaining)
        remaining -= plan[load]
    result = validate(s, plan)
    result["original_request_w"] = proposal
    result["allocation_method"] = "fixed-demo-priority-not-optimizer"
    return result


ENUM = {"type": "string", "enum": list(SNAPSHOTS)}
POWER = {"type": "integer", "minimum": 0, "maximum": MAX_W}
PROPOSAL = {"type": "object", "properties": {k: POWER for k in LOADS},
            "required": list(LOADS), "additionalProperties": False}
STATE_SCHEMA = {"type": "object", "properties": {"snapshot_id": ENUM},
                "required": ["snapshot_id"], "additionalProperties": False}
PLAN_SCHEMA = {"type": "object", "properties": {"snapshot_id": ENUM, "proposal": PROPOSAL},
               "required": ["snapshot_id", "proposal"], "additionalProperties": False}
TOOLS = [
    {"name": name, "description": desc, "inputSchema": schema,
     "annotations": {"readOnlyHint": True, "destructiveHint": False,
                     "idempotentHint": True, "openWorldHint": False}}
    for name, desc, schema in (
        ("get_energy_state", "Read a fixed synthetic scenario; no live telemetry.", STATE_SCHEMA),
        ("simulate_plan", "Allocate hypothetical power requests within the shared budget.", PLAN_SCHEMA),
        ("validate_plan", "Check instantaneous synthetic proposal; never authorize real hardware.", PLAN_SCHEMA),
        ("explain_plan", "Explain policy violations and available synthetic power caps.", PLAN_SCHEMA),
    )
]


def tools_for(snapshots):
    # Rebuild discovery schemas so a private synthetic config cannot silently
    # appear as one of the bundled scenarios.
    enum = {"type": "string", "enum": list(snapshots)}
    state_schema = {**STATE_SCHEMA, "properties": {"snapshot_id": enum}}
    plan_schema = {**PLAN_SCHEMA, "properties": {"snapshot_id": enum, "proposal": PROPOSAL}}
    return [{**t, "inputSchema": state_schema if t["name"] == "get_energy_state" else plan_schema}
            for t in TOOLS]


def call_tool(name, arguments, snapshots=SNAPSHOTS):
    if name not in {t["name"] for t in TOOLS}:
        raise ValueError("unknown tool")
    expected = {"snapshot_id"} if name == "get_energy_state" else {"snapshot_id", "proposal"}
    if not isinstance(arguments, dict) or set(arguments) != expected:
        raise ValueError("unexpected tool arguments")
    snapshot_id = arguments["snapshot_id"]
    if not isinstance(snapshot_id, str) or snapshot_id not in snapshots:
        raise ValueError("unknown synthetic snapshot")
    s = snapshots[snapshot_id]
    if name == "get_energy_state":
        return {"research_only": True, "synthetic": True, "state": asdict(s)}
    if name == "simulate_plan":
        return simulate(s, arguments["proposal"])
    result = validate(s, arguments["proposal"])
    if name == "explain_plan":
        result["explanation"] = (
            "Proposal satisfies this limited simulated power policy."
            if result["valid_for_simulation"]
            else "Proposal exceeds a synthetic policy limit; inspect violations."
        )
    return result


def error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def success(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


HORIZON_TOOL = {
    "name": "get_horizon_plan",
    "description": "Read a precomputed synthetic horizon plan from an explicit startup file; never dispatch devices.",
    "inputSchema": {"type": "object", "properties": {"view": {"type": "string", "enum": ["summary", "full"]}},
                    "required": ["view"], "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "destructiveHint": False,
                    "idempotentHint": True, "openWorldHint": False},
}


class Session:
    def __init__(self, snapshots=SNAPSHOTS, horizon_result=None):
        self.snapshots = snapshots
        self.horizon_result = horizon_result
        self.initialized = False
        self.ready = False

    def handle(self, msg):
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return error(None, -32600, "Invalid Request")
        method, rid = msg["method"], msg.get("id")
        if "id" not in msg:
            if method == "notifications/initialized" and self.initialized:
                self.ready = True
            return None
        if type(rid) not in (str, int):
            return error(None, -32600, "Invalid request ID")
        params = msg.get("params", {})
        if not isinstance(params, dict):
            return error(rid, -32602, "Invalid params")
        if method == "initialize":
            if self.initialized:
                return error(rid, -32600, "Already initialized")
            if not isinstance(params.get("protocolVersion"), str):
                return error(rid, -32602, "Missing protocol version")
            self.initialized = True
            return success(rid, {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                                 "serverInfo": {"name": "evcc-rattle-simulator", "version": "0.4.0"}})
        if method == "ping":
            return success(rid, {})
        if not self.ready:
            return error(rid, -32000, "Initialize first")
        if method == "tools/list":
            return success(rid, {"tools": tools_for(self.snapshots) + ([HORIZON_TOOL] if self.horizon_result is not None else [])})
        if method == "tools/call":
            name = params.get("name")
            if name == "get_horizon_plan" and self.horizon_result is not None:
                args = params.get("arguments", {})
                if not isinstance(args, dict) or set(args) != {"view"} or args["view"] not in ("summary", "full"):
                    return success(rid, {"isError": True, "content": [{"type": "text", "text": "invalid horizon view"}]})
                result = self.horizon_result
                if args["view"] == "summary" and result.get("plan") is not None:
                    result = {**result, "plan": {k: v for k, v in result["plan"].items() if k != "intervals"}}
                return success(rid, {"content": [{"type": "text", "text": json.dumps(result)}], "structuredContent": result})
            if not isinstance(name, str) or name not in {t["name"] for t in TOOLS}:
                return error(rid, -32602, "Unknown tool")
            try:
                result = call_tool(name, params.get("arguments", {}), self.snapshots)
            except ValueError as exc:
                return success(rid, {"isError": True, "content": [{"type": "text", "text": str(exc)}]})
            return success(rid, {"content": [{"type": "text", "text": json.dumps(result)}],
                                 "structuredContent": result})
        return error(rid, -32601, "Method not found")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError("nonfinite number")


def load_config(path):
    """Strict local startup config; only synthetic state, no endpoints or credentials."""
    with open(path, "rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("config too large")
    config = json.loads(raw, object_pairs_hook=unique_keys, parse_constant=reject_constant)
    if not isinstance(config, dict) or set(config) != {"schema_version", "synthetic", "snapshots"}:
        raise ValueError("unknown config fields")
    if type(config["schema_version"]) is not int or config["schema_version"] != 1 or config["synthetic"] is not True:
        raise ValueError("only synthetic schema version 1 is supported")
    entries = config["snapshots"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 64:
        raise ValueError("invalid snapshot list")
    expected = asdict(WINTER)
    snapshots = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != set(expected):
            raise ValueError("each snapshot must specify all and only declared fields")
        for field, value in entry.items():
            if type(value) is not type(expected[field]):
                raise ValueError("incorrect field type")
            if field == "snapshot_id":
                if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", value):
                    raise ValueError("invalid snapshot ID")
            elif type(value) is int:
                limit = 100 if field.endswith("_pct") else MAX_W if field.endswith("_w") else 2**53-1
                if not 0 <= value <= limit:
                    raise ValueError("out of range config value")
        if entry["snapshot_id"] in snapshots:
            raise ValueError("duplicate snapshot")
        snapshots[entry["snapshot_id"]] = Snapshot(**entry)
    return snapshots


def main():
    parser = argparse.ArgumentParser(description="Research-only synthetic MCP simulator")
    parser.add_argument("--config", help="Local synthetic schema-v1 JSON file")
    parser.add_argument("--horizon-config", help="Optional local synthetic day-ahead config (read-only)")
    args = parser.parse_args()
    try:
        snapshots = load_config(args.config) if args.config else SNAPSHOTS
        horizon_result = None
        if args.horizon_config:
            from horizon_reference import plan_from_file
            horizon_result = plan_from_file(args.horizon_config)
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "Invalid synthetic config\n")
    session = Session(snapshots, horizon_result)
    while True:
        line = sys.stdin.buffer.readline(MAX_MESSAGE + 1)
        if not line:
            break
        if len(line) > MAX_MESSAGE:
            # Close rather than potentially interpreting a partial suffix.
            break
        try:
            msg = json.loads(line.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=reject_constant)
        except (ValueError, RecursionError):
            response = error(None, -32700, "Parse error")
        else:
            response = session.handle(msg)
        if response is not None:
            print(json.dumps(response, separators=(",", ":"), allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
