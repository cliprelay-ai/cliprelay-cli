"""ClipRelay Python CLI entrypoint (stdlib argparse only)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, TextIO

from . import __version__
from .catalog import (
    DEFAULT_BASE_URL,
    MCP_ENDPOINT_URL,
    find_model,
    list_catalog_models,
    load_catalog,
    normalize_resolution_token,
)
from .client import ClipRelayClient, ClipRelayError
from .mcp import SUPPORTED_MCP_CLIENTS, get_mcp_config, write_mcp_config
from .quote import estimate_quote, format_usd


def _format_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [
        max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(str(h))
        for i, h in enumerate(headers)
    ]

    def render(cols: Sequence[str]) -> str:
        return "  ".join(str(c).ljust(widths[i]) for i, c in enumerate(cols)).rstrip()

    sep = "  ".join("-" * w for w in widths)
    return "\n".join([render(headers), sep, *(render(r) for r in rows)])


def _format_rate_summary(model: Dict[str, Any]) -> str:
    suffix = "/s" if model["type"] == "video" else ""
    parts = []
    for tier in model["resolutions"]:
        price = float(model["retail"][tier])
        txt = f"{price:.4f}".rstrip("0").rstrip(".")
        parts.append(f"{tier}:${txt}{suffix}")
    return " | ".join(parts)


def _format_spec_summary(model: Dict[str, Any]) -> str:
    if model["type"] == "video":
        dur = model.get("duration")
        dur_str = f'{dur["min"]}-{dur["max"]}s' if dur else "-"
        audio_str = "audio:on" if model.get("audio") == "required" else "audio:opt"
        return f"{dur_str}, {audio_str}"
    refs = f'<= {model["maxImages"]} refs' if model.get("maxImages") else "t2i"
    fee = f'(${model["perRefImageUsd"]}/ref)' if model.get("perRefImageUsd", 0) > 0 else "($0 ref)"
    return f"{refs} {fee}"


def _format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def _validate_model_options(
    model: Dict[str, Any],
    *,
    res: Optional[str] = None,
    seconds: Optional[int] = None,
    ratio: Optional[str] = None,
) -> Dict[str, Any]:
    mtype = model["type"]
    norm_res = normalize_resolution_token(res, mtype) if res else model["defaultResolution"]
    if norm_res not in model["retail"]:
        tiers = ", ".join(model["resolutions"])
        raise ValueError(f'Model "{model["id"]}" does not support resolution "{res}". Supported tiers: {tiers}.')

    checked_seconds = None
    if mtype == "video":
        if seconds is None or seconds < 1:
            raise ValueError(f'Invalid --seconds "{seconds}". Must be a positive integer.')
        dur = model.get("duration")
        if dur and (seconds < dur["min"] or seconds > dur["max"]):
            raise ValueError(
                f'Model "{model["id"]}" supports duration {dur["min"]}–{dur["max"]}s (got {seconds}s).'
            )
        checked_seconds = seconds

    clean_ratio = (ratio or "").strip()
    allowed_ratios = model.get("aspectRatios") or []
    if clean_ratio and allowed_ratios and clean_ratio not in allowed_ratios:
        raise ValueError(
            f'Model "{model["id"]}" does not support aspect ratio "{clean_ratio}". '
            f'Supported ratios: {", ".join(allowed_ratios)}.'
        )
    return {"resolution": norm_res, "seconds": checked_seconds, "ratio": clean_ratio}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cliprelay",
        description="ClipRelay AI — Pay-as-you-go AI Video & Image CLI + Remote MCP Helper",
    )
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command")

    p_models = sub.add_parser("models", help="List active visual models with USD pricing and specs")
    p_models.add_argument("-t", "--type", choices=["all", "video", "image"], default="all")
    p_models.add_argument("--offline", action="store_true")
    p_models.add_argument("--base-url", default=None)
    p_models.add_argument("--json", action="store_true")

    p_quote = sub.add_parser("quote", help="Estimate exact USD batch cost and subscription comparison")
    p_quote.add_argument("model", help="Model ID (e.g. muse-video-2, happywan, gpt-image-2.6)")
    p_quote.add_argument("-s", "--seconds", type=int, default=None)
    p_quote.add_argument("-r", "--res", "--quality", dest="res", default=None)
    p_quote.add_argument("-n", "--count", type=int, default=1)
    p_quote.add_argument("--offline", action="store_true")
    p_quote.add_argument("--base-url", default=None)
    p_quote.add_argument("--json", action="store_true")

    p_img = sub.add_parser("image", help="Generate images via /v1/images/generations")
    p_img.add_argument("prompt", nargs="+", help="Image prompt")
    p_img.add_argument("-m", "--model", default="gpt-image-2.6")
    p_img.add_argument("-s", "--size", "--ratio", "--aspect-ratio", dest="size", default="1:1")
    p_img.add_argument("-q", "--quality", "-r", "--res", dest="quality", default=None)
    p_img.add_argument("-n", "--count", type=int, default=1)
    p_img.add_argument("--background", default=None)
    p_img.add_argument("--ref", action="append", default=[])
    p_img.add_argument("-o", "--out", default="out.png")
    p_img.add_argument("--dry-run", action="store_true")
    p_img.add_argument("--offline", action="store_true")
    p_img.add_argument("--api-key", default=None)
    p_img.add_argument("--base-url", default=None)
    p_img.add_argument("--json", action="store_true")

    p_vid = sub.add_parser("video", help="Generate video via /v1/video/generations and poll /v1/tasks/<id>")
    p_vid.add_argument("prompt", nargs="+", help="Video prompt")
    p_vid.add_argument("-m", "--model", default="muse-video-2")
    p_vid.add_argument("-s", "--seconds", "--duration", dest="seconds", type=int, default=5)
    p_vid.add_argument("-r", "--res", default=None)
    p_vid.add_argument("--ratio", "--aspect-ratio", dest="ratio", default="16:9")
    audio_grp = p_vid.add_mutually_exclusive_group()
    audio_grp.add_argument("--audio", dest="audio", action="store_true", default=None)
    audio_grp.add_argument("--no-audio", dest="audio", action="store_false")
    p_vid.add_argument("--first-frame", default=None)
    p_vid.add_argument("--last-frame", default=None)
    p_vid.add_argument("--ref", action="append", default=[])
    p_vid.add_argument("-o", "--out", default="out.mp4")
    p_vid.add_argument("--poll-interval", type=float, default=5.0)
    p_vid.add_argument("--timeout", type=float, default=900.0)
    p_vid.add_argument("--dry-run", action="store_true")
    p_vid.add_argument("--offline", action="store_true")
    p_vid.add_argument("--api-key", default=None)
    p_vid.add_argument("--base-url", default=None)
    p_vid.add_argument("--json", action="store_true")

    p_mcp = sub.add_parser("mcp", help=f"Print or write remote MCP config ({MCP_ENDPOINT_URL})")
    p_mcp.add_argument("-c", "--client", choices=list(SUPPORTED_MCP_CLIENTS), default="cursor")
    p_mcp.add_argument("-w", "--write", action="store_true")
    p_mcp.add_argument("-p", "--path", default=None)
    p_mcp.add_argument("--api-key", default=None)
    p_mcp.add_argument("--endpoint", default=MCP_ENDPOINT_URL)
    p_mcp.add_argument("--json", action="store_true")

    return parser


def run_cli(
    argv: Optional[Sequence[str]] = None,
    *,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
    opener: Optional[Callable[..., Any]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = _build_parser()
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        parser.print_help(file=out)
        return 0

    try:
        ns = parser.parse_args(args_list)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1

    try:
        if ns.command == "models":
            base_url = ns.base_url or os.environ.get("CLIPRELAY_BASE_URL") or DEFAULT_BASE_URL
            source, models = load_catalog(base_url=base_url, offline=ns.offline, opener=opener)
            items = list_catalog_models(models, model_type=ns.type)
            if ns.json:
                out.write(json.dumps({"source": source, "count": len(items), "models": items}, indent=2) + "\n")
                return 0
            rows = [
                [
                    m["id"],
                    m["type"],
                    m["provider"],
                    _format_rate_summary(m),
                    _format_spec_summary(m),
                    ",".join(m["aspectRatios"][:6]) + (",..." if len(m["aspectRatios"]) > 6 else ""),
                ]
                for m in items
            ]
            out.write(f"ClipRelay AI Visual Models ({len(items)} active · source: {source})\n\n")
            out.write(_format_table(["MODEL ID", "TYPE", "PROVIDER", "RATES (USD)", "SPECS", "RATIOS"], rows) + "\n\n")
            out.write("Pay-as-you-go: $0/mo minimum · 0% top-up fee · 100% auto-refund on failure ($0.00 charged).\n")
            out.write("Try a cost breakdown: cliprelay quote muse-video-2 --seconds 6 --count 10\n")
            return 0

        if ns.command == "quote":
            base_url = ns.base_url or os.environ.get("CLIPRELAY_BASE_URL") or DEFAULT_BASE_URL
            source, models = load_catalog(base_url=base_url, offline=ns.offline, opener=opener)
            q = estimate_quote(models, ns.model, seconds=ns.seconds, res=ns.res, count=ns.count)
            if ns.json:
                out.write(json.dumps({"source": source, **q}, indent=2) + "\n")
                return 0
            unit_label = "/sec" if q["type"] == "video" else "/image"
            workload = (
                f'{q["count"]} x {q["seconds"]}s ({q["count"] * q["seconds"]}s total) @ {q["resolution"]}'
                if q["type"] == "video"
                else f'{q["count"]} image(s) @ {q["resolution"]}'
            )
            out.write(f'Quote: {q["modelId"]} ({q["label"]} · {q["provider"]}) [catalog: {source}]\n')
            out.write(f"Workload:       {workload}\n")
            out.write(f'ClipRelay rate: {format_usd(q["unitRateUsd"])}{unit_label}  ->  Total: {format_usd(q["totalUsd"])}\n')
            if q["officialUnitRateUsd"] is not None and q["officialTotalUsd"] is not None:
                out.write(
                    f'Reference rate: {format_usd(q["officialUnitRateUsd"])}{unit_label}  ->  '
                    f'Total: {format_usd(q["officialTotalUsd"])} '
                    f'(save {format_usd(q["savingsUsd"])} / {q["savingsPct"]}%)\n'
                )
            out.write(
                f'$10 budget:     ~{q["perTenDollars"]["quantity"]} {q["perTenDollars"]["unit"]} at {q["resolution"]}\n'
            )
            out.write("\nvs Fixed Monthly Subscriptions (zero unused credit lock-in):\n")
            for plan in q["subscriptions"]:
                delta = plan["vsPlanDeltaUsd"]
                cmp_txt = (
                    f'save {format_usd(delta)} vs paying ${plan["monthlyUsd"]}/mo'
                    if delta >= 0
                    else f'{format_usd(abs(delta))} above ${plan["monthlyUsd"]}/mo'
                )
                unit_name = f'x {q["seconds"]}s clips' if q["type"] == "video" else "images"
                out.write(
                    f'  - {plan["name"]}: ${plan["monthlyUsd"]} buys {plan["breakEvenItems"]} {unit_name} PAYG ({cmp_txt})\n'
                )
            out.write(f'\nBilling: {q["billingNotes"]}\n')
            return 0

        if ns.command == "image":
            prompt = " ".join(ns.prompt).strip()
            if not prompt:
                raise ValueError("Prompt cannot be empty.")
            base_url = ns.base_url or os.environ.get("CLIPRELAY_BASE_URL") or DEFAULT_BASE_URL
            _, models = load_catalog(base_url=base_url, offline=bool(ns.offline or ns.dry_run), opener=opener)
            model = find_model(models, ns.model)
            if not model or model["type"] != "image":
                raise ValueError(
                    f'Unknown image model "{ns.model}". Run "cliprelay models --type image" to list supported image models.'
                )
            checked = _validate_model_options(
                model,
                res=ns.quality or model["defaultResolution"],
                ratio=ns.size,
            )
            quote = estimate_quote(models, model["id"], res=checked["resolution"], count=ns.count)
            client = ClipRelayClient(api_key=ns.api_key, base_url=base_url, opener=opener)
            req_spec = client.build_image_request(
                prompt,
                model=model["id"],
                size=checked["ratio"],
                quality=checked["resolution"],
                count=ns.count,
                background=ns.background,
                image_urls=ns.ref or None,
            )

            if ns.dry_run:
                dry = {
                    "dryRun": True,
                    "request": {
                        "method": req_spec["method"],
                        "url": req_spec["url"],
                        "headers": {
                            "Authorization": "Bearer <CLIPRELAY_API_KEY>",
                            "Content-Type": "application/json",
                        },
                        "body": req_spec["payload"],
                    },
                    "outputPath": ns.out,
                    "estimatedCostUsd": quote["totalUsd"],
                    "unitRateUsd": quote["unitRateUsd"],
                    "billing": quote["billingNotes"],
                }
                if ns.json:
                    out.write(json.dumps(dry, indent=2) + "\n")
                else:
                    out.write("[DRY RUN] No API call made, no API key required.\n\n")
                    out.write(f'{req_spec["method"]} {req_spec["url"]}\n')
                    out.write("Authorization: Bearer <CLIPRELAY_API_KEY>\n")
                    out.write("Content-Type:  application/json\n\n")
                    out.write(json.dumps(req_spec["payload"], indent=2) + "\n\n")
                    out.write(
                        f'Estimated cost: {format_usd(quote["totalUsd"])} '
                        f'({ns.count} x {format_usd(quote["unitRateUsd"])} @ {checked["resolution"]})\n'
                    )
                    out.write(f"Output target:  {ns.out}\n")
                return 0

            err.write(
                f'Generating {ns.count} image(s) with {model["id"]} ({checked["resolution"]}, {checked["ratio"]})...\n'
            )
            resp = client.generate_image(
                prompt,
                model=model["id"],
                size=checked["ratio"],
                quality=checked["resolution"],
                count=ns.count,
                background=ns.background,
                image_urls=ns.ref or None,
            )
            saved = client.save_image_response(resp, ns.out)
            if ns.json:
                out.write(
                    json.dumps(
                        {
                            "model": model["id"],
                            "resolution": checked["resolution"],
                            "size": checked["ratio"],
                            "estimatedCostUsd": quote["totalUsd"],
                            "saved": saved,
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                for item in saved:
                    out.write(f'Saved {item["path"]} ({_format_bytes(item["bytes"])})\n')
                out.write(
                    f'Estimated cost: {format_usd(quote["totalUsd"])} ({model["id"]} @ {checked["resolution"]})\n'
                )
            return 0

        if ns.command == "video":
            prompt = " ".join(ns.prompt).strip()
            if not prompt:
                raise ValueError("Prompt cannot be empty.")
            base_url = ns.base_url or os.environ.get("CLIPRELAY_BASE_URL") or DEFAULT_BASE_URL
            _, models = load_catalog(base_url=base_url, offline=bool(ns.offline or ns.dry_run), opener=opener)
            model = find_model(models, ns.model)
            if not model or model["type"] != "video":
                raise ValueError(
                    f'Unknown video model "{ns.model}". Run "cliprelay models --type video" to list supported video models.'
                )
            checked = _validate_model_options(
                model,
                res=ns.res or model["defaultResolution"],
                seconds=ns.seconds,
                ratio=ns.ratio,
            )
            quote = estimate_quote(
                models,
                model["id"],
                seconds=checked["seconds"],
                res=checked["resolution"],
                count=1,
            )
            client = ClipRelayClient(api_key=ns.api_key, base_url=base_url, opener=opener)
            req_spec = client.build_video_request(
                prompt,
                model=model["id"],
                seconds=checked["seconds"],
                res=checked["resolution"],
                ratio=checked["ratio"],
                generate_audio=ns.audio,
                first_frame_url=ns.first_frame,
                last_frame_url=ns.last_frame,
                reference_images=ns.ref or None,
            )

            if ns.dry_run:
                dry = {
                    "dryRun": True,
                    "request": {
                        "method": req_spec["method"],
                        "url": req_spec["url"],
                        "headers": {
                            "Authorization": "Bearer <CLIPRELAY_API_KEY>",
                            "Content-Type": "application/json",
                        },
                        "body": req_spec["payload"],
                    },
                    "pollEndpoint": f"{client.base_url}/v1/tasks/<task_id>",
                    "outputPath": ns.out,
                    "estimatedCostUsd": quote["totalUsd"],
                    "unitRateUsd": quote["unitRateUsd"],
                    "billing": quote["billingNotes"],
                }
                if ns.json:
                    out.write(json.dumps(dry, indent=2) + "\n")
                else:
                    out.write("[DRY RUN] No API call made, no API key required.\n\n")
                    out.write(f'{req_spec["method"]} {req_spec["url"]}\n')
                    out.write("Authorization: Bearer <CLIPRELAY_API_KEY>\n")
                    out.write("Content-Type:  application/json\n\n")
                    out.write(json.dumps(req_spec["payload"], indent=2) + "\n\n")
                    out.write(f"Poll endpoint:  GET {client.base_url}/v1/tasks/<task_id>\n")
                    out.write(
                        f'Estimated cost: {format_usd(quote["totalUsd"])} '
                        f'({checked["seconds"]}s x {format_usd(quote["unitRateUsd"])}/s @ {checked["resolution"]})\n'
                    )
                    out.write(f"Output target:  {ns.out}\n")
                return 0

            created = client.create_video_task(
                prompt,
                model=model["id"],
                seconds=checked["seconds"],
                res=checked["resolution"],
                ratio=checked["ratio"],
                generate_audio=ns.audio,
                first_frame_url=ns.first_frame,
                last_frame_url=ns.last_frame,
                reference_images=ns.ref or None,
            )
            if not ns.json:
                err.write(
                    f'Submitted task {created["taskId"]} ({model["id"]}, '
                    f'{checked["seconds"]}s @ {checked["resolution"]}, est. {format_usd(quote["totalUsd"])})\n'
                )

            def on_progress(p: Dict[str, Any]) -> None:
                if ns.json:
                    return
                pct = f' progress={p["progress"]}' if p.get("progress") is not None else ""
                warn = f' ({p["warning"]})' if p.get("warning") else ""
                err.write(f'[{p["elapsedSec"]}s] task={p["taskId"]} status={p.get("status") or "queued"}{pct}{warn}\n')

            done = client.wait_for_video_task(
                created["taskId"],
                poll_interval=ns.poll_interval,
                timeout=ns.timeout,
                on_progress=on_progress,
                sleep_fn=sleep_fn,
            )
            dl = client.download_to_file(done["videoUrl"], ns.out)
            if ns.json:
                out.write(
                    json.dumps(
                        {
                            "taskId": created["taskId"],
                            "model": model["id"],
                            "status": done["status"],
                            "videoUrl": done["videoUrl"],
                            "path": dl["path"],
                            "bytes": dl["bytes"],
                            "estimatedCostUsd": quote["totalUsd"],
                        },
                        indent=2,
                    )
                    + "\n"
                )
            else:
                out.write(f'Saved {dl["path"]} ({_format_bytes(dl["bytes"])})\n')
                out.write(f'Task ID: {created["taskId"]} · Estimated cost: {format_usd(quote["totalUsd"])}\n')
            return 0

        if ns.command == "mcp":
            api_key = ns.api_key or os.environ.get("CLIPRELAY_API_KEY", "")
            if ns.write:
                res = write_mcp_config(client=ns.client, target_path=ns.path, api_key=api_key, endpoint=ns.endpoint)
                if ns.json:
                    out.write(
                        json.dumps(
                            {
                                "written": True,
                                "client": res["client"],
                                "path": res["writtenPath"],
                                "endpoint": res["endpoint"],
                                "config": res["merged"],
                            },
                            indent=2,
                        )
                        + "\n"
                    )
                else:
                    out.write(f'Wrote ClipRelay remote MCP config for "{res["client"]}" -> {res["writtenPath"]}\n')
                    if not api_key:
                        out.write('Replace "YOUR_CLIPRELAY_API_KEY" with your key from https://cliprelayai.com/relay\n')
                    out.write("Tools exposed: list_models ($0 free verify), generate_image, generate_video, get_task\n")
                return 0

            spec = get_mcp_config(client=ns.client, api_key=api_key, endpoint=ns.endpoint)
            if ns.json:
                out.write(json.dumps(spec, indent=2) + "\n")
                return 0
            out.write(f'Remote MCP config for "{spec["client"]}" (zero local server install required)\n')
            out.write(f'Endpoint:     {spec["endpoint"]}\n')
            out.write(f'Default file: {spec["defaultPath"]}\n\n')
            if spec["cliCommand"]:
                out.write(f'One-liner for Claude Code:\n  {spec["cliCommand"]}\n\n')
            out.write(f'JSON snippet:\n{json.dumps(spec["config"], indent=2)}\n\n')
            out.write(f'Tip: Add --write to merge this directly into {spec["defaultPath"]}\n')
            return 0

        parser.print_help(file=out)
        return 0
    except ClipRelayError as exc:
        err.write(f"Error: {exc}\n")
        if exc.refunded and "100% refunded" not in str(exc).lower():
            err.write("Billing notice: Failed generations are automatically 100% refunded ($0.00 charged).\n")
        return 1
    except Exception as exc:
        err.write(f"Error: {exc}\n")
        return 1


def main() -> None:
    raise SystemExit(run_cli())
