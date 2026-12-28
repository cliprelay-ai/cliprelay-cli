import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import {
  ClipRelayClient,
  OFFLINE_MODEL_SNAPSHOT,
  estimateQuote,
  getMcpConfig,
  mergeLivePricingCatalog,
  runCli,
  writeMcpConfig,
} from "../src/index.mjs";

function createCaptureIo(extra = {}) {
  let out = "";
  let err = "";
  return {
    get out() {
      return out;
    },
    get err() {
      return err;
    },
    io: {
      writeOut: (s) => {
        out += s;
      },
      writeErr: (s) => {
        err += s;
      },
      sleepImpl: async () => {},
      ...extra,
    },
  };
}

function mockJsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async json() {
      return data;
    },
    async arrayBuffer() {
      return Buffer.from(JSON.stringify(data));
    },
  };
}

test("offline catalog contains all 10 core visual models and zero discontinued or text models", () => {
  const required = [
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
  ];
  for (const id of required) {
    assert.ok(OFFLINE_MODEL_SNAPSHOT[id], `missing core model ${id}`);
  }
  assert.equal(OFFLINE_MODEL_SNAPSHOT["muse-video-2"].retail["720p"], 0.018);
  assert.deepEqual(OFFLINE_MODEL_SNAPSHOT.happywan.duration, { min: 4, max: 45 });
  assert.equal(OFFLINE_MODEL_SNAPSHOT["midjourney"], undefined);
  assert.equal(OFFLINE_MODEL_SNAPSHOT["kling-4.0"], undefined);
  for (const m of Object.values(OFFLINE_MODEL_SNAPSHOT)) {
    assert.ok(m.type === "video" || m.type === "image", `unexpected non-visual model ${m.id}`);
  }
});

test("mergeLivePricingCatalog filters out text models and disabled models", () => {
  const merged = mergeLivePricingCatalog({
    success: true,
    data: {
      models: {
        "muse-video-2": {
          label: "Muse Video 2.0",
          provider: "Meta",
          type: "video",
          unit: "per_sec",
          enabled: true,
          retail: { "720p": 0.018 },
          official: { "720p": 0.025 },
        },
        "claude-sonnet-5-6": {
          label: "Claude Sonnet 5.6",
          provider: "Anthropic",
          type: "text",
          unit: "per_1m_tokens",
          enabled: true,
          retail: { input: 0.9, output: 4.5 },
        },
        midjourney: {
          label: "Midjourney",
          provider: "Midjourney",
          type: "image",
          enabled: false,
          retail: { "1k": 0.065 },
        },
      },
    },
  });
  assert.equal(merged.source, "live");
  assert.deepEqual(Object.keys(merged.models), ["muse-video-2"]);
});

test("models command renders offline table and supports --type filter and --json", async () => {
  const cap = createCaptureIo();
  const code = await runCli(["models", "--type", "video", "--offline"], cap.io);
  assert.equal(code, 0);
  assert.match(cap.out, /muse-video-2/);
  assert.match(cap.out, /happywan/);
  assert.match(cap.out, /4-45s/);
  assert.doesNotMatch(cap.out, /gpt-image-2\.6/);

  const capJson = createCaptureIo();
  const codeJson = await runCli(["models", "--type", "image", "--offline", "--json"], capJson.io);
  assert.equal(codeJson, 0);
  const parsed = JSON.parse(capJson.out);
  assert.equal(parsed.source, "offline");
  assert.ok(parsed.models.every((m) => m.type === "image"));
  assert.ok(parsed.models.some((m) => m.id === "gpt-image-2.6"));
});

test("quote computes exact video and image totals and rejects invalid specs without silent downgrade", async () => {
  const qVid = estimateQuote(OFFLINE_MODEL_SNAPSHOT, {
    modelId: "muse-video-2",
    seconds: 6,
    res: "720p",
    count: 10,
  });
  assert.equal(qVid.totalUsd, 1.08);
  assert.equal(qVid.officialTotalUsd, 1.5);
  assert.equal(qVid.savingsPct, 28);

  const qImg = estimateQuote(OFFLINE_MODEL_SNAPSHOT, {
    modelId: "gpt-image-2.6",
    res: "2k",
    count: 100,
  });
  assert.equal(qImg.totalUsd, 1.9);
  assert.equal(qImg.officialTotalUsd, 8);

  assert.throws(
    () => estimateQuote(OFFLINE_MODEL_SNAPSHOT, { modelId: "muse-video-2", seconds: 6, res: "1080p" }),
    /does not support resolution/,
  );
  assert.throws(
    () => estimateQuote(OFFLINE_MODEL_SNAPSHOT, { modelId: "happywan", seconds: 46, res: "720p" }),
    /supports duration 4–45s/,
  );

  const cap = createCaptureIo();
  const code = await runCli(["quote", "muse-video-2", "--seconds", "6", "--res", "720p", "--count", "10", "--offline"], cap.io);
  assert.equal(code, 0);
  assert.match(cap.out, /\$1\.08/);
  assert.match(cap.out, /\$30\/mo/);
});

