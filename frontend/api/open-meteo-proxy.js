// Vercel serverless Open-Meteo proxy for DengueSense daily ingestion.
//
// Why: Render's shared egress IP exhausts Open-Meteo's free daily quota
// through other tenants (HTTP 429, proven 2026-12-26 on the forecast
// endpoint; see weather-proxy.js). Ingestion's archive / forecast /
// air-quality calls had the same exposure, so they route through this
// function (different egress IP + edge cache) instead of Render direct.
//
// This is NOT an open proxy: the upstream host is chosen by a fixed
// mode enum (never client-supplied), locations are capped at 16 inside
// Bangladesh bounds, every other parameter is allowlisted per mode
// with strict validation matching exactly what backend ingestion
// requests, unknown parameters are rejected, and timezone is fixed
// server-side.

const USER_AGENT = "DengueSense/1.2 (+https://denguesense-flax.vercel.app)";
const MAX_LOCATIONS = 16;
const LAT_MIN = 20;
const LAT_MAX = 27;
const LON_MIN = 88;
const LON_MAX = 93;

const DAILY_WEATHER = [
  "temperature_2m_mean",
  "temperature_2m_max",
  "temperature_2m_min",
  "relative_humidity_2m_mean",
  "precipitation_sum",
  "wind_speed_10m_max",
];

export const MODES = {
  archive: {
    upstream: "https://archive-api.open-meteo.com/v1/archive",
    cache: "public, s-maxage=86400, stale-while-revalidate=3600",
    params: {
      start_date: "date",
      end_date: "date",
      daily: [...DAILY_WEATHER, "soil_moisture_0_to_7cm_mean"],
    },
    required: ["start_date", "end_date", "daily"],
  },
  forecast: {
    upstream: "https://api.open-meteo.com/v1/forecast",
    cache: "public, s-maxage=3600, stale-while-revalidate=600",
    params: {
      past_days: { int: [0, 14] },
      forecast_days: { int: [0, 16] },
      current: [
        "temperature_2m",
        "relative_humidity_2m",
        "precipitation",
        "wind_speed_10m",
      ],
      daily: DAILY_WEATHER,
    },
    required: ["past_days", "forecast_days", "current", "daily"],
  },
  air: {
    upstream: "https://air-quality-api.open-meteo.com/v1/air-quality",
    cache: "public, s-maxage=3600, stale-while-revalidate=600",
    params: {
      past_days: { int: [0, 14] },
      forecast_days: { int: [0, 16] },
      hourly: ["pm2_5", "pm10", "european_aqi", "us_aqi"],
    },
    required: ["past_days", "forecast_days", "hourly"],
  },
};

function parseLocations(latParam, lonParam) {
  if (!latParam || !lonParam) {
    return { error: "latitude and longitude query parameters are required" };
  }
  const lats = String(latParam).split(",");
  const lons = String(lonParam).split(",");
  if (lats.length !== lons.length) {
    return { error: "latitude and longitude lists must have equal length" };
  }
  if (lats.length < 1 || lats.length > MAX_LOCATIONS) {
    return { error: `between 1 and ${MAX_LOCATIONS} locations per request` };
  }
  const locations = [];
  for (let i = 0; i < lats.length; i += 1) {
    const lat = Number(lats[i]);
    const lon = Number(lons[i]);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || lats[i].trim() === "" || lons[i].trim() === "") {
      return { error: "latitude/longitude values must be numeric" };
    }
    if (lat < LAT_MIN || lat > LAT_MAX || lon < LON_MIN || lon > LON_MAX) {
      return { error: "locations must be within Bangladesh bounds" };
    }
    locations.push([lat, lon]);
  }
  return { locations };
}

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const d = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== value) return null;
  return d;
}

export function validateQuery(query) {
  const mode = query?.mode;
  const spec = MODES[mode];
  if (!spec) {
    return { error: "mode must be one of: archive, forecast, air" };
  }
  const allowed = new Set(["mode", "latitude", "longitude", ...Object.keys(spec.params)]);
  for (const key of Object.keys(query)) {
    if (!allowed.has(key)) return { error: `parameter not allowed for mode ${mode}: ${key}` };
  }
  for (const key of spec.required) {
    if (query[key] === undefined || query[key] === "") {
      return { error: `parameter required for mode ${mode}: ${key}` };
    }
  }
  const { locations, error } = parseLocations(query.latitude, query.longitude);
  if (error) return { error };

  const params = {
    latitude: locations.map(([lat]) => String(lat)).join(","),
    longitude: locations.map(([, lon]) => String(lon)).join(","),
    timezone: "Asia/Dhaka",
  };
  for (const [key, rule] of Object.entries(spec.params)) {
    const raw = String(query[key]);
    if (rule === "date") {
      if (!validDate(raw)) return { error: `${key} must be a valid YYYY-MM-DD date` };
      params[key] = raw;
    } else if (Array.isArray(rule)) {
      const vars = raw.split(",");
      if (vars.some((v) => !rule.includes(v))) {
        return { error: `${key} contains a variable that is not allowlisted` };
      }
      if (new Set(vars).size !== vars.length) {
        return { error: `${key} must not contain duplicates` };
      }
      params[key] = vars.join(",");
    } else if (rule.int) {
      if (!/^\d+$/.test(raw)) return { error: `${key} must be a non-negative integer` };
      const n = Number(raw);
      if (n < rule.int[0] || n > rule.int[1]) {
        return { error: `${key} must be between ${rule.int[0]} and ${rule.int[1]}` };
      }
      params[key] = String(n);
    }
  }
  if (mode === "archive") {
    const start = validDate(params.start_date);
    const end = validDate(params.end_date);
    const spanDays = (end - start) / 86400000;
    if (spanDays < 0) return { error: "start_date must be on or before end_date" };
    if (spanDays > 92) return { error: "archive date range must not exceed 92 days" };
    if (start < new Date("2020-01-01T00:00:00Z")) {
      return { error: "start_date must not be before 2020-01-01" };
    }
    // Archive is historical reanalysis; ingestion asks up to today-5.
    // Allow a small clock-skew margin, reject far-future ranges.
    if (end > new Date(Date.now() + 2 * 86400000)) {
      return { error: "end_date must not be in the future" };
    }
  }
  return { mode, spec, params };
}

export function buildUpstreamUrl(query) {
  const { spec, params, error } = validateQuery(query);
  if (error) return { error };
  return { url: `${spec.upstream}?${new URLSearchParams(params).toString()}`, cache: spec.cache };
}

export default async function handler(req, res) {
  if (req.method !== "GET") {
    res.setHeader("Allow", "GET");
    return res.status(405).json({ error: "method not allowed" });
  }
  const { url, cache, error } = buildUpstreamUrl(req.query || {});
  if (error) {
    return res.status(400).json({ error });
  }
  let upstream;
  try {
    upstream = await fetch(url, { headers: { "User-Agent": USER_AGENT } });
  } catch (err) {
    return res.status(502).json({ error: `upstream fetch failed: ${err.message}` });
  }
  const body = await upstream.text();
  res.setHeader("Content-Type", "application/json");
  if (!upstream.ok) {
    // Passthrough status+body so backend retry/logging sees the real
    // upstream reason (e.g. 429 quota) instead of a masked 502.
    return res.status(upstream.status).send(body);
  }
  res.setHeader("Cache-Control", cache);
  return res.status(200).send(body);
}
