from types import SimpleNamespace
from unittest.mock import Mock

import requests
from django.test import SimpleTestCase

from routing.services.exceptions import ExternalProviderError
from routing.services.routing_provider import OpenRouteServiceProvider


class FakeResponse:
    def __init__(self, *, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} response", response=self
            )

    def json(self):
        return self.payload


def route_payload():
    return {
        "features": [
            {
                "properties": {
                    "summary": {"distance": 160934.4, "duration": 7200}
                },
                "geometry": {
                    "coordinates": [[-74.0, 40.7], [-75.0, 41.0]]
                },
            }
        ]
    }


class OpenRouteServiceProviderTests(SimpleTestCase):
    def build_provider(self, session, sleep=None):
        geocoder = Mock()
        geocoder.geocode.side_effect = [
            SimpleNamespace(latitude=40.7, longitude=-74.0),
            SimpleNamespace(latitude=41.0, longitude=-75.0),
        ]
        return OpenRouteServiceProvider(
            api_key="test-key",
            timeout=30,
            max_retries=2,
            retry_backoff=0.25,
            session=session,
            geocoder=geocoder,
            sleep=sleep or Mock(),
        )

    def test_retries_timeouts_and_requests_minimal_simplified_response(self):
        session = Mock()
        session.post.side_effect = [
            requests.Timeout("slow"),
            requests.Timeout("still slow"),
            FakeResponse(payload=route_payload()),
        ]
        sleep = Mock()
        provider = self.build_provider(session, sleep)

        result = provider.get_route("New York, NY", "Philadelphia, PA")

        self.assertEqual(result.distance_miles, 100)
        self.assertEqual(session.post.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.25, 0.5])
        request_kwargs = session.post.call_args.kwargs
        self.assertEqual(request_kwargs["timeout"], 30)
        self.assertEqual(
            request_kwargs["json"],
            {
                "coordinates": [[-74.0, 40.7], [-75.0, 41.0]],
                "instructions": False,
                "elevation": False,
                "geometry": True,
                "geometry_simplify": True,
            },
        )

    def test_returns_graceful_error_after_final_timeout(self):
        session = Mock()
        session.post.side_effect = requests.Timeout("slow")
        provider = self.build_provider(session)

        with self.assertRaisesMessage(
            ExternalProviderError,
            "timed out after 3 attempts with a 30-second timeout",
        ):
            provider.get_route("New York, NY", "Los Angeles, CA")

        self.assertEqual(session.post.call_count, 3)

    def test_retries_transient_status_but_not_regular_client_error(self):
        session = Mock()
        session.post.side_effect = [
            FakeResponse(status_code=503),
            FakeResponse(payload=route_payload()),
        ]
        provider = self.build_provider(session)

        provider.get_route("New York, NY", "Philadelphia, PA")

        self.assertEqual(session.post.call_count, 2)

        client_error_session = Mock()
        client_error_session.post.return_value = FakeResponse(status_code=400)
        client_error_provider = self.build_provider(client_error_session)

        with self.assertRaises(ExternalProviderError):
            client_error_provider.get_route(
                "New York, NY", "Philadelphia, PA"
            )

        self.assertEqual(client_error_session.post.call_count, 1)
