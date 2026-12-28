/**
 * Terminal table & styling helpers (zero external dependencies).
 */

export function formatTable(headers, rows) {
  const widths = headers.map((h, i) =>
    Math.max(
      String(h).length,
      ...rows.map((row) => String(row[i] ?? "").length),
    ),
  );

  const renderRow = (cols) =>
    cols.map((col, i) => String(col ?? "").padEnd(widths[i])).join("  ").trimEnd();

  const sep = widths.map((w) => "-".repeat(w)).join("  ");
  return [renderRow(headers), sep, ...rows.map(renderRow)].join("\n");
}

export function formatRateSummary(model) {
  const suffix = model.type === "video" ? "/s" : "";
  return model.resolutions
    .map((tier) => {
      const price = Number(model.retail[tier]);
      const formatted = price.toFixed(4).replace(/0+$/, "").replace(/\.$/, "");
      return `${tier}:$${formatted}${suffix}`;
    })
    .join(" | ");
}

export function formatSpecSummary(model) {
  if (model.type === "video") {
    const dur = model.duration ? `${model.duration.min}-${model.duration.max}s` : "-";
    const audio = model.audio === "required" ? "audio:on" : "audio:opt";
    return `${dur}, ${audio}`;
  }
  const refs = model.maxImages ? `<= ${model.maxImages} refs` : "t2i";
  const refFee = model.perRefImageUsd > 0 ? `($${model.perRefImageUsd}/ref)` : "($0 ref)";
  return `${refs} ${refFee}`;
}

export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
