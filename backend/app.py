import math
import os
import re
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request
from flask_cors import CORS


load_dotenv()

app = Flask(__name__)

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]
CORS(app, resources={r"/api/*": {"origins": CORS_ORIGINS}})

GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
PLACES_REGION_CODE = os.getenv("GOOGLE_MAPS_REGION_CODE", "IN").strip().upper()
AIR_QUALITY_SAMPLE_POINTS = max(
    2, min(10, int(os.getenv("AIR_QUALITY_SAMPLE_POINTS", "5")))
)

PLACES_AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
PLACES_DETAILS_URL = "https://places.googleapis.com/v1/places"
PLACES_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
ROUTES_COMPUTE_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
AIR_QUALITY_LOOKUP_URL = (
    "https://airquality.googleapis.com/v1/currentConditions:lookup"
)
AIR_QUALITY_TILE_URL = (
    "https://airquality.googleapis.com/v1/mapTypes/{map_type}/heatmapTiles/{z}/{x}/{y}"
)

ALLOWED_HEATMAP_TYPES = {
    "UAQI_RED_GREEN",
    "UAQI_INDIGO_PERSIAN",
    "PM25_INDIGO_PERSIAN",
    "US_AQI",
}

PLACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,300}$")
SESSION_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

WEIGHT_AIR_QUALITY = 0.50
WEIGHT_TRAVEL_TIME = 0.30
WEIGHT_DISTANCE = 0.20


def google_headers(field_mask=None):
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": GOOGLE_MAPS_API_KEY,
    }
    if field_mask:
        headers["X-Goog-FieldMask"] = field_mask
    return headers


def validate_coordinates(value):
    # All API coordinates use GeoJSON order: [longitude, latitude].
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("Coordinates must be [longitude, latitude].")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in value):
        raise ValueError("Coordinates must be numbers.")
    lng, lat = float(value[0]), float(value[1])
    if not (
        math.isfinite(lng)
        and math.isfinite(lat)
        and -180 <= lng <= 180
        and -90 <= lat <= 90
    ):
        raise ValueError("Invalid longitude or latitude.")
    return [lng, lat]


def haversine_meters(coord_a, coord_b):
    lng1, lat1 = map(math.radians, coord_a)
    lng2, lat2 = map(math.radians, coord_b)
    dlng = lng2 - lng1
    dlat = lat2 - lat1
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    )
    return 6371000.0 * 2 * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def decode_polyline(encoded):
    """Decode a Google encoded polyline string into GeoJSON [lng, lat] coordinates."""
    if not encoded or not isinstance(encoded, str):
        return []

    coordinates = []
    index = 0
    length = len(encoded)
    lat = 0
    lng = 0

    while index < length:
        for is_lng in (False, True):
            shift = 0
            result = 0
            while True:
                if index >= length:
                    raise ValueError("Malformed encoded polyline.")
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        coordinates.append([round(lng / 1e5, 6), round(lat / 1e5, 6)])

    return coordinates


def parse_duration_seconds(duration_value):
    """Parse Google Routes API protobuf duration strings like '1522s' or '12.5s'."""
    if isinstance(duration_value, (int, float)) and not isinstance(duration_value, bool):
        return float(duration_value)
    if not isinstance(duration_value, str):
        return None
    stripped = duration_value.strip()
    if stripped.endswith("s"):
        stripped = stripped[:-1]
    try:
        seconds = float(stripped)
        return seconds if math.isfinite(seconds) and seconds >= 0 else None
    except ValueError:
        return None


def sample_route_points(geometry, number_of_points=AIR_QUALITY_SAMPLE_POINTS):
    coordinates = geometry.get("coordinates", []) if isinstance(geometry, dict) else []
    if not coordinates:
        return []
    if number_of_points <= 1 or len(coordinates) <= number_of_points:
        return coordinates

    selected = []
    for i in range(number_of_points):
        idx = round(i * (len(coordinates) - 1) / (number_of_points - 1))
        selected.append(coordinates[idx])
    return selected


