import { useEffect, useMemo, useState } from "react";
import { CircleMarker, GeoJSON, MapContainer, Popup, TileLayer, useMap } from "react-leaflet";
import { useLanguage } from "../context/LanguageContext";
import { normalizeTier } from "../lib/edsi";

// Fit the whole country in view (audit 2026-12-28: fixed zoom 7 cropped
// the north/south on narrow mobile screens). Refit on resize until the
// user pans/zooms themselves.
const BD_BOUNDS = [
  [20.55, 88.0],
  [26.65, 92.7],
];
function FitBangladesh({ disabled }) {
  const map = useMap();
  useEffect(() => {
    if (disabled) return undefined;
    let interacted = false;
    const fit = () => {
      if (!interacted) map.fitBounds(BD_BOUNDS, { padding: [8, 8], animate: false });
    };
    const mark = () => { interacted = true; };
    fit();
    map.on("dragstart", mark);
    const onResize = () => { map.invalidateSize(); fit(); };
    window.addEventListener("resize", onResize);
    return () => {
      map.off("dragstart", mark);
      window.removeEventListener("resize", onResize);
    };
  }, [map, disabled]);
  return null;
}

function MapUpdater({ center, zoom }) {
  const map = useMap();
  useEffect(() => {
    if (center && Array.isArray(center) && center[0] && center[1]) {
      map.flyTo(center, zoom || 8, { duration: 1.2 });
    }
  }, [center, zoom, map]);
  return null;
}

// 2-Color Palette (#14080e & #49475b) in Day Mode (Bolt.new Aesthetic)
// Retest fix (bug 10): LOW and NO DATA were near-identical near-whites
// (#dedde5 vs #ffffff) and MODERATE sat too close to HIGH, so risk
// levels were hard to tell apart. Same palette family, more separation.
const RISK_FILL = {
  LOW: "#b7b5c6",        // Muted lavender-grey
  MODERATE: "#857f9c",   // Mid violet-grey
  HIGH: "#49475b",       // Slate Charcoal Violet
  CRITICAL: "#14080e",   // Deep Raisin Black
  "NO DATA": "#ffffff",  // Pure White
};