test("image --dry-run requires no API key and prints standard /v1/images/generations request", async () => {
  const cap = createCaptureIo();
  const code = await runCli(
    [
      "image",
      "Minimalist coffee mug on oak table",
      "-m",
      "gpt-image-2.6",
      "--size",
      "16:9",
      "--quality",
      "2k",
      "-o",
      "mug.png",
      "--dry-run",
      "--json",
    ],
    cap.io,
  );
  assert.equal(code, 0);
  const parsed = JSON.parse(cap.out);
  assert.equal(parsed.dryRun, true);
  assert.equal(parsed.request.url, "https://cliprelayai.com/v1/images/generations");
  assert.equal(parsed.request.body.model, "gpt-image-2.6");
  assert.equal(parsed.request.body.aspect_ratio, "16:9");
  assert.equal(parsed.request.body.resolution, "2k");
  assert.equal(parsed.estimatedCostUsd, 0.019);
});

test("image live flow calls API and writes downloaded PNG bytes to disk", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "cliprelay-img-"));
  const outFile = path.join(tmpDir, "result.png");
  const pngBytes = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10, 1, 2, 3, 4]);

  const calls = [];
  const fakeFetch = async (url, opts) => {
    calls.push({ url, method: opts?.method || "GET", headers: opts?.headers || {} });
    if (url.endsWith("/v1/cliprelay-pricing")) {
      return mockJsonResponse({}, 503);
    }
    if (url.endsWith("/v1/images/generations")) {
      return mockJsonResponse({
        data: [{ url: "https://cdn.example.com/render-1.png" }],
      });
    }
    if (url === "https://cdn.example.com/render-1.png") {
      return {
        ok: true,
        status: 200,
        async arrayBuffer() {
          return pngBytes;
        },
      };
    }
    throw new Error(`Unexpected fetch URL: ${url}`);
  };

  const cap = createCaptureIo({ fetchImpl: fakeFetch });
  const code = await runCli(
    [
      "image",
      "Clean packshot",
      "-m",
      "muse-image-2",
      "--size",
      "1:1",
      "--quality",
      "1k",
      "-o",
      outFile,
      "--api-key",
      "sk-test-token",
    ],
    cap.io,
  );
  assert.equal(code, 0);
  assert.ok(fs.existsSync(outFile));
  assert.deepEqual(fs.readFileSync(outFile), pngBytes);
  assert.ok(calls.some((c) => c.url.endsWith("/v1/images/generations")));
  fs.rmSync(tmpDir, { recursive: true, force: true });
});

test("video --dry-run prints /v1/video/generations request and /v1/tasks/<id> poll endpoint", async () => {
  const cap = createCaptureIo();
  const code = await runCli(
    [
      "video",
      "Golden hour waves crashing against black basalt rocks",
      "-m",
      "muse-video-2",
      "--seconds",
      "5",
      "--res",
      "720p",
      "--ratio",
      "16:9",
      "-o",
      "waves.mp4",
      "--dry-run",
      "--json",
    ],
    cap.io,
  );
  assert.equal(code, 0);
  const parsed = JSON.parse(cap.out);
  assert.equal(parsed.dryRun, true);
  assert.equal(parsed.request.url, "https://cliprelayai.com/v1/video/generations");
  assert.equal(parsed.pollEndpoint, "https://cliprelayai.com/v1/tasks/<task_id>");
  assert.equal(parsed.request.body.duration, 5);
  assert.equal(parsed.estimatedCostUsd, 0.09);
});

