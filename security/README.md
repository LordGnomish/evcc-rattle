# Public research security baseline

Scope: synthetic source checks only on GitHub-hosted Ubuntu 26.04, no home runner, device access, commands against real services, deployment or release. Existing native/reference CI is independent and unchanged.

* Full available checkout history and worktree scanned by pinned Gitleaks with 100% redaction, read-only source mount and no scanner network.
* Pinned CodeQL analyzes supported Python and C/C++ source only: Python in every run, C/C++ as soon as there is some. C/C++ no-build mode is source analysis, not a compiled native test. It can have incomplete extraction. Python tooling alone does not establish Python application coverage. SARIF presence and tool/run structure are checked and any reported result is a failing review gate; analyzer failure/missing report is not green.
* GitHub dependency review blocks high/critical supported dependency-graph deltas in PRs. It does not scan all existing dependencies or native Blood/Rattle compiler/library packages. Unsupported native packages and absent graph data are not certified. No license allowlist/denylist is authorized; license-file presence/inventory is reported, not legal clearance.
* Syft generates a CycloneDX **source** SBOM from the exact tracked archive. Inventory records source counts, tracked dependency/toolchain manifest digests, Python runtime/build requirement counts and license file presence. Empty components are not zero-risk. Source archives and SBOM hashes are evidence, not artifact signing or a runtime/binary/compiler SBOM.
* No DAST target exists in this source-only gate. Loopback/E2E/native tests elsewhere are not DAST. No native compiler is downloaded or executed by this security workflow. Rattle/Blood/AnTT are not supported by CodeQL; native proof/lint/build and source/FFI review remain independent. Actual native compiler provenance and dependency SCA/SBOM are unresolved until separately verified build evidence links them.
* No external package/model or production data is used. Secrets, private/runtime artifacts, symlinks, submodules, dirty tracked state and oversized source files fail source admission. Public future fixture exceptions require explicit review rather than silently relaxing the guard.

Pinned upstream identities: [CodeQL v4 action commit](https://github.com/github/codeql-action/commit/536ab0cf61cdc964bbc218ac93b5274e7c297b2c), [dependency-review v5.0.1](https://github.com/actions/dependency-review-action/releases/tag/v5.0.1), Syft action commit dfcb83b97731532d72be422cbc51ee64adb6fd56 and explicit Syft v1.58.0; Gitleaks v8.30.1 amd64 manifest digest b109bc5f8f76a38196a3e413704fc5b9e3c32360bce4e4b603bd6f45b3721dbb verified upstream. CodeQL source-mode coverage documented [here](https://docs.github.com/en/code-security/reference/code-scanning/codeql/build-options-for-compiled-languages).

Run local source guard tests with Python 3.11+:
```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s security -p 'test_*.py' -v
```
Actual hosted workflow execution and findings are required before claiming scanner passage. For evcc-rattle, no existing main workflow has been replaced. Public draft only; no merge or deployment.