def get_google_upstream_error_message(response):
    try:
        payload = response.json()
        err = payload.get("error", {})
        if isinstance(err, dict):
            msg = err.get("message")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()[:240]
    except ValueError:
        pass
    return f"Upstream Google Maps API returned HTTP {response.status_code}."


def search_places_autocomplete(query, session_token=None):
    body = {
        "input": query,
        "languageCode": "en",
    }
    if PLACES_REGION_CODE:
        body["includedRegionCodes"] = [PLACES_REGION_CODE]
    if session_token and SESSION_TOKEN_PATTERN.match(session_token):
        body["sessionToken"] = session_token

    response = requests.post(
        PLACES_AUTOCOMPLETE_URL,
        headers=google_headers(
            "suggestions.placePrediction.placeId,"
            "suggestions.placePrediction.text,"
            "suggestions.placePrediction.structuredFormat"
        ),
        json=body,
        timeout=10,
    )
    if not response.ok:
        raise RuntimeError(get_google_upstream_error_message(response))

    results = []
    seen = set()
    for suggestion in response.json().get("suggestions", []):
        prediction = suggestion.get("placePrediction")
        if not isinstance(prediction, dict):
            continue
        place_id = prediction.get("placeId")
        if not isinstance(place_id, str) or not PLACE_ID_PATTERN.match(place_id):
            continue
        if place_id in seen:
            continue
        seen.add(place_id)
        text_obj = prediction.get("text") or {}
        structured = prediction.get("structuredFormat") or {}
        main_text = (structured.get("mainText") or {}).get("text") or ""
        secondary_text = (structured.get("secondaryText") or {}).get("text") or ""
        label = text_obj.get("text") or ", ".join(
            part for part in (main_text, secondary_text) if part
        )
        if not label:
            continue
        results.append(
            {
                "place_id": place_id,
                "label": label,
                "main_text": main_text or label,
                "secondary_text": secondary_text,
                "provider": "Google Places",
            }
        )
    return results


def fetch_place_details(place_id, session_token=None):
    if not isinstance(place_id, str) or not PLACE_ID_PATTERN.match(place_id):
        raise ValueError("Invalid place ID.")

    params = {}
    if session_token and SESSION_TOKEN_PATTERN.match(session_token):
        params["sessionToken"] = session_token

    response = requests.get(
        f"{PLACES_DETAILS_URL}/{place_id}",
        headers=google_headers("id,displayName,formattedAddress,location"),
        params=params,
        timeout=10,
    )
    if not response.ok:
        raise RuntimeError(get_google_upstream_error_message(response))

    data = response.json()
    location = data.get("location") or {}
    coords = validate_coordinates([location.get("longitude"), location.get("latitude")])
    display_name = (data.get("displayName") or {}).get("text")
    formatted = data.get("formattedAddress")
    label = formatted or display_name or f"{coords[1]:.6f}, {coords[0]:.6f}"

    return {
        "place_id": data.get("id") or place_id,
        "label": label,
        "coordinates": coords,
        "provider": "Google Places",
    }


def geocode_text_search(query):
    body = {
        "textQuery": query,
        "languageCode": "en",
        "maxResultCount": 1,
    }
    if PLACES_REGION_CODE:
        body["regionCode"] = PLACES_REGION_CODE

    response = requests.post(
        PLACES_TEXT_SEARCH_URL,
        headers=google_headers("places.id,places.displayName,places.formattedAddress,places.location"),
        json=body,
        timeout=10,
    )
    if not response.ok:
        raise RuntimeError(get_google_upstream_error_message(response))

    places = response.json().get("places", [])
    if not places:
        raise ValueError(f"Could not find location: {query}.")

    location = places[0].get("location") or {}
    return validate_coordinates([location.get("longitude"), location.get("latitude")])


