"""Onshape API client for REST API communication."""

import asyncio
import base64
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
import httpx
from typing import Any, Dict, Iterator, Optional, Tuple
from pydantic import BaseModel
from loguru import logger

from ..lang import say
from .memory import forget, recall, remember
from .usage import balance, record_call


API_OFF = say(
    "The Onshape API is off: nothing was sent. The quota is yearly. Plans and drawings work without it, and so does "
    "FeatureScript pasted in the browser (docs/public-part-step-by-step.md). Only a person can turn it on: in /plugin, tab "
    "Installed, open the plugin, turn on \"Use the Onshape API\" and reconnect in /mcp. The environment variable "
    "ONSHAPE_API=on also turns it on.",
    "A API do Onshape está desligada: nada foi enviado. A cota é anual e a equipe trabalha pelo navegador, "
    "com FeatureScript (docs/public-part-step-by-step.pt-BR.md). Só uma pessoa pode ligar: em /plugin, na aba Installed, "
    "abra o plugin, ligue \"Usar a API do Onshape\" e reconecte em /mcp. A variável de ambiente ONSHAPE_API=ligada "
    "também liga.")


def api_enabled() -> bool:
    """ONSHAPE_API wins; without it, the option of the plugin decides."""
    switch = os.environ.get("ONSHAPE_API", "").strip().lower()
    return switch in ("on", "ligada") if switch else os.environ.get("ONSHAPE_API_OPCAO", "").strip().lower() == "true"


def api_budget() -> int:
    """Calls one server run may send. A person sets ONSHAPE_API_LIMITE to change it."""
    try:
        return int(os.environ.get("ONSHAPE_API_LIMITE", ""))
    except ValueError:
        return 20


class OnshapeCredentials(BaseModel):
    """Onshape API credentials."""

    access_key: str
    secret_key: str
    base_url: str = "https://cad.onshape.com"


# (document_id, version_id, link_document_id) while reading a version; see version_read().
_version_read: ContextVar[Optional[Tuple[str, str, Optional[str], str]]] = ContextVar(
    "onshape_version_read", default=None
)


def _retry_after(response: Any, default: float = 1.0) -> float:
    try:
        return float(response.headers.get("Retry-After", default))
    except ValueError:  # the header can also carry an HTTP date
        return default


def _rate_limit_text(response: Any) -> str:
    """What Onshape says about the limit, for the error message of a 429."""
    wait = response.headers.get("Retry-After")
    if not wait:
        text = "Onshape did not say when the limit ends (no Retry-After header)"
    elif wait.isdigit():
        text = f"Onshape asks to wait {wait} s (about {max(1, round(int(wait) / 60))} min)"
    else:
        text = f"Onshape asks to wait until {wait}"
    left = response.headers.get("X-Rate-Limit-Remaining")
    return text + (f"; calls left: {left}" if left else "")


