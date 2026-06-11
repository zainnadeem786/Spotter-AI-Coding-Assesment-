class RouteOptimizationError(Exception):
    status_code = 503
    code = "route_optimization_error"

    def __init__(self, message, *, status_code=None, code=None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class ProviderConfigurationError(RouteOptimizationError):
    code = "provider_not_configured"


class ExternalProviderError(RouteOptimizationError):
    code = "external_provider_error"


class LocationNotFoundError(RouteOptimizationError):
    status_code = 422
    code = "location_not_found"


class FuelDataUnavailableError(RouteOptimizationError):
    code = "fuel_data_unavailable"


class FuelDataImportError(Exception):
    pass
