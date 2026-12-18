"""YouTube write actions (BLUEPRINT section 9.3). Moved from collectors/youtube.apply_change.

Every call needs the write scope (youtube.force-ssl) and costs 50 Data API units."""

from __future__ import annotations

import datetime as dt
import mimetypes
from pathlib import Path

import httpx
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from analyst import paths
from analyst.actions.base import ALREADY_CHANGED, ActionError, ApplyResult
from analyst.collectors import youtube as yt

TITLE_MAX = 100
DESCRIPTION_MAX_BYTES = 5000
TAGS_MAX = 500
THUMBNAIL_MAX_BYTES = 2 * 1024 * 1024
SNIPPET_KEYS = ("title", "description", "categoryId", "tags", "defaultLanguage", "defaultAudioLanguage")


def first_paragraph(description: str | None) -> str:
    return (description or "").split("\n\n", 1)[0]


def _norm_tags(value: str | None) -> str:
    return ", ".join(t.strip() for t in (value or "").split(",") if t.strip())


def check_value(kind: str, value: str) -> str:
    """YouTube's limits; returns the cleaned value or raises ActionError."""
    v = value.strip()
    if kind == "title":
        if not v or len(v) > TITLE_MAX or "<" in v or ">" in v:
            raise ActionError(f"A title needs 1-{TITLE_MAX} characters, without < or >.")
    elif kind == "description":
        if not v or len(v.encode()) > DESCRIPTION_MAX_BYTES:
            raise ActionError(f"The description opening needs 1-{DESCRIPTION_MAX_BYTES} bytes.")
    elif kind == "tags":
        v = _norm_tags(v)
        if len(v.replace(", ", ",")) > TAGS_MAX:
            raise ActionError(f"Tags together may be at most {TAGS_MAX} characters.")
    elif kind == "comment_reply" and (not v or len(v) > 10000):
        raise ActionError("A reply needs 1-10,000 characters.")
    return v


def _http_error(e: HttpError) -> ActionError:
    if e.resp.status in (401, 403):
        return ActionError("YouTube write permission not granted yet. In Settings > Accounts > YouTube, press "
                           "Allow applying approved changes.")
    return ActionError(f"YouTube error {e.resp.status}: {yt.describe_error(e)}")


