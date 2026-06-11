import math

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(first, second):
    lon1, lat1 = map(math.radians, first)
    lon2, lat2 = map(math.radians, second)
    delta_lon = lon2 - lon1
    delta_lat = lat2 - lat1
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1, math.sqrt(value)))


def sampled_route_with_progress(geometry, total_distance_miles, max_points=300):
    if len(geometry) < 2:
        raise ValueError("Route geometry must contain at least two points.")

    cumulative = [0.0]
    for index in range(1, len(geometry)):
        cumulative.append(
            cumulative[-1] + haversine_miles(geometry[index - 1], geometry[index])
        )

    geometry_distance = cumulative[-1]
    scale = total_distance_miles / geometry_distance if geometry_distance else 1.0
    if len(geometry) <= max_points:
        indices = range(len(geometry))
    else:
        indices = sorted(
            {
                round(index * (len(geometry) - 1) / (max_points - 1))
                for index in range(max_points)
            }
        )
    return [
        (tuple(map(float, geometry[index])), cumulative[index] * scale)
        for index in indices
    ]


def _relative_xy_miles(point, origin):
    lon, lat = point
    origin_lon, origin_lat = origin
    mean_latitude = math.radians((lat + origin_lat) / 2)
    return (
        (lon - origin_lon) * 69.172 * math.cos(mean_latitude),
        (lat - origin_lat) * 69.0,
    )


def project_point_onto_route(point, sampled_route):
    best_distance = math.inf
    best_progress = 0.0

    for index in range(1, len(sampled_route)):
        first, first_progress = sampled_route[index - 1]
        second, second_progress = sampled_route[index]
        first_x, first_y = _relative_xy_miles(first, point)
        second_x, second_y = _relative_xy_miles(second, point)
        segment_x = second_x - first_x
        segment_y = second_y - first_y
        segment_squared = segment_x**2 + segment_y**2
        if segment_squared == 0:
            fraction = 0.0
        else:
            fraction = max(
                0.0,
                min(
                    1.0,
                    -(first_x * segment_x + first_y * segment_y) / segment_squared,
                ),
            )
        projected_x = first_x + fraction * segment_x
        projected_y = first_y + fraction * segment_y
        distance = math.hypot(projected_x, projected_y)
        if distance < best_distance:
            best_distance = distance
            best_progress = first_progress + fraction * (
                second_progress - first_progress
            )

    return best_progress, best_distance
