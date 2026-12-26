// Vercel serverless weather proxy for the DengueSense forecast outlook.
//
// Why this exists (2026-12-26): the Flask API runs on Render, whose
// shared egress IP exhausts Open-Meteo's free daily quota through other
// tenants ("HTTP 429 Daily API request limit exceeded" in Render logs,
// while the same URL works from anywhere else). Routing the forecast
// fetch through this Vercel function gives it a different egress IP,
// and the 6h edge cache below means repeat outlook requests inside a
// cache window never reach Open-Meteo at all.
//
// Abuse surface is deliberately tiny: clients supply ONLY latitude /
// longitude lists. Locations are capped at 16 and must fall inside
// Bangladesh bounds; daily variables, forecast_days and timezone are
// fixed server-side, so this cannot be used as a general open proxy.

const UPSTREAM = "https://api.open-meteo.com/v1/forecast";
const USER_AGENT = "DengueSense/1.2 (+https://denguesense-flax.vercel.app)";
const MAX_LOCATIONS = 16;
// Bangladesh bounding box (district centroids sit well inside it).
const LAT_MIN = 20;
const LAT_MAX = 27;
const LON_MIN = 88;
const LON_MAX = 93;

export function parseLocations(latParam, lonParam) {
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
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
      return { error: "latitude/longitude values must be numeric" };
    }
    if (lat < LAT_MIN || lat > LAT_MAX || lon < LON_MIN || lon > LON_MAX) {
      return { error: "locations must be within Bangladesh bounds" };
    }
    locations.push([lat, lon]);
  }
  return { locations };
}

export function buildUpstreamUrl(locations) {
  const params = new URLSearchParams({
    latitude: locations.map(([lat]) => String(lat)).join(","),
    longitude: locations.map(([, lon]) => String(lon)).join(","),
    daily: "temperature_2m_mean,relative_humidity_2m_mean,precipitation_sum",
    forecast_days: "15",
    timezone: "Asia/Dhaka",
  });
  return `${UPSTREAM}?${params.toString()}`;
}

export default async function handler(req, res) {
  if (req.method !== "GET") {
    res.setHeader("Allow", "GET");
    return res.status(405).json({ error: "method not allowed" });
  }
  const { locations, error } = parseLocations(req.query?.latitude, req.query?.longitude);
  if (error) {
    return res.status(400).json({ error });
  }
  let upstream;
  try {
    upstream = await fetch(buildUpstreamUrl(locations), {
      headers: { "User-Agent": USER_AGENT },
    });
  } catch (err) {
    return res.status(502).json({ error: `upstream fetch failed: ${err.message}` });
  }
  const body = await upstream.text();
  if (!upstream.ok) {
    return res
      .status(502)
      .json({ error: `upstream HTTP ${upstream.status}`, detail: body.slice(0, 200) });
  }
  // 6h edge cache matches the backend outlook cache window; stale
  // serving covers brief upstream outages without extra quota burn.
  res.setHeader(
    "Cache-Control",
    "public, s-maxage=21600, stale-while-revalidate=3600",
  );
  res.setHeader("Content-Type", "application/json");
  return res.status(200).send(body);
}
