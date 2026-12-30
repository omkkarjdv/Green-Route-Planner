import unittest
from unittest.mock import MagicMock, patch

import app as backend


def _mock_response(payload, status_code=200):
    resp = MagicMock()
    resp.ok = 200 <= status_code < 300
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.content = b"\x89PNG\r\n\x1a\n"
    resp.headers = {"Content-Type": "image/png"}
    return resp


class GoogleMapsBackendTests(unittest.TestCase):
    def setUp(self):
        self.client = backend.app.test_client()

    def test_decode_polyline_standard_example(self):
        # Standard Google polyline example: (38.5, -120.2), (40.7, -120.95), (43.252, -126.453)
        encoded = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
        coords = backend.decode_polyline(encoded)
        self.assertEqual(
            coords,
            [
                [-120.2, 38.5],
                [-120.95, 40.7],
                [-126.453, 43.252],
            ],
        )

    def test_decode_polyline_malformed_raises(self):
        with self.assertRaises(ValueError):
            backend.decode_polyline("_p~iF~")

    def test_parse_duration_seconds(self):
        self.assertEqual(backend.parse_duration_seconds("1522s"), 1522.0)
        self.assertEqual(backend.parse_duration_seconds("45.5s"), 45.5)
        self.assertIsNone(backend.parse_duration_seconds("invalid"))
        self.assertIsNone(backend.parse_duration_seconds(True))

    def test_validate_coordinates(self):
        self.assertEqual(backend.validate_coordinates([73.7898, 19.9975]), [73.7898, 19.9975])
        with self.assertRaises(ValueError):
            backend.validate_coordinates([190, 19.99])
        with self.assertRaises(ValueError):
            backend.validate_coordinates([True, 19.99])
        with self.assertRaises(ValueError):
            backend.validate_coordinates([73.7898, float("nan")])

    def test_single_route_scoring_ind_cpcb(self):
        routes = [
            {
                "route_id": 1,
                "average_aqi": 250.0,
                "duration_minutes": 40.0,
                "distance_km": 20.0,
            }
        ]
        scored, mode = backend.calculate_green_route_scores(routes, "ind_cpcb")
        self.assertEqual(mode, "absolute_single_route")
        self.assertEqual(scored[0]["green_route_score"], 50.0)
        self.assertIsNone(scored[0]["time_component"])
        self.assertIsNone(scored[0]["distance_component"])

    def test_multi_route_scoring_uaqi_higher_is_better(self):
        routes = [
            {
                "route_id": 1,
                "average_aqi": 80.0,  # Cleaner (lower burden)
                "duration_minutes": 30.0,
                "distance_km": 12.0,
            },
            {
                "route_id": 2,
                "average_aqi": 40.0,  # More polluted (higher burden)
                "duration_minutes": 30.0,
                "distance_km": 12.0,
            },
        ]
        scored, mode = backend.calculate_green_route_scores(routes, "uaqi")
        self.assertEqual(mode, "relative")
        self.assertLess(scored[0]["green_route_score"], scored[1]["green_route_score"])
        self.assertEqual(scored[0]["aqi_component"], 0.0)
        self.assertEqual(scored[1]["aqi_component"], 100.0)

    def test_health_endpoint(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("google_maps_configured", data)

    def test_locations_requires_query_length(self):
        resp = self.client.get("/api/locations?q=ab")
        self.assertEqual(resp.status_code, 400)

    def test_locations_missing_key(self):
        with patch.object(backend, "GOOGLE_MAPS_API_KEY", ""):
            resp = self.client.get("/api/locations?q=Nashik")
            self.assertEqual(resp.status_code, 500)

    def test_locations_and_place_details(self):
        autocomplete_payload = {
            "suggestions": [
                {
                    "placePrediction": {
                        "placeId": "ChIJ_test_123",
                        "text": {"text": "Nashik, Maharashtra, India"},
                        "structuredFormat": {
                            "mainText": {"text": "Nashik"},
                            "secondaryText": {"text": "Maharashtra, India"},
                        },
                    }
                }
            ]
        }
        details_payload = {
            "id": "ChIJ_test_123",
            "displayName": {"text": "Nashik"},
            "formattedAddress": "Nashik, Maharashtra, India",
            "location": {"latitude": 19.9975, "longitude": 73.7898},
        }
        with patch.object(backend, "GOOGLE_MAPS_API_KEY", "fake-key"), patch.object(
            backend.requests, "post", return_value=_mock_response(autocomplete_payload)
        ) as mock_post, patch.object(
            backend.requests, "get", return_value=_mock_response(details_payload)
        ) as mock_get:
            r1 = self.client.get("/api/locations?q=Nashik&session_token=tok-123")
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.get_json()["results"][0]["place_id"], "ChIJ_test_123")
            self.assertEqual(mock_post.call_args.kwargs["json"]["sessionToken"], "tok-123")

            r2 = self.client.get("/api/places/ChIJ_test_123?session_token=tok-123")
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.get_json()["coordinates"], [73.7898, 19.9975])
            self.assertEqual(mock_get.call_args.kwargs["params"]["sessionToken"], "tok-123")

    def test_find_route_end_to_end_deduplicates_aq(self):
        routes_payload = {
            "routes": [
                {
                    "description": "NH60",
                    "routeLabels": ["DEFAULT_ROUTE"],
                    "distanceMeters": 15000,
                    "duration": "1200s",
                    "polyline": {"encodedPolyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"},
                },
                {
                    "description": "Bypass Rd",
                    "routeLabels": ["ALTERNATE_ROUTE"],
                    "distanceMeters": 17000,
                    "duration": "1500s",
                    "polyline": {"encodedPolyline": "_p~iF~ps|U_ulLnnqC_mqNvxq`@"},
                },
            ]
        }

        def fake_post(url, headers=None, json=None, timeout=None):
            if "computeRoutes" in url:
                return _mock_response(routes_payload)
            if "currentConditions:lookup" in url:
                return _mock_response(
                    {
                        "regionCode": "in",
                        "indexes": [
                            {"code": "uaqi", "aqi": 68, "dominantPollutant": "pm25"},
                            {"code": "ind_cpcb", "aqi": 112, "dominantPollutant": "pm25"},
                        ],
                        "pollutants": [
                            {"code": "pm25", "concentration": {"value": 42.3}},
                            {"code": "pm10", "concentration": {"value": 81.1}},
                        ],
                    }
                )
            raise AssertionError(f"Unexpected URL: {url}")

        with patch.object(backend, "GOOGLE_MAPS_API_KEY", "fake-key"), patch.object(
            backend.requests, "post", side_effect=fake_post
        ) as mock_post:
            resp = self.client.post(
                "/api/find-route",
                json={
                    "source": "Start",
                    "destination": "End",
                    "source_coordinates": [73.78, 19.99],
                    "destination_coordinates": [73.90, 20.05],
                },
            )
            self.assertEqual(resp.status_code, 200)
            body = resp.get_json()
            self.assertEqual(body["route_count"], 2)
            self.assertEqual(body["aqi_standard"], "ind_cpcb")
            self.assertEqual(body["scoring_mode"], "relative")
            # Two identical polylines with 3 points -> only 3 unique AQ lookups (not 6!)
            self.assertEqual(body["unique_aq_queries"], 3)
            self.assertEqual(body["recommended_route_id"], 1)
            self.assertEqual(body["routes"][0]["average_aqi"], 112.0)
            self.assertEqual(body["routes"][0]["pollution_category"], "Moderate")
            # 1 computeRoutes + 3 unique AQ lookups = 4 POSTs total
            self.assertEqual(mock_post.call_count, 4)

    def test_find_route_rejects_same_coordinates(self):
        with patch.object(backend, "GOOGLE_MAPS_API_KEY", "fake-key"):
            resp = self.client.post(
                "/api/find-route",
                json={
                    "source": "A",
                    "destination": "B",
                    "source_coordinates": [73.7898, 19.9975],
                    "destination_coordinates": [73.7898, 19.9975],
                },
            )
            self.assertEqual(resp.status_code, 400)

    def test_heatmap_tile_validation_and_proxy(self):
        with patch.object(backend, "GOOGLE_MAPS_API_KEY", "fake-key"), patch.object(
            backend.requests, "get", return_value=_mock_response({})
        ):
            bad_type = self.client.get("/api/air-quality-tiles/INVALID/3/4/2")
            self.assertEqual(bad_type.status_code, 400)

            bad_zoom = self.client.get("/api/air-quality-tiles/UAQI_RED_GREEN/20/0/0")
            self.assertEqual(bad_zoom.status_code, 400)

            ok = self.client.get("/api/air-quality-tiles/UAQI_RED_GREEN/3/4/2")
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.mimetype, "image/png")


if __name__ == "__main__":
    unittest.main()