def fetch_google_routes(source_coords, destination_coords):
    body = {
        "origin": {
            "location": {
                "latLng": {
                    "latitude": source_coords[1],
                    "longitude": source_coords[0],
                }
            }
        },
        "destination": {
            "location": {
                "latLng": {
                    "latitude": destination_coords[1],
                    "longitude": destination_coords[0],
                }
            }
        },
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        "computeAlternativeRoutes": True,
        "languageCode": "en-US",
        "units": "METRIC",
    }

    response = requests.post(
        ROUTES_COMPUTE_URL,
        headers=google_headers(
            "routes.duration,"
            "routes.distanceMeters,"
            "routes.polyline.encodedPolyline,"
            "routes.description,"
            "routes.routeLabels"
        ),
        json=body,
        timeout=20,
    )
    if not response.ok:
        raise RuntimeError(get_google_upstream_error_message(response))

    return response.json().get("routes", [])


def fetch_point_air_quality(coord):
    lng, lat = coord
    body = {
        "location": {
            "latitude": lat,
            "longitude": lng,
        },
        "universalAqi": True,
        "extraComputations": [
            "LOCAL_AQI",
            "POLLUTANT_CONCENTRATION",
        ],
        "languageCode": "en",
    }

    response = requests.post(
        AIR_QUALITY_LOOKUP_URL,
        headers=google_headers(),
        json=body,
        timeout=15,
    )
    if not response.ok:
        raise RuntimeError(get_google_upstream_error_message(response))

    data = response.json()
    indexes = {}
    for index_item in data.get("indexes") or []:
        if not isinstance(index_item, dict):
            continue
        code = index_item.get("code")
        aqi = index_item.get("aqi")
        if code and isinstance(aqi, (int, float)) and not isinstance(aqi, bool):
            indexes[code] = {
                "aqi": float(aqi),
                "category": index_item.get("category"),
                "display_name": index_item.get("displayName"),
                "dominant_pollutant": index_item.get("dominantPollutant"),
            }

    pollutants = {}
    for item in data.get("pollutants") or []:
        if not isinstance(item, dict):
            continue
        code = item.get("code")
        conc = (item.get("concentration") or {}).get("value")
        if code and isinstance(conc, (int, float)) and not isinstance(conc, bool):
            pollutants[code] = float(conc)

    return {
        "coordinates": [round(lng, 6), round(lat, 6)],
        "region_code": data.get("regionCode"),
        "date_time": data.get("dateTime"),
        "indexes": indexes,
        "pm25": pollutants.get("pm25"),
        "pm10": pollutants.get("pm10"),
    }


def coord_cache_key(coord):
    # Round to ~110m grid to avoid duplicate API calls for shared endpoints/segments.
    return (round(coord[0], 3), round(coord[1], 3))


def fetch_air_quality_for_routes(route_geometries):
    sampled_per_route = [
        sample_route_points(geometry, number_of_points=AIR_QUALITY_SAMPLE_POINTS)
        for geometry in route_geometries
    ]

    unique_coords = {}
    for points in sampled_per_route:
        for point in points:
            key = coord_cache_key(point)
            if key not in unique_coords:
                unique_coords[key] = point

    results_by_key = {}
    failed_count = 0

    if unique_coords:
        workers = min(6, len(unique_coords))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {
                key: pool.submit(fetch_point_air_quality, coord)
                for key, coord in unique_coords.items()
            }
            for key, future in future_map.items():
                try:
                    results_by_key[key] = future.result()
                except (requests.exceptions.RequestException, RuntimeError, ValueError) as error:
                    app.logger.warning(
                        "Air quality lookup failed for a route sample point: %s",
                        error if isinstance(error, RuntimeError) else type(error).__name__,
                    )
                    results_by_key[key] = None
                    failed_count += 1

    return sampled_per_route, results_by_key, len(unique_coords), failed_count


def get_pollution_category(aqi, standard="ind_cpcb"):
    if aqi is None:
        return "Unknown"

    if standard == "ind_cpcb":
        if aqi <= 50:
            return "Good"
        if aqi <= 100:
            return "Satisfactory"
        if aqi <= 200:
            return "Moderate"
        if aqi <= 300:
            return "Poor"
        if aqi <= 400:
            return "Very Poor"
        return "Severe"

    # Google Universal AQI (0-100, higher is better)
    if aqi >= 80:
        return "Excellent"
    if aqi >= 60:
        return "Good"
    if aqi >= 40:
        return "Moderate"
    if aqi >= 20:
        return "Low"
    return "Poor"


