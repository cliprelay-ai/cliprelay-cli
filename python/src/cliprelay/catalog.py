"""Built-in visual model catalog snapshot and live public pricing loader."""

from __future__ import annotations

import copy
import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

DEFAULT_BASE_URL = "https://cliprelayai.com"
PUBLIC_PRICING_PATH = "/v1/cliprelay-pricing"
MCP_ENDPOINT_URL = "https://cliprelayai.com/mcp"

STANDARD_VIDEO_RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
EXTENDED_VIDEO_RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9"]
STANDARD_IMAGE_RATIOS = ["1:1", "2:3", "3:2", "4:3", "3:4", "16:9", "9:16", "21:9"]
NANO_IMAGE_RATIOS = [*STANDARD_IMAGE_RATIOS, "4:5", "5:4"]
NANO_WIDE_IMAGE_RATIOS = [*NANO_IMAGE_RATIOS, "1:4", "4:1", "1:8", "8:1"]
SEEDREAM_IMAGE_RATIOS = [*STANDARD_IMAGE_RATIOS, "2:1", "1:2", "9:21"]
GPT_IMAGE_26_RATIOS = [*STANDARD_IMAGE_RATIOS, "5:2"]
GROK_IMAGE_RATIOS = [
    "auto",
    *STANDARD_IMAGE_RATIOS,
    "2:1",
    "1:2",
    "5:2",
    "19.5:9",
    "9:19.5",
    "20:9",
    "9:20",
]

