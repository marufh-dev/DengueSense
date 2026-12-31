import { Suspense, lazy, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { Activity, AlertTriangle, CheckCircle2, ChevronRight, Compass, MapPin, Shield, X } from "lucide-react";
import { apiRequest } from "../api/client";
import { useLanguage } from "../context/LanguageContext";
import { useAuth } from "../context/AuthContext";
import RiskBadge from "../components/RiskBadge";
import { tierForScore } from "../lib/edsi";
import ForecastStrip from "../components/ForecastStrip";
import {
  requestDeviceGps,
  matchDistrictByCoordinates,
  fetchSubdistrictName,
  fetchIpLocation,
} from "../lib/geoUtils";

// Lazy-load heavy map and district drawer modules
const BangladeshMap = lazy(() => import("../components/BangladeshMap"));
const DistrictDrawer = lazy(() => import("../components/DistrictDrawer"));

export default function DashboardPage() {
  const { lang, t } = useLanguage();
  const { user, token } = useAuth();
  const [reportsTotal, setReportsTotal] = useState(0);
  const [riskData, setRiskData] = useState(null);
  const [dataHealth, setDataHealth] = useState(null);
  const [reports, setReports] = useState([]);
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");
  const [showTour, setShowTour] = useState(false);
  const [tourStep, setTourStep] = useState(0);
  const [dismissTour, setDismissTour] = useState(() => {
    return localStorage.getItem("denguesense_tour_dismissed") === "true";
  });

  // Cached GeoJSON boundaries for point-in-polygon matching
  const [geojson, setGeojson] = useState(null);

  // Device Geolocation State (Discards old inaccurate IP or fallback caches)
  const [userLocation, setUserLocation] = useState(() => {
    try {
      const saved = localStorage.getItem("denguesense_user_location");
      if (saved) {
        const parsed = JSON.parse(saved);
        // Only accept validated GPS or manual user selections inside Bangladesh
        if (
          parsed &&
          (parsed.source === "gps" || parsed.source === "manual") &&
          parsed.lat >= 20.5 &&
          parsed.lat <= 26.8 &&
          parsed.lon >= 88.0 &&
          parsed.lon <= 92.8
        ) {
          return parsed;
        }
        localStorage.removeItem("denguesense_user_location");
      }
      return null;
    } catch {
      return null;
    }
  });
  const [locating, setLocating] = useState(false);
  const [locationStatus, setLocationStatus] = useState("idle"); // 'idle' | 'detecting' | 'detected' | 'denied' | 'timeout' | 'out_of_bounds'

  // Preload district boundary polygons for instant boundary testing
  useEffect(() => {
    fetch("/data/bangladesh_districts.geojson")
      .then((r) => r.json())
      .then((data) => setGeojson(data))
      .catch(() => {});
  }, []);

  const detectDeviceLocation = async (districtsList = []) => {
    const list = districtsList.length > 0 ? districtsList : (riskData?.districts || []);
    if (!list.length) return;

    setLocating(true);
    setLocationStatus("detecting");

    try {
      // 1. Ensure GeoJSON is loaded for boundary matching
      let gj = geojson;
      if (!gj) {
        try {
          const r = await fetch("/data/bangladesh_districts.geojson");
          gj = await r.json();
          setGeojson(gj);
        } catch (e) {
          console.warn("Could not load district geojson boundaries:", e);
        }
      }

      // 2. Query High-Accuracy Hardware GPS (15s timeout, 0 maximumAge to prevent stale cell tower fixes)
      const coords = await requestDeviceGps({ timeout: 15000 });
      const { latitude, longitude, accuracy } = coords;

      // 3. Verify within Bangladesh territory (lat 20.5 - 26.8, lon 88.0 - 92.8)
      if (
        latitude < 20.5 ||
        latitude > 26.8 ||
        longitude < 88.0 ||
        longitude > 92.8
      ) {
        setLocationStatus("out_of_bounds");
        if (!userLocation) {
          const defaultDist = list.find((d) => d.name_en === "Dhaka") || list[0];
          if (defaultDist) handleSelectDistrict(defaultDist);
        }
        return;
      }

      // 4. Mathematical Point-in-Polygon administrative boundary match
      const matchResult = matchDistrictByCoordinates(latitude, longitude, gj, list);
      if (!matchResult || !matchResult.district) {
        throw new Error("Unable to map GPS coordinates to a Bangladesh district.");
      }

      const matchedDistrict = matchResult.district;

      const locObj = {
        lat: latitude,
        lon: longitude,
        districtName: matchedDistrict.name_en,
        districtId: matchedDistrict.id,
        subdistrict: null,
        accuracy: Math.round(accuracy),
        source: "gps",
        matchedBy: matchResult.method, // 'polygon_exact' | 'proximity'
      };

      setUserLocation(locObj);
      setLocationStatus("detected");
      try {
        localStorage.setItem("denguesense_user_location", JSON.stringify(locObj));
      } catch {}

      handleSelectDistrict(matchedDistrict);

      // 5. Asynchronously enhance with local neighbourhood/subdistrict name from OSM Nominatim
      fetchSubdistrictName(latitude, longitude).then((subName) => {
        if (subName) {
          setUserLocation((prev) => {
            if (!prev || prev.districtId !== matchedDistrict.id) return prev;
            const updated = { ...prev, subdistrict: subName };
            try {
              localStorage.setItem("denguesense_user_location", JSON.stringify(updated));
            } catch {}
            return updated;
          });
        }
      });
    } catch (err) {
      console.info("Hardware GPS position unavailable or denied:", err?.message || err);

      // Desktop PCs have no GPS hardware and Chrome's network location
      // provider can refuse even with permission Allow. Fall back to an
      // approximate IP-based district, clearly labelled as approximate.
      // GPS detection only runs on an explicit button click, so the user
      // asked for detection; a saved manual selection does not block it.
      {
        const ipLoc = await fetchIpLocation();
        if (
          ipLoc &&
          ipLoc.latitude >= 20.5 &&
          ipLoc.latitude <= 26.8 &&
          ipLoc.longitude >= 88.0 &&
          ipLoc.longitude <= 92.8
        ) {
          const ipMatch = matchDistrictByCoordinates(ipLoc.latitude, ipLoc.longitude, geojson, list);
          if (ipMatch && ipMatch.district) {
            const locObj = {
              lat: ipLoc.latitude,
              lon: ipLoc.longitude,
              districtName: ipMatch.district.name_en,
              districtId: ipMatch.district.id,
              subdistrict: ipLoc.city,
              accuracy: null,
              source: "ip_approx",
              matchedBy: ipMatch.method,
            };
            setUserLocation(locObj);
            setLocationStatus("detected");
            handleSelectDistrict(ipMatch.district);
            return;
          }
        }
      }

      if (err?.code === 1) {
        setLocationStatus("denied");
      } else if (err?.code === 3) {
        setLocationStatus("timeout");
      } else {
        setLocationStatus("unavailable");
      }

      // If user already has a saved manual or GPS location, keep it
      if (userLocation && userLocation.districtId) {
        const match = list.find((d) => d.id === userLocation.districtId);
        if (match) handleSelectDistrict(match);
      } else {
        // Default to national capital (Dhaka) without inventing a fake IP location
        const dhaka = list.find((d) => d.name_en === "Dhaka") || list[0];
        if (dhaka) {
          handleSelectDistrict(dhaka);
        }
      }
    } finally {
      setLocating(false);
    }
  };

  const handleManualLocationChange = (distId) => {
    const list = riskData?.districts || [];
    const matched = list.find((d) => d.id === distId);
    if (!matched) return;
    const locObj = {
      lat: matched.centroid_lat,
      lon: matched.centroid_lon,
      districtName: matched.name_en,
      districtId: matched.id,
      subdistrict: null,
      accuracy: null,
      source: "manual",
      matchedBy: "manual_selection",
    };
    setUserLocation(locObj);
    setLocationStatus("detected");
    try {
      localStorage.setItem("denguesense_user_location", JSON.stringify(locObj));
    } catch {}
    handleSelectDistrict(matched);
  };

  const handleDismissTour = () => {
    setDismissTour(true);
    localStorage.setItem("denguesense_tour_dismissed", "true");
  };

  const [loadErrors, setLoadErrors] = useState([]);
  // Retest fix (bug 3): with no loading flag the dashboard first
  // rendered "—", "0 with environmental data", "0 HIGH" and "No approved
  // community reports yet" while the requests were still in flight.
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // C11: previously Promise.all with a single .catch replaced the whole
    // dashboard with an error if any one of the three requests failed.
    // Load each section independently and only report the failed ones.
    setLoading(true);
    Promise.allSettled([
      apiRequest("/api/districts/risk"),
      apiRequest("/api/data-health", token ? { token } : {}),
      // Phase 1 privacy: individual reports are signed-in only;
      // anonymous visitors get the aggregate count.
      token
        ? apiRequest("/api/reports?limit=10", { token })
        : apiRequest("/api/reports"),
    ]).then(([rk, dh, rep]) => {
      const failed = [];
      if (rk.status === "fulfilled") {
        setRiskData(rk.value);
      } else {
        failed.push("district risk data");
      }
      if (dh.status === "fulfilled") {
        setDataHealth(dh.value);
      } else {
        failed.push("data health");
      }
      if (rep.status === "fulfilled") {
        setReports(rep.value.reports || []);
        setReportsTotal(rep.value.total ?? (rep.value.reports || []).length);
      } else {
        failed.push("community reports");
      }
      if (failed.length === 3) {
        setError("Could not load dashboard data. Please try again later.");
      } else if (failed.length > 0) {
        setLoadErrors(failed);
      }

      const list = rk.status === "fulfilled" ? rk.value.districts || [] : [];
      setLoading(false);
      // If user already has a valid saved location, select it; otherwise detect via GPS
      if (userLocation && userLocation.districtId) {
        const match = list.find((d) => d.id === userLocation.districtId);
        if (match) {
          handleSelectDistrict(match);
          return;
        }
      }
      // GPS only after an explicit user action (audit 2026-12-28):
      // no auto-detect / permission prompt / warning on load.
      const dhaka = list.find((d) => d.name_en === "Dhaka") || list[0];
      if (dhaka) handleSelectDistrict(dhaka);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const handleSelectDistrict = (district) => {
    // Retest fix (bug 2): a polygon click can arrive as a stub
    // {district_code, name_en} when the map layer resolved before the
    // district list loaded. Resolve it; if the data is not there yet,
    // surface the load error instead of silently doing nothing.
    let d = district;
    if (district && !district.id) {
      const list = riskData?.districts || [];
      d =
        list.find((x) => x.district_code === district.district_code) ||
        list.find((x) => x.name_en === district.name_en) ||
        null;
      if (!d) {
        setError("District data is still loading. Please try again in a moment.");
        return;
      }
    }
    setSelected(d);
    setDetailLoading(true);
    apiRequest(`/api/districts/${d.id}`, token ? { token } : {})
      .then((res) => setDetail(res))
      .catch(() => setDetail(null))
      .finally(() => setDetailLoading(false));
  };

  const districts = riskData?.districts || [];
  // Canonical tiers from scores (LOW<60 MOD 60–69.9 HIGH 70–94.9
  // CRITICAL>=95); do not trust a stale summary/risk_level.
  const summary = districts.length
    ? districts.reduce(
        (acc, d) => {
          const tier = tierForScore(d.environmental_score);
          if (tier !== "NO DATA") acc[tier] = (acc[tier] || 0) + 1;
          return acc;
        },
        { LOW: 0, MODERATE: 0, HIGH: 0, CRITICAL: 0 }
      )
    : riskData?.summary || {};
  const withData = districts.filter((d) => d.environmental_score != null).length;
  const latestLog = dataHealth?.latest_log;

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <h1>{t.dashboard.title}</h1>
          <p className="subtitle">{t.dashboard.subtitle}</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          {latestLog && (
            <div className="freshness-pill" style={lang === "bn" ? { textTransform: "none", fontFamily: "inherit" } : undefined}>
              <CheckCircle2 size={14} color="#000000" />
              <span>
                {t.dashboard.lastIngest}:{" "}
                <span className="mono tabular-nums">
                  {new Date(latestLog.completed_at || latestLog.started_at).toLocaleString("en-GB", { timeZone: "Asia/Dhaka", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false })} Asia/Dhaka
                </span>
              </span>
            </div>
          )}
        </div>
      </div>

      {error && <div className="alert-banner alert-error">{error}</div>}
      {loadErrors.length > 0 && (
        <div className="alert-banner alert-error">
          Could not load {loadErrors.join(", ")}. Showing the sections that loaded successfully.
        </div>
      )}

      {/* High-Precision GPS / District Location Status Box */}
      {userLocation ? (
        <div
          style={{
            border: "1px solid #14080e",
            background: "#ffffff",
            boxShadow: "2px 2px 0px #14080e",
            padding: "10px 14px",
            marginBottom: 20,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 10,
            fontFamily: "var(--font-mono)",
            fontSize: "12px",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span
              style={{
                display: "inline-block",
                width: 8,
                height: 8,
                background: userLocation.source === "gps" ? "#14080e" : "#49475b",
                boxShadow: "0 0 0 2px #ffffff, 0 0 0 3px #14080e",
              }}
            />
            <div>
              <strong>
                [{userLocation.source === "gps" ? t.dashboard.gpsLocked : userLocation.source === "ip_approx" ? t.dashboard.ipApprox : t.dashboard.districtSelected}]:{" "}
                {userLocation.districtName.toUpperCase()}
                {userLocation.subdistrict ? ` (${userLocation.subdistrict})` : ""}
              </strong>
              <span style={{ color: "var(--ink-secondary)", marginLeft: 8 }}>
                {userLocation.source === "gps"
                  ? `(${userLocation.lat.toFixed(4)}° N, ${userLocation.lon.toFixed(4)}° E · ${t.dashboard.accuracy} ±${userLocation.accuracy || 10}m · ${t.dashboard.boundaryVerified})`
                  : userLocation.source === "ip_approx"
                    ? `(${t.dashboard.ipApproxNote})`
                    : `(${t.dashboard.centroid}: ${userLocation.lat.toFixed(4)}° N, ${userLocation.lon.toFixed(4)}° E · ${t.dashboard.manualActive})`}
              </span>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span style={{ fontSize: "11px", color: "var(--ink-secondary)" }}>
              {t.dashboard.switchDistrict}
            </span>
            <select
              id="dashboard-switch-district"
              value={userLocation.districtId || ""}
              onChange={(e) => handleManualLocationChange(e.target.value)}
              className="input-field"
              style={{ height: 26, padding: "0 6px", fontSize: "11px", width: "auto" }}
              title={t.dashboard.switchDistrict}
            >
              {districts.map((d) => (
                <option key={d.id} value={d.id}>
                  {lang === "bn" ? d.name_bn || d.name_en : d.name_en} ({d.division})
                </option>
              ))}
            </select>
            <button
              onClick={() => detectDeviceLocation()}
              disabled={locating}
              className="btn btn-secondary"
              style={{ height: 26, padding: "0 8px", fontSize: "10.5px" }}
              title={t.dashboard.detectGps}
            >
              <MapPin size={11} style={{ marginRight: 4 }} />
              {locating ? t.dashboard.acquiringGps : t.dashboard.detectGps}
            </button>
          </div>
        </div>
      ) : (
        <div
          style={{
            border: "1px solid #14080e",
            background: "#ffffff",
            boxShadow: "2px 2px 0px #14080e",
            padding: "10px 14px",
            marginBottom: 20,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 10,
            fontFamily: "var(--font-mono)",
            fontSize: "12px",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <Compass size={16} />
            <div>
              <strong>[{t.dashboard.locationPromptTitle}]:</strong>{" "}
              <span>{t.dashboard.locationPrompt}</span>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <select
              defaultValue=""
              onChange={(e) => {
                if (e.target.value) handleManualLocationChange(e.target.value);
              }}
              className="input-field"
              style={{ height: 26, padding: "0 6px", fontSize: "11px", width: "auto" }}
            >
              <option value="" disabled>{t.dashboard.selectDistrict}</option>
              {districts.map((d) => (
                <option key={d.id} value={d.id}>
                  {lang === "bn" ? d.name_bn || d.name_en : d.name_en} ({d.division})
                </option>
              ))}
            </select>
            <button
              onClick={() => detectDeviceLocation()}
              disabled={locating}
              className="btn btn-secondary"
              style={{ height: 26, padding: "0 8px", fontSize: "10.5px" }}
            >
              <MapPin size={11} style={{ marginRight: 4 }} />
              {locating ? t.dashboard.acquiringGps : t.dashboard.detectGps}
            </button>
          </div>
        </div>
      )}

      {locationStatus === "denied" && (
        <div
          style={{
            border: "1px solid #14080e",
            background: "#fafafa",
            padding: "8px 12px",
            marginBottom: 16,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            fontFamily: "var(--font-mono)",
            fontSize: "11px",
          }}
        >
          <span>{t.dashboard.gpsDenied}</span>
        </div>
      )}

      {locationStatus === "timeout" && (
        <div
          style={{
            border: "1px solid #14080e",
            background: "#fafafa",
            padding: "8px 12px",
            marginBottom: 16,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            fontFamily: "var(--font-mono)",
            fontSize: "11px",
          }}
        >
          <span>{t.dashboard.gpsTimeout}</span>
        </div>
      )}

      {locationStatus === "out_of_bounds" && (
        <div
          style={{
            border: "1px solid #14080e",
            background: "#fafafa",
            padding: "8px 12px",
            marginBottom: 16,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            fontFamily: "var(--font-mono)",
            fontSize: "11px",
          }}
        >
          <span>{t.dashboard.gpsOutside}</span>
        </div>
      )}

      {!dismissTour && (
        <div
          style={{
            marginTop: 16,
            marginBottom: 20,
            padding: "12px 18px",
            background: "#ffffff",
            border: "1px solid #000000",
            boxShadow: "2px 2px 0px #000000",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div
              style={{
                width: 34,
                height: 34,
                border: "1px solid #14080e",
                background: "#14080e",
                color: "#ffffff",
                display: "grid",
                placeItems: "center",
                fontFamily: "var(--font-mono)",
                fontSize: "1rem",
              }}
            >
              <Compass size={18} />
            </div>
            <div>
              <strong style={{ fontSize: "0.92rem", color: "#000000", textTransform: lang === "bn" ? "none" : "uppercase", fontFamily: lang === "bn" ? "inherit" : "var(--font-mono)" }}>
                {t.tour.bannerTitle}
              </strong>
              <p style={{ margin: "2px 0 0", fontSize: "0.8rem", color: "var(--ink-secondary)" }}>
                {t.tour.bannerSub}
              </p>
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              style={{ padding: "6px 14px", fontSize: "0.82rem" }}
              onClick={() => {
                setTourStep(0);
                setShowTour(true);
              }}
            >
              {t.tour.startTour}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ padding: "6px 10px", fontSize: "0.82rem" }}
              onClick={handleDismissTour}
            >
              {t.tour.dismiss}
            </button>
          </div>
        </div>
      )}

      <section className="kpi-grid" aria-label="National summary metrics">
        <div className="card kpi-card">
          <div className="kpi-label"><MapPin size={14} /> {t.dashboard.totalDistricts}</div>
          <div className="kpi-value tabular-nums">{loading ? "…" : riskData?.total_districts ?? "—"}</div>
          <div className="kpi-sub tabular-nums">{loading ? "…" : `${withData} ${t.dashboard.withData}`}</div>
        </div>
        <div className="card kpi-card">
          <div className="kpi-label"><AlertTriangle size={14} /> {t.dashboard.highSuitability}</div>
          <div className="kpi-value tabular-nums">
            {loading ? "…" : summary.HIGH ?? "—"}
          </div>
          <div className="kpi-sub">EDSI 70.0 – 94.9</div>
        </div>
        <div className="card kpi-card">
          <div className="kpi-label"><AlertTriangle size={14} /> {t.dashboard.criticalSuitability}</div>
          <div className="kpi-value tabular-nums">
            {loading ? "…" : summary.CRITICAL ?? "—"}
          </div>
          <div className="kpi-sub">EDSI 95.0 – 100</div>
        </div>
        <div className="card kpi-card">
          <div className="kpi-label"><Activity size={14} /> {t.dashboard.activeReportsCount}</div>
          <div className="kpi-value tabular-nums">
            {loading ? "…" : reportsTotal}
          </div>
          <div className="kpi-sub">{t.dashboard.activeReportsSub}</div>
        </div>
      </section>

      <section className="split-layout" style={{ marginTop: 24 }}>
        <div className="map-col">
          <Suspense
            fallback={
              <div
                className="card skeleton-shimmer"
                style={{ height: "540px", display: "flex", alignItems: "center", justifyContent: "center" }}
              >
                <span className="mono" style={{ fontSize: "12px", color: "var(--ink-secondary)" }}>
                  {t.dashboard.loadingMap}
                </span>
              </div>
            }
          >
            <BangladeshMap
              districts={districts}
              reports={reports}
              selectedDistrictId={selected?.id}
              onSelectDistrict={handleSelectDistrict}
              userLocation={userLocation}
              height="540px"
            />
          </Suspense>
        </div>
        <div className="drawer-col">
          <Suspense fallback={<div className="card skeleton-shimmer" style={{ height: "400px" }} />}>
            <DistrictDrawer district={selected} detail={detail} loading={detailLoading} />
          </Suspense>
        </div>
      </section>

      <ForecastStrip />

      <section className="two-col-grid" style={{ marginTop: 24 }}>
        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t.dashboard.recentReports}</h2>
          {loading ? (
            <p className="muted-empty">{t.dashboard.loading}</p>
          ) : !user ? (
            <p className="muted-empty">
              {lang === "bn"
                ? `${reportsTotal}টি অনুমোদিত নাগরিক প্রতিবেদন সক্রিয় আছে। বিস্তারিত দেখতে সাইন ইন করুন।`
                : `${reportsTotal} approved community reports are active. Sign in to view report details.`}{" "}
              <Link to="/login">{t.nav.signIn}</Link>
            </p>
          ) : reports.length === 0 ? (
            <p className="muted-empty">{t.dashboard.noReports}</p>
          ) : (
            <ul className="simple-list">
              {reports.map((r) => (
                <li key={r.id} className="simple-list-item">
                  <div>
                    <strong>{r.report_type.replaceAll("_", " ")}</strong> ·{" "}
                    <span>{r.district_name}</span>
                    {r.priority === "HIGH_WATERLOGGING_ALERT" && (
                      <span className="badge badge-high" style={{ marginLeft: 6, fontSize: "0.7rem", padding: "2px 6px", background: "#14080e", color: "#ffffff", border: "1px solid #14080e" }}>
                        <AlertTriangle size={11} style={{ marginRight: 3, verticalAlign: "middle" }} />
                        {lang === "bn" ? "জরুরি জলাবদ্ধতা" : "High Waterlogging"}
                      </span>
                    )}
                    <div className="meta-label">{r.description}</div>
                  </div>
                  <span className="mono meta-label">{r.created_at.slice(0, 10)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t.dashboard.topDistricts}</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>{t.dashboard.colDistrict}</th>
                  <th>{t.dashboard.colDivision}</th>
                  <th>{t.dashboard.colEdsi}</th>
                  <th>{t.dashboard.colLevel}</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={4} className="muted-empty">{t.dashboard.loading}</td>
                  </tr>
                ) : (
                  [...districts]
                  .sort((a, b) => (b.environmental_score ?? -1) - (a.environmental_score ?? -1))
                  .slice(0, 8)
                  .map((d) => (
                    <tr
                      key={d.id}
                      onClick={() => handleSelectDistrict(d)}
                      style={{ cursor: "pointer" }}
                    >
                      <td><strong>{lang === "bn" ? d.name_bn || d.name_en : d.name_en}</strong></td>
                      <td>{d.division}</td>
                      <td className="tabular-nums mono">
                        {d.environmental_score !== null ? d.environmental_score.toFixed(1) : "—"}
                      </td>
                      <td><RiskBadge level={d.risk_level} score={d.environmental_score} /></td>
                    </tr>
                  )))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* 60-Second Onboarding Tour Modal */}
      {showTour && createPortal(
        <div className="modal-backdrop" onClick={() => setShowTour(false)}>
          <div className="card modal-card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 500, padding: 24 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span className="badge badge-low" style={{ background: "rgba(2, 132, 199, 0.15)", color: "#0284c7" }}>
                {t.tour.stepLabel} {tourStep + 1} / 4
              </span>
              <button type="button" className="btn btn-ghost" onClick={() => setShowTour(false)} style={{ padding: 4 }}>
                <X size={18} />
              </button>
            </div>

            <div style={{ textAlign: "center", margin: "20px 0 16px" }}>
              <div style={{ display: "flex", justifyContent: "center", marginBottom: 14, color: "#14080e" }}>
                {tourStep === 0 && <MapPin size={42} />}
                {tourStep === 1 && <AlertTriangle size={42} />}
                {tourStep === 2 && <Activity size={42} />}
                {tourStep === 3 && <Shield size={42} />}
              </div>
              <h2 style={{ fontSize: "1.25rem", margin: "0 0 8px" }}>
                {tourStep === 0 && t.tour.step1Title}
                {tourStep === 1 && t.tour.step2Title}
                {tourStep === 2 && t.tour.step3Title}
                {tourStep === 3 && t.tour.step4Title}
              </h2>
              <p style={{ fontSize: "0.88rem", color: "var(--ink-secondary)", lineHeight: 1.6, margin: 0 }}>
                {tourStep === 0 && t.tour.step1Desc}
                {tourStep === 1 && t.tour.step2Desc}
                {tourStep === 2 && t.tour.step3Desc}
                {tourStep === 3 && t.tour.step4Desc}
              </p>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 24, paddingTop: 16, borderTop: "1px solid var(--border-subtle)" }}>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={tourStep === 0}
                onClick={() => setTourStep((s) => Math.max(0, s - 1))}
              >
                {t.tour.prev}
              </button>

              {tourStep < 3 ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => setTourStep((s) => s + 1)}
                >
                  {t.tour.next} <ChevronRight size={14} />
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => {
                    setShowTour(false);
                    handleDismissTour();
                  }}
                >
                  {t.tour.finish}
                </button>
              )}
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
