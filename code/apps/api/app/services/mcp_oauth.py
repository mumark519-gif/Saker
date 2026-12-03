"""Sign-in (OAuth 2.1) for remote MCP servers, as the MCP authorization spec describes.

Flow, all done by the Saker API so tokens never reach the browser:

1. Discovery. Ask the MCP server for its Protected Resource Metadata (RFC 9728), found through the
   ``WWW-Authenticate`` header of a 401 or the well-known path. It names the authorization server.
   Then read the authorization server's metadata (RFC 8414, with the OpenID fallback). Servers built
   for the 2025-03-26 spec have no resource metadata: the authorization server is then the MCP
   server's own origin, with the default /authorize, /token and /register endpoints.
2. Registration. Use Dynamic Client Registration (RFC 7591) when offered; otherwise the user gives a
   client ID (and secret, if the service issued one).
3. Authorization code with PKCE (S256), a ``state`` bound to the server row, and the ``resource``
   parameter (RFC 8707) on both the authorize and token requests.
4. Tokens are stored encrypted on the server row, sent as ``Authorization: Bearer`` and refreshed
   shortly before they expire (refresh tokens rotate when the server rotates them).

Every outbound request goes through the same private-network check as MCP traffic.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
import uuid
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse

import httpx

from app.config import get_settings
from app.security import decrypt_secret, encrypt_secret
from app.services.mcp_policy import McpPolicyError, check_url

PENDING_TTL_SECONDS = 600
REFRESH_MARGIN_SECONDS = 60
CLIENT_NAME = "Saker"


class McpOAuthError(RuntimeError):
    """A sign-in problem with a message that is safe to show the user."""

    def __init__(self, message: str, code: str = "oauth_failed"):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------------------------


def redirect_uri() -> str:
    return get_settings().api_base_url.rstrip("/") + "/api/mcp/oauth/callback"


def canonical_resource(url: str) -> str:
    """RFC 8707 resource: lowercase scheme and host, no fragment, no trailing slash."""
    p = urlparse(url.strip())
    path = p.path.rstrip("/") if p.path not in {"", "/"} else ""
    return urlunparse((p.scheme.lower(), p.netloc.lower(), path, "", p.query, ""))


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _safe(url: str) -> str:
    try:
        return check_url(url)
    except McpPolicyError as exc:
        raise McpOAuthError(str(exc)) from exc


def _client() -> httpx.Client:
    return httpx.Client(timeout=20.0, follow_redirects=False)


def _get_json(client: httpx.Client, url: str) -> dict[str, Any] | None:
    try:
        resp = client.get(_safe(url), headers={"accept": "application/json"})
    except McpOAuthError:
        raise
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def parse_www_authenticate(header: str | None) -> dict[str, str]:
    """Pull auth-params (resource_metadata, scope, error) out of a Bearer challenge."""
    out: dict[str, str] = {}
    for key, quoted, bare in re.findall(r'([A-Za-z_]+)\s*=\s*(?:"([^"]*)"|([^\s,]+))', header or ""):
        out[key.lower()] = quoted if quoted else bare
    return out


def _well_known(url: str, suffix: str, *, insert: bool = True) -> str:
    """https://h/path + suffix → https://h/.well-known/<suffix>/path (RFC 8414/9728 style),
    or https://h/path/.well-known/<suffix> (the OpenID style) when insert=False."""
    p = urlparse(url)
    path = p.path.rstrip("/")
    if insert:
        new_path = f"/.well-known/{suffix}{path}"
    else:
        new_path = f"{path}/.well-known/{suffix}"
    return urlunparse((p.scheme, p.netloc, new_path, "", "", ""))


def _origin(url: str) -> str:
    p = urlparse(url)
    return urlunparse((p.scheme, p.netloc, "", "", "", ""))


# --------------------------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------------------------