OFFLINE_MODEL_SNAPSHOT: Dict[str, Dict[str, Any]] = {
    "seedance-2.6": {
        "id": "seedance-2.6",
        "label": "Seedance 2.6",
        "provider": "ByteDance",
        "type": "video",
        "unit": "per_sec",
        "retail": {"720p": 0.219, "1080p": 0.539, "4k": 0.869},
        "official": {"720p": 0.2527, "1080p": 0.6221, "4k": 1.0109},
        "resolutions": ["720p", "1080p", "4k"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 30},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-30s, start/end frames, up to 50 multimodal refs, native audio",
    },
    "seedance-2.6-flash": {
        "id": "seedance-2.6-flash",
        "label": "Seedance 2.6 Flash",
        "provider": "ByteDance",
        "type": "video",
        "unit": "per_sec",
        "retail": {"720p": 0.088, "1080p": 0.176},
        "official": {"720p": 0.1015, "1080p": 0.2035},
        "resolutions": ["720p", "1080p"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 30},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-30s, fast lower-cost Seedance 2.6 with native audio & editing",
    },
    "seedance-2.5": {
        "id": "seedance-2.5",
        "label": "Seedance 2.5",
        "provider": "ByteDance",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.075, "720p": 0.145, "1080p": 0.359, "4k": 0.769},
        "official": {"480p": 0.1028, "720p": 0.2311, "1080p": 0.5686, "4k": 0.9137},
        "resolutions": ["480p", "720p", "1080p", "4k"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 30},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-30s, 480p-4K, draft mode, start/end frames, native audio",
    },
    "seedance-2.5-flash": {
        "id": "seedance-2.5-flash",
        "label": "Seedance 2.5 Flash",
        "provider": "ByteDance",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.049, "720p": 0.099},
        "official": {"480p": 0.0673, "720p": 0.1512},
        "resolutions": ["480p", "720p"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 30},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-30s, high-throughput 480p/720p with native audio",
    },
    "kling-4.5-preview": {
        "id": "kling-4.5-preview",
        "label": "Kling 4.5 Preview",
        "provider": "Kuaishou",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.046, "1080p": 0.159},
        "official": {"480p": 0.049, "1080p": 0.197},
        "resolutions": ["480p", "1080p"],
        "defaultResolution": "480p",
        "duration": {"min": 4, "max": 45},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-45s, 480p draft -> 1080p master, start/end frames, native audio",
    },
    "happywan": {
        "id": "happywan",
        "label": "HappyWan",
        "provider": "Alibaba",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.029, "720p": 0.058, "1080p": 0.116},
        "official": {"480p": 0.05, "720p": 0.1, "1080p": 0.2},
        "resolutions": ["480p", "720p", "1080p"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 45},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-45s, up to 70 multimodal refs (50 img/10 vid/10 audio), edit/extend",
    },
    "muse-video-2": {
        "id": "muse-video-2",
        "label": "Muse Video 2.0",
        "provider": "Meta",
        "type": "video",
        "unit": "per_sec",
        "retail": {"720p": 0.018},
        "official": {"720p": 0.025},
        "resolutions": ["720p"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 30},
        "aspectRatios": EXTENDED_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-30s, $0.018/s 720p with native audio, up to 10 ref images",
    },
    "wan-3.0": {
        "id": "wan-3.0",
        "label": "Wan 3.0",
        "provider": "Alibaba",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.023, "720p": 0.052, "1080p": 0.11},
        "official": {"480p": 0.05, "720p": 0.1, "1080p": 0.2},
        "resolutions": ["480p", "720p", "1080p"],
        "defaultResolution": "720p",
        "duration": {"min": 2, "max": 30},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "2-30s, start/end frames, up to 20 refs, native audio",
    },
    "pixverse-v7": {
        "id": "pixverse-v7",
        "label": "PixVerse V7",
        "provider": "PixVerse",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.03, "720p": 0.059, "1080p": 0.115, "4k": 0.21},
        "official": {"480p": 0.0356, "720p": 0.0711, "1080p": 0.1422, "4k": 0.2667},
        "resolutions": ["480p", "720p", "1080p", "4k"],
        "defaultResolution": "720p",
        "duration": {"min": 3, "max": 60},
        "aspectRatios": EXTENDED_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "3-60s continuous, up to 40 multimodal refs, audio included",
    },
    "seedance-2.0-mini": {
        "id": "seedance-2.0-mini",
        "label": "Seedance 2.0 Mini",
        "provider": "ByteDance",
        "type": "video",
        "unit": "per_sec",
        "retail": {"480p": 0.019, "720p": 0.039},
        "official": {"480p": 0.0352, "720p": 0.0756},
        "resolutions": ["480p", "720p"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 15},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-15s, ultra-low-cost batch drafting",
    },
    "minimax-h3": {
        "id": "minimax-h3",
        "label": "MiniMax H3",
        "provider": "MiniMax",
        "type": "video",
        "unit": "per_sec",
        "retail": {"720p": 0.026, "1080p": 0.045},
        "official": {"720p": 0.08, "1080p": 0.13},
        "resolutions": ["720p", "1080p"],
        "defaultResolution": "720p",
        "duration": {"min": 4, "max": 15},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "required",
        "highlights": "4-15s, expressive facial acting, native audio",
    },
    "magi-2": {
        "id": "magi-2",
        "label": "MAGI-2",
        "provider": "Sand AI",
        "type": "video",
        "unit": "per_sec",
        "retail": {"1080p": 0.068},
        "official": {"1080p": 0.08},
        "resolutions": ["1080p"],
        "defaultResolution": "1080p",
        "duration": {"min": 4, "max": 30},
        "aspectRatios": STANDARD_VIDEO_RATIOS,
        "audio": "optional",
        "highlights": "4-30s, native 1080p autoregressive physics",
    },
    "gemini-omni-1.2-flash": {
        "id": "gemini-omni-1.2-flash",
        "label": "Gemini Omni 1.2 Flash",
        "provider": "Google",
        "type": "video",
        "unit": "per_sec",
        "retail": {"720p": 0.026, "1080p": 0.032, "4k": 0.069},
        "official": {"720p": 0.07, "1080p": 0.104, "4k": 0.209},
        "resolutions": ["720p", "1080p", "4k"],
        "defaultResolution": "720p",
        "duration": {"min": 3, "max": 15},
        "aspectRatios": ["16:9", "9:16"],
        "audio": "optional",
        "highlights": "3-15s, 720p/1080p/4K spatial camera control",
    },
    "seedream-5.5": {
        "id": "seedream-5.5",
        "label": "Seedream 5.5",
        "provider": "ByteDance",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.0099, "2k": 0.0198},
        "official": {"1k": 0.02, "2k": 0.035},
        "resolutions": ["1k", "2k"],
        "defaultResolution": "2k",
        "aspectRatios": SEEDREAM_IMAGE_RATIOS,
        "maxImages": 8,
        "perRefImageUsd": 0.006,
        "highlights": "1K/2K, bilingual poster typography & commercial portrait lighting",
    },
    "muse-image-2": {
        "id": "muse-image-2",
        "label": "Muse Image 2.0",
        "provider": "Meta",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.005, "2k": 0.007},
        "official": {"1k": 0.01, "2k": 0.01},
        "resolutions": ["1k", "2k"],
        "defaultResolution": "2k",
        "aspectRatios": NANO_IMAGE_RATIOS,
        "maxImages": 10,
        "perRefImageUsd": 0,
        "highlights": "1K ($0.005) / 2K ($0.007), up to 10 ref images ($0 surcharge)",
    },
    "gpt-image-2.6": {
        "id": "gpt-image-2.6",
        "label": "GPT Image 2.6",
        "provider": "OpenAI",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.016, "2k": 0.019, "4k": 0.024},
        "official": {"1k": 0.04, "2k": 0.08, "4k": 0.12},
        "resolutions": ["1k", "2k", "4k"],
        "defaultResolution": "2k",
        "aspectRatios": GPT_IMAGE_26_RATIOS,
        "maxImages": 16,
        "perRefImageUsd": 0,
        "highlights": "1K/2K/4K, native transparent PNG, up to 16 ref images ($0 surcharge)",
    },
    "nano-banana-3": {
        "id": "nano-banana-3",
        "label": "Nano Banana 3",
        "provider": "Google",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.018, "2k": 0.022, "4k": 0.028},
        "official": {"1k": 0.0336, "2k": 0.0504, "4k": 0.113},
        "resolutions": ["1k", "2k", "4k"],
        "defaultResolution": "2k",
        "aspectRatios": NANO_WIDE_IMAGE_RATIOS,
        "maxImages": 14,
        "perRefImageUsd": 0,
        "highlights": "1K/2K/4K, 14 aspect ratios incl. ultrawide, up to 14 ref images ($0 surcharge)",
    },
    "nano-banana-pro": {
        "id": "nano-banana-pro",
        "label": "Nano Banana Pro",
        "provider": "Google",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.025, "2k": 0.029, "4k": 0.035},
        "official": {"1k": 0.134, "2k": 0.134, "4k": 0.24},
        "resolutions": ["1k", "2k", "4k"],
        "defaultResolution": "2k",
        "aspectRatios": NANO_IMAGE_RATIOS,
        "maxImages": 14,
        "perRefImageUsd": 0,
        "highlights": "1K/2K/4K, complex spatial reasoning & poster typography",
    },
    "nano-banana-2-lite": {
        "id": "nano-banana-2-lite",
        "label": "Nano Banana 2 Lite",
        "provider": "Google",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.012},
        "official": {"1k": 0.025},
        "resolutions": ["1k"],
        "defaultResolution": "1k",
        "aspectRatios": NANO_IMAGE_RATIOS,
        "maxImages": 14,
        "perRefImageUsd": 0,
        "highlights": "1K ($0.012) fast storyboard drafting",
    },
    "grok-imagine-2.0": {
        "id": "grok-imagine-2.0",
        "label": "Grok Imagine 2.0",
        "provider": "xAI",
        "type": "image",
        "unit": "per_image",
        "retail": {"1k": 0.018, "1.5k": 0.018, "2k": 0.022},
        "official": {"1k": 0.06, "2k": 0.08},
        "resolutions": ["1k", "1.5k", "2k"],
        "defaultResolution": "2k",
        "aspectRatios": GROK_IMAGE_RATIOS,
        "maxImages": 3,
        "perRefImageUsd": 0,
        "highlights": "1K/1.5K/2K, photorealistic film grain & dramatic lighting",
    },
}

