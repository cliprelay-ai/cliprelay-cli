/**
 * Zero-dependency HTTP client for ClipRelay AI image and video generation.
 * Uses native Node.js >= 18 global fetch.
 */
import fs from "node:fs";
import path from "node:path";
import { DEFAULT_BASE_URL, loadCatalog } from "./catalog.mjs";

export class ClipRelayError extends Error {
  constructor(message, { status = null, code = null, taskId = null, refunded = false, body = null } = {}) {
    super(message);
    this.name = "ClipRelayError";
    this.status = status;
    this.code = code;
    this.taskId = taskId;
    this.refunded = refunded;
    this.body = body;
  }
}

function extractApiErrorMessage(body, fallbackStatus) {
  if (!body || typeof body !== "object") return `HTTP ${fallbackStatus}`;
  if (typeof body.error === "string") return body.error;
  if (body.error && typeof body.error === "object") {
    return body.error.message || body.error.code || JSON.stringify(body.error);
  }
  if (typeof body.message === "string") return body.message;
  return `HTTP ${fallbackStatus}`;
}

function extractTaskId(body) {
  return (
    body?.task_id ||
    body?.id ||
    body?.data?.task_id ||
    body?.data?.id ||
    null
  );
}

function extractVideoUrl(body) {
  const data = body?.status ? body : body?.data || body || {};
  let url = data.video_url || data.url || data.result_url || null;
  if (!url && Array.isArray(data?.result?.videos) && data.result.videos.length > 0) {
    url = data.result.videos[0]?.url || data.result.videos[0] || null;
  }
  if (!url && Array.isArray(data?.output) && data.output.length > 0) {
    url = typeof data.output[0] === "string" ? data.output[0] : data.output[0]?.url || null;
  }
  if (Array.isArray(url)) {
    url = url[0] || null;
  }
  return typeof url === "string" && url.trim() ? url.trim() : null;
}

function resolveMediaUrl(rawUrl, baseUrl) {
  return new URL(rawUrl, baseUrl).toString();
}

function shouldAttachAuthHeader(downloadUrl, baseUrl) {
  try {
    return new URL(downloadUrl).origin === new URL(baseUrl).origin;
  } catch {
    return false;
  }
}

export class ClipRelayClient {
  constructor({
    apiKey = process.env.CLIPRELAY_API_KEY || "",
    baseUrl = process.env.CLIPRELAY_BASE_URL || DEFAULT_BASE_URL,
    fetchImpl = globalThis.fetch,
  } = {}) {
    this.apiKey = String(apiKey || "").trim();
    this.baseUrl = String(baseUrl || DEFAULT_BASE_URL).replace(/\/+$/, "");
    this.fetch = fetchImpl;
  }

  requireApiKey() {
    if (!this.apiKey) {
      throw new ClipRelayError(
        "Missing API key. Set CLIPRELAY_API_KEY or pass --api-key (get one at https://cliprelayai.com/relay).",
      );
    }
    return this.apiKey;
  }

  authHeaders(extra = {}) {
    return {
      Authorization: `Bearer ${this.requireApiKey()}`,
      ...extra,
    };
  }

  async getModels({ offline = false, timeoutMs = 6000 } = {}) {
    return loadCatalog({
      baseUrl: this.baseUrl,
      offline,
      timeoutMs,
      fetchImpl: this.fetch,
    });
  }

  buildImageRequest({
    prompt,
    model = "gpt-image-2.6",
    size = "1:1",
    quality = "2k",
    count = 1,
    background,
    imageUrls,
  }) {
    const payload = {
      model,
      prompt,
      aspect_ratio: size,
      resolution: quality,
      n: count,
    };
    if (background) payload.background = background;
    if (Array.isArray(imageUrls) && imageUrls.length > 0) {
      payload.image_urls = imageUrls;
    }
    return {
      method: "POST",
      url: `${this.baseUrl}/v1/images/generations`,
      payload,
    };
  }