def summarize_route_air_quality(points, results_by_key, standard):
    if not points:
        return {
            "average_aqi": None,
            "average_uaqi": None,
            "average_ind_cpcb": None,
            "average_pm2_5": None,
            "average_pm10": None,
            "pollution_category": "Unknown",
            "sample_points": 0,
            "valid_sample_points": 0,
            "dominant_pollutant": None,
        }

    ind_values = []
    uaqi_values = []
    pm25_values = []
    pm10_values = []
    dominant_counts = {}
    valid_points = 0

    for point in points:
        reading = results_by_key.get(coord_cache_key(point))
        if not reading:
            continue
        valid_points += 1
        indexes = reading.get("indexes", {})
        if "ind_cpcb" in indexes:
            ind_values.append(indexes["ind_cpcb"]["aqi"])
            dom = indexes["ind_cpcb"].get("dominant_pollutant")
            if dom:
                dominant_counts[dom] = dominant_counts.get(dom, 0) + 1
        if "uaqi" in indexes:
            uaqi_values.append(indexes["uaqi"]["aqi"])
            if "ind_cpcb" not in indexes:
                dom = indexes["uaqi"].get("dominant_pollutant")
                if dom:
                    dominant_counts[dom] = dominant_counts.get(dom, 0) + 1
        if reading.get("pm25") is not None:
            pm25_values.append(reading["pm25"])
        if reading.get("pm10") is not None:
            pm10_values.append(reading["pm10"])

    avg_ind = sum(ind_values) / len(ind_values) if ind_values else None
    avg_uaqi = sum(uaqi_values) / len(uaqi_values) if uaqi_values else None
    avg_pm25 = sum(pm25_values) / len(pm25_values) if pm25_values else None
    avg_pm10 = sum(pm10_values) / len(pm10_values) if pm10_values else None

    primary_aqi = avg_ind if standard == "ind_cpcb" else avg_uaqi
    dominant = (
        max(dominant_counts, key=dominant_counts.get) if dominant_counts else None
    )

    return {
        "average_aqi": round(primary_aqi, 1) if primary_aqi is not None else None,
        "average_uaqi": round(avg_uaqi, 1) if avg_uaqi is not None else None,
        "average_ind_cpcb": round(avg_ind, 1) if avg_ind is not None else None,
        "average_pm2_5": round(avg_pm25, 1) if avg_pm25 is not None else None,
        "average_pm10": round(avg_pm10, 1) if avg_pm10 is not None else None,
        "pollution_category": get_pollution_category(primary_aqi, standard),
        "sample_points": len(points),
        "valid_sample_points": valid_points,
        "dominant_pollutant": dominant,
    }


def select_consistent_aqi_standard(sampled_per_route, results_by_key):
    """Choose ind_cpcb only if every route has at least one ind_cpcb reading; else uaqi."""
    if not sampled_per_route:
        return "uaqi"
    all_have_ind = True
    for points in sampled_per_route:
        has_ind = any(
            (results_by_key.get(coord_cache_key(p)) or {})
            .get("indexes", {})
            .get("ind_cpcb")
            is not None
            for p in points
        )
        if not has_ind:
            all_have_ind = False
            break
    return "ind_cpcb" if all_have_ind else "uaqi"


def normalize_value(value, minimum, maximum):
    if maximum == minimum:
        return 0.0
    return ((value - minimum) / (maximum - minimum)) * 100.0