class YouTubeExecutor:
    platform = "youtube"
    supported = frozenset({"title", "description", "tags", "thumbnail", "comment_reply", "playlist"})
    revertible = frozenset({"title", "description", "tags", "thumbnail", "playlist"})

    def __init__(self, service=None, downloader=None):
        self._service = service
        self.download = downloader or _download

    @property
    def api(self):
        if self._service is None:
            self._service = build("youtube", "v3", credentials=yt.stored_credentials(), cache_discovery=False)
        return self._service

    # ---- reading ----------------------------------------------------------
    def _snippet(self, video_id: str) -> dict:
        items = self.api.videos().list(part="snippet", id=video_id).execute().get("items", [])
        if not items:
            raise ActionError("Video not found on YouTube.")
        return items[0]["snippet"]

    def current_value(self, post_id: str, kind: str) -> str | None:
        s = self._snippet(post_id)
        return {"title": s.get("title"), "description": first_paragraph(s.get("description")),
                "tags": ", ".join(s.get("tags", []))}.get(kind)

    # ---- writing ----------------------------------------------------------
    def apply(self, proposal: dict) -> ApplyResult:
        kind = proposal["kind"]
        try:
            if kind in ("title", "description", "tags"):
                return self._set_text(proposal["post_id"], kind, proposal["proposed_value"],
                                      expected=proposal.get("current_value"))
            if kind == "thumbnail":
                return self._set_thumbnail(proposal["post_id"], proposal.get("asset_path"))
            if kind == "comment_reply":
                return self._reply(proposal.get("target_id"), proposal["proposed_value"])
            if kind == "playlist":
                return self._add_to_playlist(proposal["post_id"], proposal.get("target_id"))
        except HttpError as e:
            raise _http_error(e) from None
        raise ActionError(f"Kind {kind} cannot be applied automatically.")

    def revert(self, action: dict) -> ApplyResult:
        kind = action["action"].removeprefix("set_")
        try:
            if kind in ("title", "description", "tags"):
                # Put the old value back only if nobody changed the video since our change.
                return self._set_text(action["post_id"], kind, action["before_value"] or "",
                                      expected=action["after_value"])
            if kind == "thumbnail":
                if not action["before_value"] or not Path(action["before_value"]).exists():
                    raise ActionError("The old thumbnail file is missing, so it cannot be put back.")
                self._upload_thumbnail(action["post_id"], action["before_value"])
                return ApplyResult(True, action["after_value"], action["before_value"], "Old thumbnail restored.")
            if action["action"] == "add_to_playlist":
                self.api.playlistItems().delete(id=action["after_value"]).execute()
                return ApplyResult(True, action["after_value"], None, "Removed from the playlist.")
        except HttpError as e:
            raise _http_error(e) from None
        raise ActionError("This change cannot be reverted automatically.")

    def _set_text(self, video_id: str, kind: str, value: str, expected: str | None) -> ApplyResult:
        new = check_value(kind, value) if value or kind != "tags" else ""
        snippet = self._snippet(video_id)
        body = {k: snippet[k] for k in SNIPPET_KEYS if k in snippet}  # the update replaces the whole snippet
        before = {"title": snippet.get("title", ""), "description": first_paragraph(snippet.get("description")),
                  "tags": ", ".join(snippet.get("tags", []))}[kind]
        same = _norm_tags(before) == _norm_tags(expected) if kind == "tags" else before.strip() == (expected or "").strip()
        if expected is not None and not same:
            return ApplyResult(False, before, None, f"Not applied: the {kind} {ALREADY_CHANGED} on YouTube since "
                                                     "this proposal was made.")
        if kind == "title":
            body["title"] = new
        elif kind == "description":
            rest = (snippet.get("description") or "").split("\n\n", 1)
            body["description"] = new + ("\n\n" + rest[1] if len(rest) > 1 else "")
            if len(body["description"].encode()) > DESCRIPTION_MAX_BYTES:
                raise ActionError(f"The full description would be over {DESCRIPTION_MAX_BYTES} bytes.")
        else:
            body["tags"] = [t.strip() for t in new.split(",") if t.strip()]
        self.api.videos().update(part="snippet", body={"id": video_id, "snippet": body}).execute()
        return ApplyResult(True, before, new, f"Video {kind} updated on YouTube.")

    def _set_thumbnail(self, video_id: str, asset_path: str | None) -> ApplyResult:
        if not asset_path or not Path(asset_path).exists():
            raise ActionError("Upload the new thumbnail image first.")
        thumbs = self._snippet(video_id).get("thumbnails", {})
        old_url = next((thumbs[s]["url"] for s in ("maxres", "standard", "high", "medium", "default")
                        if thumbs.get(s, {}).get("url")), None)
        before = None
        if old_url:
            stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")
            before = str(paths.thumbnails_dir() / f"{video_id}-{stamp}-before.jpg")
            self.download(old_url, before)
        self._upload_thumbnail(video_id, asset_path)
        return ApplyResult(True, before, asset_path, "Thumbnail updated on YouTube. The old one is kept for Revert.")

    def _upload_thumbnail(self, video_id: str, path: str) -> None:
        mime = mimetypes.guess_type(path)[0] or "image/jpeg"
        self.api.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(path, mimetype=mime)).execute()

    def _reply(self, comment_id: str | None, text: str) -> ApplyResult:
        if not comment_id:
            raise ActionError("This reply has no comment to answer.")
        body = {"snippet": {"parentId": comment_id, "textOriginal": check_value("comment_reply", text)}}
        reply = self.api.comments().insert(part="snippet", body=body).execute()
        return ApplyResult(True, None, reply.get("id"), "Reply posted on YouTube.")

    def _add_to_playlist(self, video_id: str, playlist_id: str | None) -> ApplyResult:
        if not playlist_id:
            raise ActionError("This proposal has no playlist.")
        body = {"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
        item = self.api.playlistItems().insert(part="snippet", body=body).execute()
        return ApplyResult(True, None, item.get("id"), "Video added to the playlist.")


def _download(url: str, dest: str) -> None:
    r = httpx.get(url, timeout=30, follow_redirects=True)
    r.raise_for_status()
    Path(dest).write_bytes(r.content)