  async generateImage(options) {
    const req = this.buildImageRequest(options);
    const resp = await this.fetch(req.url, {
      method: req.method,
      headers: this.authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(req.payload),
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new ClipRelayError(extractApiErrorMessage(body, resp.status), {
        status: resp.status,
        code: body?.error?.code || null,
        refunded: true,
        body,
      });
    }
    return body;
  }

  buildVideoRequest({
    prompt,
    model = "muse-video-2",
    seconds = 5,
    res = "720p",
    ratio = "16:9",
    generateAudio,
    firstFrameUrl,
    lastFrameUrl,
    referenceImages,
  }) {
    const payload = {
      model,
      prompt,
      aspect_ratio: ratio,
      resolution: res,
      duration: seconds,
    };
    if (typeof generateAudio === "boolean") payload.generate_audio = generateAudio;
    if (firstFrameUrl) payload.first_frame_url = firstFrameUrl;
    if (lastFrameUrl) payload.last_frame_url = lastFrameUrl;
    if (firstFrameUrl || lastFrameUrl) payload.mode = "frames";
    if (Array.isArray(referenceImages) && referenceImages.length > 0) {
      payload.reference_images = referenceImages;
    }
    return {
      method: "POST",
      url: `${this.baseUrl}/v1/video/generations`,
      payload,
    };
  }

  async createVideoTask(options) {
    const req = this.buildVideoRequest(options);
    const resp = await this.fetch(req.url, {
      method: req.method,
      headers: this.authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(req.payload),
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new ClipRelayError(extractApiErrorMessage(body, resp.status), {
        status: resp.status,
        code: body?.error?.code || null,
        refunded: true,
        body,
      });
    }
    const taskId = extractTaskId(body);
    if (!taskId) {
      throw new ClipRelayError("Video submission succeeded without returning a task_id.", {
        status: resp.status,
        body,
      });
    }
    return { taskId: String(taskId), raw: body };
  }

  async getTask(taskId) {
    const url = `${this.baseUrl}/v1/tasks/${encodeURIComponent(taskId)}`;
    const resp = await this.fetch(url, {
      method: "GET",
      headers: this.authHeaders({ Accept: "application/json" }),
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new ClipRelayError(extractApiErrorMessage(body, resp.status), {
        status: resp.status,
        taskId,
        body,
      });
    }
    const data = body?.status ? body : body?.data || body || {};
    const status = String(data.status || "").trim().toLowerCase();
    const progress =
      typeof data.progress === "number"
        ? data.progress
        : typeof data.progress === "string" && data.progress.trim()
          ? data.progress.trim()
          : null;
    const videoUrl = extractVideoUrl(body);
    const errorMessage =
      typeof data.error === "string"
        ? data.error
        : data.error?.message || data.fail_reason || data.message || null;
    return {
      taskId,
      status,
      progress,
      videoUrl: videoUrl ? resolveMediaUrl(videoUrl, this.baseUrl) : null,
      errorMessage,
      raw: body,
    };
  }

  async waitForVideoTask(
    taskId,
    {
      pollIntervalMs = 5000,
      timeoutMs = 900_000,
      onProgress = null,
      sleepImpl = (ms) => new Promise((r) => setTimeout(r, ms)),
    } = {},
  ) {
    const startedAt = Date.now();
    let consecutivePollErrors = 0;

    while (true) {
      const elapsedSec = Math.floor((Date.now() - startedAt) / 1000);
      if (Date.now() - startedAt > timeoutMs) {
        throw new ClipRelayError(
          `Timed out waiting for task ${taskId} after ${Math.round(timeoutMs / 1000)}s. Task may still complete; check status with GET /v1/tasks/${taskId}.`,
          { taskId },
        );
      }

      let state;
      try {
        state = await this.getTask(taskId);
        consecutivePollErrors = 0;
      } catch (err) {
        consecutivePollErrors += 1;
        const retryable = !err.status || err.status >= 500 || err.status === 429 || err.status === 404;
        if (!retryable || consecutivePollErrors >= 8) {
          throw err;
        }
        if (typeof onProgress === "function") {
          onProgress({
            taskId,
            status: "reconnecting",
            progress: null,
            elapsedSec,
            warning: err.message,
          });
        }
        await sleepImpl(pollIntervalMs);
        continue;
      }

      if (typeof onProgress === "function") {
        onProgress({ ...state, elapsedSec });
      }

      if (state.status === "completed" || state.status === "succeeded") {
        if (!state.videoUrl) {
          throw new ClipRelayError(`Task ${taskId} completed without a downloadable video URL.`, {
            taskId,
            body: state.raw,
          });
        }
        return state;
      }

      if (["failed", "cancelled", "canceled", "error"].includes(state.status)) {
        const reason = state.errorMessage || `Task ended with status "${state.status}"`;
        throw new ClipRelayError(
          `${reason}. Failed generations are automatically 100% refunded ($0.00 charged).`,
          {
            taskId,
            refunded: true,
            body: state.raw,
          },
        );
      }

      await sleepImpl(pollIntervalMs);
    }
  }

  async downloadToFile(url, outputPath) {
    const resolvedUrl = resolveMediaUrl(url, this.baseUrl);
    const headers = shouldAttachAuthHeader(resolvedUrl, this.baseUrl) && this.apiKey
      ? { Authorization: `Bearer ${this.apiKey}` }
      : {};
    const resp = await this.fetch(resolvedUrl, { method: "GET", headers });
    if (!resp.ok) {
      throw new ClipRelayError(`Failed to download media (${resp.status}) from ${resolvedUrl}`, {
        status: resp.status,
      });
    }
    const buf = Buffer.from(await resp.arrayBuffer());
    const dest = path.resolve(outputPath);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.writeFileSync(dest, buf);
    return { path: dest, bytes: buf.byteLength };
  }

  async saveImageResponse(responseBody, outputPath) {
    const items = Array.isArray(responseBody?.data) ? responseBody.data : [];
    if (items.length === 0) {
      throw new ClipRelayError("Image API returned no image items.", { body: responseBody });
    }
    const parsed = path.parse(path.resolve(outputPath));
    const saved = [];
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i];
      const dest =
        items.length === 1
          ? path.resolve(outputPath)
          : path.join(parsed.dir, `${parsed.name}-${i + 1}${parsed.ext || ".png"}`);

      if (item?.url) {
        const dl = await this.downloadToFile(item.url, dest);
        saved.push({ ...dl, url: item.url });
      } else if (item?.b64_json) {
        const buf = Buffer.from(item.b64_json, "base64");
        fs.mkdirSync(path.dirname(dest), { recursive: true });
        fs.writeFileSync(dest, buf);
        saved.push({ path: dest, bytes: buf.byteLength, url: null });
      } else {
        throw new ClipRelayError(`Image item #${i + 1} has neither url nor b64_json.`, {
          body: item,
        });
      }
    }
    return saved;
  }
}