def calculate_green_route_scores(routes, aqi_standard="ind_cpcb"):
    """
    Calculate Green Route Score (0-100, LOWER IS BETTER).

    - When >= 2 valid routes exist, uses min-max normalization across routes with
      weights 50% air quality + 30% travel time + 20% distance.
    - When only 1 valid route exists, falls back to an absolute air-quality burden
      score so a heavily polluted solo route is never reported as 0 (Excellent).
    """
    higher_is_better = aqi_standard == "uaqi"

    valid_routes = [
        route
        for route in routes
        if (
            route.get("average_aqi") is not None
            and route.get("duration_minutes") is not None
            and route.get("distance_km") is not None
        )
    ]

    for route in routes:
        route.setdefault("aqi_component", None)
        route.setdefault("time_component", None)
        route.setdefault("distance_component", None)
        route.setdefault("green_route_score", None)

    if not valid_routes:
        return routes, "unavailable"

    def pollution_burden(route):
        aqi = route["average_aqi"]
        return max(0.0, 100.0 - aqi) if higher_is_better else max(0.0, aqi)

    if len(valid_routes) == 1:
        route = valid_routes[0]
        burden = pollution_burden(route)
        abs_aqi_score = (
            min(100.0, burden)
            if higher_is_better
            else min(100.0, (burden / 500.0) * 100.0)
        )
        route["aqi_component"] = round(abs_aqi_score, 2)
        route["time_component"] = None
        route["distance_component"] = None
        route["green_route_score"] = round(abs_aqi_score, 2)
        return routes, "absolute_single_route"

    burdens = [pollution_burden(route) for route in valid_routes]
    time_values = [route["duration_minutes"] for route in valid_routes]
    distance_values = [route["distance_km"] for route in valid_routes]

    min_burden, max_burden = min(burdens), max(burdens)
    min_time, max_time = min(time_values), max(time_values)
    min_distance, max_distance = min(distance_values), max(distance_values)

    for route, burden in zip(valid_routes, burdens):
        aqi_score = normalize_value(burden, min_burden, max_burden)
        time_score = normalize_value(route["duration_minutes"], min_time, max_time)
        distance_score = normalize_value(
            route["distance_km"], min_distance, max_distance
        )
        green_score = (
            (aqi_score * WEIGHT_AIR_QUALITY)
            + (time_score * WEIGHT_TRAVEL_TIME)
            + (distance_score * WEIGHT_DISTANCE)
        )
        route["aqi_component"] = round(aqi_score, 2)
        route["time_component"] = round(time_score, 2)
        route["distance_component"] = round(distance_score, 2)
        route["green_route_score"] = round(green_score, 2)

    return routes, "relative"


@app.route("/")
def home():
    return jsonify({"message": "Green Route Planner Backend is running!"})


@app.route("/api/health")
def health():
    return jsonify(
        {
            "status": "success",
            "message": "Backend is healthy and running!",
            "google_maps_configured": bool(GOOGLE_MAPS_API_KEY),
            "air_quality_sample_points": AIR_QUALITY_SAMPLE_POINTS,
            "region_code": PLACES_REGION_CODE or None,
        }
    )


@app.get("/api/locations")
def locations():
    query = request.args.get("q", "").strip()
    session_token = request.args.get("session_token", "").strip() or None

    if not 3 <= len(query) <= 200:
        return jsonify({"error": "Enter between 3 and 200 characters."}), 400
    if not GOOGLE_MAPS_API_KEY:
        return (
            jsonify(
                {
                    "error": (
                        "GOOGLE_MAPS_API_KEY is not configured in backend/.env. "
                        "Use coordinates or a map pin after configuring Maps JS API."
                    )
                }
            ),
            500,
        )

    try:
        results = search_places_autocomplete(query, session_token=session_token)
        return jsonify({"results": results, "providers": ["Google Places"]})
    except requests.exceptions.RequestException:
        app.logger.warning("Google Places autocomplete request failed.")
        return jsonify({"error": "Location search unavailable. Try again shortly."}), 502
    except RuntimeError as error:
        app.logger.warning("Google Places autocomplete error: %s", error)
        return jsonify({"error": "Location search failed. Check API key and enabled APIs."}), 502