def _challenge(client: httpx.Client, server_url: str) -> dict[str, str]:
    """Send an unauthenticated initialize to read the server's WWW-Authenticate challenge."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "saker-ai", "version": "1.0.0"}},
    }
    try:
        resp = client.post(
            _safe(server_url),
            json=body,
            headers={"content-type": "application/json", "accept": "application/json, text/event-stream"},
        )
    except McpOAuthError:
        raise
    except httpx.HTTPError:
        return {}
    if resp.status_code != 401:
        return {}
    return parse_www_authenticate(resp.headers.get("www-authenticate"))


def discover(server_url: str) -> dict[str, Any]:
    """Find the authorization server and its endpoints for an MCP server URL."""
    with _client() as client:
        challenge = _challenge(client, server_url)
        prm: dict[str, Any] | None = None
        candidates = []
        if challenge.get("resource_metadata"):
            candidates.append(challenge["resource_metadata"])
        candidates += [
            _well_known(server_url, "oauth-protected-resource"),
            _origin(server_url) + "/.well-known/oauth-protected-resource",
        ]
        for url in dict.fromkeys(candidates):
            prm = _get_json(client, url)
            if prm:
                break

        if prm and prm.get("resource") and _origin(canonical_resource(str(prm["resource"]))) != _origin(canonical_resource(server_url)):
            # RFC 9728 §3.3: metadata for a different site must not be trusted.
            raise McpOAuthError("This server's sign-in settings point to a different site, so Saker won't use them.")
        issuer: str | None = None
        if prm and prm.get("authorization_servers"):
            issuer = str(prm["authorization_servers"][0])
        legacy = issuer is None
        if legacy:
            issuer = _origin(server_url)

        meta: dict[str, Any] | None = None
        assert issuer
        for url in dict.fromkeys(
            [
                _well_known(issuer, "oauth-authorization-server"),
                _well_known(issuer, "openid-configuration"),
                _well_known(issuer, "openid-configuration", insert=False),
            ]
        ):
            meta = _get_json(client, url)
            if meta:
                break

    if not meta:
        if not legacy:
            raise McpOAuthError("Couldn't read the sign-in settings of this service.")
        # 2025-03-26 servers: default endpoints on the MCP server's origin.
        meta = {
            "issuer": issuer,
            "authorization_endpoint": issuer + "/authorize",
            "token_endpoint": issuer + "/token",
            "registration_endpoint": issuer + "/register",
        }
    if not meta.get("authorization_endpoint") or not meta.get("token_endpoint"):
        raise McpOAuthError("This service's sign-in settings are incomplete.")
    methods = meta.get("code_challenge_methods_supported")
    if isinstance(methods, list) and methods and "S256" not in methods:
        raise McpOAuthError("This service doesn't support secure sign-in (PKCE), so Saker can't use it.")

    scope = challenge.get("scope")
    if not scope and prm and isinstance(prm.get("scopes_supported"), list):
        scope = " ".join(str(s) for s in prm["scopes_supported"]) or None
    return {
        "issuer": issuer,
        "authorization_endpoint": str(meta["authorization_endpoint"]),
        "token_endpoint": str(meta["token_endpoint"]),
        "registration_endpoint": meta.get("registration_endpoint"),
        "token_endpoint_auth_methods": meta.get("token_endpoint_auth_methods_supported") or [],
        "scope": scope,
        "resource": canonical_resource(str((prm or {}).get("resource") or server_url)),
    }


def register_client(discovered: dict[str, Any]) -> dict[str, Any]:
    endpoint = discovered.get("registration_endpoint")
    if not endpoint:
        raise McpOAuthError(
            "This service doesn't let apps register on their own. Create an app in the service's developer "
            f"settings with the callback address {redirect_uri()}, then enter its client ID here.",
            code="client_id_required",
        )
    body: dict[str, Any] = {
        "client_name": CLIENT_NAME,
        "redirect_uris": [redirect_uri()],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    if discovered.get("scope"):
        body["scope"] = discovered["scope"]
    with _client() as client:
        try:
            resp = client.post(_safe(str(endpoint)), json=body, headers={"accept": "application/json"})
        except httpx.HTTPError as exc:
            raise McpOAuthError("Couldn't reach the service to register Saker.") from exc
    if resp.status_code not in {200, 201}:
        raise McpOAuthError(
            f"The service refused to register Saker (HTTP {resp.status_code}). Enter a client ID instead.",
            code="client_id_required",
        )
    data = resp.json()
    if not data.get("client_id"):
        raise McpOAuthError("The service registered Saker but didn't return a client ID.")
    return {
        "client_id": str(data["client_id"]),
        "client_secret": data.get("client_secret"),
        "auth_method": data.get("token_endpoint_auth_method") or ("client_secret_post" if data.get("client_secret") else "none"),
    }


# --------------------------------------------------------------------------------------------
# Stored state (encrypted JSON on McpServer.oauth_encrypted)
# --------------------------------------------------------------------------------------------


def load(row: Any) -> dict[str, Any]:
    raw = getattr(row, "oauth_encrypted", None)
    if not raw:
        return {}
    try:
        data = json.loads(decrypt_secret(raw))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save(row: Any, data: dict[str, Any] | None) -> None:
    row.oauth_encrypted = encrypt_secret(json.dumps(data)) if data else None


def is_signed_in(row: Any) -> bool:
    return bool(load(row).get("access_token"))


def public_state(row: Any) -> dict[str, Any]:
    data = load(row)
    return {
        "signed_in": bool(data.get("access_token")),
        "can_refresh": bool(data.get("refresh_token")),
        "issuer": data.get("issuer"),
    }


# --------------------------------------------------------------------------------------------
# The flow
# --------------------------------------------------------------------------------------------


def start(row: Any, *, client_id: str | None = None, client_secret: str | None = None) -> str:
    """Prepare sign-in for a server row and return the URL to send the browser to."""
    if row.transport not in {"http", "sse"} or not row.url:
        raise McpOAuthError("Only servers added by web address can use sign-in.")
    data = load(row)
    discovered = discover(row.url)
    same_issuer = data.get("issuer") == discovered["issuer"]
    if client_id:
        client = {
            "client_id": client_id.strip(),
            "client_secret": (client_secret or "").strip() or None,
            "auth_method": "client_secret_post" if (client_secret or "").strip() else "none",
        }
    elif same_issuer and data.get("client", {}).get("client_id"):
        client = data["client"]  # reuse an earlier registration
    else:
        client = register_client(discovered)

    verifier, challenge = _pkce()
    nonce = secrets.token_urlsafe(24)
    state = f"{row.id}.{nonce}"
    data.update(
        {
            "issuer": discovered["issuer"],
            "token_endpoint": discovered["token_endpoint"],
            "auth_methods": discovered["token_endpoint_auth_methods"],
            "resource": discovered["resource"],
            "scope": discovered["scope"],
            "client": client,
            "pending": {"state_hash": _hash(nonce), "verifier": verifier, "expires_at": time.time() + PENDING_TTL_SECONDS},
        }
    )
    save(row, data)
    params = {
        "response_type": "code",
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri(),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "resource": discovered["resource"],
    }
    if discovered["scope"]:
        params["scope"] = discovered["scope"]
    endpoint = _safe(discovered["authorization_endpoint"])
    joiner = "&" if urlparse(endpoint).query else "?"
    return endpoint + joiner + urlencode(params)


def server_id_from_state(state: str) -> uuid.UUID:
    try:
        return uuid.UUID(state.split(".", 1)[0])
    except (ValueError, AttributeError) as exc:
        raise McpOAuthError("That sign-in link isn't valid. Start again from Saker.") from exc


def _token_request(data: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    client = data.get("client") or {}
    form = {**form, "client_id": client.get("client_id", "")}
    auth = None
    if client.get("client_secret"):
        if client.get("auth_method") == "client_secret_basic":
            auth = (client["client_id"], client["client_secret"])
        else:
            form["client_secret"] = client["client_secret"]
    with _client() as http:
        try:
            resp = http.post(
                _safe(data["token_endpoint"]), data=form, auth=auth, headers={"accept": "application/json"}
            )
        except httpx.HTTPError as exc:
            raise McpOAuthError("Couldn't reach the service to finish sign-in.") from exc
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    if resp.status_code != 200 or not payload.get("access_token"):
        reason = payload.get("error_description") or payload.get("error") or f"HTTP {resp.status_code}"
        raise McpOAuthError(f"The service didn't accept the sign-in: {reason}", code=str(payload.get("error") or "oauth_failed"))
    return payload


def _store_tokens(data: dict[str, Any], payload: dict[str, Any]) -> None:
    data["access_token"] = payload["access_token"]
    if payload.get("refresh_token"):
        data["refresh_token"] = payload["refresh_token"]  # rotated tokens replace the old one
    expires_in = payload.get("expires_in")
    data["expires_at"] = time.time() + float(expires_in) if expires_in else None
    if payload.get("scope"):
        data["granted_scope"] = payload["scope"]


def finish(row: Any, state: str, code: str) -> None:
    data = load(row)
    pending = data.get("pending") or {}
    nonce = state.split(".", 1)[1] if "." in state else ""
    if not pending or not secrets.compare_digest(pending.get("state_hash", ""), _hash(nonce)):
        raise McpOAuthError("That sign-in link isn't valid. Start again from Saker.")
    if time.time() > float(pending.get("expires_at") or 0):
        raise McpOAuthError("Sign-in took too long. Start again from Saker.")
    payload = _token_request(
        data,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri(),
            "code_verifier": pending["verifier"],
            "resource": data.get("resource") or "",
        },
    )
    data.pop("pending", None)
    _store_tokens(data, payload)
    save(row, data)


def access_token(row: Any, *, force_refresh: bool = False) -> str | None:
    """A valid access token for the row, refreshing it if needed. Updates the row (caller commits)."""
    data = load(row)
    token = data.get("access_token")
    if not token:
        return None
    expires_at = data.get("expires_at")
    expiring = bool(expires_at) and time.time() > float(expires_at) - REFRESH_MARGIN_SECONDS
    if not (force_refresh or expiring):
        return token
    if not data.get("refresh_token"):
        if force_refresh or (expires_at and time.time() > float(expires_at)):
            data.pop("access_token", None)
            save(row, data)
            return None
        return token
    try:
        payload = _token_request(
            data,
            {"grant_type": "refresh_token", "refresh_token": data["refresh_token"], "resource": data.get("resource") or ""},
        )
    except McpOAuthError:
        # Refresh token revoked or expired: the user has to sign in again.
        for key in ("access_token", "refresh_token", "expires_at"):
            data.pop(key, None)
        save(row, data)
        return None
    _store_tokens(data, payload)
    save(row, data)
    return data["access_token"]


def sign_out(row: Any) -> None:
    data = load(row)
    for key in ("access_token", "refresh_token", "expires_at", "granted_scope", "pending"):
        data.pop(key, None)
    save(row, data)  # keep the client registration so signing in again is quick
