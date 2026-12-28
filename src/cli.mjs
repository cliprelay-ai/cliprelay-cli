/**
 * ClipRelay CLI entrypoint & command dispatcher.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  DEFAULT_BASE_URL,
  MCP_ENDPOINT_URL,
  findModel,
  listCatalogModels,
  loadCatalog,
  normalizeResolutionToken,
} from "./catalog.mjs";
import { ClipRelayClient } from "./client.mjs";
import { formatBytes, formatRateSummary, formatSpecSummary, formatTable } from "./format.mjs";
import { SUPPORTED_MCP_CLIENTS, getMcpConfig, writeMcpConfig } from "./mcp.mjs";
import { estimateQuote, formatUsd } from "./quote.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PKG_VERSION = (() => {
  try {
    const pkg = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "package.json"), "utf8"));
    return pkg.version || "0.1.0";
  } catch {
    return "0.1.0";
  }
})();

function renderMainHelp() {
  return `cliprelay v${PKG_VERSION} — Pay-as-you-go AI Video & Image CLI + Remote MCP Helper

Usage:
  cliprelay <command> [options]

Commands:
  models [--type video|image] [--offline] [--json]
      List active visual models with live USD pricing, duration/ref specs, and aspect ratios.

  quote <model> [--seconds 6] [--res 720p] [--count 10] [--offline] [--json]
      Estimate exact USD batch cost and compare against reference & monthly plan rates.

  image "<prompt>" [-m gpt-image-2.6] [--size 16:9] [--quality 2k] [-o out.png] [--dry-run]
      Generate images via /v1/images/generations and save to disk.

  video "<prompt>" [-m muse-video-2] [--seconds 5] [--res 720p] [--ratio 16:9] [-o out.mp4] [--dry-run]
      Submit video job via /v1/video/generations, poll /v1/tasks/<id>, and download MP4.

  mcp [--client claude|cursor|windsurf] [--write] [--path <file>]
      Print or write zero-install remote MCP config (${MCP_ENDPOINT_URL}).

Global options:
  --api-key <key>      API key (defaults to CLIPRELAY_API_KEY env var)
  --base-url <url>     API base URL (defaults to ${DEFAULT_BASE_URL})
  --json               Output machine-readable JSON
  -h, --help           Show help
  -v, --version        Show CLI version

No-code studio: https://cliprelayai.com/video
API keys & docs: https://cliprelayai.com/relay`;
}

function parseCommandArgs(argv, spec) {
  const values = {};
  const positionals = [];
  const multiFlags = new Set(spec.multi || []);
  const boolFlags = new Set(spec.booleans || []);
  const aliases = spec.aliases || {};

  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === "--") {
      positionals.push(...argv.slice(i + 1));
      break;
    }
    if (!token.startsWith("-") || token === "-") {
      positionals.push(token);
      continue;
    }

    if (token.startsWith("--no-")) {
      const bare = token.slice(5);
      if (boolFlags.has(bare)) {
        values[bare] = false;
        continue;
      }
    }

    let rawName = token;
    let inlineVal;
    const eqIdx = token.indexOf("=");
    if (eqIdx !== -1) {
      rawName = token.slice(0, eqIdx);
      inlineVal = token.slice(eqIdx + 1);
    }

    const mapped = aliases[rawName] || (rawName.startsWith("--") ? rawName.slice(2) : null);
    if (!mapped) {
      throw new Error(`Unknown option "${rawName}". Run "cliprelay --help" for usage.`);
    }

    if (boolFlags.has(mapped)) {
      if (inlineVal !== undefined) {
        values[mapped] = inlineVal !== "false" && inlineVal !== "0";
      } else {
        values[mapped] = true;
      }
      continue;
    }

    const allowedValueFlags = new Set(spec.values || []);
    if (!allowedValueFlags.has(mapped)) {
      throw new Error(`Unknown option "${rawName}". Run "cliprelay --help" for usage.`);
    }

    let val = inlineVal;
    if (val === undefined) {
      if (i + 1 >= argv.length) {
        throw new Error(`Option "${rawName}" requires a value.`);
      }
      val = argv[i + 1];
      i += 1;
    }

    if (multiFlags.has(mapped)) {
      if (!Array.isArray(values[mapped])) values[mapped] = [];
      values[mapped].push(val);
    } else {
      values[mapped] = val;
    }
  }

  return { values, positionals };
}

function validateModelOptions(model, { res, seconds, ratio }) {
  const normalizedRes = res ? normalizeResolutionToken(res, model.type) : model.defaultResolution;
  if (!Object.prototype.hasOwnProperty.call(model.retail, normalizedRes)) {
    throw new Error(
      `Model "${model.id}" does not support resolution "${res}". Supported tiers: ${model.resolutions.join(", ")}.`,
    );
  }

  let validatedSeconds = null;
  if (model.type === "video") {
    const parsedSec = Number(seconds);
    if (!Number.isInteger(parsedSec) || parsedSec < 1) {
      throw new Error(`Invalid --seconds "${seconds}". Must be an integer.`);
    }
    if (model.duration && (parsedSec < model.duration.min || parsedSec > model.duration.max)) {
      throw new Error(
        `Model "${model.id}" supports duration ${model.duration.min}–${model.duration.max}s (got ${parsedSec}s).`,
      );
    }
    validatedSeconds = parsedSec;
  }

  const cleanRatio = String(ratio || "").trim();
  if (cleanRatio && Array.isArray(model.aspectRatios) && model.aspectRatios.length > 0) {
    if (!model.aspectRatios.includes(cleanRatio)) {
      throw new Error(
        `Model "${model.id}" does not support aspect ratio "${cleanRatio}". Supported ratios: ${model.aspectRatios.join(", ")}.`,
      );
    }
  }

  return { resolution: normalizedRes, seconds: validatedSeconds, ratio: cleanRatio };
}

async function handleModels(argv, io) {
  const { values } = parseCommandArgs(argv, {
    values: ["type", "base-url"],
    booleans: ["offline", "json", "help"],
    aliases: { "-t": "type", "-h": "help" },
  });

  if (values.help) {
    io.writeOut(
      `Usage: cliprelay models [--type video|image] [--offline] [--json]\n\nLists active visual models with USD rates, specs, and aspect ratios.\n`,
    );
    return 0;
  }

  const filterType = String(values.type || "all").trim().toLowerCase();
  if (!["all", "video", "image"].includes(filterType)) {
    throw new Error(`Invalid --type "${values.type}". Expected "video" or "image".`);
  }

  const baseUrl = values["base-url"] || process.env.CLIPRELAY_BASE_URL || DEFAULT_BASE_URL;
  const { source, models } = await loadCatalog({
    baseUrl,
    offline: Boolean(values.offline),
    fetchImpl: io.fetchImpl,
  });
  const list = listCatalogModels(models, { type: filterType });

  if (values.json) {
    io.writeOut(`${JSON.stringify({ source, count: list.length, models: list }, null, 2)}\n`);
    return 0;
  }

  const rows = list.map((m) => [
    m.id,
    m.type,
    m.provider,
    formatRateSummary(m),
    formatSpecSummary(m),
    (m.aspectRatios || []).slice(0, 6).join(",") + ((m.aspectRatios || []).length > 6 ? ",..." : ""),
  ]);

  io.writeOut(`ClipRelay AI Visual Models (${list.length} active · source: ${source})\n\n`);
  io.writeOut(`${formatTable(["MODEL ID", "TYPE", "PROVIDER", "RATES (USD)", "SPECS", "RATIOS"], rows)}\n\n`);
  io.writeOut(`Pay-as-you-go: $0/mo minimum · 0% top-up fee · 100% auto-refund on failure ($0.00 charged).\n`);
  io.writeOut(`Try a cost breakdown: cliprelay quote muse-video-2 --seconds 6 --count 10\n`);
  return 0;
}

async function handleQuote(argv, io) {
  const { values, positionals } = parseCommandArgs(argv, {
    values: ["seconds", "res", "quality", "count", "base-url"],
    booleans: ["offline", "json", "help"],
    aliases: {
      "-s": "seconds",
      "-r": "res",
      "-q": "quality",
      "-n": "count",
      "-h": "help",
    },
  });

  if (values.help || positionals.length === 0) {
    io.writeOut(
      `Usage: cliprelay quote <model> [--seconds 6] [--res 720p] [--count 10] [--offline] [--json]\n\nExamples:\n  cliprelay quote muse-video-2 --seconds 6 --res 720p --count 10\n  cliprelay quote happywan --seconds 15 --res 1080p --count 5\n  cliprelay quote gpt-image-2.6 --res 2k --count 100\n`,
    );
    return positionals.length === 0 && !values.help ? 1 : 0;
  }

  const modelId = positionals[0];
  const baseUrl = values["base-url"] || process.env.CLIPRELAY_BASE_URL || DEFAULT_BASE_URL;
  const { source, models } = await loadCatalog({
    baseUrl,
    offline: Boolean(values.offline),
    fetchImpl: io.fetchImpl,
  });

  const q = estimateQuote(models, {
    modelId,
    seconds: values.seconds !== undefined ? Number(values.seconds) : undefined,
    res: values.res || values.quality,
    count: values.count !== undefined ? Number(values.count) : 1,
  });

  if (values.json) {
    io.writeOut(`${JSON.stringify({ source, ...q }, null, 2)}\n`);
    return 0;
  }

  const unitLabel = q.type === "video" ? "/sec" : "/image";
  const workloadDesc =
    q.type === "video"
      ? `${q.count} x ${q.seconds}s (${q.count * q.seconds}s total) @ ${q.resolution}`
      : `${q.count} image(s) @ ${q.resolution}`;

  io.writeOut(`Quote: ${q.modelId} (${q.label} · ${q.provider}) [catalog: ${source}]\n`);
  io.writeOut(`Workload:       ${workloadDesc}\n`);
  io.writeOut(`ClipRelay rate: ${formatUsd(q.unitRateUsd)}${unitLabel}  ->  Total: ${formatUsd(q.totalUsd)}\n`);
  if (q.officialUnitRateUsd !== null && q.officialTotalUsd !== null) {
    io.writeOut(
      `Reference rate: ${formatUsd(q.officialUnitRateUsd)}${unitLabel}  ->  Total: ${formatUsd(q.officialTotalUsd)} (save ${formatUsd(q.savingsUsd)} / ${q.savingsPct}%)\n`,
    );
  }
  io.writeOut(
    `$10 budget:     ~${q.perTenDollars.quantity} ${q.perTenDollars.unit} at ${q.resolution}\n`,
  );
  io.writeOut(`\nvs Fixed Monthly Subscriptions (zero unused credit lock-in):\n`);
  for (const plan of q.subscriptions) {
    const cmp =
      plan.vsPlanDeltaUsd >= 0
        ? `save ${formatUsd(plan.vsPlanDeltaUsd)} vs paying $${plan.monthlyUsd}/mo`
        : `${formatUsd(Math.abs(plan.vsPlanDeltaUsd))} above $${plan.monthlyUsd}/mo`;
    const unitName = q.type === "video" ? `x ${q.seconds}s clips` : "images";
    io.writeOut(
      `  - ${plan.name}: $${plan.monthlyUsd} buys ${plan.breakEvenItems} ${unitName} PAYG (${cmp})\n`,
    );
  }
  io.writeOut(`\nBilling: ${q.billingNotes}\n`);
  return 0;
}

async function handleImage(argv, io) {
  const { values, positionals } = parseCommandArgs(argv, {
    values: ["model", "size", "quality", "res", "count", "background", "ref", "out", "api-key", "base-url"],
    booleans: ["dry-run", "offline", "json", "help"],
    multi: ["ref"],
    aliases: {
      "-m": "model",
      "-s": "size",
      "--ratio": "size",
      "--aspect-ratio": "size",
      "-q": "quality",
      "-r": "res",
      "-n": "count",
      "-o": "out",
      "-h": "help",
    },
  });

  if (values.help || positionals.length === 0) {
    io.writeOut(
      `Usage: cliprelay image "<prompt>" [-m gpt-image-2.6] [--size 16:9] [--quality 2k] [-o out.png] [--dry-run]\n\nOptions:\n  -m, --model <id>        Image model ID (default: gpt-image-2.6)\n  --size <ratio>          Aspect ratio e.g. 1:1, 16:9, 9:16 (default: 1:1)\n  --quality <tier>        Resolution tier: 1k, 2k, 4k (default: model default)\n  -n, --count <num>       Number of images to generate (default: 1)\n  --background <mode>     Optional e.g. transparent (gpt-image-2.6)\n  --ref <url>             Reference image URL (repeatable)\n  -o, --out <path>        Output file path (default: out.png)\n  --dry-run               Print exact HTTP request & USD estimate without API key\n  --json                  Output JSON\n`,
    );
    return positionals.length === 0 && !values.help ? 1 : 0;
  }

  const prompt = positionals.join(" ").trim();
  if (!prompt) throw new Error("Prompt cannot be empty.");

  const modelId = values.model || "gpt-image-2.6";
  const baseUrl = values["base-url"] || process.env.CLIPRELAY_BASE_URL || DEFAULT_BASE_URL;
  const count = values.count !== undefined ? Number(values.count) : 1;
  if (!Number.isInteger(count) || count < 1) {
    throw new Error(`Invalid --count "${values.count}". Must be a positive integer.`);
  }

  const { models } = await loadCatalog({
    baseUrl,
    offline: Boolean(values.offline || values["dry-run"]),
    fetchImpl: io.fetchImpl,
  });
  const model = findModel(models, modelId);
  if (!model || model.type !== "image") {
    throw new Error(
      `Unknown image model "${modelId}". Run "cliprelay models --type image" to list supported image models.`,
    );
  }

  const requestedQuality = values.quality || values.res || model.defaultResolution;
  const requestedSize = values.size || "1:1";
  const checked = validateModelOptions(model, {
    res: requestedQuality,
    ratio: requestedSize,
  });

  const quote = estimateQuote(models, {
    modelId: model.id,
    res: checked.resolution,
    count,
  });

  const outPath = values.out || "out.png";
  const client = new ClipRelayClient({
    apiKey: values["api-key"] || process.env.CLIPRELAY_API_KEY || "",
    baseUrl,
    fetchImpl: io.fetchImpl,
  });
  const reqSpec = client.buildImageRequest({
    prompt,
    model: model.id,
    size: checked.ratio,
    quality: checked.resolution,
    count,
    background: values.background,
    imageUrls: values.ref,
  });

  if (values["dry-run"]) {
    const dryPayload = {
      dryRun: true,
      request: {
        method: reqSpec.method,
        url: reqSpec.url,
        headers: {
          Authorization: "Bearer <CLIPRELAY_API_KEY>",
          "Content-Type": "application/json",
        },
        body: reqSpec.payload,
      },
      outputPath: outPath,
      estimatedCostUsd: quote.totalUsd,
      unitRateUsd: quote.unitRateUsd,
      billing: quote.billingNotes,
    };
    if (values.json) {
      io.writeOut(`${JSON.stringify(dryPayload, null, 2)}\n`);
    } else {
      io.writeOut(`[DRY RUN] No API call made, no API key required.\n\n`);
      io.writeOut(`${reqSpec.method} ${reqSpec.url}\n`);
      io.writeOut(`Authorization: Bearer <CLIPRELAY_API_KEY>\n`);
      io.writeOut(`Content-Type:  application/json\n\n`);
      io.writeOut(`${JSON.stringify(reqSpec.payload, null, 2)}\n\n`);
      io.writeOut(
        `Estimated cost: ${formatUsd(quote.totalUsd)} (${count} x ${formatUsd(quote.unitRateUsd)} @ ${checked.resolution})\n`,
      );
      io.writeOut(`Output target:  ${outPath}\n`);
    }
    return 0;
  }

  io.writeErr(`Generating ${count} image(s) with ${model.id} (${checked.resolution}, ${checked.ratio})...\n`);
  try {
    const resp = await client.generateImage({
      prompt,
      model: model.id,
      size: checked.ratio,
      quality: checked.resolution,
      count,
      background: values.background,
      imageUrls: values.ref,
    });
    const saved = await client.saveImageResponse(resp, outPath);
    if (values.json) {
      io.writeOut(
        `${JSON.stringify({ model: model.id, resolution: checked.resolution, size: checked.ratio, estimatedCostUsd: quote.totalUsd, saved }, null, 2)}\n`,
      );
    } else {
      for (const file of saved) {
        io.writeOut(`Saved ${file.path} (${formatBytes(file.bytes)})\n`);
      }
      io.writeOut(`Estimated cost: ${formatUsd(quote.totalUsd)} (${model.id} @ ${checked.resolution})\n`);
    }
    return 0;
  } catch (err) {
    if (err.refunded) {
      io.writeErr(`Error: ${err.message}\n`);
      io.writeErr(`Billing notice: Failed image requests are automatically 100% refunded ($0.00 charged).\n`);
    } else {
      io.writeErr(`Error: ${err.message}\n`);
    }
    return 1;
  }
}

async function handleVideo(argv, io) {
  const { values, positionals } = parseCommandArgs(argv, {
    values: [
      "model",
      "seconds",
      "res",
      "ratio",
      "out",
      "first-frame",
      "last-frame",
      "ref",
      "poll-interval",
      "timeout",
      "api-key",
      "base-url",
    ],
    booleans: ["audio", "dry-run", "offline", "json", "help"],
    multi: ["ref"],
    aliases: {
      "-m": "model",
      "-s": "seconds",
      "-r": "res",
      "-o": "out",
      "-h": "help",
      "--duration": "seconds",
      "--aspect-ratio": "ratio",
    },
  });

  if (values.help || positionals.length === 0) {
    io.writeOut(
      `Usage: cliprelay video "<prompt>" [-m muse-video-2] [--seconds 5] [--res 720p] [--ratio 16:9] [-o out.mp4] [--dry-run]\n\nOptions:\n  -m, --model <id>        Video model ID (default: muse-video-2)\n  -s, --seconds <int>     Duration in integer seconds (default: 5)\n  -r, --res <tier>        Resolution tier e.g. 480p, 720p, 1080p, 4k\n  --ratio <ratio>         Aspect ratio e.g. 16:9, 9:16, 1:1 (default: 16:9)\n  --audio / --no-audio    Toggle native audio generation when optional\n  --first-frame <url>     Start frame image URL\n  --last-frame <url>      End frame image URL\n  --ref <url>             Reference image URL (repeatable)\n  -o, --out <path>        Output MP4 path (default: out.mp4)\n  --poll-interval <sec>   Task polling interval in seconds (default: 5)\n  --timeout <sec>         Max wait time in seconds (default: 900)\n  --dry-run               Print exact HTTP request & USD estimate without API key\n  --json                  Output JSON\n`,
    );
    return positionals.length === 0 && !values.help ? 1 : 0;
  }

  const prompt = positionals.join(" ").trim();
  if (!prompt) throw new Error("Prompt cannot be empty.");

  const modelId = values.model || "muse-video-2";
  const baseUrl = values["base-url"] || process.env.CLIPRELAY_BASE_URL || DEFAULT_BASE_URL;

  const { models } = await loadCatalog({
    baseUrl,
    offline: Boolean(values.offline || values["dry-run"]),
    fetchImpl: io.fetchImpl,
  });
  const model = findModel(models, modelId);
  if (!model || model.type !== "video") {
    throw new Error(
      `Unknown video model "${modelId}". Run "cliprelay models --type video" to list supported video models.`,
    );
  }

  const seconds = values.seconds !== undefined ? Number(values.seconds) : 5;
  const requestedRes = values.res || model.defaultResolution;
  const requestedRatio = values.ratio || "16:9";
  const checked = validateModelOptions(model, {
    res: requestedRes,
    seconds,
    ratio: requestedRatio,
  });

  const quote = estimateQuote(models, {
    modelId: model.id,
    seconds: checked.seconds,
    res: checked.resolution,
    count: 1,
  });

  const outPath = values.out || "out.mp4";
  const client = new ClipRelayClient({
    apiKey: values["api-key"] || process.env.CLIPRELAY_API_KEY || "",
    baseUrl,
    fetchImpl: io.fetchImpl,
  });

  const reqSpec = client.buildVideoRequest({
    prompt,
    model: model.id,
    seconds: checked.seconds,
    res: checked.resolution,
    ratio: checked.ratio,
    generateAudio: typeof values.audio === "boolean" ? values.audio : undefined,
    firstFrameUrl: values["first-frame"],
    lastFrameUrl: values["last-frame"],
    referenceImages: values.ref,
  });

  if (values["dry-run"]) {
    const dryPayload = {
      dryRun: true,
      request: {
        method: reqSpec.method,
        url: reqSpec.url,
        headers: {
          Authorization: "Bearer <CLIPRELAY_API_KEY>",
          "Content-Type": "application/json",
        },
        body: reqSpec.payload,
      },
      pollEndpoint: `${client.baseUrl}/v1/tasks/<task_id>`,
      outputPath: outPath,
      estimatedCostUsd: quote.totalUsd,
      unitRateUsd: quote.unitRateUsd,
      billing: quote.billingNotes,
    };
    if (values.json) {
      io.writeOut(`${JSON.stringify(dryPayload, null, 2)}\n`);
    } else {
      io.writeOut(`[DRY RUN] No API call made, no API key required.\n\n`);
      io.writeOut(`${reqSpec.method} ${reqSpec.url}\n`);
      io.writeOut(`Authorization: Bearer <CLIPRELAY_API_KEY>\n`);
      io.writeOut(`Content-Type:  application/json\n\n`);
      io.writeOut(`${JSON.stringify(reqSpec.payload, null, 2)}\n\n`);
      io.writeOut(`Poll endpoint:  GET ${client.baseUrl}/v1/tasks/<task_id>\n`);
      io.writeOut(
        `Estimated cost: ${formatUsd(quote.totalUsd)} (${checked.seconds}s x ${formatUsd(quote.unitRateUsd)}/s @ ${checked.resolution})\n`,
      );
      io.writeOut(`Output target:  ${outPath}\n`);
    }
    return 0;
  }

  const pollIntervalSec = values["poll-interval"] !== undefined ? Number(values["poll-interval"]) : 5;
  const timeoutSec = values.timeout !== undefined ? Number(values.timeout) : 900;
  if (!Number.isFinite(pollIntervalSec) || pollIntervalSec <= 0) {
    throw new Error(`Invalid --poll-interval "${values["poll-interval"]}".`);
  }
  if (!Number.isFinite(timeoutSec) || timeoutSec <= 0) {
    throw new Error(`Invalid --timeout "${values.timeout}".`);
  }

  try {
    const created = await client.createVideoTask({
      prompt,
      model: model.id,
      seconds: checked.seconds,
      res: checked.resolution,
      ratio: checked.ratio,
      generateAudio: typeof values.audio === "boolean" ? values.audio : undefined,
      firstFrameUrl: values["first-frame"],
      lastFrameUrl: values["last-frame"],
      referenceImages: values.ref,
    });
    if (!values.json) {
      io.writeErr(
        `Submitted task ${created.taskId} (${model.id}, ${checked.seconds}s @ ${checked.resolution}, est. ${formatUsd(quote.totalUsd)})\n`,
      );
    }

    const done = await client.waitForVideoTask(created.taskId, {
      pollIntervalMs: Math.round(pollIntervalSec * 1000),
      timeoutMs: Math.round(timeoutSec * 1000),
      sleepImpl: io.sleepImpl,
      onProgress: (p) => {
        if (values.json) return;
        const pct = p.progress !== null && p.progress !== undefined ? ` progress=${p.progress}` : "";
        const warn = p.warning ? ` (${p.warning})` : "";
        io.writeErr(`[${p.elapsedSec}s] task=${p.taskId} status=${p.status || "queued"}${pct}${warn}\n`);
      },
    });

    const dl = await client.downloadToFile(done.videoUrl, outPath);
    if (values.json) {
      io.writeOut(
        `${JSON.stringify({ taskId: created.taskId, model: model.id, status: done.status, videoUrl: done.videoUrl, path: dl.path, bytes: dl.bytes, estimatedCostUsd: quote.totalUsd }, null, 2)}\n`,
      );
    } else {
      io.writeOut(`Saved ${dl.path} (${formatBytes(dl.bytes)})\n`);
      io.writeOut(`Task ID: ${created.taskId} · Estimated cost: ${formatUsd(quote.totalUsd)}\n`);
    }
    return 0;
  } catch (err) {
    io.writeErr(`Error: ${err.message}\n`);
    if (err.refunded && !/100% refunded/i.test(err.message)) {
      io.writeErr(`Billing notice: Failed video tasks are automatically 100% refunded ($0.00 charged).\n`);
    }
    return 1;
  }
}

async function handleMcp(argv, io) {
  const { values } = parseCommandArgs(argv, {
    values: ["client", "path", "api-key", "endpoint"],
    booleans: ["write", "json", "help"],
    aliases: { "-c": "client", "-p": "path", "-w": "write", "-h": "help" },
  });

  if (values.help) {
    io.writeOut(
      `Usage: cliprelay mcp [--client claude|cursor|windsurf|generic] [--write] [--path <file>]\n\nPrints or writes zero-install remote MCP config pointing to ${MCP_ENDPOINT_URL}.\nSupported clients: ${SUPPORTED_MCP_CLIENTS.join(", ")}\n`,
    );
    return 0;
  }

  const client = values.client || "cursor";
  const apiKey = values["api-key"] || process.env.CLIPRELAY_API_KEY || "";
  const endpoint = values.endpoint || MCP_ENDPOINT_URL;

  if (values.write) {
    const result = writeMcpConfig(client, { targetPath: values.path, apiKey, endpoint });
    if (values.json) {
      io.writeOut(
        `${JSON.stringify({ written: true, client: result.client, path: result.writtenPath, endpoint: result.endpoint, config: result.merged }, null, 2)}\n`,
      );
    } else {
      io.writeOut(`Wrote ClipRelay remote MCP config for "${result.client}" -> ${result.writtenPath}\n`);
      if (!apiKey) {
        io.writeOut(`Replace "YOUR_CLIPRELAY_API_KEY" with your key from https://cliprelayai.com/relay\n`);
      }
      io.writeOut(`Tools exposed: list_models ($0 free verify), generate_image, generate_video, get_task\n`);
    }
    return 0;
  }

  const spec = getMcpConfig(client, { apiKey, endpoint });
  if (values.json) {
    io.writeOut(`${JSON.stringify(spec, null, 2)}\n`);
    return 0;
  }

  io.writeOut(`Remote MCP config for "${spec.client}" (zero local server install required)\n`);
  io.writeOut(`Endpoint:     ${spec.endpoint}\n`);
  io.writeOut(`Default file: ${spec.defaultPath}\n\n`);
  if (spec.cliCommand) {
    io.writeOut(`One-liner for Claude Code:\n  ${spec.cliCommand}\n\n`);
  }
  io.writeOut(`JSON snippet:\n${JSON.stringify(spec.config, null, 2)}\n\n`);
  io.writeOut(`Tip: Add --write to merge this directly into ${spec.defaultPath}\n`);
  return 0;
}

export async function runCli(
  argv = [],
  {
    writeOut = (s) => process.stdout.write(s),
    writeErr = (s) => process.stderr.write(s),
    fetchImpl = globalThis.fetch,
    sleepImpl = (ms) => new Promise((r) => setTimeout(r, ms)),
  } = {},
) {
  const io = { writeOut, writeErr, fetchImpl, sleepImpl };
  if (!argv.length || argv[0] === "-h" || argv[0] === "--help" || argv[0] === "help") {
    writeOut(`${renderMainHelp()}\n`);
    return 0;
  }
  if (argv[0] === "-v" || argv[0] === "--version") {
    writeOut(`${PKG_VERSION}\n`);
    return 0;
  }

  const [command, ...rest] = argv;
  try {
    switch (command) {
      case "models":
        return await handleModels(rest, io);
      case "quote":
        return await handleQuote(rest, io);
      case "image":
        return await handleImage(rest, io);
      case "video":
        return await handleVideo(rest, io);
      case "mcp":
        return await handleMcp(rest, io);
      default:
        writeErr(`Unknown command "${command}". Run "cliprelay --help" for available commands.\n`);
        return 1;
    }
  } catch (err) {
    writeErr(`Error: ${err?.message || String(err)}\n`);
    return 1;
  }
}
