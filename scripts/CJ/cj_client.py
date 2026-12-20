"""Shared CJ Dropshipping API client — auth + requests in Python.

Design:
  - Auth is lazy and embedded: callers never manage tokens themselves.
  - Tokens persist to scripts/CJ/sourcing_output/.cj-tokens.json so every script
    invocation shares one account session.
  - State machine: use stored access token if healthy (> 3-day margin) ->
    refreshAccessToken(refreshToken) -> getAccessToken(apiKey) as fallback.
  - One retry on auth failure (1600001 / HTTP 401): force-refresh, retry once.
  - CJ rate limit is 1 QPS across endpoints — the client throttles to >= 1.1s.
  - Tokens/apiKey are redacted from all output and errors.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from dotenv import load_dotenv
import requests

BASE = "https://developers.cjdropshipping.com/api2.0/v1"
STORE_PATH = Path("scripts/CJ/sourcing_output/.cj-tokens.json")
ACCESS_MARGIN_MS = 3 * 24 * 60 * 60 * 1000  # 3 days in ms
MIN_REQUEST_GAP_MS = 1100  # 1.1 seconds

def load_env():
    env_path = Path(".env")
    if env_path.exists():
        load_dotenv(dotenv_path=env_path)

def get_api_key():
    load_env()
    return os.getenv("CJ_API_KEY")

def read_store():
    try:
        if STORE_PATH.exists():
            return json.loads(STORE_PATH.read_text("utf-8"))
    except Exception:
        pass
    return None

def write_store(data):
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(json.dumps(data, indent=2), "utf-8")

_runtime_secrets = {}

def redact(text):
    if not isinstance(text, str):
        return text
    out = text
    secrets = [
        os.getenv("CJ_API_KEY"),
        _runtime_secrets.get("accessToken"),
        _runtime_secrets.get("refreshToken"),
    ]
    for s in secrets:
        if s and len(s) >= 8:
            out = out.replace(s, "[REDACTED]")
    return out

_last_request_at = 0

def throttle():
    global _last_request_at
    now = time.time() * 1000
    elapsed = now - _last_request_at
    wait = MIN_REQUEST_GAP_MS - elapsed
    if wait > 0:
        time.sleep(wait / 1000.0)
    _last_request_at = time.time() * 1000

def raw_request(pathname, method="GET", body=None, token=None, params=None):
    throttle()
    url = BASE + pathname
    headers = {"Content-Type": "application/json"}
    if token:
        headers["CJ-Access-Token"] = token

    try:
        if method == "GET":
            res = requests.get(url, headers=headers, params=params, timeout=30)
        elif method == "POST":
            res = requests.post(url, headers=headers, json=body, params=params, timeout=30)
        else:
            raise ValueError(f"Unsupported method {method}")
    except Exception as e:
        raise RuntimeError(f"CJ request failed (network): {redact(str(e))}")

    try:
        json_data = res.json()
    except Exception:
        raise RuntimeError(f"CJ request failed: HTTP {res.status_code} (non-JSON response)")

    code = str(json_data.get("code", res.status_code))
    if res.status_code == 401 or code == "1600001":
        err = RuntimeError(f"CJ auth error: code={code} {redact(str(json_data.get('message', '')))}")
        err.code = code
        err.authError = True
        raise err

    if code != "200" and code != "0":
        err = RuntimeError(f"CJ API error: code={code} {redact(str(json_data.get('message', '')))} requestId={json_data.get('requestId', '')}")
        err.code = code
        raise err

    return json_data

def parse_expiry(s):
    if not s:
        return None
    try:
        # ISO format parsing
        from datetime import datetime
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return int(dt.timestamp() * 1000)
    except Exception:
        return None

def normalize_token(data):
    return {
        "openId": data.get("openId"),
        "accessToken": data.get("accessToken"),
        "accessTokenExpiryDate": data.get("accessTokenExpiryDate"),
        "refreshToken": data.get("refreshToken"),
        "refreshTokenExpiryDate": data.get("refreshTokenExpiryDate"),
        "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

def get_access_token():
    apiKey = get_api_key()
    if not apiKey:
        raise RuntimeError("Missing CJ_API_KEY in .env")
    json_res = raw_request("/authentication/getAccessToken", method="POST", body={"apiKey": apiKey})
    store = normalize_token(json_res.get("data", {}))
    if not store["accessToken"]:
        raise RuntimeError("CJ getAccessToken returned no accessToken")
    _runtime_secrets["accessToken"] = store["accessToken"]
    _runtime_secrets["refreshToken"] = store["refreshToken"]
    write_store(store)
    return store

def refresh_access_token():
    store = read_store()
    if not store or not store.get("refreshToken"):
        raise RuntimeError("No refresh token stored — run reauth")
    json_res = raw_request("/authentication/refreshAccessToken", method="POST", body={"refreshToken": store["refreshToken"]})
    updated = normalize_token(json_res.get("data", {}))
    if not updated["accessToken"]:
        raise RuntimeError("CJ refreshAccessToken returned no accessToken")
    updated["openId"] = updated.get("openId") or store.get("openId")
    _runtime_secrets["accessToken"] = updated["accessToken"]
    _runtime_secrets["refreshToken"] = updated["refreshToken"]
    write_store(updated)
    return updated

def logout():
    store = read_store()
    if not store or not store.get("accessToken"):
        raise RuntimeError("No access token stored")
    raw_request("/authentication/logout", method="POST", token=store["accessToken"])
    if STORE_PATH.exists():
        STORE_PATH.unlink()
    return True

_inflight = None

def ensure_access_token(force=False):
    store = read_store()
    now = int(time.time() * 1000)
    access_left = (parse_expiry(store.get("accessTokenExpiryDate")) or 0) - now if store else 0
    refresh_left = (parse_expiry(store.get("refreshTokenExpiryDate")) or 0) - now if store else 0

    if not force and store and store.get("accessToken") and access_left > ACCESS_MARGIN_MS:
        return store

    if store and store.get("refreshToken") and refresh_left > 0:
        try:
            return refresh_access_token()
        except Exception as e:
            if getattr(e, "authError", False) or getattr(e, "code", None) == "1600003":
                pass
            else:
                raise e
    return get_access_token()

def cj_request(pathname, method="GET", body=None, params=None, retried=False):
    store = ensure_access_token()
    try:
        return raw_request(pathname, method=method, body=body, params=params, token=store["accessToken"])
    except Exception as e:
        if getattr(e, "authError", False) and not retried:
            ensure_access_token(force=True)
            return cj_request(pathname, method=method, body=body, params=params, retried=True)
        raise e

def token_health(store):
    now = int(time.time() * 1000)
    def days(t):
        if not t:
            return None
        return max(0, round((t - now) / 86400000))
    return {
        "openId": store.get("openId") if store else None,
        "accessTokenSet": bool(store and store.get("accessToken")),
        "accessDaysLeft": days(parse_expiry(store.get("accessTokenExpiryDate") if store else None)),
        "refreshDaysLeft": days(parse_expiry(store.get("refreshTokenExpiryDate") if store else None)),
        "accessTokenExpiryDate": store.get("accessTokenExpiryDate") if store else None,
        "refreshTokenExpiryDate": store.get("refreshTokenExpiryDate") if store else None,
        "fetchedAt": store.get("fetchedAt") if store else None,
    }

def init_cj_client():
    load_env()

def read_stored_tokens():
    return read_store()


# Aliases for compatibility
initCjClient = init_cj_client
cjRequest = cj_request
getAccessToken = get_access_token
refreshAccessToken = refresh_access_token
readStoredTokens = read_stored_tokens
tokenHealth = token_health
