from django.contrib import admin

from routing.models import FuelStation, GeocodeCache


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "state", "retail_price", "coordinate_source")
    list_filter = ("state", "coordinate_source")
    search_fields = ("name", "city", "address", "opis_id")


@admin.register(GeocodeCache)
class GeocodeCacheAdmin(admin.ModelAdmin):
    list_display = ("query", "provider", "latitude", "longitude", "updated_at")
    search_fields = ("query", "normalized_query")
