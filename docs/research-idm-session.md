# IDM synthetic correlated read session (Rattle)

This pure laboratory candidate has no network capability and no runtime credentials or address configuration. It calls the existing `idm_read_gate`, `parse_read_frame` and `idm_power_words` instead of reimplementing their policy, frame and conservative power bounds.

A synthetic owning caller creates a new nonzero session epoch; start consumes idle state and returns one FC04 two-register request. Feed consumes outstanding state, checks the same epoch and independently attested profile/device/firmware, rejects stale/backwards time, bounds the entire exchange to the half-open interval [start,start+200 ms), and accumulates at most 13 bytes. Zero-byte timer ticks never renew the budget. The model requires explicit synthetic message-end evidence before it accepts an exact frame; wrong MBAP fields, transaction, unit, function, byte count, exception, truncation or extra bytes consume the session without a sample. The final normalized interval is an electrical power candidate; valid zero is distinct from denial. The reported capture lower bound is the request start, not a proof of device-internal sampling time. Results always have trusted=false.

The constants in the tests (including PDU offset 123, unit 255 and word-order alternatives) are imaginary profile fixtures only. The manufacturer label 4122 is not a wire address. No installed firmware, device identity, actual offset, encoding or word order is claimed. No socket, scan, write, actuator, thermal policy or production command. A real transport must implement the serial epoch allocator, monotonic clock and exact framing/connection ownership; this model cannot establish those external facts or persistent anti-replay. Keep NAVIGATOR native safety independent.

Run only in an isolated compatible Rattle compiler environment:
```sh
bazel test :idm_session_test
```
The 40 named tests were generated from `fixtures/idm-session-v1.json`, with 80 state events including fragment boundaries. Fixture manifest is identical to the Blood research version. Native execution must be observed separately for each language; a synthetic reference pass is not compiler/runtime acceptance.

Exact source SHA256 `d770cfe1e6cf12dab94049435420f13411ecc7ee88819ef4a85e436e765f1fcf` compiled in the pinned isolated Rattle research environment; proof-enabled Bazel test target passed 40/40, zero failures, using upstream commit 3237c1496bb7566637d2bacf51c67d8c984d4e56. This is native synthetic acceptance only; it is not an end-to-end live transport or device proof.
