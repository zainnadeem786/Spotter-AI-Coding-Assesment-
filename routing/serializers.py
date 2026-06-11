from rest_framework import serializers


class RouteOptimizeRequestSerializer(serializers.Serializer):
    start = serializers.CharField(max_length=255, trim_whitespace=True)
    finish = serializers.CharField(max_length=255, trim_whitespace=True)

    def validate_start(self, value):
        if not value.strip():
            raise serializers.ValidationError("Start location is required.")
        return value.strip()

    def validate_finish(self, value):
        if not value.strip():
            raise serializers.ValidationError("Finish location is required.")
        return value.strip()

    def validate(self, attrs):
        if attrs["start"].casefold() == attrs["finish"].casefold():
            raise serializers.ValidationError(
                {"finish": "Finish location must differ from start location."}
            )
        return attrs
