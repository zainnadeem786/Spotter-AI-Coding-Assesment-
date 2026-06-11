from unittest.mock import patch

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase


class RouteOptimizeViewTests(APITestCase):
    def test_rejects_missing_finish(self):
        response = self.client.post(
            reverse("route-optimize"), {"start": "New York, NY"}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("routing.views.RouteOptimizationService")
    def test_returns_service_result(self, service_class):
        service_class.return_value.optimize.return_value = {
            "start": "New York, NY",
            "finish": "Chicago, IL",
            "total_distance_miles": 790.0,
            "fuel_stops": [],
        }

        response = self.client.post(
            reverse("route-optimize"),
            {"start": "New York, NY", "finish": "Chicago, IL"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total_distance_miles"], 790.0)
