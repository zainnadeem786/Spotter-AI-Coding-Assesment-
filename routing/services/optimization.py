import math
from dataclasses import dataclass

from routing.services.route_geometry import (
    project_point_onto_route,
    sampled_route_with_progress,
)


@dataclass(frozen=True)
class ProjectedStation:
    station: object
    route_progress_miles: float
    detour_miles: float


@dataclass(frozen=True)
class OptimizationResult:
    fuel_stops: list
    total_fuel_cost: float
    total_fuel_required_gallons: float
    projected_station_count: int
    assumptions: list


def calculate_fuel_cost(distance_miles, mpg, price_per_gallon):
    if distance_miles < 0 or mpg <= 0 or price_per_gallon < 0:
        raise ValueError("Distance and price must be non-negative, and MPG must be positive.")
    gallons = distance_miles / mpg
    return gallons, gallons * price_per_gallon


def project_stations(geometry, total_distance_miles, stations, max_detour_miles=100):
    sampled_route = sampled_route_with_progress(geometry, total_distance_miles)
    projected = []
    for station in stations:
        point = (float(station.longitude), float(station.latitude))
        progress, detour = project_point_onto_route(point, sampled_route)
        if detour <= max_detour_miles:
            projected.append(
                ProjectedStation(
                    station=station,
                    route_progress_miles=max(
                        0.0, min(total_distance_miles, progress)
                    ),
                    detour_miles=detour,
                )
            )
    return projected


def _candidate_score(candidate, target_miles, segment_gallons, mpg):
    price = float(candidate.station.retail_price)
    detour_fuel_cost = (candidate.detour_miles * 2 / mpg) * price
    target_penalty = abs(candidate.route_progress_miles - target_miles) * 0.002
    return segment_gallons * price + detour_fuel_cost + target_penalty


def _select_candidate(
    candidates,
    *,
    target_miles,
    segment_gallons,
    mpg,
    first_segment,
    corridor_miles,
    used_station_keys,
    current_progress_miles=0,
    vehicle_range_miles=500,
    total_distance_miles=0,
):
    if first_segment:
        normal_start, normal_end = 0, target_miles + 75
        expanded_start, expanded_end = 0, target_miles + 150
        fallback_start = 0
        fallback_end = min(total_distance_miles, vehicle_range_miles)
    else:
        normal_start, normal_end = target_miles - 75, target_miles
        expanded_start, expanded_end = target_miles - 150, target_miles
        fallback_start = current_progress_miles
        fallback_end = target_miles

    available = [
        candidate
        for candidate in candidates
        if candidate.station.station_key not in used_station_keys
        and candidate.route_progress_miles > current_progress_miles
    ]
    if first_segment:
        available = [
            candidate
            for candidate in candidates
            if candidate.station.station_key not in used_station_keys
        ]
    search_groups = [
        [
            candidate
            for candidate in available
            if normal_start <= candidate.route_progress_miles <= normal_end
            and candidate.detour_miles <= corridor_miles
        ],
        [
            candidate
            for candidate in available
            if expanded_start <= candidate.route_progress_miles <= expanded_end
            and candidate.detour_miles <= corridor_miles * 2
        ],
    ]
    for group in search_groups:
        if group:
            return min(
                group,
                key=lambda candidate: _candidate_score(
                    candidate, target_miles, segment_gallons, mpg
                ),
            )

    fallback_candidates = [
        candidate
        for candidate in available
        if fallback_start <= candidate.route_progress_miles <= fallback_end
    ]
    if fallback_candidates:
        return min(
            fallback_candidates,
            key=lambda candidate: (
                abs(candidate.route_progress_miles - target_miles)
                + candidate.detour_miles * 2
            ),
        )
    return None


