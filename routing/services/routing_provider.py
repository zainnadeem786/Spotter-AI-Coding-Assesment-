import time
from dataclasses import dataclass
from urllib.parse import urlencode

import requests
from django.conf import settings

from routing.services.exceptions import ExternalProviderError, ProviderConfigurationError
from routing.services.geocoding import OpenRouteServiceGeocoder

METERS_PER_MILE = 1609.344
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


@dataclass(frozen=True)
class RouteResult:
    distance_miles: float
    duration_seconds: float
    geometry: list
    map_url: str
    provider: str
    start_coordinates: tuple
    finish_coordinates: tuple


class OpenRouteServiceProvider:
    provider_name = "openrouteservice"

    def __init__(
        self,
        *,
        api_key=None,
        base_url=None,
        timeout=None,
        max_retries=None,
        retry_backoff=None,
        session=None,
        geocoder=None,
        sleep=None,
    ):
        self.api_key = api_key if api_key is not None else settings.ORS_API_KEY
        self.base_url = (base_url or settings.ORS_API_BASE_URL).rstrip("/")
        self.timeout = (
            timeout if timeout is not None else settings.ORS_TIMEOUT_SECONDS
        )
        self.max_retries = (
            max_retries
            if max_retries is not None
            else settings.ORS_MAX_RETRIES
        )
        self.retry_backoff = (
            retry_backoff
            if retry_backoff is not None
            else settings.ORS_RETRY_BACKOFF_SECONDS
        )
        self.session = session or requests.Session()
        self.sleep = sleep or time.sleep
        self.geocoder = geocoder or OpenRouteServiceGeocoder(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=self.timeout,
            session=self.session,
        )

    def _sleep_before_retry(self, attempt):
        self.sleep(self.retry_backoff * (2**attempt))

    def _request_directions(self, coordinates):
        url = f"{self.base_url}/v2/directions/driving-car/geojson"
        headers = {
            "Authorization": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "coordinates": coordinates,
            "instructions": False,
            "elevation": False,
            "geometry": True,
            "geometry_simplify": True,
        }
        total_attempts = self.max_retries + 1

        for attempt in range(total_attempts):
            try:
                response = self.session.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.Timeout as exc:
                if attempt < self.max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise ExternalProviderError(
                    "OpenRouteService directions timed out after "
                    f"{total_attempts} attempts with a {self.timeout}-second timeout. "
                    "Please try the request again shortly."
                ) from exc
            except requests.ConnectionError as exc:
                if attempt < self.max_retries:
                    self._sleep_before_retry(attempt)
                    continue
                raise ExternalProviderError(
                    "OpenRouteService directions could not be reached after "
                    f"{total_attempts} attempts. Please try again shortly."
                ) from exc
            except requests.RequestException as exc:
                raise ExternalProviderError(
                    f"OpenRouteService directions request failed: {exc}"
                ) from exc

            if (
                response.status_code in RETRYABLE_STATUS_CODES
                and attempt < self.max_retries
            ):
                self._sleep_before_retry(attempt)
                continue

            try:
                response.raise_for_status()
                return response.json()
            except requests.RequestException as exc:
                raise ExternalProviderError(
                    f"OpenRouteService directions request failed: {exc}"
                ) from exc
            except ValueError as exc:
                raise ExternalProviderError(
                    "OpenRouteService returned an invalid directions response."
                ) from exc

        raise ExternalProviderError("OpenRouteService directions request failed.")

    def get_route(self, start, finish):
        if not self.api_key:
            raise ProviderConfigurationError(
                "ORS_API_KEY is not configured. Add it to .env before requesting routes."
            )

        start_location = self.geocoder.geocode(start)
        finish_location = self.geocoder.geocode(finish)
        coordinates = [
            [start_location.longitude, start_location.latitude],
            [finish_location.longitude, finish_location.latitude],
        ]

        payload = self._request_directions(coordinates)

        features = payload.get("features") or []
        if not features:
            raise ExternalProviderError("OpenRouteService returned no drivable route.")
        feature = features[0]
        summary = feature.get("properties", {}).get("summary", {})
        geometry = feature.get("geometry", {}).get("coordinates") or []
        if not summary.get("distance") or len(geometry) < 2:
            raise ExternalProviderError("OpenRouteService returned incomplete route data.")

        map_query = urlencode(
            {
                "engine": "fossgis_osrm_car",
                "route": (
                    f"{start_location.latitude:.6f},{start_location.longitude:.6f};"
                    f"{finish_location.latitude:.6f},{finish_location.longitude:.6f}"
                ),
            }
        )
        return RouteResult(
            distance_miles=float(summary["distance"]) / METERS_PER_MILE,
            duration_seconds=float(summary.get("duration", 0)),
            geometry=geometry,
            map_url=f"https://www.openstreetmap.org/directions?{map_query}",
            provider=self.provider_name,
            start_coordinates=(start_location.longitude, start_location.latitude),
            finish_coordinates=(finish_location.longitude, finish_location.latitude),
        )
