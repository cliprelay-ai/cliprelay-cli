"""Zero-dependency synchronous Python client for ClipRelay AI (stdlib urllib only)."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .catalog import DEFAULT_BASE_URL, load_catalog


class ClipRelayError(RuntimeError):
    """Raised when a ClipRelay API request or video generation task fails."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        task_id: Optional[str] = None,
        refunded: bool = False,
        body: Any = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.task_id = task_id
        self.refunded = refunded
        self.body = body


def _extract_error_message(body: Any, fallback_status: int) -> str:
    if not isinstance(body, dict):
        return f"HTTP {fallback_status}"
    err = body.get("error")
    if isinstance(err, str):
        return err
    if isinstance(err, dict):
        return str(err.get("message") or err.get("code") or json.dumps(err))
    if isinstance(body.get("message"), str):
        return body["message"]
    return f"HTTP {fallback_status}"


def _extract_task_id(body: Dict[str, Any]) -> Optional[str]:
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    tid = body.get("task_id") or body.get("id") or data.get("task_id") or data.get("id")
    return str(tid) if tid else None


def _extract_video_url(body: Dict[str, Any]) -> Optional[str]:
    data = body if body.get("status") else (body.get("data") if isinstance(body.get("data"), dict) else body)
    url = data.get("video_url") or data.get("url") or data.get("result_url")
    if not url:
        videos = (data.get("result") or {}).get("videos") if isinstance(data.get("result"), dict) else None
        if isinstance(videos, list) and videos:
            first = videos[0]
            url = first.get("url") if isinstance(first, dict) else first
    if not url and isinstance(data.get("output"), list) and data["output"]:
        first = data["output"][0]
        url = first if isinstance(first, str) else (first.get("url") if isinstance(first, dict) else None)
    if isinstance(url, list):
        url = url[0] if url else None
    if isinstance(url, str) and url.strip():
        return url.strip()
    return None


def _same_origin(url_a: str, url_b: str) -> bool:
    pa = urllib.parse.urlparse(url_a)
    pb = urllib.parse.urlparse(url_b)
    return (pa.scheme, pa.netloc) == (pb.scheme, pb.netloc)


