import logging
from threading import Lock
from time import perf_counter
from typing import Any

import httpx
from django.conf import settings

from routing.exceptions import (
    RoutingConfigurationError,
    RoutingProviderError,
    RoutingRateLimitError,
    RoutingTimeoutError,
    RouteNotFoundError,
)


logger = logging.getLogger(__name__)


class ORSClient:
    """HTTP client for openrouteservice with lazy initialization."""

    def __init__(self) -> None:
        self._client = None
        self._request_count = 0
        self._lock = Lock()

    @property
    def client(self) -> httpx.Client:
        with self._lock:
            if self._client is None:
                self._client = self._create_client()

            return self._client

    @property
    def request_count(self) -> int:
        with self._lock:
            return self._request_count

    @staticmethod
    def _create_client() -> httpx.Client:
        api_key = (settings.ORS_API_KEY or "").strip()

        if not api_key:
            raise RoutingConfigurationError(
                "ORS API key is not configured."
            )

        return httpx.Client(
            base_url=settings.ORS_BASE_URL.rstrip("/"),
            headers={
                "Authorization": api_key,
                "Accept": "application/json, application/geo+json",
            },
            timeout=httpx.Timeout(
                settings.ROUTING_TIMEOUT_SECONDS,
                connect=3.0,
            ),
            limits=httpx.Limits(
                max_connections=10,
                max_keepalive_connections=5,
            ),
            follow_redirects=False,
        )

    def request(self, method: str, path: str, **kwargs: Any) -> dict:
        if not path.startswith("/") or path.startswith("//"):
            raise RoutingConfigurationError(
                "Invalid routing provider path."
            )

        started_at = perf_counter()

        try:
            client = self.client

            # Geocoding requests may share this client across threads.
            with self._lock:
                self._request_count += 1

            response = client.request(method, path, **kwargs)

            self._handle_response(response, path)

            payload = response.json()

            if not isinstance(payload, dict):
                raise RoutingProviderError(
                    "Unexpected routing provider response."
                )

            return payload

        except httpx.TimeoutException as exc:
            logger.warning("Routing provider request timed out.")

            raise RoutingTimeoutError(
                "Routing provider request timed out."
            ) from exc

        except httpx.HTTPError as exc:
            logger.warning(
                "Routing provider request failed: %s",
                type(exc).__name__,
            )

            raise RoutingProviderError(
                "Routing provider request failed."
            ) from exc

        except ValueError as exc:
            raise RoutingProviderError(
                "Invalid routing provider response."
            ) from exc

        finally:
            logger.debug(
                "Provider request: %s | %.2f ms",
                method,
                (perf_counter() - started_at) * 1000,
            )

    @staticmethod
    def _handle_response(response: httpx.Response, path: str) -> None:
        status = response.status_code

        if status == 429 or (
            status == 403
            and "quota exceeded" in response.text.lower()
        ):
            raise RoutingRateLimitError(
                "Routing provider quota or rate limit exceeded."
            )

        if status in (401, 403):
            raise RoutingConfigurationError(
                "Routing provider rejected API credentials."
            )

        if status == 404 and path.startswith(
            "/openrouteservice/v2/directions/"
        ):
            raise RouteNotFoundError(
                "No driving route was found."
            )

        response.raise_for_status()

    def get(self, path: str, **kwargs: Any) -> dict:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> dict:
        return self.request("POST", path, **kwargs)

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
                self._client = None

    def __enter__(self) -> "ORSClient":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()