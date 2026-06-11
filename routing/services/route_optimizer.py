import hashlib

from django.conf import settings
from django.core.cache import cache
from django.db.models import Avg

from routing.models import FuelStation
from routing.services.exceptions import FuelDataUnavailableError
from routing.services.optimization import optimize_fuel_stops
from routing.services.routing_provider import OpenRouteServiceProvider


class RouteOptimizationService:
    def __init__(self, *, route_provider=None, use_cache=True):
        self.route_provider = route_provider or OpenRouteServiceProvider()
        self.use_cache = use_cache

    @staticmethod
    def _cache_key(start, finish):
        value = f"{start.casefold().strip()}|{finish.casefold().strip()}"
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
        return f"route-optimization:{digest}"

    def optimize(self, start, finish):
        cache_key = self._cache_key(start, finish)
        if self.use_cache:
            cached_response = cache.get(cache_key)
            if cached_response:
                return cached_response

        station_summary = FuelStation.objects.aggregate(
            average_price=Avg("retail_price")
        )
        average_price = station_summary["average_price"]
        if average_price is None:
            raise FuelDataUnavailableError(
                "No fuel stations are loaded. Run the import_fuel_stations command."
            )

        route = self.route_provider.get_route(start, finish)
        longitudes = [float(point[0]) for point in route.geometry]
        latitudes = [float(point[1]) for point in route.geometry]
        latitude_padding = 1.5
        longitude_padding = 2.0
        stations = list(
            FuelStation.objects.filter(
                latitude__isnull=False,
                longitude__isnull=False,
                latitude__gte=min(latitudes) - latitude_padding,
                latitude__lte=max(latitudes) + latitude_padding,
                longitude__gte=min(longitudes) - longitude_padding,
                longitude__lte=max(longitudes) + longitude_padding,
            ).only(
                "station_key",
                "opis_id",
                "name",
                "address",
                "city",
                "state",
                "retail_price",
                "latitude",
                "longitude",
            )
        )

        optimization = optimize_fuel_stops(
            total_distance_miles=route.distance_miles,
            geometry=route.geometry,
            stations=stations,
            average_price=float(average_price),
            vehicle_range_miles=settings.VEHICLE_RANGE_MILES,
            fuel_efficiency_mpg=settings.FUEL_EFFICIENCY_MPG,
            corridor_miles=settings.ROUTE_CORRIDOR_MILES,
        )
        response = {
            "start": start,
            "finish": finish,
            "total_distance_miles": round(route.distance_miles, 2),
            "estimated_duration_minutes": round(route.duration_seconds / 60, 1),
            "vehicle_range_miles": settings.VEHICLE_RANGE_MILES,
            "fuel_efficiency_mpg": settings.FUEL_EFFICIENCY_MPG,
            "total_fuel_required_gallons": optimization.total_fuel_required_gallons,
            "total_fuel_cost": optimization.total_fuel_cost,
            "route": {
                "geometry": route.geometry,
                "map_url": route.map_url,
                "provider": route.provider,
            },
            "fuel_stops": optimization.fuel_stops,
            "metadata": {
                "route_api_calls": 1,
                "geocoded_station_candidates": optimization.projected_station_count,
                "station_coordinate_method": "cached city centroid",
            },
            "assumptions": optimization.assumptions,
        }
        if self.use_cache:
            cache.set(cache_key, response)
        return response