@app.get("/api/places/<place_id>")
def place_details(place_id):
    session_token = request.args.get("session_token", "").strip() or None
    if not GOOGLE_MAPS_API_KEY:
        return jsonify({"error": "GOOGLE_MAPS_API_KEY is not configured."}), 500

    try:
        details = fetch_place_details(place_id, session_token=session_token)
        return jsonify(details)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except requests.exceptions.RequestException:
        app.logger.warning("Google Place Details request failed.")
        return jsonify({"error": "Could not load place coordinates."}), 502
    except RuntimeError as error:
        app.logger.warning("Google Place Details error: %s", error)
        return jsonify({"error": "Could not load place details. Check API configuration."}), 502


@app.get("/api/air-quality-tiles/<map_type>/<int:z>/<int:x>/<int:y>")
def air_quality_heatmap_tile(map_type, z, x, y):
    if not GOOGLE_MAPS_API_KEY:
        return jsonify({"error": "GOOGLE_MAPS_API_KEY is not configured."}), 500
    if map_type not in ALLOWED_HEATMAP_TYPES:
        return jsonify({"error": "Unsupported heatmap type."}), 400
    if not (0 <= z <= 16):
        return jsonify({"error": "Zoom level must be between 0 and 16."}), 400
    max_tile = 2 ** z
    if not (0 <= x < max_tile and 0 <= y < max_tile):
        return jsonify({"error": "Invalid tile coordinates."}), 400

    url = AIR_QUALITY_TILE_URL.format(map_type=map_type, z=z, x=x, y=y)
    try:
        response = requests.get(
            url,
            headers={"X-Goog-Api-Key": GOOGLE_MAPS_API_KEY},
            timeout=10,
        )
        if not response.ok:
            return Response(status=response.status_code if response.status_code == 404 else 502)
        return Response(
            response.content,
            status=200,
            mimetype=response.headers.get("Content-Type", "image/png"),
            headers={"Cache-Control": "public, max-age=1800"},
        )
    except requests.exceptions.RequestException:
        app.logger.warning("Air quality heatmap tile request failed.")
        return Response(status=502)