class ClipRelayClient:
    """Synchronous zero-dependency ClipRelay AI client using Python stdlib urllib."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 90.0,
        opener: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.environ.get("CLIPRELAY_API_KEY", "")).strip()
        resolved_base = base_url if base_url is not None else os.environ.get("CLIPRELAY_BASE_URL", DEFAULT_BASE_URL)
        self.base_url = (resolved_base or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    def _require_api_key(self) -> str:
        if not self.api_key:
            raise ClipRelayError(
                "Missing API key. Set CLIPRELAY_API_KEY or pass api_key (get one at https://cliprelayai.com/relay)."
            )
        return self.api_key

    def _request_json(
        self,
        method: str,
        url: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        refund_on_http_error: bool = False,
        task_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._require_api_key()}",
            "Accept": "application/json",
            "User-Agent": "cliprelay-py/0.1.0",
        }
        data_bytes = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data_bytes = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with self._opener(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            try:
                err_body = json.loads(raw_err) if raw_err.strip() else {}
            except json.JSONDecodeError:
                err_body = {"message": raw_err}
            code = err_body.get("error", {}).get("code") if isinstance(err_body.get("error"), dict) else None
            raise ClipRelayError(
                _extract_error_message(err_body, exc.code),
                status=exc.code,
                code=code,
                task_id=task_id,
                refunded=refund_on_http_error,
                body=err_body,
            ) from exc
        except urllib.error.URLError as exc:
            raise ClipRelayError(f"Network error: {exc.reason}", task_id=task_id) from exc

    def get_models(self, *, offline: bool = False, timeout: float = 6.0) -> Tuple[str, Dict[str, Dict[str, Any]]]:
        return load_catalog(base_url=self.base_url, offline=offline, timeout=timeout, opener=self._opener)

    def build_image_request(
        self,
        prompt: str,
        *,
        model: str = "gpt-image-2.6",
        size: str = "1:1",
        quality: str = "2k",
        count: int = 1,
        background: Optional[str] = None,
        image_urls: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "aspect_ratio": size,
            "resolution": quality,
            "n": count,
        }
        if background:
            payload["background"] = background
        if image_urls:
            payload["image_urls"] = list(image_urls)
        return {
            "method": "POST",
            "url": f"{self.base_url}/v1/images/generations",
            "payload": payload,
        }

    def generate_image(
        self,
        prompt: str,
        *,
        model: str = "gpt-image-2.6",
        size: str = "1:1",
        quality: str = "2k",
        count: int = 1,
        background: Optional[str] = None,
        image_urls: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        req = self.build_image_request(
            prompt,
            model=model,
            size=size,
            quality=quality,
            count=count,
            background=background,
            image_urls=image_urls,
        )
        return self._request_json("POST", req["url"], req["payload"], refund_on_http_error=True)

    def build_video_request(
        self,
        prompt: str,
        *,
        model: str = "muse-video-2",
        seconds: int = 5,
        res: str = "720p",
        ratio: str = "16:9",
        generate_audio: Optional[bool] = None,
        first_frame_url: Optional[str] = None,
        last_frame_url: Optional[str] = None,
        reference_images: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "aspect_ratio": ratio,
            "resolution": res,
            "duration": seconds,
        }
        if isinstance(generate_audio, bool):
            payload["generate_audio"] = generate_audio
        if first_frame_url:
            payload["first_frame_url"] = first_frame_url
        if last_frame_url:
            payload["last_frame_url"] = last_frame_url
        if first_frame_url or last_frame_url:
            payload["mode"] = "frames"
        if reference_images:
            payload["reference_images"] = list(reference_images)
        return {
            "method": "POST",
            "url": f"{self.base_url}/v1/video/generations",
            "payload": payload,
        }

    def create_video_task(
        self,
        prompt: str,
        *,
        model: str = "muse-video-2",
        seconds: int = 5,
        res: str = "720p",
        ratio: str = "16:9",
        generate_audio: Optional[bool] = None,
        first_frame_url: Optional[str] = None,
        last_frame_url: Optional[str] = None,
        reference_images: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        req = self.build_video_request(
            prompt,
            model=model,
            seconds=seconds,
            res=res,
            ratio=ratio,
            generate_audio=generate_audio,
            first_frame_url=first_frame_url,
            last_frame_url=last_frame_url,
            reference_images=reference_images,
        )
        body = self._request_json("POST", req["url"], req["payload"], refund_on_http_error=True)
        task_id = _extract_task_id(body)
        if not task_id:
            raise ClipRelayError("Video submission succeeded without returning a task_id.", body=body)
        return {"taskId": task_id, "raw": body}

    def get_task(self, task_id: str) -> Dict[str, Any]:
        encoded = urllib.parse.quote(task_id, safe="")
        url = f"{self.base_url}/v1/tasks/{encoded}"
        body = self._request_json("GET", url, task_id=task_id)
        data = body if body.get("status") else (body.get("data") if isinstance(body.get("data"), dict) else body)
        status = str(data.get("status") or "").strip().lower()
        progress = data.get("progress")
        video_url = _extract_video_url(body)
        if video_url:
            video_url = urllib.parse.urljoin(self.base_url + "/", video_url)
        err = data.get("error")
        err_msg = (
            err
            if isinstance(err, str)
            else (err.get("message") if isinstance(err, dict) else data.get("fail_reason") or data.get("message"))
        )
        return {
            "taskId": task_id,
            "status": status,
            "progress": progress,
            "videoUrl": video_url,
            "errorMessage": err_msg,
            "raw": body,
        }

    def wait_for_video_task(
        self,
        task_id: str,
        *,
        poll_interval: float = 5.0,
        timeout: float = 900.0,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> Dict[str, Any]:
        started = time.monotonic()
        consecutive_errors = 0

        while True:
            elapsed = int(time.monotonic() - started)
            if time.monotonic() - started > timeout:
                raise ClipRelayError(
                    f"Timed out waiting for task {task_id} after {int(timeout)}s.",
                    task_id=task_id,
                )

            try:
                state = self.get_task(task_id)
                consecutive_errors = 0
            except ClipRelayError as exc:
                consecutive_errors += 1
                retryable = exc.status is None or exc.status >= 500 or exc.status in (429, 404)
                if not retryable or consecutive_errors >= 8:
                    raise
                if on_progress:
                    on_progress(
                        {
                            "taskId": task_id,
                            "status": "reconnecting",
                            "progress": None,
                            "elapsedSec": elapsed,
                            "warning": str(exc),
                        }
                    )
                sleep_fn(poll_interval)
                continue

            if on_progress:
                on_progress({**state, "elapsedSec": elapsed})

            if state["status"] in ("completed", "succeeded"):
                if not state["videoUrl"]:
                    raise ClipRelayError(
                        f"Task {task_id} completed without a downloadable video URL.",
                        task_id=task_id,
                        body=state["raw"],
                    )
                return state

            if state["status"] in ("failed", "cancelled", "canceled", "error"):
                reason = state["errorMessage"] or f'Task ended with status "{state["status"]}"'
                raise ClipRelayError(
                    f"{reason}. Failed generations are automatically 100% refunded ($0.00 charged).",
                    task_id=task_id,
                    refunded=True,
                    body=state["raw"],
                )

            sleep_fn(poll_interval)

    def download_to_file(self, url: str, output_path: str) -> Dict[str, Any]:
        resolved = urllib.parse.urljoin(self.base_url + "/", url)
        headers = {"User-Agent": "cliprelay-py/0.1.0"}
        if self.api_key and _same_origin(resolved, self.base_url):
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(resolved, headers=headers, method="GET")
        try:
            with self._opener(req, timeout=max(self.timeout, 120.0)) as resp:
                data = resp.read()
        except urllib.error.HTTPError as exc:
            raise ClipRelayError(f"Failed to download media ({exc.code}) from {resolved}", status=exc.code) from exc
        except urllib.error.URLError as exc:
            raise ClipRelayError(f"Network error downloading media: {exc.reason}") from exc

        dest = Path(output_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return {"path": str(dest), "bytes": len(data)}

    def save_image_response(self, response_body: Dict[str, Any], output_path: str) -> List[Dict[str, Any]]:
        items = response_body.get("data")
        if not isinstance(items, list) or not items:
            raise ClipRelayError("Image API returned no image items.", body=response_body)

        base_dest = Path(output_path).resolve()
        saved: List[Dict[str, Any]] = []
        for idx, item in enumerate(items, start=1):
            if len(items) == 1:
                dest = base_dest
            else:
                suffix = base_dest.suffix or ".png"
                dest = base_dest.with_name(f"{base_dest.stem}-{idx}{suffix}")

            if isinstance(item, dict) and item.get("url"):
                dl = self.download_to_file(str(item["url"]), str(dest))
                saved.append({**dl, "url": item["url"]})
            elif isinstance(item, dict) and item.get("b64_json"):
                raw = base64.b64decode(item["b64_json"])
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                saved.append({"path": str(dest), "bytes": len(raw), "url": None})
            else:
                raise ClipRelayError(f"Image item #{idx} has neither url nor b64_json.", body=item)
        return saved
