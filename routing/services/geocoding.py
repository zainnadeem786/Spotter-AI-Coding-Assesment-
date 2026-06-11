import re
from dataclasses import dataclass
from functools import lru_cache

import geonamescache
import requests
from django.conf import settings

from routing.models import GeocodeCache
from routing.services.exceptions import (
    ExternalProviderError,
    LocationNotFoundError,
    ProviderConfigurationError,
)


def normalize_location_query(value):
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


@dataclass(frozen=True)
class GeocodedLocation:
    latitude: float
    longitude: float
    display_name: str
    provider: str


class LocalCityGeocoder:
    provider_name = "geonamescache"

    @staticmethod
    @lru_cache(maxsize=1)
    def _city_lookup():
        lookup = {}
        cities = geonamescache.GeonamesCache().get_cities().values()
        for city in cities:
            if city.get("countrycode") != "US":
                continue
            state = city.get("admin1code", "").upper()
            names = [city.get("name", ""), *city.get("alternatenames", [])]
            for name in names:
                key = (normalize_location_query(name), state)
                current = lookup.get(key)
                if current is None or city.get("population", 0) > current.get("population", 0):
                    lookup[key] = city
        return lookup

    def geocode(self, city, state):
        state = state.strip().upper()
        result = self._city_lookup().get((normalize_location_query(city), state))
        if result is None:
            return None
        return GeocodedLocation(
            latitude=float(result["latitude"]),
            longitude=float(result["longitude"]),
            display_name=f"{result['name']}, {state}",
            provider=self.provider_name,
        )


class OpenRouteServiceGeocoder:
    provider_name = "openrouteservice"

    def __init__(self, *, api_key=None, base_url=None, timeout=None, session=None):
        self.api_key = api_key if api_key is not None else settings.ORS_API_KEY
        self.base_url = (base_url or settings.ORS_API_BASE_URL).rstrip("/")
        self.timeout = timeout or settings.ORS_TIMEOUT_SECONDS
        self.session = session or requests.Session()

    def geocode(self, query):
        normalized_query = normalize_location_query(query)
        cached = GeocodeCache.objects.filter(normalized_query=normalized_query).first()
        if cached:
            return GeocodedLocation(
                latitude=float(cached.latitude),
                longitude=float(cached.longitude),
                display_name=cached.display_name or cached.query,
                provider=cached.provider,
            )

        if not self.api_key:
            raise ProviderConfigurationError(
                "ORS_API_KEY is not configured. Add it to .env before requesting routes."
            )

        try:
            response = self.session.get(
                f"{self.base_url}/geocode/search",
                params={
                    "api_key": self.api_key,
                    "text": query,
                    "boundary.country": "US",
                    "size": 1,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise ExternalProviderError(
                f"OpenRouteService geocoding failed: {exc}"
            ) from exc

        features = payload.get("features") or []
        if not features:
            raise LocationNotFoundError(f"Could not find a USA location matching '{query}'.")

        feature = features[0]
        coordinates = feature.get("geometry", {}).get("coordinates") or []
        if len(coordinates) < 2:
            raise ExternalProviderError("OpenRouteService returned invalid geocoding data.")

        properties = feature.get("properties", {})
        result = GeocodedLocation(
            latitude=float(coordinates[1]),
            longitude=float(coordinates[0]),
            display_name=properties.get("label", query),
            provider=self.provider_name,
        )
        GeocodeCache.objects.update_or_create(
            normalized_query=normalized_query,
            defaults={
                "query": query,
                "latitude": result.latitude,
                "longitude": result.longitude,
                "provider": self.provider_name,
                "display_name": result.display_name,
            },
        )
        return result
