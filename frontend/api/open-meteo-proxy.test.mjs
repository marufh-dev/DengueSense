// Plain-node tests for the ingestion Open-Meteo proxy validation.
// Run: node frontend/api/open-meteo-proxy.test.mjs
import assert from "node:assert";
import { buildUpstreamUrl, validateQuery } from "./open-meteo-proxy.js";

const loc = { latitude: "23.81,22.70", longitude: "90.41,89.90" };

// Valid modes build the exact allowlisted upstream URLs ingestion needs.
let r = buildUpstreamUrl({
  mode: "archive", ...loc,
  start_date: "2026-12-19", end_date: "2026-12-21",
  daily: "temperature_2m_mean,soil_moisture_0_to_7cm_mean",
});
let url = new URL(r.url);
assert.equal(url.origin + url.pathname, "https://archive-api.open-meteo.com/v1/archive");
assert.equal(url.searchParams.get("timezone"), "Asia/Dhaka");
assert.equal(url.searchParams.get("mode"), null);
assert.match(r.cache, /s-maxage=86400/);

r = buildUpstreamUrl({
  mode: "forecast", ...loc, past_days: "7", forecast_days: "1",
  current: "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
  daily: "temperature_2m_mean,precipitation_sum",
});
url = new URL(r.url);
assert.equal(url.origin + url.pathname, "https://api.open-meteo.com/v1/forecast");
assert.match(r.cache, /s-maxage=3600/);

r = buildUpstreamUrl({
  mode: "air", ...loc, past_days: "5", forecast_days: "1",
  hourly: "pm2_5,pm10,european_aqi,us_aqi",
});
url = new URL(r.url);
assert.equal(url.origin + url.pathname, "https://air-quality-api.open-meteo.com/v1/air-quality");

// Rejections: unknown/host-smuggling mode, unknown param, timezone override.
assert.ok(validateQuery({ mode: "https://evil.example", ...loc }).error);
assert.ok(validateQuery({ ...loc }).error);
assert.ok(validateQuery({
  mode: "air", ...loc, past_days: "5", forecast_days: "1",
  hourly: "pm2_5", url: "https://evil.example",
}).error);
assert.ok(validateQuery({
  mode: "air", ...loc, past_days: "5", forecast_days: "1",
  hourly: "pm2_5", timezone: "UTC",
}).error);

// Rejections: non-allowlisted / duplicate variables per mode.
assert.ok(validateQuery({
  mode: "forecast", ...loc, past_days: "7", forecast_days: "1",
  current: "temperature_2m", daily: "temperature_2m_mean,soil_moisture_0_to_7cm_mean",
}).error); // soil moisture is archive-only
assert.ok(validateQuery({
  mode: "air", ...loc, past_days: "5", forecast_days: "1", hourly: "pm2_5,pm2_5",
}).error);
assert.ok(validateQuery({
  mode: "air", ...loc, past_days: "5", forecast_days: "1", hourly: "carbon_monoxide",
}).error);

// Rejections: out-of-bounds, >16, mismatched locations.
assert.ok(validateQuery({
  mode: "air", latitude: "51.50", longitude: "-0.12",
  past_days: "5", forecast_days: "1", hourly: "pm2_5",
}).error);
assert.ok(validateQuery({
  mode: "air",
  latitude: Array(17).fill("23.81").join(","),
  longitude: Array(17).fill("90.41").join(","),
  past_days: "5", forecast_days: "1", hourly: "pm2_5",
}).error);
assert.ok(validateQuery({
  mode: "air", latitude: "23.81,22.70", longitude: "90.41",
  past_days: "5", forecast_days: "1", hourly: "pm2_5",
}).error);

// Rejections: unbounded ints, bad/reversed/oversized/future archive dates.
assert.ok(validateQuery({
  mode: "forecast", ...loc, past_days: "999", forecast_days: "1",
  current: "temperature_2m", daily: "temperature_2m_mean",
}).error);
assert.ok(validateQuery({
  mode: "forecast", ...loc, past_days: "-1", forecast_days: "1",
  current: "temperature_2m", daily: "temperature_2m_mean",
}).error);
const arch = { mode: "archive", ...loc, daily: "temperature_2m_mean" };
assert.ok(validateQuery({ ...arch, start_date: "2026-13-01", end_date: "2026-12-21" }).error);
assert.ok(validateQuery({ ...arch, start_date: "2026-12-21", end_date: "2026-12-19" }).error);
assert.ok(validateQuery({ ...arch, start_date: "2026-01-01", end_date: "2026-12-21" }).error);
assert.ok(validateQuery({ ...arch, start_date: "2099-01-01", end_date: "2099-01-02" }).error);
assert.ok(validateQuery({ ...arch, start_date: "2019-12-01", end_date: "2019-12-02" }).error);

// Missing required param per mode.
assert.ok(validateQuery({ mode: "archive", ...loc, start_date: "2026-12-19" }).error);

console.log("open-meteo-proxy tests passed");
