import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.serializers import RouteOptimizeRequestSerializer
from routing.services.exceptions import RouteOptimizationError
from routing.services.route_optimizer import RouteOptimizationService

logger = logging.getLogger(__name__)


class RouteOptimizeView(APIView):
    def post(self, request):
        serializer = RouteOptimizeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = RouteOptimizationService().optimize(
                serializer.validated_data["start"],
                serializer.validated_data["finish"],
            )
        except RouteOptimizationError as exc:
            return Response(
                {"error": {"code": exc.code, "detail": exc.message}},
                status=exc.status_code,
            )
        except Exception:
            logger.exception("Unexpected route optimization error")
            return Response(
                {
                    "error": {
                        "code": "internal_error",
                        "detail": "The route could not be optimized.",
                    }
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return Response(result, status=status.HTTP_200_OK)