// Normalise a district name for fallback matching (case, punctuation,
// apostrophes and whitespace-insensitive, e.g. "Cox's Bazar").
const normalizeName = (name) =>
  String(name || "")
    .toLowerCase()
    .replace(/['’`]/g, "")
    .replace(/[^a-z0-9\u0980-\u09ff]/g, "");

export default function BangladeshMap({
  districts = [],
  reports = [],
  selectedDistrictId,
  onSelectDistrict,
  userLocation = null,
  height = "560px",
}) {
  const { lang, t } = useLanguage();
  const [geojson, setGeojson] = useState(null);
  const [geoError, setGeoError] = useState(false);

  const legendItems = [
    { label: t.risk.criticalRange, color: RISK_FILL.CRITICAL },
    { label: t.risk.highRange, color: RISK_FILL.HIGH },
    { label: t.risk.moderateRange, color: RISK_FILL.MODERATE },
    { label: t.risk.lowRange, color: RISK_FILL.LOW },
    { label: t.risk.noDataRange, color: RISK_FILL["NO DATA"] },
  ];

  // Retest fix (bug 12): a single failed GeoJSON fetch left the polygons
  // blank with no explanation. Retry once after a short delay.
  useEffect(() => {
    let cancelled = false;
    let retryTimer = null;
    const load = (attempt) => {
      fetch("/data/bangladesh_districts.geojson")
        .then((r) => {
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          return r.json();
        })
        .then((data) => {
          if (!cancelled) {
            setGeojson(data);
            setGeoError(false);
          }
        })
        .catch(() => {
          if (cancelled) return;
          if (attempt === 0) {
            retryTimer = setTimeout(() => load(1), 2000);
          } else {
            setGeoError(true);
          }
        });
    };
    load(0);
    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, []);

  // Retest fix (bug 2): react-leaflet binds onEachFeature only when the
  // GeoJSON layer is created, so a layer mounted while the district list
  // was still empty kept an empty lookup forever — every polygon click
  // showed "EDSI: NO DATA" and did nothing until a dropdown selection
  // forced a remount. Remount the layer whenever the district data
  // arrives or changes, not only when the selection changes.
  const districtsVersion = useMemo(
    () => `${districts.length}|${districts[0]?.score_date || ""}`,
    [districts]
  );

  const byCode = useMemo(() => {
    const map = {};
    for (const d of districts) {
      map[d.district_code] = d;
    }
    return map;
  }, [districts]);

  // Name-based fallback so a district_code mismatch between the GeoJSON
  // and the API can never silently swallow a click either.
  const byName = useMemo(() => {
    const map = {};
    for (const d of districts) {
      if (d.name_en) map[normalizeName(d.name_en)] = d;
      if (d.name_bn) map[normalizeName(d.name_bn)] = d;
    }
    return map;
  }, [districts]);

  const resolveDistrict = (feature) => {
    const props = feature.properties || {};
    return (
      byCode[props.district_code] ||
      byName[normalizeName(props.name_en)] ||
      byName[normalizeName(props.name_bn)] ||
      null
    );
  };

  const styleFeature = (feature) => {
    const d = resolveDistrict(feature);
    const level = normalizeTier(d?.risk_level, d?.environmental_score);
    const isSelected = d && d.id === selectedDistrictId;

    return {
      fillColor: RISK_FILL[level] || RISK_FILL["NO DATA"],
      fillOpacity: level === "NO DATA" ? 0.35 : isSelected ? 0.9 : 0.65,
      color: isSelected ? "#000000" : "#27272a",
      weight: isSelected ? 3 : 1.2,
      dashArray: level === "NO DATA" ? "4 3" : undefined,
    };
  };

  const onEachFeature = (feature, layer) => {
    const props = feature.properties || {};
    const d = resolveDistrict(feature);
    const name =
      lang === "bn"
        ? d?.name_bn || props.name_bn || d?.name_en
        : d?.name_en || props.name_en;
    const level = normalizeTier(d?.risk_level, d?.environmental_score);
    const levelLabel = t.risk[level] || level;
    const scoreText =
      d?.environmental_score !== null && d?.environmental_score !== undefined
        ? `${Number(d.environmental_score).toFixed(1)} / 100`
        : t.risk["NO DATA"];

    layer.bindTooltip(
      `<strong>${name}</strong><br/>EDSI: ${levelLabel} (${scoreText})`,
      { sticky: true }
    );
    layer.on("click", () => {
      if (!onSelectDistrict) return;
      // Retest fix (bug 2): never silently swallow a polygon click. If
      // the district still cannot be resolved (data not loaded yet), pass
      // a stub with the GeoJSON code/name so the parent can resolve it
      // from its own list or show a loading error instead of nothing.
      onSelectDistrict(
        d || { district_code: props.district_code, name_en: props.name_en, name_bn: props.name_bn }
      );
    });
  };

  return (
    <div className="map-wrapper" style={{ height }}>
      <MapContainer
        center={[23.6, 90.35]}
        zoom={7}
        zoomSnap={0.25}
        minZoom={5}
        maxZoom={14}
        style={{ height: "100%", width: "100%", background: "#f8fafc" }}
      >
        {/* Standard OpenStreetMap tiles - Free, reliable, NO API key required */}
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitBangladesh disabled={Boolean(userLocation)} />
        {/* Only center on userLocation if it is strictly within Bangladesh */}
        {userLocation &&
          userLocation.lat >= 20.5 &&
          userLocation.lat <= 26.8 &&
          userLocation.lon >= 88.0 &&
          userLocation.lon <= 92.8 && (
            <MapUpdater center={[userLocation.lat, userLocation.lon]} zoom={9} />
          )}
        {geojson && (
          <GeoJSON
            key={`${selectedDistrictId || "base"}|${districtsVersion}`}
            data={geojson}
            style={styleFeature}
            onEachFeature={onEachFeature}
          />
        )}
        {geoError && (
          <div
            className="alert-banner alert-error"
            style={{ position: "absolute", top: 12, left: 12, right: 12, zIndex: 500, marginBottom: 0 }}
          >
            {lang === "bn" ? "জেলার সীমানা লোড করা যায়নি। অনুগ্রহ করে পৃষ্ঠাটি রিফ্রেশ করুন।" : "District boundaries could not be loaded. Please refresh the page."}
          </div>
        )}
        {/* Device GPS Location Marker - Only displayed within Bangladesh */}
        {userLocation &&
          userLocation.lat >= 20.5 &&
          userLocation.lat <= 26.8 &&
          userLocation.lon >= 88.0 &&
          userLocation.lon <= 92.8 && (
            <>
              <CircleMarker
                center={[userLocation.lat, userLocation.lon]}
                radius={18}
                pathOptions={{
                  color: "#14080e",
                  fillColor: "#14080e",
                  fillOpacity: 0.12,
                  weight: 1.5,
                  dashArray: "3 3",
                }}
              />
              <CircleMarker
                center={[userLocation.lat, userLocation.lon]}
                radius={8}
                pathOptions={{
                  color: "#ffffff",
                  fillColor: "#14080e",
                  fillOpacity: 1,
                  weight: 2.5,
                }}
              >
                <Popup autoPanPadding={[40, 40]} maxWidth={260}>
                  <div style={{ fontFamily: "monospace", fontSize: 12 }}>
                    <strong>{lang === "bn" ? "[ডিভাইসের জিপিএস অবস্থান]" : "[DEVICE GPS LOCATION]"}</strong>
                    <div style={{ marginTop: 4 }}>
                      {lang === "bn" ? "জেলা" : "District"}: <strong>{userLocation.districtName}</strong>
                    </div>
                    <div style={{ color: "#71717a", fontSize: 11, marginTop: 2 }}>
                      {userLocation.lat.toFixed(4)}° N, {userLocation.lon.toFixed(4)}° E
                    </div>
                  </div>
                </Popup>
              </CircleMarker>
            </>
          )}
        {reports.map((r) => (
          <CircleMarker
            key={r.id}
            center={[r.latitude, r.longitude]}
            radius={r.priority === "HIGH_WATERLOGGING_ALERT" ? 7 : 5}
            pathOptions={{
              color: r.priority === "HIGH_WATERLOGGING_ALERT" ? "#0369a1" : "#0284c7",
              fillColor: r.priority === "HIGH_WATERLOGGING_ALERT" ? "#bae6fd" : "#38bdf8",
              fillOpacity: 0.85,
              weight: r.priority === "HIGH_WATERLOGGING_ALERT" ? 2.5 : 1.5,
            }}
          >
            {/* Retest fix (bug 9): popups opened near the map edge were
                clipped. autoPanPadding forces the map to pan enough to
                keep the whole popup in view, and a maxWidth keeps long
                descriptions from running past the edge. Report type and
                district name also follow the language toggle (bug 11). */}
            <Popup autoPanPadding={[40, 40]} maxWidth={260}>
              <strong>{t.submit.types[r.report_type] || r.report_type}</strong>
              {r.priority === "HIGH_WATERLOGGING_ALERT" && (
                <div style={{ color: "#0369a1", fontWeight: 600, fontSize: 11, marginTop: 2 }}>
                  {lang === "bn" ? "জরুরি জলাবদ্ধতা সংকেত" : "HIGH WATERLOGGING ALERT"}
                </div>
              )}
              <div style={{ fontSize: 12, marginTop: 4 }}>{r.description}</div>
              <div className="meta-label" style={{ marginTop: 4 }}>
                {lang === "bn" ? r.district_name_bn || r.district_name || "District" : r.district_name || "District"} · {new Date(r.created_at).toLocaleDateString()}
              </div>
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>

      <div className="map-legend">
        <div className="legend-title">{t.risk.suitabilityScale}</div>
        {legendItems.map((item) => (
          <div key={item.label} className="legend-row">
            <span className="legend-swatch" style={{ background: item.color }} />
            <span>{item.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
