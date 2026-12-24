# geocodingapi-python

[![PyPI](https://img.shields.io/pypi/v/geocodingapi.svg)](https://pypi.org/project/geocodingapi/)
[![CI](https://github.com/geocodingapidev/geocodingapi-python/actions/workflows/ci.yml/badge.svg)](https://github.com/geocodingapidev/geocodingapi-python/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Official zero-dependency Python client for **[GeocodingAPI.dev](https://www.geocodingapi.dev)** — global forward geocoding, reverse geocoding, address autocomplete, concurrent CSV/batch geocoding, and OpenStreetMap point-of-interest search across 250+ countries.

- **Zero external runtime dependencies** (uses Python 3.9+ standard library `urllib` + `concurrent.futures` + typed PEP 561 `py.typed` dataclasses)
- **Calibrated precision signals** — every candidate returns `confidence` (`0..1`) and `match_quality` (`"primary"` vs `"coarse_fallback"`)
- **Built-in concurrent batch & CSV helpers** (`geocode_batch`, `geocode_csv_rows`, `geocode_csv_text`) with automatic `429`/`5xx` exponential backoff

## Installation

```bash
pip install geocodingapi
```

Create a free `gapi_` API key (`1,000 calls/day` free, no credit card required) at **[https://www.geocodingapi.dev/dashboard](https://www.geocodingapi.dev/dashboard)**.

## Quickstart

```python
import os
from geocodingapi import GeocodingClient

client = GeocodingClient(os.environ["GEOCODING_API_KEY"])

resp = client.geocode("10 Downing Street, London SW1A 2AA", country="GB")
if resp.top:
    print(resp.top.lat, resp.top.lon, resp.top.match_quality, resp.top.formatted)
```

## Batch CSV Geocoding

```python
with open("customers.csv", encoding="utf-8") as f:
    enriched_csv = client.geocode_csv_text(
        f.read(),
        address_column="address",
        default_country="US",
        concurrency=8,
    )

with open("customers_geocoded.csv", "w", encoding="utf-8") as out:
    out.write(enriched_csv)
```

## Links

- PyPI Package: [https://pypi.org/project/geocodingapi/](https://pypi.org/project/geocodingapi/)
- REST API Reference: [https://www.geocodingapi.dev/docs](https://www.geocodingapi.dev/docs)
- OpenAPI 3.0 Spec: [https://www.geocodingapi.dev/openapi.yaml](https://www.geocodingapi.dev/openapi.yaml)
- MCP Server: [https://github.com/geocodingapidev/geocodingapi-mcp](https://github.com/geocodingapidev/geocodingapi-mcp)

## License

MIT — see [LICENSE](LICENSE).
