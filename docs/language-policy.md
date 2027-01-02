# Language policy and exact path roster

Repository: `LordGnomish/evcc-rattle`  
Base: the main commit named as `base` in `docs/language-roster.json`  
Owner decision: 01.01.2027  
Scope: this slice adds only `docs/language-policy.md` and `docs/language-roster.json`. It is a draft pull request only; nobody merges it. It does not touch `.github/workflows/gates.yml` or `docs/records/2026-12-27-research-status.md`.

## Policy

- Rattle is the primary language. The `.rt` files under `src/` are the source of truth.
- Rust is only a documented temporary gap. Each Rust gap must name the missing Rattle feature or boundary, an owner, and an exit date.
- Python is only for tests and CI. Existing Python that is product or runtime code is migration debt: it stays for now, gets no new runtime work, and is planned for migration. It is not a test.
- Upstream Rattle is a research preview and is not security audited. The owner accepts that risk: we use it ourselves, and anyone else uses it at their own risk. This does not lower any QA, main protection, or release gate.
- `docs/language-roster.json` records what is there. It is inventory only, it grants no exception, and no gate enforces it yet. An approved exception can only come first on the protected base, from the owner and an independent reviewer; a pull request cannot excuse itself.

## Classes

- `native`: Rattle source (`.rt`), and files that are not program source in another language, such as docs, data, fixtures, configuration, workflows, build files, proofs, and licences.
- `generated`: a file made from Rattle source by a generator, not written by hand. A generated entry must also carry `made_from` and `recipe`. There are no generated entries on this base.
- `temporary-gap`: program source written in Rust, Python, or another language, whether product code, migration debt, or test/CI code.

## Roles

- `rattle-source`: hand-written Rattle source.
- `generated-from-rattle`: generated from Rattle source.
- `rust-test`: Rust test code.
- `python-test-ci`: Python used only for tests or CI.
- `migration-debt`: existing Python product/runtime code kept temporarily and planned for migration.
- `temporary-rust-boundary`: Rust code covering a missing Rattle feature or boundary.
- `not-program-source`: docs, data, fixtures, configuration, workflows, build files, proofs, licences, and similar files.

## Gap groups

Every roster entry whose role is `temporary-rust-boundary` or `migration-debt` is a gap group and must carry `gap`, `owner`, and `exit_date`. The exit dates in the roster are proposed until the architect confirms them.

| Path | Gap | Owner | Exit date | Status |
|---|---|---|---|---|
| `simulator/adapter_reference.py` | Missing native Rattle adapter runtime boundary in `src` | acting architect (Dot) | see the roster | proposed until architect confirms |
| `simulator/energy_mcp.py` | Missing native Rattle energy MCP runtime boundary in `src` | acting architect (Dot) | see the roster | proposed until architect confirms |
| `simulator/horizon_reference.py` | Missing native Rattle horizon planning runtime boundary in `src` | acting architect (Dot) | see the roster | proposed until architect confirms |

There are no `temporary-rust-boundary` or `rust-test` entries on this base.
