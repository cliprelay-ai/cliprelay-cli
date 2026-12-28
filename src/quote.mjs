/**
 * Exact USD cost estimator & subscription / reference-price comparator.
 */
import { findModel, normalizeResolutionToken } from "./catalog.mjs";

const SUBSCRIPTION_BENCHMARKS = [
  { name: "Typical $30/mo creator plan", monthlyUsd: 30 },
  { name: "Typical $99/mo pro plan", monthlyUsd: 99 },
];

export function formatUsd(amount) {
  const n = Number(amount);
  if (!Number.isFinite(n)) return "$0.00";
  if (n === 0) return "$0.00";
  if (n < 0.01) return `$${n.toFixed(4)}`;
  if (n < 1) return `$${n.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}`;
  return `$${n.toFixed(2)}`;
}

export function estimateQuote(modelsMap, { modelId, seconds, res, count = 1 } = {}) {
  const model = findModel(modelsMap, modelId);
  if (!model) {
    const known = Object.keys(modelsMap).sort().join(", ");
    throw new Error(`Unknown model "${modelId}". Run "cliprelay models" to inspect active models. Available: ${known}`);
  }

  const parsedCount = Number(count);
  if (!Number.isInteger(parsedCount) || parsedCount < 1) {
    throw new Error(`Invalid --count "${count}". Must be a positive integer.`);
  }

  const requestedRes = res ? normalizeResolutionToken(res, model.type) : model.defaultResolution;
  if (!Object.prototype.hasOwnProperty.call(model.retail, requestedRes)) {
    throw new Error(
      `Model "${model.id}" does not support resolution "${res}". Supported tiers: ${model.resolutions.join(", ")}.`,
    );
  }

  const unitRate = model.retail[requestedRes];
  const officialUnitRate = model.official?.[requestedRes] ?? null;

  let effectiveSeconds = null;
  let totalUsd = 0;
  let officialTotalUsd = null;

  if (model.type === "video") {
    const sec = seconds === undefined || seconds === null ? 6 : Number(seconds);
    if (!Number.isInteger(sec) || sec < 1) {
      throw new Error(`Invalid --seconds "${seconds}". Must be an integer number of seconds.`);
    }
    if (model.duration && (sec < model.duration.min || sec > model.duration.max)) {
      throw new Error(
        `Model "${model.id}" supports duration ${model.duration.min}–${model.duration.max}s (got ${sec}s).`,
      );
    }
    effectiveSeconds = sec;
    totalUsd = Number((unitRate * sec * parsedCount).toFixed(6));
    if (officialUnitRate !== null) {
      officialTotalUsd = Number((officialUnitRate * sec * parsedCount).toFixed(6));
    }
  } else {
    totalUsd = Number((unitRate * parsedCount).toFixed(6));
    if (officialUnitRate !== null) {
      officialTotalUsd = Number((officialUnitRate * parsedCount).toFixed(6));
    }
  }

  const savingsUsd =
    officialTotalUsd !== null && officialTotalUsd > totalUsd
      ? Number((officialTotalUsd - totalUsd).toFixed(6))
      : 0;
  const savingsPct =
    officialTotalUsd !== null && officialTotalUsd > 0
      ? Math.round(((officialTotalUsd - totalUsd) / officialTotalUsd) * 100)
      : 0;

  const singleItemCost = model.type === "video" ? unitRate * effectiveSeconds : unitRate;
  const subscriptions = SUBSCRIPTION_BENCHMARKS.map((plan) => {
    const breakEvenItems = singleItemCost > 0 ? Math.floor(plan.monthlyUsd / singleItemCost) : 0;
    const vsPlanDeltaUsd = Number((plan.monthlyUsd - totalUsd).toFixed(2));
    return {
      name: plan.name,
      monthlyUsd: plan.monthlyUsd,
      breakEvenItems,
      vsPlanDeltaUsd,
    };
  });

  return {
    modelId: model.id,
    label: model.label,
    provider: model.provider,
    type: model.type,
    unit: model.unit,
    resolution: requestedRes,
    seconds: effectiveSeconds,
    count: parsedCount,
    unitRateUsd: unitRate,
    totalUsd,
    officialUnitRateUsd: officialUnitRate,
    officialTotalUsd,
    savingsUsd,
    savingsPct,
    perTenDollars:
      model.type === "video"
        ? { quantity: Math.floor(10 / unitRate), unit: "seconds" }
        : { quantity: Math.floor(10 / unitRate), unit: "images" },
    subscriptions,
    billingNotes: "$0/mo minimum · 0% top-up fee · 100% auto-refund on failure ($0.00 charged)",
  };
}
