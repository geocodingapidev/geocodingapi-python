from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from geocodingapi import GeocodingAPIError, GeocodingClient


class _MockHandler(BaseHTTPRequestHandler):
    transient_hits = 0

    def log_message(self, fmt: str, *args: object) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/v1/places/categories":
            self._send_json(200, {"count": 1, "source": "osm_tags", "categories": [{"category": "cafe", "osm_tag": "amenity:cafe"}]})
            return

        if self.headers.get("X-Api-Key") != "gapi_valid":
            self._send_json(401, {"ok": False, "error": "invalid_api_key", "message": "Invalid API key format."}, {"X-Request-Id": "err-401"})
            return

        if qs.get("q", [""])[0] == "RETRY_ME" and _MockHandler.transient_hits < 1:
            _MockHandler.transient_hits += 1
            self._send_json(503, {"ok": False, "error": "upstream_unavailable", "message": "Retry"})
            return

        self._send_json(
            200,
            {
                "ok": True,
                "request_id": "req-py-1",
                "count": 1,
                "results": [
                    {
                        "formatted": "10 Downing Street, London, SW1A 2AA, GB",
                        "lat": 51.503396,
                        "lon": -0.12764,
                        "type": "house",
                        "confidence": 0.9912,
                        "match_quality": "primary",
                        "components": {
                            "name": "10 Downing Street",
                            "house_number": "10",
                            "street": "Downing Street",
                            "city": "London",
                            "state": None,
                            "postcode": "SW1A 2AA",
                            "country": "United Kingdom",
                            "country_code": "GB",
                        },
                    }
                ],
            },
            {
                "X-RateLimit-Limit": "1000",
                "X-RateLimit-Remaining": "999",
                "X-Cache": "HIT",
                "X-Request-Id": "req-py-1",
            },
        )

    def _send_json(self, code: int, payload: dict, extra_headers: dict | None = None) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)


class GeocodingClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _MockHandler.transient_hits = 0
        cls.httpd = HTTPServer(("127.0.0.1", 0), _MockHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_geocode_reverse_autocomplete_batch_and_csv(self) -> None:
        client = GeocodingClient("gapi_valid", base_url=self.base_url, max_retries=2)

        res = client.geocode("10 Downing Street", country="gb")
        self.assertIsNotNone(res.top)
        assert res.top is not None
        self.assertEqual(res.top.match_quality, "primary")
        self.assertEqual(res.top.components.postcode, "SW1A 2AA")
        self.assertEqual(res.meta.limit, 1000)
        self.assertEqual(res.meta.remaining, 999)

        rev = client.reverse(51.503396, -0.12764)
        self.assertEqual(rev.count, 1)

        ac = client.autocomplete("10 Downing", country="GB")
        self.assertEqual(len(ac.results), 1)

        cats = client.list_place_categories()
        self.assertEqual(cats["categories"][0]["category"], "cafe")

        batch = client.geocode_batch(["10 Downing Street", "RETRY_ME"], country="GB", concurrency=2)
        self.assertEqual(len(batch), 2)
        self.assertIsNone(batch[1].error)
        assert batch[1].top is not None
        self.assertEqual(batch[1].top.components.country_code, "GB")

        csv_out = client.geocode_csv_text("id,address\n1,10 Downing Street\n", default_country="GB")
        self.assertIn("match_quality", csv_out)
        self.assertIn("51.503396", csv_out)

    def test_unauthorized_raises_structured_error(self) -> None:
        bad = GeocodingClient("wrong_key", base_url=self.base_url, max_retries=0)
        with self.assertRaises(GeocodingAPIError) as ctx:
            bad.geocode("Berlin")
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.code, "invalid_api_key")


if __name__ == "__main__":
    unittest.main()
