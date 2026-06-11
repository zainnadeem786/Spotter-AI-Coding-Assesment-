from django.test import SimpleTestCase

from routing.serializers import RouteOptimizeRequestSerializer


class RouteOptimizeRequestSerializerTests(SimpleTestCase):
    def test_requires_start_and_finish(self):
        serializer = RouteOptimizeRequestSerializer(data={"start": "New York, NY"})

        self.assertFalse(serializer.is_valid())
        self.assertIn("finish", serializer.errors)

    def test_rejects_identical_locations(self):
        serializer = RouteOptimizeRequestSerializer(
            data={"start": "New York, NY", "finish": " new york, ny "}
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("finish", serializer.errors)

    def test_trims_valid_locations(self):
        serializer = RouteOptimizeRequestSerializer(
            data={"start": " New York, NY ", "finish": " Chicago, IL "}
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["start"], "New York, NY")
