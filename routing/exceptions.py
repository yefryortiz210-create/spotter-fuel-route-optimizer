
class RoutingError(Exception):
    status_code = 500
    code = "routing_error"


class RoutingConfigurationError(RoutingError):
    status_code = 503
    code = "routing_configuration_error"


class RoutingProviderError(RoutingError):
    status_code = 502
    code = "routing_provider_error"


class RoutingRateLimitError(RoutingError):
    status_code = 503
    code = "routing_rate_limit"


class RoutingTimeoutError(RoutingError):
    status_code = 504
    code = "routing_timeout"


class LocationNotFoundError(RoutingError):
    status_code = 404
    code = "location_not_found"


class RouteNotFoundError(RoutingError):
    status_code = 404
    code = "route_not_found"


class FuelOptimizationError(RoutingError):
    status_code = 422
    code = "fuel_optimization_error"
