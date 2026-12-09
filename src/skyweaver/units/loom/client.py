"""The HTTP calls to the service of Loom (its `docs/service.md`, version 1)."""

from __future__ import annotations

from typing import Any

import httpx

TIMEOUT = httpx.Timeout(10.0, connect=2.0)


class LoomUnreachable(RuntimeError):
    """The service did not answer."""


class LoomRefused(RuntimeError):
    """The service answered and did not accept the request."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        return response.text[:200]
    if isinstance(detail, dict):
        return f"{detail.get('path', '')}: {detail.get('message', '')}".strip(": ")
    return str(detail)


async def call(
    url: str, method: str, path: str, body: Any | None = None
) -> dict[str, Any]:
    """One request to the service at `url`; its JSON answer."""

    try:
        # The service is a local or internal address: no proxy of the environment.
        async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
            response = await client.request(method, url + path, json=body)
    except httpx.HTTPError as error:
        raise LoomUnreachable(f"{type(error).__name__}: {error}") from error
    if response.status_code >= 400:
        raise LoomRefused(response.status_code, _detail(response))
    answer = response.json()
    if not isinstance(answer, dict):
        raise LoomRefused(response.status_code, "the answer is not an object")
    return answer


async def open_session(url: str, description: dict[str, Any]) -> dict[str, Any]:
    return await call(url, "POST", "/sessions", description)


async def close_session(url: str, session: str) -> None:
    await call(url, "DELETE", f"/sessions/{session}")


async def read_state(url: str, session: str) -> dict[str, Any]:
    return await call(url, "GET", f"/sessions/{session}")


async def command(url: str, session: str, kind: str, rate: float) -> dict[str, Any]:
    body = {"rate": rate} if kind == "start" else None
    return await call(url, "POST", f"/sessions/{session}/{kind}", body)
