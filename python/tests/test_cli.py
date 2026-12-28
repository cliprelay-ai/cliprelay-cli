import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from cliprelay import (  # noqa: E402
    ClipRelayClient,
    OFFLINE_MODEL_SNAPSHOT,
    estimate_quote,
    get_mcp_config,
    merge_live_pricing_catalog,
    write_mcp_config,
)
from cliprelay.cli import run_cli  # noqa: E402


class _MockResponse:
    def __init__(self, body_bytes: bytes, status: int = 200):
        self._bytes = body_bytes
        self.status = status

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _json_resp(payload, status: int = 200) -> _MockResponse:
    return _MockResponse(json.dumps(payload).encode("utf-8"), status=status)


class ClipRelayPythonTests(unittest.TestCase):
    def test_offline_catalog_specs_and_exclusions(self):
        required = [
            "seedance-2.6",
            "seedance-2.6-flash",
            "seedance-2.5",
            "kling-4.5-preview",
            "happywan",
            "muse-video-2",
            "seedream-5.5",
            "muse-image-2",
            "gpt-image-2.6",
            "nano-banana-3",
        ]
        for mid in required:
            self.assertIn(mid, OFFLINE_MODEL_SNAPSHOT)
        self.assertEqual(OFFLINE_MODEL_SNAPSHOT["muse-video-2"]["retail"]["720p"], 0.018)
        self.assertEqual(OFFLINE_MODEL_SNAPSHOT["happywan"]["duration"], {"min": 4, "max": 45})
        self.assertNotIn("midjourney", OFFLINE_MODEL_SNAPSHOT)
        self.assertNotIn("kling-4.0", OFFLINE_MODEL_SNAPSHOT)
        for m in OFFLINE_MODEL_SNAPSHOT.values():
            self.assertIn(m["type"], ("video", "image"))

    def test_live_catalog_merge_filters_text_and_disabled(self):
        src, models = merge_live_pricing_catalog(
            {
                "data": {
                    "models": {
                        "muse-video-2": {
                            "label": "Muse Video 2.0",
                            "provider": "Meta",
                            "type": "video",
                            "enabled": True,
                            "retail": {"720p": 0.018},
                        },
                        "gpt-6.3-astra": {
                            "label": "GPT-6.3 Astra",
                            "provider": "OpenAI",
                            "type": "text",
                            "enabled": True,
                            "retail": {"input": 2.56, "output": 12.8},
                        },
                        "midjourney": {
                            "label": "Midjourney",
                            "provider": "Midjourney",
                            "type": "image",
                            "enabled": False,
                            "retail": {"1k": 0.065},
                        },
                    }
                }
            }
        )
        self.assertEqual(src, "live")
        self.assertEqual(list(models.keys()), ["muse-video-2"])

    def test_models_cli_offline_and_type_filter(self):
        out, err = io.StringIO(), io.StringIO()
        code = run_cli(["models", "--type", "video", "--offline"], stdout=out, stderr=err)
        self.assertEqual(code, 0)
        self.assertIn("muse-video-2", out.getvalue())
        self.assertIn("happywan", out.getvalue())
        self.assertNotIn("gpt-image-2.6", out.getvalue())

    def test_quote_calculation_and_strict_validation(self):
        q = estimate_quote(OFFLINE_MODEL_SNAPSHOT, "muse-video-2", seconds=6, res="720p", count=10)
        self.assertEqual(q["totalUsd"], 1.08)
        self.assertEqual(q["officialTotalUsd"], 1.5)
        self.assertEqual(q["savingsPct"], 28)

        with self.assertRaises(ValueError):
            estimate_quote(OFFLINE_MODEL_SNAPSHOT, "muse-video-2", seconds=6, res="1080p")
        with self.assertRaises(ValueError):
            estimate_quote(OFFLINE_MODEL_SNAPSHOT, "happywan", seconds=50, res="720p")

        out, err = io.StringIO(), io.StringIO()
        code = run_cli(
            ["quote", "gpt-image-2.6", "--res", "2k", "--count", "100", "--offline", "--json"],
            stdout=out,
            stderr=err,
        )
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["totalUsd"], 1.9)

    def test_image_dry_run_and_live_save(self):
        out, err = io.StringIO(), io.StringIO()
        code = run_cli(
            [
                "image",
                "Minimalist glass bottle",
                "-m",
                "gpt-image-2.6",
                "--size",
                "16:9",
                "--quality",
                "2k",
                "-o",
                "bottle.png",
                "--dry-run",
                "--json",
            ],
            stdout=out,
            stderr=err,
        )
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertTrue(parsed["dryRun"])
        self.assertEqual(parsed["request"]["url"], "https://cliprelayai.com/v1/images/generations")
        self.assertEqual(parsed["estimatedCostUsd"], 0.019)

        png_bytes = b"\x89PNG\r\n\x1a\nmock"

        def opener(req, timeout=30):
            if req.full_url.endswith("/v1/cliprelay-pricing"):
                return _json_resp({}, status=503)
            if req.full_url.endswith("/v1/images/generations"):
                return _json_resp({"data": [{"url": "https://cdn.example.com/pic.png"}]})
            if req.full_url == "https://cdn.example.com/pic.png":
                return _MockResponse(png_bytes, status=200)
            raise AssertionError(f"Unexpected URL {req.full_url}")

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.png"
            out2, err2 = io.StringIO(), io.StringIO()
            code2 = run_cli(
                [
                    "image",
                    "Minimalist glass bottle",
                    "-m",
                    "muse-image-2",
                    "--size",
                    "1:1",
                    "--quality",
                    "1k",
                    "-o",
                    str(dest),
                    "--api-key",
                    "sk-test",
                ],
                stdout=out2,
                stderr=err2,
                opener=opener,
            )
            self.assertEqual(code2, 0)
            self.assertEqual(dest.read_bytes(), png_bytes)

    def test_video_dry_run_live_poll_and_refund_on_failure(self):
        out, err = io.StringIO(), io.StringIO()
        code = run_cli(
            [
                "video",
                "Mist over valley",
                "-m",
                "muse-video-2",
                "--seconds",
                "5",
                "--res",
                "720p",
                "--ratio",
                "16:9",
                "-o",
                "valley.mp4",
                "--dry-run",
                "--json",
            ],
            stdout=out,
            stderr=err,
        )
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["request"]["url"], "https://cliprelayai.com/v1/video/generations")
        self.assertEqual(parsed["estimatedCostUsd"], 0.09)

        mp4_bytes = b"ftypisom-mock-video"
        polls = {"n": 0}

        def opener_ok(req, timeout=30):
            if req.full_url.endswith("/v1/cliprelay-pricing"):
                return _json_resp({}, status=503)
            if req.full_url.endswith("/v1/video/generations"):
                return _json_resp({"task_id": "py_vid_42"})
            if req.full_url.endswith("/v1/tasks/py_vid_42"):
                polls["n"] += 1
                if polls["n"] == 1:
                    return _json_resp({"status": "processing", "progress": 50})
                return _json_resp({"status": "completed", "video_url": "/v1/videos/py_vid_42/content"})
            if req.full_url.endswith("/v1/videos/py_vid_42/content"):
                return _MockResponse(mp4_bytes, status=200)
            raise AssertionError(f"Unexpected URL {req.full_url}")

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "clip.mp4"
            out2, err2 = io.StringIO(), io.StringIO()
            code2 = run_cli(
                [
                    "video",
                    "Mist over valley",
                    "-m",
                    "muse-video-2",
                    "--seconds",
                    "5",
                    "--res",
                    "720p",
                    "--ratio",
                    "16:9",
                    "-o",
                    str(dest),
                    "--poll-interval",
                    "0.01",
                    "--api-key",
                    "sk-test",
                ],
                stdout=out2,
                stderr=err2,
                opener=opener_ok,
                sleep_fn=lambda _: None,
            )
            self.assertEqual(code2, 0)
            self.assertEqual(polls["n"], 2)
            self.assertEqual(dest.read_bytes(), mp4_bytes)

        def opener_fail(req, timeout=30):
            if req.full_url.endswith("/v1/cliprelay-pricing"):
                return _json_resp({}, status=503)
            if req.full_url.endswith("/v1/video/generations"):
                return _json_resp({"task_id": "py_fail_1"})
            if req.full_url.endswith("/v1/tasks/py_fail_1"):
                return _json_resp({"status": "failed", "error": "Content moderation rejection"})
            raise AssertionError(f"Unexpected URL {req.full_url}")

        out3, err3 = io.StringIO(), io.StringIO()
        code3 = run_cli(
            [
                "video",
                "Fail test",
                "-m",
                "muse-video-2",
                "--seconds",
                "5",
                "--poll-interval",
                "0.01",
                "--api-key",
                "sk-test",
            ],
            stdout=out3,
            stderr=err3,
            opener=opener_fail,
            sleep_fn=lambda _: None,
        )
        self.assertEqual(code3, 1)
        self.assertIn("100% refunded", err3.getvalue())
        self.assertIn("$0.00 charged", err3.getvalue())

    def test_mcp_print_and_write_merge(self):
        claude = get_mcp_config("claude", api_key="sk-demo")
        self.assertEqual(claude["endpoint"], "https://cliprelayai.com/mcp")
        self.assertIn("claude mcp add --transport http cliprelay-ai", claude["cliCommand"])

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "mcp.json"
            cfg_path.write_text(json.dumps({"mcpServers": {"other": {"url": "https://other.local/mcp"}}}), encoding="utf-8")
            write_mcp_config("cursor", target_path=str(cfg_path), api_key="sk-demo")
            merged = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(merged["mcpServers"]["other"]["url"], "https://other.local/mcp")
            self.assertEqual(merged["mcpServers"]["cliprelay-ai"]["url"], "https://cliprelayai.com/mcp")

    def test_sdk_and_forbidden_terms_guard(self):
        client = ClipRelayClient(api_key="sk-abc")
        req = client.build_image_request("Test", model="nano-banana-3", size="16:9", quality="2k")
        self.assertEqual(req["url"], "https://cliprelayai.com/v1/images/generations")

        pattern = re.compile(r"(上游|\bupstream\b|供货商|渠道源|argolink|apimart|\bmidjourney\b|kling-4\.0)", re.I)
        for path in [
            ROOT / "pyproject.toml",
            ROOT / "README.md",
            *sorted((ROOT / "src" / "cliprelay").glob("*.py")),
        ]:
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(pattern.search(text), f"Forbidden term found in {path}")


if __name__ == "__main__":
    unittest.main()
