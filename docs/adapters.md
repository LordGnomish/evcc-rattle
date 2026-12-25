# Adapter research spike: protocol boundaries and known unknowns

**Synthetic replay only.** No device communication, commands, credentials,
live configuration, or firmware changes. The independent Python decoder is
tested; the candidate Rattle predicates in `src/adapters.rt` are standalone
research source and not yet wired into the compiler target or proof checked.

## Independent product / configuration contract

evcc-rattle is a separately installable research simulator, not dependent on
cave-smart-home, HA or a particular AI provider. For the Python stdio
prototype:

```sh
python3 -I simulator/energy_mcp.py --config examples/energy-config.json
```

The optional local startup JSON carries explicit schema version 1, an
affirmative synthetic marker, and a complete list of typed snapshots.
Unknown fields, missing keys, non-synthetic inputs, duplicate IDs, wrong
types and out-of-range values are rejected. Tool discovery reads the supplied
scenario IDs. The MCP client cannot change config or supply a filesystem path.
The bundled examples are fake data; private deployment configuration belongs
in a separate operator-controlled repository and must not be published.
The product must remain model-independent (any compatible MCP host); no AI
is required for its deterministic validation.

## Device matrix (2026-12-25)

| Target family | Read boundary / source | Spike status |
|---|---|---|
| SMA Hybrid X STPH25-70 + Storage M | [SMA Modbus ennexOS v1.4](https://files.sma.de/downloads/SMAModbus-ennexOS-TI-en-14.pdf), generic big-endian U32/S32 NaN sentinels. | Generic typed decoder, no X25 measurement register maps guessed. `sma_x25_measurement` explicitly unavailable. |
| go-e Gemini V4 | [Vendor Modbus API v2](https://github.com/goecharger/go-eCharger-API-v2/blob/main/modbus-en.md) read input registers: CAR_STATE (document 30101/wire 100), POWER_TOTAL (30122/wire 121), FWV (30107/wire 106). | Synthetic complete Modbus TCP response parsing, state, centiwatts, constrained ASCII version. No inference of actual firmware from version strings. Vehicle identity is never inferred from plugged state. |
| IDM Navigator 2.0 | [Vendor technical document](https://www.idm-energie.at/wp-content/uploads/2021/04/tu_en_812584_myiDM_energy-Navigator-2.0.pdf), p.14 identifies RO input field 4122 actual heat pump consumption. | Validate raw words, return unavailable until exact encoding/unit/offset and firmware profile confirmed. No guessed float conversion. |
| Zehnder ComfoConnect Pro / ComfoAir Q | [Manufacturer product](https://www.zehnder-systems.de/de/zuhause-profi/produkte-zubehoer/produkte-wohnraumlueftung/steuerungen-und-sensoren/schnittstelle/zehnder-comfoconnect-pro) and [vendor-labelled 11/2024 register document](https://devicelib.my-gekko.com/download_docu.php?ext=pdf&fname=Zehnder_CSY_ComfoConnect-Pro_TES_CH-de.pdf&id_pk=734) distributed by an integration partner. Link status/fault are read-only fields. | Normalized fields decoded; 0 healthy only with no fault; 30/40/50 not healthy. Actual wire address convention and compatible sensor firmware must be checked. Never modifies ventilation or native safety. |
| Tesla Vehicle | [Fleet Telemetry data description](https://developer.tesla.com/docs/fleet-api/fleet-telemetry/available-data) Soc usable %; [Fleet API](https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-endpoints). | Accept only a fresh identity-bound normalized value. Unknown/missing/stale/future/NaN/out-of-range rejected. No vehicle requests, tokens, wake or cloud connection. |

## Technical acceptance gates

- Pin documented stable vendor firmware and the exact device/firmware-specific
  profile. Vendor-released does not mean installed or compatible. Unknown
  versions fail closed; never auto-flash devices; investigate new stable
  releases in isolated tests first.
- Frame parser verifies Modbus transaction, unit, protocol ID, function,
  exact framing/byte counts and known read expectation. It rejects exceptions,
  truncated/oversized frames and foreign/malformed responses; the expected
  address must be bound to the outstanding request by the future transport.
  No write opcodes or arbitrary request builder exist.
- Numeric and unavailable markers must not be silently treated as zero.
  Keep exact normalized units and source timestamp; model-supported modes,
  proposed modes and observed physical state are distinct. Refuse an
  unsupported X25 mode rather than mapping it to the nearest other mode.
- Validate one writer per control loop; no permissions on this prototype.
  The device remains authoritative for safety, manual intervention, islanding,
  grid curtailment and hardware interlocks. A verified software contract
  cannot establish that a real packet actuated the device.
- Build the Rattle toolchain and validate contracts in a dedicated isolated
  VM. Proof obligations, exact semantics, cache hygiene and assumptions are
  explicit. Do not equate reference tests with Rattle proofs. Differential
  tests of the compiled checker are a subsequent gate.
- No live data or network at this stage. Pinned evcc optimizer must replay
  with WAN denied and no remote fallback; forecast scores must be based on
  issue times before decisions, not retrospective weather reanalysis.
  Energy-TTM predicts only the first 24 h; baseline extension for a 48 h
  horizon must be labeled. Test Wh conservation through 15-minute slots and
  DST boundaries, avoid double counting EV/battery/heating demand.
