# cliprelay

Zero-dependency CLI and lightweight Node.js / Python SDK for **ClipRelay AI** pay-as-you-go video and image generation, batch USD cost quoting, and one-command remote MCP setup (`https://cliprelayai.com/mcp`).

- **Runtime dependencies:** `0` (Node.js >= 18 native `fetch`; Python >= 3.9 stdlib `urllib.request`)
- **Billing model:** `$0/mo` minimum, `0%` top-up fee, `100%` automatic refund on failed generations (`$0.00` charged)
- **No-code web studio:** https://cliprelayai.com/video
- **API keys & live docs:** https://cliprelayai.com/relay

---

## Quickstart

### Node.js (npx / npm)

```bash
# Inspect live visual models & USD rates (works offline with built-in snapshot)
npx cliprelay models
npx cliprelay models --type video
npx cliprelay models --type image

# Estimate exact batch cost before spending a cent
npx cliprelay quote muse-video-2 --seconds 6 --res 720p --count 10
npx cliprelay quote happywan --seconds 15 --res 1080p --count 5
npx cliprelay quote gpt-image-2.6 --res 2k --count 100

# Dry-run image / video requests (no API key required)
npx cliprelay image "Matte black ceramic espresso cup on concrete, studio softbox" -m gpt-image-2.6 --size 16:9 --quality 2k -o out.png --dry-run
npx cliprelay video "Slow drone dolly over misty pine forest at sunrise" -m muse-video-2 --seconds 5 --res 720p --ratio 16:9 -o out.mp4 --dry-run

# Generate & save to disk (requires CLIPRELAY_API_KEY)
export CLIPRELAY_API_KEY="sk-your-key"
npx cliprelay image "Minimalist product packshot, clean studio light" -m gpt-image-2.6 --size 1:1 --quality 2k --background transparent -o packshot.png
npx cliprelay video "Cyberpunk street noodle stall in rain, handheld 35mm" -m muse-video-2 --seconds 6 --res 720p --ratio 16:9 -o clip.mp4

# Configure zero-install remote MCP for Cursor / Claude Code / Windsurf
npx cliprelay mcp --client cursor
npx cliprelay mcp --client claude
npx cliprelay mcp --client windsurf
npx cliprelay mcp --client cursor --write
```

### Python (pip)

```bash
pip install cliprelay

cliprelay models --type video
cliprelay quote seedance-2.6-flash --seconds 10 --res 720p --count 4
cliprelay image "Editorial sneaker studio photo" -m nano-banana-3 --size 16:9 --quality 2k -o out.png --dry-run
cliprelay video "Close-up pour-over coffee steam in morning sunlight" -m happywan --seconds 8 --res 720p --ratio 16:9 -o out.mp4 --dry-run
cliprelay mcp --client claude
```

---

## Visual Model Rates & Capabilities

Rates below reflect ClipRelay AI pay-as-you-go pricing vs published reference rates (`$0/mo`, `0%` top-up fee, automatic `100%` refund on task failure). Run `cliprelay models` at any time to fetch live rates from `https://cliprelayai.com/v1/cliprelay-pricing`.

### Core Video Models (per second)

| Model ID | Provider | Duration | ClipRelay Rate (USD/s) | Reference Rate (USD/s) | Highlights |
| --- | --- | --- | --- | --- | --- |
| `muse-video-2` | Meta | 4–30s | `720p`: **$0.018** | `$0.025` | `$0.018/s` 720p + native audio, up to 10 ref images (~555s per `$10`) |
| `happywan` | Alibaba | 4–45s | `480p`: **$0.029** · `720p`: **$0.058** · `1080p`: **$0.116** | `$0.05` / `$0.10` / `$0.20` | Up to 45s continuous, 70 multimodal refs (50 img / 10 vid / 10 audio), edit/extend |
| `kling-4.5-preview` | Kuaishou | 4–45s | `480p`: **$0.046** · `1080p`: **$0.159** | `$0.049` / `$0.197` | 4–45s, cheap `480p` draft -> `1080p` final, start/end frames, native audio |
| `seedance-2.6-flash` | ByteDance | 4–30s | `720p`: **$0.088** · `1080p`: **$0.176** | `$0.1015` / `$0.2035` | Fast Seedance 2.6 with native audio, multi-ref, and video editing |
| `seedance-2.5` | ByteDance | 4–30s | `480p`: **$0.075** · `720p`: **$0.145** · `1080p`: **$0.359** · `4k`: **$0.769** | `$0.1028` / `$0.2311` / `$0.5686` / `$0.9137` | 480p–4K, draft mode, start/end frames, up to 50 multimodal refs |
| `seedance-2.6` | ByteDance | 4–30s | `720p`: **$0.219** · `1080p`: **$0.539** · `4k`: **$0.869** | `$0.2527` / `$0.6221` / `$1.0109` | Flagship 4–30s up to 4K, 30 img + 10 vid + 10 audio refs, native audio |

