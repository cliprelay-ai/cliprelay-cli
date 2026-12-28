# cliprelay (Python CLI & SDK)

Zero-dependency CLI and lightweight synchronous Python SDK (stdlib `urllib.request` only) for **ClipRelay AI** pay-as-you-go video and image generation, batch USD cost quoting, and remote MCP setup (`https://cliprelayai.com/mcp`).

- **Runtime dependencies:** `0` (Python >= 3.9 standard library only)
- **Billing:** `$0/mo` minimum, `0%` top-up fee, `100%` automatic refund on failed tasks (`$0.00` charged)
- **No-code studio:** https://cliprelayai.com/video
- **Source & Node.js CLI (`npx cliprelay`):** https://github.com/cliprelay-ai/cliprelay-cli

## Install

```bash
pip install cliprelay
```

## CLI Quickstart

```bash
# Live visual models & USD rates (auto-fallback to offline snapshot)
cliprelay models
cliprelay models --type video
cliprelay models --type image

# Exact batch USD cost estimation
cliprelay quote muse-video-2 --seconds 6 --res 720p --count 10
cliprelay quote happywan --seconds 15 --res 1080p --count 5
cliprelay quote gpt-image-2.6 --res 2k --count 100

# Dry-run without API key
cliprelay image "Matte ceramic cup on concrete" -m gpt-image-2.6 --size 16:9 --quality 2k -o out.png --dry-run
cliprelay video "Aerial fog rolling over coastal cliffs" -m muse-video-2 --seconds 5 --res 720p --ratio 16:9 -o out.mp4 --dry-run

# Generate & download (requires CLIPRELAY_API_KEY)
export CLIPRELAY_API_KEY="sk-your-key"
cliprelay image "Minimalist watch packshot" -m gpt-image-2.6 --size 1:1 --quality 2k --background transparent -o watch.png
cliprelay video "Rain droplets on neon window, 35mm" -m muse-video-2 --seconds 6 --res 720p --ratio 16:9 -o rain.mp4

# Remote MCP config for Claude Code / Cursor / Windsurf
cliprelay mcp --client cursor
cliprelay mcp --client claude
cliprelay mcp --client windsurf --write
```

## Python SDK

```python
import os
from cliprelay import ClipRelayClient

client = ClipRelayClient(api_key=os.environ["CLIPRELAY_API_KEY"])

img = client.generate_image(
    "Studio packshot of glass perfume bottle, clean soft lighting",
    model="nano-banana-3",
    size="4:5",
    quality="2k",
)
client.save_image_response(img, "perfume.png")

job = client.create_video_task(
    "Slow dolly through sunlit bamboo grove",
    model="muse-video-2",
    seconds=5,
    res="720p",
    ratio="16:9",
)
done = client.wait_for_video_task(job["taskId"], poll_interval=5)
client.download_to_file(done["videoUrl"], "bamboo.mp4")
```

## License

MIT
