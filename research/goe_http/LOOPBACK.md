# Fixed-localhost HTTP research

The manual conditional native target retrieves exactly one GET from a synthetic IPv4 localhost listener; URL not configurable. No live device, credentials, DNS, external network, writes, or inferred physical measurements. Require status 200, exact JSON MIME, unambiguous length/chunk framing, bounded body/header and deadline. Native semantic gate uses the existing JSON parser with synthetic profile assertions only. libcurl/Jansson, C ABI, kernel, clock and compiler/linker are explicitly trusted; not a production or unconditional proof. Use verified distro headers in ignored directories, and the standalone fixture against the actual executable. No commands or deployment.

`python3 research/goe_http/loopback_fixture.py /path/to/standalone-native-executable`
