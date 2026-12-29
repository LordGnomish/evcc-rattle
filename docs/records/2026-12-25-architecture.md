# Record of 2026-12-25: the first decision about the architecture

This page belongs to one day and is not changed later. What is true today stands in [How the parts fit together](../architecture.md).
The text below was the page docs/architecture.md, word for word. Two short pieces are left out, marked with [...].

---

# ADR-001: Reuse energy planners; research a formally specified policy boundary

Status: **proposed research architecture**, not a production integration.

## Decision

Do not rewrite evcc, its device adapters, energy forecasting, or numerical
optimization in Rattle. Explore a narrowly scoped, local policy verifier that
can inspect proposals from a model-independent MCP client or an existing
optimizer. In the initial release all inputs are synthetic; no action can
leave the simulator. The Python reference and the Rattle candidate are
different implementations until equivalence and compilation are established.

```text
Local tool-capable LLM
    | local MCP (stdio; future authenticated LAN transport)
    v
Read-only energy snapshot / plan / explanation interface
    |
    +-- Forecast providers (Energy-TTM, Quartz; measured accuracy required)
    |
    +-- Planning provider (evcc optimizer initially; EOS/EMHASS alternatives)
    |
    v
Independent policy checker (Rattle research candidate)
    |
    v
Simulation / replay only       [future approved execution boundary]
```

Even after research, a validated plan would not be an authorization to act.
A production controller would need independent device/vendor validation,
time-of-check/time-of-use safeguards, an exclusive writer, short expiring
leases, hardware readback and native protection. The LLM must never
acquire device credentials or emit unrestricted register writes. The house
must remain operational when the model, MCP, optimizer, network, or cloud
is down. Rattle's own upstream warning precludes production use today.

## Reuse and differentiation

| Capability | Candidate | Decision |
|---|---|---|
| Device integrations & ordinary charging loop | [evcc](https://github.com/evcc-io/evcc) and native HA/device integrations | Reuse, don't fork; [...] |
| MCP surface | [evcc MCP](https://docs.evcc.io/de/integrations/mcp/) / HA MCP | Reuse domain read APIs where safe. This project exposes plan validation rather than another generic device-control API. |
| Numerical planning | [evcc optimizer](https://github.com/evcc-io/optimizer), [EOS](https://github.com/Akkudoktor-EOS/EOS), [EMHASS](https://github.com/davidusb-geek/emhass) | Pluggable providers; compare before integrating. No new optimizer required. |
| Full platform | [OpenEMS](https://github.com/OpenEMS/openems) | Existing mature architectural alternative; avoid duplicating its platform. |
| Load forecast | [Energy-TTM](https://huggingface.co/EnergyFM/energy-ttm) | CPU-first evaluation; 168 hourly observations predict 24 hours. Apache-2.0 weights; [...] |
| Solar forecast | [Quartz](https://github.com/openclimatefix/Open-Source-Quartz-Solar-Forecast) | Site-oriented weather-driven candidate; compare against an ordinary physics-based PV forecast. Cache data and distinguish stale/offline states. |
| Learned battery policy | [Ghent RL research](https://huggingface.co/soki95/global-model-for-home-battery-controller) | Comparative simulation only; pretrained on Belgian households. Not a controller recommendation. Review weight format before loading; never load untrusted pickles. |
| Agentic planning | [Agentic AI HEMS](https://github.com/RedaElMakroum/agentic-ai-hems) ([paper](https://arxiv.org/abs/2510.26603)) | Reuse research lessons; general tool-calling LLM, not a bespoke energy LLM training project. |
| Evaluation | [CityLearn](https://github.com/citylearn-project/CityLearn) | Research benchmark for EV, battery, thermal loads and outages. Simulate locally with public/synthetic data. |

No suitable identical Rattle+MCP policy verifier was found in the initial
search on 2026-12-25. This is not a claim that none exists. Recheck upstream
project scope before major work; contribute reusable fixes instead of
copying third-party code. Record licenses, version pins and provenance before
integrating any dependency or weights.

## Milestone 0.2 (implemented reference simulator)

- Legacy MCP stdio protocol revision 2025-11-25, read-only tools:
  `get_energy_state`, `simulate_plan`, `validate_plan`, `explain_plan`.
  No network transport, real MCP client/model, provider or external device
  integration has been verified; the tests exercise subprocess wire framing
  and tool calls.
- Nine immutable synthetic snapshots; four bounded discretionary loads:
  battery charging, EV charging, heat-pump comfort boost, ventilation boost.
  Integer watts, explicit snapshot selection and shared site headroom; one
  simulated time point, not an energy trajectory. No discharge, no actual
  temperature or pressure setpoints, no charge/defrost commands.
- Fixed illustrative priorities, not optimization. Heat boost / ventilation
  are only optional requests; absence of a request does not stop devices.
- Strict input schema/validation, no real device addresses, no I/O beyond
  local stdio, no network/credential dependencies, no write tool.
- Native battery/EV/heat/ventilation authorities would remain independent.
  The reference snapshot uses aggregate headroom, not a verified per-phase
  electrical model; it cannot establish safety of a real action.

## Follow-on milestones and exit criteria

1. **Canonical multi-slot plan and config-as-code:** typed unit conventions,
   timezone-safe UTC boundaries, immutable telemetry/forecast revision, clear
   tariff/forecast provenance and validity, battery/EV energy balance and
   reserve throughout the horizon, per-phase limits and local policy ranges.
   Reject unknown capability, stale data and negative/overflow values; bind
   proofs to exact snapshot, policy and plan revisions.
2. **Forecast benchmark:** compare Energy-TTM with seasonal persistence;
   compare Quartz with physics-based forecast using strictly chronological
   splits. Include cold/cloudy days, snow, missing signals and uncertainty,
   report MAE, calibrated prediction intervals, forecast availability/runtime
   on CPU. Only use models that improve measured baseline.
3. **Planner benchmark:** adapter for an isolated local evcc optimizer
   version, then optionally EOS/EMHASS. Compare daily cost including import,
   export, losses and cycling, missed EV readiness, comfort violations and
   unserved demand with identical scenario data and native-rule baseline.
   No live endpoints or credentials. Test outage and adverse input replay.
4. **Rattle toolchain proof experiment:** pin upstream revision in a
   disposable research VM; prove typed candidate bounds, cross-load sum,
   per-slot invariants and fail-closed conditions, with explicit limitations.
   Never convert a Python test pass into proof success. Differential-test
   reference and compiled code when supported; independently review model
   assumptions. Rattle remains research-only.
5. **Local AI integration:** use a supported, model-independent MCP SDK and
   current protocol revision, verify with an actual local tool-capable model
   against synthetic fixtures. Untrusted instructions are data. AI cannot
   authorize hardware, alter declarative policy, or impersonate owner.
   Any later authenticated LAN transport needs scoped identity, separate
   read/write roles, schema checks, audit, auth/revocation tests.
6. **Production gate (not planned for v0):** no production writer built or
   deployed until owner/installer authorization and independent verified
   vendor interface, multi-phase limits, native fail-safe/recovery behavior,
   offline survivability, precedence, emergency stop and rollback. No use of
   unaudited Rattle research preview in live control.

A minimal state machine and allocator are more useful than a second
generic HEMS. Success means verified rejection of unsafe simulated proposals,
not a new language rewrite or the number of integrated devices.