def optimize_fuel_stops(
    *,
    total_distance_miles,
    geometry,
    stations,
    average_price,
    vehicle_range_miles=500,
    fuel_efficiency_mpg=10,
    corridor_miles=25,
):
    if total_distance_miles <= 0:
        raise ValueError("Route distance must be positive.")
    if vehicle_range_miles <= 0 or fuel_efficiency_mpg <= 0:
        raise ValueError("Vehicle range and fuel efficiency must be positive.")

    projected = project_stations(geometry, total_distance_miles, stations)
    used_station_keys = set()
    selected_stations = []
    fallback_segments = 0

    first_segment_gallons = min(
        total_distance_miles, vehicle_range_miles
    ) / fuel_efficiency_mpg
    selected = _select_candidate(
        projected,
        target_miles=0,
        segment_gallons=first_segment_gallons,
        mpg=fuel_efficiency_mpg,
        first_segment=True,
        corridor_miles=corridor_miles,
        used_station_keys=used_station_keys,
        vehicle_range_miles=vehicle_range_miles,
        total_distance_miles=total_distance_miles,
    )
    if selected:
        selected_stations.append(selected)
        used_station_keys.add(selected.station.station_key)
        current_progress = selected.route_progress_miles
        while total_distance_miles - current_progress > vehicle_range_miles:
            if len(selected_stations) == 1:
                target_miles = vehicle_range_miles
            else:
                target_miles = current_progress + vehicle_range_miles
            next_station = _select_candidate(
                projected,
                target_miles=target_miles,
                segment_gallons=vehicle_range_miles / fuel_efficiency_mpg,
                mpg=fuel_efficiency_mpg,
                first_segment=False,
                corridor_miles=corridor_miles,
                used_station_keys=used_station_keys,
                current_progress_miles=current_progress,
                vehicle_range_miles=vehicle_range_miles,
                total_distance_miles=total_distance_miles,
            )
            if next_station is None:
                fallback_segments += math.ceil(
                    (total_distance_miles - current_progress) / vehicle_range_miles
                )
                break
            selected_stations.append(next_station)
            used_station_keys.add(next_station.station.station_key)
            current_progress = next_station.route_progress_miles
    else:
        fallback_segments = math.ceil(total_distance_miles / vehicle_range_miles)

    fuel_stops = []
    total_cost = 0.0
    priced_distance = 0.0
    for index, selected in enumerate(selected_stations):
        allocation_start = 0.0 if index == 0 else selected.route_progress_miles
        if index + 1 < len(selected_stations):
            allocation_end = selected_stations[index + 1].route_progress_miles
        elif fallback_segments:
            allocation_end = min(
                total_distance_miles,
                selected.route_progress_miles + vehicle_range_miles,
            )
        else:
            allocation_end = total_distance_miles
        segment_distance = max(0.0, allocation_end - allocation_start)
        segment_gallons = segment_distance / fuel_efficiency_mpg
        price = float(selected.station.retail_price)
        segment_cost = segment_gallons * price
        total_cost += segment_cost
        priced_distance = max(priced_distance, allocation_end)
        fuel_stops.append(
            {
                "station_id": str(selected.station.opis_id),
                "name": selected.station.name,
                "address": selected.station.address,
                "city": selected.station.city,
                "state": selected.station.state,
                "price_per_gallon": round(price, 4),
                "distance_from_start_miles": round(
                    selected.route_progress_miles, 2
                ),
                "distance_from_route_miles": round(selected.detour_miles, 2),
                "gallons": round(segment_gallons, 2),
                "cost": round(segment_cost, 2),
            }
        )

    if priced_distance < total_distance_miles:
        unpriced_distance = total_distance_miles - priced_distance
        total_cost += (
            unpriced_distance / fuel_efficiency_mpg
        ) * float(average_price)

    assumptions = [
        (
            "Fuel is estimated in driving segments no longer than "
            f"{vehicle_range_miles:g} miles at {fuel_efficiency_mpg:g} MPG."
        ),
        (
            "The first recommendation prices the initial tank near the route origin; "
            "later recommendations are selected shortly before each range limit."
        ),
        (
            "Station coordinates may be city centroids rather than exact pump locations; "
            "reported off-route distance is therefore approximate."
        ),
        "Fuel detours are considered during station ranking but are not added to route distance.",
    ]
    if fallback_segments:
        assumptions.append(
            f"{fallback_segments} segment(s) used the database-wide average fuel price "
            "because no geocoded station candidate was available."
        )

    return OptimizationResult(
        fuel_stops=fuel_stops,
        total_fuel_cost=round(total_cost, 2),
        total_fuel_required_gallons=round(
            total_distance_miles / fuel_efficiency_mpg, 2
        ),
        projected_station_count=len(projected),
        assumptions=assumptions,
    )
