// Single source of truth for EDSI tiers (audit 2026-12-28):
// LOW <60, MODERATE 60–69.9, HIGH 70–94.9, CRITICAL >=95.
export function tierForScore(score) {
  if (score === null || score === undefined || score === "") return "NO DATA";
  const s = Number(score);
  if (!Number.isFinite(s)) return "NO DATA";
  if (s >= 95) return "CRITICAL";
  if (s >= 70) return "HIGH";
  if (s >= 60) return "MODERATE";
  return "LOW";
}

// Prefer the tier derived from the score so a stale backend risk_level
// (e.g. 66 labelled HIGH) can never contradict the displayed score.
export function normalizeTier(level, score) {
  if (score !== null && score !== undefined && score !== "" && Number.isFinite(Number(score))) {
    return tierForScore(score);
  }
  return level || "NO DATA";
}

export function slugifyDistrict(name) {
  return String(name || "")
    .toLowerCase()
    .replace(/['’`]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

// /districts/dhaka style links; backend resolves slug or id.
export function districtPath(district) {
  if (!district) return "/map";
  const slug =
    district.slug ||
    slugifyDistrict(district.name_en) ||
    district.id ||
    district.district_id;
  return `/districts/${slug}`;
}