Additional active video models included in `cliprelay models --type video`: `wan-3.0`, `pixverse-v7` (3–60s), `seedance-2.5-flash`, `seedance-2.0-mini`, `minimax-h3`, `magi-2`, `gemini-omni-1.2-flash`.

### Core Image Models (per image)

| Model ID | Provider | ClipRelay Rate (USD/img) | Reference Rate (USD/img) | Whole Images / `$10` | Highlights |
| --- | --- | --- | --- | ---: | --- |
| `muse-image-2` | Meta | `1k`: **$0.005** · `2k`: **$0.007** | `$0.010` / `$0.010` | 2,000 (1K) / 1,428 (2K) | Up to 10 ref images (`$0` surcharge) |
| `seedream-5.5` | ByteDance | `1k`: **$0.0099** · `2k`: **$0.0198** | `$0.020` / `$0.035` | 1,010 (1K) / 505 (2K) | Bilingual poster typography & commercial portraits |
| `gpt-image-2.6` | OpenAI | `1k`: **$0.016** · `2k`: **$0.019** · `4k`: **$0.024** | `$0.040` / `$0.080` / `$0.120` | 625 (1K) / 526 (2K) | Native transparent PNG, up to 16 ref images (`$0` surcharge) |
| `nano-banana-3` | Google | `1k`: **$0.018** · `2k`: **$0.022** · `4k`: **$0.028** | `$0.0336` / `$0.0504` / `$0.113` | 555 (1K) / 454 (2K) | 14 aspect ratios incl. ultrawide, up to 14 ref images (`$0` surcharge) |

Additional active image models included in `cliprelay models --type image`: `nano-banana-pro`, `nano-banana-2-lite`, `grok-imagine-2.0`.

---

## Lightweight SDK Usage

### Node.js (`cliprelay`)

```js
import { ClipRelayClient } from "cliprelay";

const client = new ClipRelayClient({ apiKey: process.env.CLIPRELAY_API_KEY });

// 1. Generate and save an image
const img = await client.generateImage({
  model: "gpt-image-2.6",
  prompt: "Studio packshot of matte aluminum headphones, soft key light",
  size: "1:1",
  quality: "2k",
  background: "transparent",
});
await client.saveImageResponse(img, "headphones.png");

// 2. Submit a video job, poll until completion, and download MP4
const { taskId } = await client.createVideoTask({
  model: "muse-video-2",
  prompt: "Macro shot of rain droplets sliding down a neon-lit car window",
  seconds: 6,
  res: "720p",
  ratio: "16:9",
});
const done = await client.waitForVideoTask(taskId, {
  pollIntervalMs: 5000,
  onProgress: (p) => console.error(`[${p.elapsedSec}s] ${p.status}`),
});
await client.downloadToFile(done.videoUrl, "rain.mp4");
```

### Python (`cliprelay`)

```python
import os
from cliprelay import ClipRelayClient

client = ClipRelayClient(api_key=os.environ["CLIPRELAY_API_KEY"])

# 1. Generate and save an image
img = client.generate_image(
    "Minimalist ceramic vase on travertine pedestal, warm directional light",
    model="nano-banana-3",
    size="4:5",
    quality="2k",
)
client.save_image_response(img, "vase.png")

# 2. Submit a video job, poll until completion, and download MP4
job = client.create_video_task(
    "Slow tracking shot across a sunlit Tokyo alleyway at golden hour",
    model="happywan",
    seconds=8,
    res="720p",
    ratio="16:9",
)
done = client.wait_for_video_task(job["taskId"], poll_interval=5)
client.download_to_file(done["videoUrl"], "tokyo.mp4")
```

---

## Remote MCP for Cursor / Claude Code / Windsurf

ClipRelay hosts a zero-install Streamable HTTP / SSE MCP server at `https://cliprelayai.com/mcp` exposing `list_models` (`$0` free verification), `generate_image`, `generate_video`, and `get_task`.

Generate or write the config with one command:

```bash
# Print Claude Code one-liner & .mcp.json snippet
npx cliprelay mcp --client claude

# Merge directly into .cursor/mcp.json
CLIPRELAY_API_KEY="sk-your-key" npx cliprelay mcp --client cursor --write

# Merge directly into ~/.codeium/windsurf/mcp_config.json
CLIPRELAY_API_KEY="sk-your-key" npx cliprelay mcp --client windsurf --write
```

### Example Prompts Inside Cursor / Claude Code

- *"Call ClipRelay `list_models` to verify connectivity, then generate a 2K 16:9 transparent PNG hero illustration with `gpt-image-2.6` and save the URL into `public/hero-spec.json`."*
- *"Use ClipRelay `generate_video` with `muse-video-2` (6s, 720p, 16:9) to render a product teaser clip and poll `get_task` until the MP4 URL is ready."*

---

## No-Code Web Workbench

Prefer visual shot iteration, frame extraction, multi-shot storyboards, or side-by-side model comparison without writing code? Open the web studio directly:

- Video Workbench: https://cliprelayai.com/video
- Image Workbench: https://cliprelayai.com/image
- Live Pricing Table: https://cliprelayai.com/pricing

## License

MIT — see [LICENSE](./LICENSE).
