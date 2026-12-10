import httpx

from django.conf import settings

from routing.exceptions import (
    RoutingConfigurationError,
    RoutingProviderError,
    RoutingRateLimitError,
    RoutingTimeoutError,
    RouteNotFoundError,
)


class ORSClient:
    """Reusable HTTP client for openrouteservice."""

    def __init__(self):
        if not settings.ORS_API_KEY:
            raise RoutingConfigurationError(
                "ORS API key is not configured."
            )

        self.client = httpx.Client(
            base_url=settings.ORS_BASE_URL.rstrip("/"),
            headers={
                "Authorization": settings.ORS_API_KEY,
                "Accept": "application/json, application/geo+json",
            },
            timeout=httpx.Timeout(
                settings.ROUTING_TIMEOUT_SECONDS,
                connect=3.0,
            ),
        )

        self.request_count = 0

    def request(self, method, path, **kwargs):
        self.request_count += 1

        try:
            response = self.client.request(
                method,
                path,
                **kwargs,
            )

            if response.status_code == 429:
                raise RoutingRateLimitError(
                    "Routing provider rate limit exceeded."
                )

            if response.status_code in (401, 403):
                raise RoutingConfigurationError(
                    "Routing provider rejected API credentials."
                )

            if (response.status_code == 404 and path.startswith("/openrouteservice/v2/directions/")):
                raise RouteNotFoundError(
                    "No driving route was found."
                )

            response.raise_for_status()

            return response.json()

        except httpx.TimeoutException as exc:
            raise RoutingTimeoutError(
                "Routing provider request timed out."
            ) from exc

        except httpx.HTTPError as exc:
            raise RoutingProviderError(
                "Routing provider request failed."
            ) from exc

        except ValueError as exc:
            raise RoutingProviderError(
                "Invalid routing provider response."
            ) from exc

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()