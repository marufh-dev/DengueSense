import { Suspense, lazy, useEffect, useMemo, useState } from "react";
import { apiRequest } from "../api/client";
import { useLanguage } from "../context/LanguageContext";
import { useAuth } from "../context/AuthContext";

// Lazy-load heavy map components
const BangladeshMap = lazy(() => import("../components/BangladeshMap"));
const DistrictDrawer = lazy(() => import("../components/DistrictDrawer"));

export default function MapPage() {
  const { t, lang } = useLanguage();
  const { token } = useAuth();
  const [districts, setDistricts] = useState([]);
  const [reports, setReports] = useState([]);
  const [division, setDivision] = useState("ALL");
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // Retest fix (bug 3): the map rendered with zero districts and no
  // loading state while the risk data was still in flight, so it looked
  // empty/broken for 5–15s.
  const [loadingData, setLoadingData] = useState(true);

  useEffect(() => {
    // C16: previously a single empty .catch(() => {}) swallowed every
    // load failure and the map rendered empty with no explanation.
    setLoadingData(true);
    Promise.allSettled([
      apiRequest("/api/districts/risk"),
      // Phase 1 privacy: report pins are signed-in only.
      token
        ? apiRequest("/api/reports?limit=50", { token })
        : Promise.resolve({ reports: [] }),
    ]).then(([rk, rep]) => {
      const failed = [];
      if (rk.status === "fulfilled") {
        setDistricts(rk.value.districts || []);
      } else {
        failed.push("district risk data");
      }
      if (rep.status === "fulfilled") {
        setReports(rep.value.reports || []);
      } else {
        failed.push("community reports");
      }
      if (failed.length > 0) {
        setError(`Could not load ${failed.join(" and ")}. Please try again later.`);
      }
      setLoadingData(false);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const divisions = useMemo(() => {
    return ["ALL", ...Array.from(new Set(districts.map((d) => d.division))).sort()];
  }, [districts]);

  const filtered = useMemo(() => {
    if (division === "ALL") return districts;
    return districts.filter((d) => d.division === division);
  }, [districts, division]);

  const handleSelect = (d) => {
    // Retest fix (bug 2): a polygon click can arrive as a stub
    // {district_code, name_en} when the map layer resolved before the
    // district list loaded. Resolve it against the loaded list; if the
    // data is genuinely not there yet, say so instead of doing nothing.
    let district = d;
    if (d && !d.id) {
      district =
        districts.find((x) => x.district_code === d.district_code) ||
        districts.find((x) => x.name_en === d.name_en) ||
        null;
      if (!district) {
        setError("District data is still loading. Please try again in a moment.");
        return;
      }
    }
    setError("");
    setSelected(district);
    setLoading(true);
    apiRequest(`/api/districts/${district.id}`, token ? { token } : {})
      .then(setDetail)
      .catch(() => setDetail(null))
      .finally(() => setLoading(false));
  };

  return (
    <div className="container">
      {error && <div className="alert-banner alert-error">{error}</div>}
      <div className="page-header">
        <div>
          <h1>{t.mapPage.title}</h1>
          <p className="subtitle">{t.mapPage.subtitle}</p>
        </div>
        <div className="filter-row">
          <label htmlFor="div-filter" className="meta-label">{t.mapPage.divisionLabel}</label>
          <select
            id="div-filter"
            className="input-field"
            value={division}
            onChange={(e) => {
              const nextDiv = e.target.value;
              setDivision(nextDiv);
              if (nextDiv !== "ALL" && selected && selected.division !== nextDiv) {
                setSelected(null);
                setDetail(null);
              }
            }}
            style={{ width: 180 }}
          >
            {divisions.map((div) => (
              <option key={div} value={div}>
                {div === "ALL" ? t.mapPage.allDivisions : div}
              </option>
            ))}
          </select>

          <label htmlFor="dist-filter" className="meta-label">
            {t.mapPage.districtLabel || "District"}
          </label>
          <select
            id="dist-filter"
            className="input-field"
            value={selected?.id || ""}
            onChange={(e) => {
              const dist = filtered.find((d) => String(d.id) === e.target.value);
              if (dist) {
                handleSelect(dist);
              } else {
                setSelected(null);
                setDetail(null);
              }
            }}
            style={{ width: 200 }}
          >
            <option value="">{t.mapPage.allDistricts || "Select District..."}</option>
            {filtered.map((d) => (
              <option key={d.id} value={d.id}>
                {lang === "bn" ? d.name_bn || d.name_en : d.name_en}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loadingData && (
        <p className="muted-empty" style={{ marginTop: 0 }}>{t.dashboard.loading}</p>
      )}

      <div className="split-layout">
        <div className="map-col">
          <Suspense
            fallback={
              <div
                className="card skeleton-shimmer"
                style={{ height: "620px", display: "flex", alignItems: "center", justifyContent: "center" }}
              >
                <span className="mono" style={{ fontSize: "12px", color: "var(--ink-secondary)" }}>
                  {lang === "bn" ? "জাতীয় ঝুঁকি মানচিত্র লোড হচ্ছে…" : "LOADING NATIONAL RISK MAP…"}
                </span>
              </div>
            }
          >
            <BangladeshMap
              districts={filtered}
              reports={reports}
              selectedDistrictId={selected?.id}
              onSelectDistrict={handleSelect}
              height="620px"
            />
          </Suspense>
        </div>
        <div className="drawer-col">
          <Suspense fallback={<div className="card skeleton-shimmer" style={{ height: "420px" }} />}>
            <DistrictDrawer district={selected} detail={detail} loading={loading} />
          </Suspense>
        </div>
      </div>
    </div>
  );
}
