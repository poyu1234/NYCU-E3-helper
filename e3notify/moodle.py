from __future__ import annotations

import time
from typing import Any

import requests


class MoodleError(Exception):
    def __init__(self, message: str, errorcode: str = ""):
        super().__init__(f"{message} ({errorcode})" if errorcode else message)
        self.errorcode = errorcode


def _flatten(prefix: str, value: Any, out: dict[str, Any]) -> None:
    """Moodle REST wants arrays/objects as courseids[0]=1, options[0][name]=x."""
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(f"{prefix}[{k}]", v, out)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _flatten(f"{prefix}[{i}]", v, out)
    elif isinstance(value, bool):
        out[prefix] = int(value)
    elif value is not None:
        out[prefix] = value


class MoodleClient:
    def __init__(self, base_url: str, token: str, timeout: float = 30):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "e3notify/1.0"

    @classmethod
    def login(cls, base_url: str, username: str, password: str, timeout: float = 30) -> "MoodleClient":
        for attempt in range(3):
            try:
                resp = requests.post(
                    f"{base_url.rstrip('/')}/login/token.php",
                    data={"username": username, "password": password, "service": "moodle_mobile_app"},
                    timeout=timeout,
                )
                break
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 2:
                    raise
                time.sleep(20)  # right after the Mac wakes from sleep the network is often not up yet
        resp.raise_for_status()
        data = resp.json()
        if "token" not in data:
            raise MoodleError(data.get("error", "login failed"), data.get("errorcode", ""))
        return cls(base_url, data["token"], timeout)

    def call(self, wsfunction: str, **params: Any) -> Any:
        payload: dict[str, Any] = {}
        for k, v in params.items():
            _flatten(k, v, payload)
        resp = self.session.post(
            f"{self.base_url}/webservice/rest/server.php",
            params={"wstoken": self.token, "wsfunction": wsfunction, "moodlewsrestformat": "json"},
            data=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict) and "exception" in data:
            raise MoodleError(data.get("message", "unknown error"), data.get("errorcode", ""))
        return data
