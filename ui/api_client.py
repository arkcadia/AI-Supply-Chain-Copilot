"""Thin HTTP client connecting the Streamlit UI exclusively to the FastAPI gateway."""

from __future__ import annotations

from typing import Any

import httpx


class APIError(RuntimeError):
    """Raised when the FastAPI gateway returns an HTTP error or is unreachable."""


class CopilotAPIClient:
    """Stateless REST client for all FastAPI Supply Chain Copilot endpoints."""

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        *,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                response = client.request(method, url, json=json, params=params)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300]
            raise APIError(f"API returned {exc.response.status_code} for {path}: {detail}") from exc
        except httpx.HTTPError as exc:
            raise APIError(f"Could not connect to FastAPI at {self.base_url}: {exc}") from exc

    def health(self, *, check_db: bool = True) -> dict[str, Any]:
        """Call GET /health."""
        return self._request("GET", "/health", params={"check_db": str(check_db).lower()})

    def model_info(self) -> dict[str, Any]:
        """Call GET /api/v1/model/info."""
        return self._request("GET", "/api/v1/model/info")

    def list_shipments(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """Call GET /api/v1/shipments."""
        return self._request("GET", "/api/v1/shipments", params={"limit": limit})

    def list_carriers(self) -> list[dict[str, Any]]:
        """Call GET /api/v1/carriers."""
        return self._request("GET", "/api/v1/carriers")

    def chat(self, message: str, *, thread_id: str | None = None) -> dict[str, Any]:
        """Call POST /api/v1/chat."""
        payload: dict[str, Any] = {"message": message}
        if thread_id:
            payload["thread_id"] = thread_id
        return self._request("POST", "/api/v1/chat", json=payload)

    def predict(self, features: dict[str, Any]) -> dict[str, Any]:
        """Call POST /api/v1/predict."""
        return self._request("POST", "/api/v1/predict", json=features)

    def simulate(
        self,
        *,
        shipment_id: str,
        new_carrier_id: str | None = None,
        new_mode: str | None = None,
    ) -> dict[str, Any]:
        """Call POST /api/v1/simulate."""
        payload: dict[str, Any] = {
            "shipment_id": shipment_id,
            "new_carrier_id": new_carrier_id,
            "new_mode": new_mode,
        }
        return self._request("POST", "/api/v1/simulate", json=payload)