RESOLUTION_ORDER = ["480p", "720p", "1080p", "1k", "1.5k", "2k", "4k"]
FEATURED_ORDER = [
    "seedance-2.6",
    "seedance-2.6-flash",
    "seedance-2.5",
    "kling-4.5-preview",
    "happywan",
    "muse-video-2",
    "wan-3.0",
    "pixverse-v7",
    "seedance-2.5-flash",
    "seedance-2.0-mini",
    "minimax-h3",
    "magi-2",
    "gemini-omni-1.2-flash",
    "gpt-image-2.6",
    "nano-banana-3",
    "seedream-5.5",
    "muse-image-2",
    "nano-banana-pro",
    "nano-banana-2-lite",
    "grok-imagine-2.0",
]


def sort_resolutions(tiers: Iterable[str]) -> List[str]:
    def key_fn(item: str) -> Tuple[int, str]:
        low = str(item).lower()
        idx = RESOLUTION_ORDER.index(low) if low in RESOLUTION_ORDER else len(RESOLUTION_ORDER)
        return (idx, low)

    return sorted([str(t) for t in tiers], key=key_fn)


def _normalize_rate_map(raw: Any) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        try:
            num = float(v)
        except (TypeError, ValueError):
            continue
        if num > 0:
            out[str(k).strip().lower()] = num
    return out