@app.route("/api/find-route", methods=["POST"])
def find_route():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body is required."}), 400

    source = data.get("source")
    destination = data.get("destination")
    if (
        not isinstance(source, str)
        or not isinstance(destination, str)
        or not source.strip()
        or not destination.strip()
    ):
        return jsonify({"error": "Source and destination are required."}), 400

    if not GOOGLE_MAPS_API_KEY:
        return (
            jsonify(
                {
                    "error": (
                        "GOOGLE_MAPS_API_KEY is not configured in backend/.env. "
                        "See README.md for Google Cloud setup steps."
                    )
                }
            ),
            500,
        )

    try:
        if "source_coordinates" in data:
            source_coordinates = validate_coordinates(data["source_coordinates"])
        elif "source_place_id" in data:
            source_coordinates = fetch_place_details(data["source_place_id"])["coordinates"]
        else:
            source_coordinates = geocode_text_search(source.strip())

        if "destination_coordinates" in data:
            destination_coordinates = validate_coordinates(data["destination_coordinates"])
        elif "destination_place_id" in data:
            destination_coordinates = fetch_place_details(data["destination_place_id"])["coordinates"]
        else:
            destination_coordinates = geocode_text_search(destination.strip())

        if haversine_meters(source_coordinates, destination_coordinates) < 10.0:
            raise ValueError("Source and destination must be at least 10 meters apart.")

        raw_routes = fetch_google_routes(source_coordinates, destination_coordinates)
        if not raw_routes:
            return jsonify({"error": "No driving route was found."}), 404

        parsed_routes = []
        geometries = []
        for idx, raw_route in enumerate(raw_routes):
            encoded = (raw_route.get("polyline") or {}).get("encodedPolyline")
            coords = decode_polyline(encoded)
            if not coords:
                continue
            geometry = {"type": "LineString", "coordinates": coords}
            distance_meters = raw_route.get("distanceMeters")
            duration_seconds = parse_duration_seconds(raw_route.get("duration"))
            parsed_routes.append(
                {
                    "route_id": idx + 1,
                    "description": raw_route.get("description") or "",
                    "route_labels": raw_route.get("routeLabels") or [],
                    "distance_km": (
                        round(distance_meters / 1000.0, 2)
                        if isinstance(distance_meters, (int, float))
                        else None
                    ),
                    "duration_minutes": (
                        round(duration_seconds / 60.0, 1)
                        if duration_seconds is not None
                        else None
                    ),
                    "geometry": geometry,
                }
            )
            geometries.append(geometry)

        if not parsed_routes:
            return jsonify({"error": "Routes were returned without geometry."}), 502

        sampled_per_route, results_by_key, unique_aq_queries, failed_aq_count = (
            fetch_air_quality_for_routes(geometries)
        )
        aqi_standard = select_consistent_aqi_standard(sampled_per_route, results_by_key)
        aqi_standard_label = (
            "India CPCB NAQI"
            if aqi_standard == "ind_cpcb"
            else "Google Universal AQI (UAQI)"
        )
        aqi_higher_is_better = aqi_standard == "uaqi"

        routes = []
        for route, points in zip(parsed_routes, sampled_per_route):
            aq = summarize_route_air_quality(points, results_by_key, aqi_standard)
            route.update(aq)
            routes.append(route)

        routes, scoring_mode = calculate_green_route_scores(routes, aqi_standard)

        scored_routes = [
            r for r in routes if r.get("green_route_score") is not None
        ]
        recommended_route_id = (
            min(scored_routes, key=lambda r: r["green_route_score"])["route_id"]
            if scored_routes
            else None
        )

        return jsonify(
            {
                "status": "success",
                "source": source.strip(),
                "destination": destination.strip(),
                "source_coordinates": source_coordinates,
                "destination_coordinates": destination_coordinates,
                "route_count": len(routes),
                "recommended_route_id": recommended_route_id,
                "scoring_mode": scoring_mode,
                "scoring_weights": {
                    "air_quality": f"{int(WEIGHT_AIR_QUALITY * 100)}%",
                    "travel_time": f"{int(WEIGHT_TRAVEL_TIME * 100)}%",
                    "distance": f"{int(WEIGHT_DISTANCE * 100)}%",
                },
                "aqi_standard": aqi_standard,
                "aqi_standard_label": aqi_standard_label,
                "aqi_higher_is_better": aqi_higher_is_better,
                "unique_aq_queries": unique_aq_queries,
                "failed_aq_queries": failed_aq_count,
                "air_quality_warning": (
                    (
                        "Air quality data could not be retrieved from Google Air Quality API. "
                        "Verify that Air Quality API is enabled and allowed for this API key in Google Cloud Console."
                    )
                    if unique_aq_queries > 0 and failed_aq_count == unique_aq_queries
                    else (
                        f"Air quality data was unavailable for {failed_aq_count} of {unique_aq_queries} sampled points."
                        if failed_aq_count > 0
                        else None
                    )
                ),
                "routes": routes,
                "routing_source": "Google Maps Routes API",
                "air_quality_source": "Google Maps Air Quality API",
                "air_quality_note": (
                    "AQI and pollutant values are retrieved from Google Air Quality API "
                    "at sampled points along each route (500m resolution model)."
                ),
            }
        )

    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except requests.exceptions.RequestException:
        app.logger.warning("Upstream Google Maps network error in find_route.")
        return jsonify({"error": "Could not connect to Google Maps APIs."}), 502
    except RuntimeError as error:
        app.logger.warning("Google Maps API error in find_route: %s", error)
        return (
            jsonify(
                {
                    "error": (
                        "A Google Maps API request failed. Verify your API key, "
                        "billing account, and enabled APIs (Routes, Air Quality, Places)."
                    )
                }
            ),
            502,
        )
    except Exception:
        app.logger.exception("Unexpected error in find_route.")
        return jsonify({"error": "An unexpected server error occurred."}), 500


if __name__ == "__main__":
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    port = int(os.getenv("PORT", "5000"))
    app.run(debug=debug_mode, port=port)