test("video live flow submits, polls /v1/tasks/<id>, and downloads MP4", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "cliprelay-vid-"));
  const outFile = path.join(tmpDir, "clip.mp4");
  const mp4Bytes = Buffer.from("ftypisom-mock-mp4-data");

  let pollCount = 0;
  const fakeFetch = async (url) => {
    if (url.endsWith("/v1/cliprelay-pricing")) return mockJsonResponse({}, 503);
    if (url.endsWith("/v1/video/generations")) {
      return mockJsonResponse({ task_id: "vid_task_123" });
    }
    if (url.endsWith("/v1/tasks/vid_task_123")) {
      pollCount += 1;
      if (pollCount === 1) {
        return mockJsonResponse({ status: "processing", progress: 45 });
      }
      return mockJsonResponse({
        status: "completed",
        video_url: "/v1/videos/vid_task_123/content",
      });
    }
    if (url.endsWith("/v1/videos/vid_task_123/content")) {
      return {
        ok: true,
        status: 200,
        async arrayBuffer() {
          return mp4Bytes;
        },
      };
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  const cap = createCaptureIo({ fetchImpl: fakeFetch });
  const code = await runCli(
    [
      "video",
      "Steam rising from ramen bowl",
      "-m",
      "muse-video-2",
      "--seconds",
      "5",
      "--res",
      "720p",
      "--ratio",
      "16:9",
      "-o",
      outFile,
      "--poll-interval",
      "0.01",
      "--api-key",
      "sk-test-token",
    ],
    cap.io,
  );
  assert.equal(code, 0);
  assert.equal(pollCount, 2);
  assert.deepEqual(fs.readFileSync(outFile), mp4Bytes);
  assert.match(cap.err, /status=processing progress=45/);
  fs.rmSync(tmpDir, { recursive: true, force: true });
});

test("video failure clearly states automatic 100% refund ($0.00 charged)", async () => {
  const fakeFetch = async (url) => {
    if (url.endsWith("/v1/cliprelay-pricing")) return mockJsonResponse({}, 503);
    if (url.endsWith("/v1/video/generations")) return mockJsonResponse({ task_id: "vid_fail_9" });
    if (url.endsWith("/v1/tasks/vid_fail_9")) {
      return mockJsonResponse({ status: "failed", error: "Safety policy triggered" });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  const cap = createCaptureIo({ fetchImpl: fakeFetch });
  const code = await runCli(
    [
      "video",
      "Test failure path",
      "-m",
      "muse-video-2",
      "--seconds",
      "5",
      "--poll-interval",
      "0.01",
      "--api-key",
      "sk-test-token",
    ],
    cap.io,
  );
  assert.equal(code, 1);
  assert.match(cap.err, /100% refunded/);
  assert.match(cap.err, /\$0\.00 charged/);
});

test("mcp command prints client configs and --write merges cleanly without clobbering existing servers", async () => {
  const claude = getMcpConfig("claude", { apiKey: "sk-demo" });
  assert.equal(claude.endpoint, "https://cliprelayai.com/mcp");
  assert.match(claude.cliCommand, /claude mcp add --transport http cliprelay-ai/);

  const windsurf = getMcpConfig("windsurf");
  assert.equal(windsurf.config.mcpServers["cliprelay-ai"].serverUrl, "https://cliprelayai.com/mcp");

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "cliprelay-mcp-"));
  const target = path.join(tmpDir, "mcp.json");
  fs.writeFileSync(
    target,
    JSON.stringify({ mcpServers: { existing: { url: "https://example.com/mcp" } } }, null, 2),
    "utf8",
  );

  const written = writeMcpConfig("cursor", { targetPath: target, apiKey: "sk-demo" });
  const saved = JSON.parse(fs.readFileSync(written.writtenPath, "utf8"));
  assert.equal(saved.mcpServers.existing.url, "https://example.com/mcp");
  assert.equal(saved.mcpServers["cliprelay-ai"].url, "https://cliprelayai.com/mcp");
  assert.equal(saved.mcpServers["cliprelay-ai"].headers.Authorization, "Bearer sk-demo");

  const cap = createCaptureIo();
  const code = await runCli(["mcp", "--client", "cursor", "--json"], cap.io);
  assert.equal(code, 0);
  assert.equal(JSON.parse(cap.out).endpoint, "https://cliprelayai.com/mcp");
  fs.rmSync(tmpDir, { recursive: true, force: true });
});

test("SDK exports work cleanly and repository files contain zero forbidden terms", () => {
  const client = new ClipRelayClient({ apiKey: "sk-abc" });
  const req = client.buildVideoRequest({ prompt: "Ocean", model: "happywan", seconds: 10, res: "720p" });
  assert.equal(req.url, "https://cliprelayai.com/v1/video/generations");
  assert.equal(req.payload.duration, 10);

  const forbidden = /(上游|\bupstream\b|供货商|渠道源|argolink|apimart|\bmidjourney\b|kling-4\.0)/i;
  const repoRoot = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Z]:)/, "$1")), "..");
  const filesToScan = [
    "README.md",
    "package.json",
    "bin/cliprelay.mjs",
    "src/index.mjs",
    "src/catalog.mjs",
    "src/client.mjs",
    "src/quote.mjs",
    "src/mcp.mjs",
    "src/format.mjs",
    "src/cli.mjs",
  ];
  for (const rel of filesToScan) {
    const content = fs.readFileSync(path.join(repoRoot, rel), "utf8");
    assert.equal(forbidden.test(content), false, `Forbidden term found in ${rel}`);
  }
});