def merge_live_pricing_catalog(live_payload: Any) -> Tuple[str, Dict[str, Dict[str, Any]]]:
    if not isinstance(live_payload, dict):
        return ("offline", copy.deepcopy(OFFLINE_MODEL_SNAPSHOT))
    raw_models = (live_payload.get("data") or {}).get("models") or live_payload.get("models") or {}
    if not isinstance(raw_models, dict):
        return ("offline", copy.deepcopy(OFFLINE_MODEL_SNAPSHOT))

    merged: Dict[str, Dict[str, Any]] = {}
    for model_id, live in raw_models.items():
        if not isinstance(live, dict):
            continue
        if live.get("enabled") is False:
            continue
        if live.get("hiddenInStudio") is True:
            continue
        mtype = live.get("type")
        if mtype not in ("video", "image"):
            continue
        retail = _normalize_rate_map(live.get("retail"))
        if not retail:
            continue

        clean_id = str(model_id).strip()
        base = OFFLINE_MODEL_SNAPSHOT.get(clean_id) or {}
        official = _normalize_rate_map(live.get("official")) or copy.deepcopy(base.get("official") or {})
        resolutions = sort_resolutions(retail.keys())
        base_default = base.get("defaultResolution")
        if base_default in resolutions:
            default_res = base_default
        else:
            preferred = "720p" if mtype == "video" else "2k"
            default_res = preferred if preferred in resolutions else resolutions[0]

        supported_ratios = live.get("supportedRatios")
        if isinstance(supported_ratios, list) and supported_ratios:
            ratios = [str(r) for r in supported_ratios]
        else:
            ratios = list(
                base.get("aspectRatios")
                or (STANDARD_VIDEO_RATIOS if mtype == "video" else STANDARD_IMAGE_RATIOS)
            )

        entry: Dict[str, Any] = {
            "id": clean_id,
            "label": str(live.get("label") or base.get("label") or clean_id),
            "provider": str(live.get("provider") or base.get("provider") or "ClipRelay"),
            "type": mtype,
            "unit": str(live.get("unit") or ("per_sec" if mtype == "video" else "per_image")),
            "retail": retail,
            "official": official,
            "resolutions": resolutions,
            "defaultResolution": default_res,
            "aspectRatios": ratios,
            "highlights": base.get("highlights") or "",
        }
        if mtype == "video":
            entry["duration"] = copy.deepcopy(base.get("duration") or {"min": 4, "max": 30})
            if base.get("audio"):
                entry["audio"] = base["audio"]
        else:
            if base.get("maxImages") is not None:
                entry["maxImages"] = base["maxImages"]
            per_ref = live.get("perRefImageUsd", base.get("perRefImageUsd", 0))
            try:
                entry["perRefImageUsd"] = float(per_ref or 0)
            except (TypeError, ValueError):
                entry["perRefImageUsd"] = 0.0

        merged[clean_id] = entry

    if not merged:
        return ("offline", copy.deepcopy(OFFLINE_MODEL_SNAPSHOT))
    return ("live", merged)


def load_catalog(
    base_url: str = DEFAULT_BASE_URL,
    offline: bool = False,
    timeout: float = 6.0,
    opener: Optional[Callable[..., Any]] = None,
) -> Tuple[str, Dict[str, Dict[str, Any]]]:
    if offline:
        return ("offline", copy.deepcopy(OFFLINE_MODEL_SNAPSHOT))
    url = f"{base_url.rstrip('/')}{PUBLIC_PRICING_PATH}"
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "cliprelay-cli/0.1.0"})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status < 200 or status >= 300:
                return ("offline", copy.deepcopy(OFFLINE_MODEL_SNAPSHOT))
            payload = json.loads(resp.read().decode("utf-8"))
            return merge_live_pricing_catalog(payload)
    except Exception:
        return ("offline", copy.deepcopy(OFFLINE_MODEL_SNAPSHOT))


def list_catalog_models(models_map: Dict[str, Dict[str, Any]], model_type: str = "all") -> List[Dict[str, Any]]:
    ft = (model_type or "all").strip().lower()
    entries = [
        m
        for m in models_map.values()
        if (ft == "video" and m.get("type") == "video")
        or (ft == "image" and m.get("type") == "image")
        or (ft == "all" and m.get("type") in ("video", "image"))
    ]

    def sort_key(m: Dict[str, Any]) -> Tuple[int, int, str]:
        type_rank = 0 if m.get("type") == "video" else 1
        mid = m.get("id", "")
        feat_rank = FEATURED_ORDER.index(mid) if mid in FEATURED_ORDER else len(FEATURED_ORDER)
        return (type_rank, feat_rank, mid)

    entries.sort(key=sort_key)
    return entries


def normalize_resolution_token(raw: Optional[str], model_type: str) -> str:
    clean = str(raw or "").strip().lower()
    if not clean:
        return ""
    if model_type == "video":
        if re.match(r"^480p?$", clean):
            return "480p"
        if re.match(r"^720p?$", clean):
            return "720p"
        if re.match(r"^1080p?$", clean):
            return "1080p"
        if re.match(r"^(?:4k|2160p?)$", clean):
            return "4k"
    elif model_type == "image":
        if clean in ("1k", "1.5k", "2k", "4k"):
            return clean
    return clean


def find_model(models_map: Dict[str, Dict[str, Any]], model_id: str) -> Optional[Dict[str, Any]]:
    clean = str(model_id or "").strip().lower()
    if not clean:
        return None
    for k, v in models_map.items():
        if k.lower() == clean:
            return v
    return None
