// Plain-node tests for the weather proxy validation/URL building.
// Run: node frontend/api/weather-proxy.test.mjs
import assert from "node:assert";
import { parseLocations, buildUpstreamUrl } from "./weather-proxy.js";

// Valid single + multi location.
assert.deepEqual(parseLocations("23.81", "90.41").locations, [[23.81, 90.41]]);
assert.equal(parseLocations("23.81,22.70", "90.41,89.90").locations.length, 2);

// Rejections: missing, mismatched, too many, non-numeric, out of bounds.
assert.ok(parseLocations(undefined, "90.41").error);
assert.ok(parseLocations("23.81,22.70", "90.41").error);
assert.ok(
  parseLocations(Array(17).fill("23.81").join(","), Array(17).fill("90.41").join(",")).error,
);
assert.ok(parseLocations("abc", "90.41").error);
assert.ok(parseLocations("51.50", "-0.12").error); // London: open-proxy abuse
assert.ok(parseLocations("23.81", "70.00").error);

// Upstream URL: fixed vars server-side, client lat/lon only.
const url = new URL(buildUpstreamUrl([[23.81, 90.41], [22.7, 89.9]]));
assert.equal(url.origin + url.pathname, "https://api.open-meteo.com/v1/forecast");
assert.equal(url.searchParams.get("latitude"), "23.81,22.7");
assert.equal(url.searchParams.get("longitude"), "90.41,89.9");
assert.equal(
  url.searchParams.get("daily"),
  "temperature_2m_mean,relative_humidity_2m_mean,precipitation_sum",
);
assert.equal(url.searchParams.get("forecast_days"), "15");
assert.equal(url.searchParams.get("timezone"), "Asia/Dhaka");

console.log("weather-proxy tests passed");