class OnshapeClient:
    """Client for interacting with Onshape REST API.

    Use as an async context manager to ensure proper cleanup:
        async with OnshapeClient(credentials) as client:
            result = await client.get("/api/v9/documents")
    """

    def __init__(self, credentials: OnshapeCredentials):
        """Initialize the Onshape client.

        Args:
            credentials: Onshape API credentials (access key and secret key)
        """
        self.credentials = credentials
        self.base_url = credentials.base_url
        self._client: Optional[httpx.AsyncClient] = None
        self._own_client = False
        # Goes up with each request that can change a model. feature_apply reuses a
        # snapshot while it stands still.
        self.writes = 0
        self._changes = 0  # goes up before and after each write, so that no old answer is remembered
        self.sent = 0
        self.answered = 0
        # Calls kept back while a mechanism is out of place, to put it back at the end.
        self.held = 0

    async def __aenter__(self):
        """Async context manager entry."""
        self._client = httpx.AsyncClient(timeout=90.0)
        self._own_client = True
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - ensures cleanup."""
        await self.close()
        return False

    def _room(self, run: bool = True) -> Tuple[int, str]:
        """Calls that may still go out, and what sets that number. `run` False leaves out the limit of this server run."""
        waiting = self.sent - self.answered  # an unanswered request may have been counted
        rooms = [(api_budget() - self.sent, say(
            f"Limit of {api_budget()} calls per connection reached: nothing else was sent. Stop and show the person what was "
            "spent. Only they can allow more, restarting the server (/mcp) or with ONSHAPE_API_LIMITE.",
            f"Limite de {api_budget()} chamadas por conexão atingido: nada mais foi enviado. Pare e mostre à pessoa o que foi "
            "gasto. Só ela libera mais, reiniciando o servidor (/mcp) ou com ONSHAPE_API_LIMITE."))] if run else [(10**9, "")]
        now = balance()
        if "plan" in now:
            rooms.append((now["plan"]["left"] - waiting, say(
                f"Ceiling of the plan \"{now['plan']['name']}\" ({now['plan']['calls']} calls) reached: nothing else was sent. "
                "Show the person what is left to do and ask for another approval.",
                f"Teto do plano \"{now['plan']['name']}\" ({now['plan']['calls']} chamadas) atingido: nada mais foi enviado. "
                "Mostre à pessoa o que falta e peça outra aprovação.")))
        if "left" in now:
            rooms.append((now["left"] - waiting, say(
                f"The yearly quota of {now['limit']} calls is over: nothing else was sent.",
                f"A cota anual de {now['limit']} chamadas acabou: nada mais foi enviado.")))
        return min(rooms, key=lambda r: r[0])

    def require(self, calls: int, what: str, resumes: bool = False) -> None:
        """Refuse a job of several calls before the first one, when they do not all fit.

        A job that `resumes` may go on after a new /mcp, so only the plan and the year count."""
        room, why = self._room(run=not resumes)
        if api_enabled() and calls > room:
            raise RuntimeError(say(
                f"{what} needs {calls} calls and only {max(room, 0)} fit: nothing was sent. {why}",
                f"{what} precisa de {calls} chamadas e só cabem {max(room, 0)}: nada foi enviado. {why}"))

    def _ensure_client(self):
        """Ensure HTTP client is initialized. Every request passes here, so the API switch is here too."""
        if not api_enabled():
            raise RuntimeError(API_OFF)
        room, why = self._room()
        if room - self.held <= 0:
            raise RuntimeError(why)
        self.sent += 1  # before the answer, so that parallel requests cannot pass the limit
        if self._client is None:
            # Create client if not using context manager (backwards compatibility)
            self._client = httpx.AsyncClient(timeout=90.0)
            self._own_client = True

    def _get_auth_header(self) -> str:
        """Generate Basic Auth header from credentials.

        Returns:
            Authorization header value
        """
        auth_string = f"{self.credentials.access_key}:{self.credentials.secret_key}"
        encoded = base64.b64encode(auth_string.encode()).decode()
        return f"Basic {encoded}"

    def _sanitize_for_logging(self, data: Any, max_length: int = 200) -> str:
        """Sanitize sensitive data for logging.

        Args:
            data: Data to sanitize
            max_length: Maximum length of output string

        Returns:
            Sanitized string safe for logging
        """
        if isinstance(data, dict):
            sanitized = {}
            for k, v in data.items():
                if k.lower() in {
                    "authorization",
                    "api_key",
                    "secret",
                    "password",
                    "token",
                    "access_key",
                    "secret_key",
                }:
                    sanitized[k] = "***REDACTED***"
                else:
                    sanitized[k] = v
            return str(sanitized)[:max_length]

        result = str(data)
        if len(result) > max_length:
            return result[:max_length] + "... (truncated)"
        return result

    def _redact_secrets(self, text: str) -> str:
        """Strip any echo of the credentials or the auth header from text."""
        for secret in (
            self._get_auth_header().split(" ", 1)[1],
            self.credentials.secret_key,
            self.credentials.access_key,
        ):
            if secret:
                text = text.replace(secret, "***REDACTED***")
        return text

    def _check_response(self, response: Any, method: str, url: str) -> None:
        """Raise on HTTP errors, logging and attaching the response body.

        httpx's default message carries only the status line; the body is
        where Onshape says what was wrong. Request headers are never logged.
        """
        self.answered += 1
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            try:
                body: Any = response.json()
            except Exception:
                body = response.text
            body_text = self._redact_secrets(self._sanitize_for_logging(body, max_length=2000))
            logger.error(f"{method} {url} failed with status {response.status_code}: {body_text}")
            limit = f" | {_rate_limit_text(response)}" if response.status_code == 429 else ""
            if response.status_code == 402:
                limit = " | The annual limit of API calls is spent. See get_api_usage."
            raise httpx.HTTPStatusError(
                f"{e}{limit} | response body: {body_text}", request=e.request, response=e.response
            ) from e
        record_call()

    @contextmanager
    def version_read(
        self,
        document_id: str,
        version_id: str,
        link_document_id: Optional[str] = None,
        kind: str = "v",
    ) -> Iterator[None]:
        """Within this block, requests on `document_id` read `version_id` instead of a workspace.

        Paths built as /d/{did}/w/<anything> become /d/{did}/v/{version_id}, and
        `kind="m"` reads a microversion (/m/) the same way. `linkDocumentId` is added so a version referenced by a public document can be
        read through that document's sharing. Only GETs and FeatureScript evaluation
        are allowed: versions are immutable and the source must stay read-only.
        """
        if kind not in ("v", "m"):
            raise ValueError(f"kind must be 'v' or 'm'; got {kind!r}")
        token = _version_read.set((document_id, version_id, link_document_id, kind))
        try:
            yield
        finally:
            _version_read.reset(token)

    def in_version_read(self) -> bool:
        """True inside a `version_read` block."""
        return _version_read.get() is not None

    def _apply_version_read(
        self, method: str, path: str, params: Optional[Dict[str, Any]]
    ) -> Tuple[str, Optional[Dict[str, Any]]]:
        scope = _version_read.get()
        if scope is None:
            return path, params
        document_id, version_id, link_document_id, kind = scope
        if method != "GET" and not path.endswith("/featurescript"):
            raise PermissionError(f"{method} {path} refused: version reads are read-only")
        if method != "GET" and link_document_id:
            # Live probe: Onshape answers 403 for FS eval through linkDocumentId.
            raise PermissionError(
                f"{method} {path} refused: FeatureScript eval is not available through linkDocumentId"
            )
        new_path, n = re.subn(
            rf"/d/{re.escape(document_id)}/w/[^/]+", f"/d/{document_id}/{kind}/{version_id}", path
        )
        if n and link_document_id:
            params = {**(params or {}), "linkDocumentId": link_document_id}
        return new_path, params

    async def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Make a GET request to Onshape API.

        Args:
            path: API endpoint path (e.g., "/api/v9/documents")
            params: Query parameters

        Returns:
            JSON response data
        """
        path, params = self._apply_version_read("GET", path, params)
        known = recall(path, params)
        if known is not None:
            return known
        changes = self._changes
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
            "Accept": "application/json;charset=UTF-8; qs=0.09",
        }

        self._ensure_client()
        logger.debug(f"GET {url} with params: {self._sanitize_for_logging(params)}")
        response = await self._client.get(url, params=params, headers=headers)
        if response.status_code == 429:
            # Rate limited: GETs are safe to repeat once. POSTs do not retry (duplicate
            # features), except a FeatureScript evaluation, which only reads.
            wait = min(_retry_after(response), 10.0)
            logger.warning(f"GET {url} returned 429; retrying once in {wait}s")
            await asyncio.sleep(wait)
            response = await self._client.get(url, params=params, headers=headers)
        self._check_response(response, "GET", url)
        result = response.json()
        if self._changes == changes:
            remember(result, path, params)
        logger.debug(f"GET {url} response: {self._sanitize_for_logging(result, max_length=500)}")
        return result

    async def get_raw(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        follow_redirects: bool = True,
    ) -> bytes:
        """Make a GET request that returns the raw response body.

        Used for binary payloads such as translation downloads and thumbnails
        where the response is not JSON.

        Args:
            path: API endpoint path
            params: Query parameters
            follow_redirects: Whether to follow 302s (Onshape often redirects
                external-data downloads to a signed URL)

        Returns:
            Raw response bytes
        """
        path, params = self._apply_version_read("GET", path, params)
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
        }

        self._ensure_client()
        logger.debug(f"GET (raw) {url} with params: {self._sanitize_for_logging(params)}")
        response = await self._client.get(
            url, params=params, headers=headers, follow_redirects=follow_redirects
        )
        self._check_response(response, "GET", url)
        logger.debug(f"GET (raw) {url} returned {len(response.content)} bytes")
        return response.content

    async def post(
        self,
        path: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Make a POST request to Onshape API.

        Args:
            path: API endpoint path
            data: JSON body data
            params: Query parameters

        Returns:
            JSON response data
        """
        path, params = self._apply_version_read("POST", path, params)
        if path.endswith("/featurescript"):  # it only reads
            known = recall(path, params, data)
            if known is not None:
                return known
            changes = self._changes
            result = await self._post(path, data, params)
            if self._changes == changes:
                remember(result, path, params, data)
            return result
        self.writes += 1
        self._changes += 1
        try:
            return await self._post(path, data, params)
        finally:  # also after an error: a request that times out may have changed the model
            self._changes += 1
            forget(path)

    async def _post(self, path: str, data: Optional[Dict[str, Any]], params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
            "Accept": "application/json;charset=UTF-8; qs=0.09",
            "Content-Type": "application/json;charset=UTF-8; qs=0.09",
        }

        self._ensure_client()
        logger.debug(f"POST {url} with params: {self._sanitize_for_logging(params)}")
        logger.debug(f"POST {url} data: {self._sanitize_for_logging(data, max_length=1000)}")
        response = await self._client.post(url, json=data, params=params, headers=headers)
        if response.status_code == 429 and path.endswith("/featurescript"):
            wait = _retry_after(response, default=2.0)
            if wait <= 10:
                logger.warning(f"POST {url} returned 429; retrying once in {wait}s")
                await asyncio.sleep(wait)
                response = await self._client.post(url, json=data, params=params, headers=headers)
        self._check_response(response, "POST", url)
        if not response.content:
            logger.debug(f"POST {url} returned empty body (status {response.status_code})")
            return {}
        result = response.json()
        logger.debug(f"POST {url} response: {self._sanitize_for_logging(result, max_length=500)}")
        return result

    async def delete(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Make a DELETE request to Onshape API.

        Args:
            path: API endpoint path
            params: Query parameters

        Returns:
            JSON response data
        """
        path, params = self._apply_version_read("DELETE", path, params)
        self.writes += 1
        self._changes += 1
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": self._get_auth_header(),
            "Accept": "application/json;charset=UTF-8; qs=0.09",
        }

        self._ensure_client()
        try:
            response = await self._client.delete(url, params=params, headers=headers)
        finally:
            self._changes += 1
            forget(path)
        self._check_response(response, "DELETE", url)
        if not response.content:
            return {}
        return response.json()

    async def close(self):
        """Close the HTTP client and clean up resources."""
        if self._client and self._own_client:
            await self._client.aclose()
            self._client = None
