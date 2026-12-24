"""Google Drive v3 REST calls, only inside the hidden app folder (`appDataFolder`, BLUEPRINT 24.4).

Plain httpx, so tests use httpx.MockTransport (no network, AGENTS.md hard rule 8). Files in the app
folder cannot be trashed; delete is permanent.
"""

from __future__ import annotations

import json
import secrets as pysecrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Self

import httpx

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
FILE_FIELDS = "id,name,size,modifiedTime"
MAX_UPLOAD = 5 * 1024 * 1024  # multipart upload limit
TIMEOUT = 60.0


class DriveError(RuntimeError):
    def __init__(self, status: int, reason: str, message: str):
        super().__init__(message)
        self.status = status
        self.reason = reason


class DriveFull(DriveError):
    """HTTP 403 storageQuotaExceeded: the user's Drive is full."""


class Unauthorized(DriveError):
    """HTTP 401: the access token is not accepted."""


@dataclass(frozen=True)
class File:
    id: str
    name: str
    size: int
    modified: str  # RFC 3339, as Drive returns it


def _file(d: dict) -> File:
    return File(d["id"], d.get("name", ""), int(d.get("size") or 0), d.get("modifiedTime", ""))


class Drive:
    """`token` returns a valid access token (google_cloud.access_token in the app, a stub in tests)."""

    def __init__(self, token: Callable[[], str], transport: httpx.BaseTransport | None = None):
        self._token = token
        self._http = httpx.Client(transport=transport, timeout=TIMEOUT)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._token()}", **kw.pop("headers", {})}
        res = self._http.request(method, url, headers=headers, **kw)
        if res.status_code < 400:
            return res
        reason, message = "", f"HTTP {res.status_code}"
        try:
            err = res.json().get("error", {})
            if isinstance(err, dict):
                message = err.get("message") or message
                errors = err.get("errors") or []
                reason = (errors[0].get("reason") if errors else "") or err.get("status", "")
        except (ValueError, AttributeError):
            pass
        if res.status_code == 403 and reason == "storageQuotaExceeded":
            raise DriveFull(403, reason, "Your Google Drive is full.")
        if res.status_code == 401:
            raise Unauthorized(401, reason, "Google did not accept the sign-in.")
        raise DriveError(res.status_code, reason, f"Google Drive error: {message}")

    def about(self) -> dict:
        return self._request("GET", f"{API}/about",
                             params={"fields": "user(displayName,emailAddress),storageQuota(limit,usage)"}).json()

    def files(self) -> list[File]:
        out: list[File] = []
        params = {"spaces": "appDataFolder", "pageSize": 1000, "fields": f"nextPageToken,files({FILE_FIELDS})"}
        while True:
            body = self._request("GET", f"{API}/files", params=params).json()
            out.extend(_file(f) for f in body.get("files", []))
            if not body.get("nextPageToken"):
                return out
            params["pageToken"] = body["nextPageToken"]

    def create(self, name: str, data: bytes, mime: str) -> File:
        """Create a file in the app folder with one multipart upload."""
        if len(data) > MAX_UPLOAD:
            raise DriveError(413, "tooLarge", f"{name} is larger than 5 MB and was not uploaded.")
        boundary = pysecrets.token_hex(16)
        meta = json.dumps({"name": name, "parents": ["appDataFolder"], "mimeType": mime}).encode()
        body = b"".join([
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(), meta,
            f"\r\n--{boundary}\r\nContent-Type: {mime}\r\n\r\n".encode(), data,
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        res = self._request("POST", f"{UPLOAD}/files", params={"uploadType": "multipart", "fields": FILE_FIELDS},
                            content=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})
        return _file(res.json())

    def download(self, file_id: str) -> bytes:
        return self._request("GET", f"{API}/files/{file_id}", params={"alt": "media"}).content

    def delete(self, file_id: str) -> None:
        try:
            self._request("DELETE", f"{API}/files/{file_id}")
        except DriveError as e:
            if e.status != 404:  # already gone is fine
                raise
