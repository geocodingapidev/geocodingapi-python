"""Official zero-dependency Python client for GeocodingAPI.dev (v1 REST API)."""

from __future__ import annotations

import concurrent.futures
import csv
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Optional, Sequence, Union

__version__ = "0.1.0"
DEFAULT_BASE_URL = "https://api.geocodingapi.dev"
MatchQuality = Literal["primary", "coarse_fallback"]


class GeocodingAPIError(Exception):
    """Raised when GeocodingAPI.dev returns a non-2xx HTTP status."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(f"GeocodingAPI HTTP {status_code} ({code}): {message}")
        self.status_code = status_code
        self.code = code
        self.message = message
        self.request_id = request_id


@dataclass(frozen=True)
class AddressComponents:
    name: str
    house_number: Optional[str]
    street: Optional[str]
    city: Optional[str]
    state: Optional[str]
    postcode: Optional[str]
    country: Optional[str]
    country_code: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AddressComponents":
        return cls(
            name=str(raw.get("name") or ""),
            house_number=raw.get("house_number"),
            street=raw.get("street"),
            city=raw.get("city"),
            state=raw.get("state"),
            postcode=raw.get("postcode"),
            country=raw.get("country"),
            country_code=str(raw.get("country_code") or ""),
        )


@dataclass(frozen=True)
class GeocodeResult:
    formatted: str
    lat: float
    lon: float
    type: str
    confidence: Optional[float]
    match_quality: str
    components: AddressComponents

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "GeocodeResult":
        conf = raw.get("confidence")
        return cls(
            formatted=str(raw.get("formatted") or ""),
            lat=float(raw["lat"]),
            lon=float(raw["lon"]),
            type=str(raw.get("type") or ""),
            confidence=float(conf) if conf is not None else None,
            match_quality=str(raw.get("match_quality") or "primary"),
            components=AddressComponents.from_dict(raw.get("components") or {}),
        )


@dataclass(frozen=True)
class RateLimitMeta:
    limit: Optional[int]
    remaining: Optional[int]
    cache: Optional[str]
    request_id: Optional[str]


@dataclass(frozen=True)
class GeocodeResponse:
    ok: bool
    request_id: str
    count: int
    results: list[GeocodeResult]
    meta: RateLimitMeta

    @property
    def top(self) -> Optional[GeocodeResult]:
        return self.results[0] if self.results else None


@dataclass(frozen=True)
class BatchItemResult:
    query: str
    top: Optional[GeocodeResult]
    response: Optional[GeocodeResponse]
    error: Optional[Exception]


class GeocodingClient:
    """Thread-safe zero-dependency client for GeocodingAPI.dev.

    Create a free ``gapi_`` key (1,000 calls/day free, no credit card) at
    https://www.geocodingapi.dev/dashboard.
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
        max_retries: int = 2,
        user_agent: str = f"geocodingapi-python/{__version__}",
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = float(timeout)
        self.max_retries = max(0, min(int(max_retries), 5))
        self.user_agent = user_agent

    def geocode(
        self,
        q: str,
        *,
        country: Optional[str] = None,
        limit: int = 1,
        lang: Optional[str] = None,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        bbox: Optional[str] = None,
    ) -> GeocodeResponse:
        """Forward geocode a street address, postcode, city, or landmark."""
        query = (q or "").strip()
        if not query:
            raise ValueError("q must be a non-empty string")
        data, meta = self._get_json(
            "/v1/geocode",
            {
                "q": query,
                "country": country.strip().upper() if country else None,
                "limit": limit,
                "lang": lang,
                "lat": lat,
                "lon": lon,
                "bbox": bbox,
            },
        )
        return self._parse_geocode_response(data, meta)

    def autocomplete(
        self,
        q: str,
        *,
        country: Optional[str] = None,
        limit: int = 5,
        lang: Optional[str] = None,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        radius: Optional[int] = None,
        bbox: Optional[str] = None,
    ) -> GeocodeResponse:
        """Return low-latency address and place typeahead suggestions."""
        query = (q or "").strip()
        if not query:
            raise ValueError("q must be a non-empty string")
        data, meta = self._get_json(
            "/v1/autocomplete",
            {
                "q": query,
                "country": country.strip().upper() if country else None,
                "limit": limit,
                "lang": lang,
                "lat": lat,
                "lon": lon,
                "radius": radius,
                "bbox": bbox,
            },
        )
        return self._parse_geocode_response(data, meta)

    def reverse(
        self,
        lat: float,
        lon: float,
        *,
        limit: int = 1,
        lang: Optional[str] = None,
    ) -> GeocodeResponse:
        """Reverse geocode WGS84 decimal latitude and longitude."""
        data, meta = self._get_json(
            "/v1/reverse",
            {"lat": float(lat), "lon": float(lon), "limit": limit, "lang": lang},
        )
        return self._parse_geocode_response(data, meta)

    def search_places(
        self,
        q: str,
        *,
        category: Optional[str] = None,
        country: Optional[str] = None,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Search OpenStreetMap points of interest by keyword or category."""
        query = (q or "").strip()
        if not query:
            raise ValueError("q must be a non-empty string")
        data, _ = self._get_json(
            "/v1/places/search",
            {
                "q": query,
                "category": category,
                "country": country.strip().upper() if country else None,
                "lat": lat,
                "lon": lon,
                "limit": limit,
            },
        )
        return data

    def nearby_places(
        self,
        lat: float,
        lon: float,
        *,
        radius: int = 1000,
        category: Optional[str] = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Find nearby points of interest within ``radius`` meters."""
        data, _ = self._get_json(
            "/v1/places/nearby",
            {
                "lat": float(lat),
                "lon": float(lon),
                "radius": int(radius),
                "category": category,
                "limit": limit,
            },
        )
        return data

    def list_place_categories(self) -> dict[str, Any]:
        """Return all supported OpenStreetMap POI category slugs."""
        data, _ = self._get_json("/v1/places/categories", {})
        return data

    def geocode_batch(
        self,
        queries: Sequence[str],
        *,
        country: Optional[str] = None,
        concurrency: int = 6,
    ) -> list[BatchItemResult]:
        """Concurrently geocode a sequence of addresses, preserving input order."""
        workers = max(1, min(int(concurrency), 32))

        def _one(q_str: str) -> BatchItemResult:
            try:
                resp = self.geocode(q_str, country=country, limit=1)
                return BatchItemResult(query=q_str, top=resp.top, response=resp, error=None)
            except Exception as exc:  # noqa: BLE001
                return BatchItemResult(query=q_str, top=None, response=None, error=exc)

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(_one, queries))

    def geocode_csv_rows(
        self,
        rows: Iterable[dict[str, Any]],
        *,
        address_column: str = "address",
        country_column: Optional[str] = None,
        default_country: Optional[str] = None,
        concurrency: int = 6,
    ) -> list[dict[str, Any]]:
        """Enrich dictionaries (e.g. from ``csv.DictReader``) with geocoded columns."""
        materialized = [dict(r) for r in rows]
        workers = max(1, min(int(concurrency), 32))

        def _enrich(row: dict[str, Any]) -> dict[str, Any]:
            addr = str(row.get(address_column) or "").strip()
            cc = str(row.get(country_column) or "").strip() if country_column else ""
            eff_cc = cc or default_country
            out = dict(row)
            if not addr:
                out.update(
                    {
                        "lat": None,
                        "lon": None,
                        "formatted": None,
                        "confidence": None,
                        "match_quality": None,
                        "country_code": None,
                        "geocode_error": "empty_address",
                    }
                )
                return out
            try:
                resp = self.geocode(addr, country=eff_cc, limit=1)
                top = resp.top
                out.update(
                    {
                        "lat": top.lat if top else None,
                        "lon": top.lon if top else None,
                        "formatted": top.formatted if top else None,
                        "confidence": top.confidence if top else None,
                        "match_quality": top.match_quality if top else None,
                        "country_code": top.components.country_code if top else None,
                        "geocode_error": None,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                out.update(
                    {
                        "lat": None,
                        "lon": None,
                        "formatted": None,
                        "confidence": None,
                        "match_quality": None,
                        "country_code": None,
                        "geocode_error": str(exc),
                    }
                )
            return out

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(_enrich, materialized))

    def geocode_csv_text(
        self,
        csv_text: str,
        *,
        address_column: str = "address",
        country_column: Optional[str] = None,
        default_country: Optional[str] = None,
        concurrency: int = 6,
    ) -> str:
        """Geocode CSV text and return enriched CSV text with ``lat``, ``lon``, ``confidence``, and ``match_quality``."""
        reader = csv.DictReader(io.StringIO(csv_text))
        base_fields = list(reader.fieldnames or [])
        enriched = self.geocode_csv_rows(
            reader,
            address_column=address_column,
            country_column=country_column,
            default_country=default_country,
            concurrency=concurrency,
        )
        extra = [c for c in ("lat", "lon", "formatted", "confidence", "match_quality", "country_code", "geocode_error") if c not in base_fields]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=base_fields + extra)
        writer.writeheader()
        writer.writerows(enriched)
        return buf.getvalue()

    @staticmethod
    def _parse_geocode_response(data: dict[str, Any], meta: RateLimitMeta) -> GeocodeResponse:
        raw_results = data.get("results") or []
        results = [GeocodeResult.from_dict(r) for r in raw_results]
        return GeocodeResponse(
            ok=bool(data.get("ok", True)),
            request_id=str(data.get("request_id") or meta.request_id or ""),
            count=int(data.get("count", len(results))),
            results=results,
            meta=meta,
        )

    def _get_json(self, path: str, params: dict[str, Union[str, int, float, None]]) -> tuple[dict[str, Any], RateLimitMeta]:
        clean_q = {k: str(v) for k, v in params.items() if v is not None and v != ""}
        url = f"{self.base_url}{path}"
        if clean_q:
            url = f"{url}?{urllib.parse.urlencode(clean_q)}"

        headers = {
            "Accept": "application/json",
            "User-Agent": self.user_agent,
        }
        if self.api_key:
            headers["X-Api-Key"] = self.api_key

        attempt = 0
        while True:
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8")
                    meta = self._extract_meta(resp.headers)
                    return json.loads(raw), meta
            except urllib.error.HTTPError as err:
                body = err.read().decode("utf-8", errors="replace")
                meta = self._extract_meta(err.headers)
                if (err.code == 429 or err.code >= 500) and attempt < self.max_retries:
                    attempt += 1
                    time.sleep(min(2.0, 0.15 * (2 ** (attempt - 1))))
                    continue
                code = f"http_{err.code}"
                msg = body or err.reason
                try:
                    parsed = json.loads(body)
                    if isinstance(parsed, dict):
                        code = str(parsed.get("error") or code)
                        msg = str(parsed.get("message") or msg)
                except ValueError:
                    pass
                raise GeocodingAPIError(err.code, code, msg, meta.request_id) from None

    @staticmethod
    def _extract_meta(headers: Any) -> RateLimitMeta:
        def _int_hdr(name: str) -> Optional[int]:
            val = headers.get(name) if headers is not None else None
            try:
                return int(val) if val is not None and val != "" else None
            except ValueError:
                return None

        return RateLimitMeta(
            limit=_int_hdr("X-RateLimit-Limit"),
            remaining=_int_hdr("X-RateLimit-Remaining"),
            cache=headers.get("X-Cache") if headers is not None else None,
            request_id=headers.get("X-Request-Id") if headers is not None else None,
        )


__all__ = [
    "AddressComponents",
    "BatchItemResult",
    "DEFAULT_BASE_URL",
    "GeocodeResponse",
    "GeocodeResult",
    "GeocodingAPIError",
    "GeocodingClient",
    "MatchQuality",
    "RateLimitMeta",
    "__version__",
]
