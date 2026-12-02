import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, AlertTriangle, ArrowRight, Droplets, MapPin, ShieldCheck, Thermometer } from "lucide-react";
import { apiRequest } from "../api/client";
import RiskBadge from "../components/RiskBadge";
import { useLanguage } from "../context/LanguageContext";

export default function PublicSummaryPage() {
  const { lang, setLang } = useLanguage();
  const [districts, setDistricts] = useState([]);
  const [summary, setSummary] = useState({});
  const [reports, setReports] = useState([]);
  const [selectedDistrictId, setSelectedDistrictId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([
      apiRequest("/api/districts/risk"),
      apiRequest("/api/reports?limit=50"),
    ])
      .then(([riskRes, repRes]) => {
        if (!active) return;
        const list = (riskRes.districts || []).slice().sort((a, b) => a.name_en.localeCompare(b.name_en));
        setDistricts(list);
        setSummary(riskRes.summary || {});
        setReports(repRes.reports || []);
        const dhaka = list.find((d) => d.name_en === "Dhaka") || list[0];
        if (dhaka) setSelectedDistrictId(dhaka.id);
      })
      .catch((err) => {
        if (active) setError(err.message || "Failed to load public summary");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const selectedDistrict = useMemo(
    () => districts.find((d) => d.id === selectedDistrictId) || null,
    [districts, selectedDistrictId]
  );

  const districtReports = useMemo(
    () => reports.filter((r) => !selectedDistrictId || r.district_id === selectedDistrictId),
    [reports, selectedDistrictId]
  );

  const highCriticalCount = (summary.HIGH || 0) + (summary.CRITICAL || 0);

  return (
    <div className="container" style={{ paddingTop: 28, paddingBottom: 48 }}>
      <div className="page-header" style={{ flexWrap: "wrap", gap: 16 }}>
        <div>
          <span className="meta-label" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Activity size={14} />
            {lang === "bn" ? "সর্বজনীন জেলা সারসংক্ষেপ" : "PUBLIC DISTRICT RISK & REPORT SUMMARY"}
          </span>
          <h1 style={{ marginTop: 6 }}>
            {lang === "bn" ? "ডেঙ্গুসেন্স জেলা ঝুঁকি ও প্রতিবেদন সারসংক্ষেপ" : "DengueSense District Summary"}
          </h1>
          <p className="subtitle">
            {lang === "bn"
              ? "লগইন ছাড়াই আপনার জেলার আবহাওয়া-ভিত্তিক ডেঙ্গু ঝুঁকি ও অনুমোদিত নাগরিক প্রতিবেদন দেখুন।"
              : "View environmental dengue suitability and verified community reports in your district without signing in."}
          </p>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setLang(lang === "en" ? "bn" : "en")}
          >
            {lang === "en" ? "বাংলা" : "EN"}
          </button>
          <Link to="/login" className="btn btn-primary" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            {lang === "bn" ? "সাইন ইন করুন" : "Sign In"}
            <ArrowRight size={15} />
          </Link>
        </div>
      </div>

      {error && (
        <div className="alert-banner alert-error" style={{ marginTop: 16 }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="card skeleton-shimmer" style={{ height: 220, marginTop: 20 }} />
      ) : (
        <>
          <div className="kpi-grid" style={{ marginTop: 20 }}>
            <div className="card">
              <div className="meta-label">{lang === "bn" ? "নজরদারিকৃত জেলা" : "MONITORED DISTRICTS"}</div>
              <div className="kpi-value">{districts.length} / 64</div>
            </div>
            <div className="card">
              <div className="meta-label">{lang === "bn" ? "উচ্চ / জরুরি ঝুঁকি" : "HIGH / CRITICAL RISK"}</div>
              <div className="kpi-value" style={{ color: highCriticalCount > 0 ? "#b91c1c" : "inherit" }}>
                {highCriticalCount}
              </div>
            </div>
            <div className="card">
              <div className="meta-label">{lang === "bn" ? "অনুমোদিত নাগরিক প্রতিবেদন" : "VERIFIED REPORTS"}</div>
              <div className="kpi-value">{reports.length}</div>
            </div>
          </div>

          <div className="card" style={{ marginTop: 20 }}>
            <div className="form-group" style={{ maxWidth: 420 }}>
              <label htmlFor="public-summary-district">
                {lang === "bn" ? "আপনার জেলা নির্বাচন করুন" : "Select Your District"}
              </label>
              <select
                id="public-summary-district"
                className="input-field"
                value={selectedDistrictId}
                onChange={(e) => setSelectedDistrictId(e.target.value)}
              >
                {districts.map((d) => (
                  <option key={d.id} value={d.id}>
                    {lang === "bn" ? d.name_bn || d.name_en : d.name_en} ({d.division})
                  </option>
                ))}
              </select>
            </div>

            {selectedDistrict && (
              <div style={{ marginTop: 18, paddingTop: 18, borderTop: "1px solid var(--border-subtle)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
                  <div>
                    <div className="meta-label">
                      {selectedDistrict.division} · {selectedDistrict.district_code}
                    </div>
                    <h2 style={{ margin: "4px 0" }}>
                      {lang === "bn" ? selectedDistrict.name_bn || selectedDistrict.name_en : selectedDistrict.name_en}
                    </h2>
                  </div>
                  <RiskBadge level={selectedDistrict.risk_level} score={selectedDistrict.environmental_score} />
                </div>

                <div className="metric-grid" style={{ marginTop: 14 }}>
                  <div className="card" style={{ background: "#fafafb" }}>
                    <div className="meta-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
                      <Thermometer size={13} />
                      {lang === "bn" ? "তাপমাত্রা (সবশেষ)" : "LATEST TEMP"}
                    </div>
                    <div style={{ fontSize: "1.15rem", fontWeight: 700, marginTop: 4 }}>
                      {selectedDistrict.score_explanation?.inputs?.latest_temp_c != null
                        ? `${selectedDistrict.score_explanation.inputs.latest_temp_c} °C`
                        : "—"}
                    </div>
                  </div>
                  <div className="card" style={{ background: "#fafafb" }}>
                    <div className="meta-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
                      <Droplets size={13} />
                      {lang === "bn" ? "আর্দ্রতা / ২১ দিনের বৃষ্টি" : "HUMIDITY / 21D RAIN"}
                    </div>
                    <div style={{ fontSize: "1.15rem", fontWeight: 700, marginTop: 4 }}>
                      {selectedDistrict.score_explanation?.inputs?.latest_humidity_pct != null
                        ? `${selectedDistrict.score_explanation.inputs.latest_humidity_pct}%`
                        : "—"}{" "}
                      ·{" "}
                      {selectedDistrict.score_explanation?.inputs?.cumulative_rainfall_21d_mm != null
                        ? `${selectedDistrict.score_explanation.inputs.cumulative_rainfall_21d_mm} mm`
                        : "—"}
                    </div>
                  </div>
                  <div className="card" style={{ background: "#fafafb" }}>
                    <div className="meta-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
                      <AlertTriangle size={13} />
                      {lang === "bn" ? "জেলার অনুমোদিত প্রতিবেদন" : "DISTRICT APPROVED REPORTS"}
                    </div>
                    <div style={{ fontSize: "1.15rem", fontWeight: 700, marginTop: 4 }}>
                      {selectedDistrict.approved_reports_count ?? districtReports.length}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="card" style={{ marginTop: 20 }}>
            <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
              <MapPin size={16} />
              {lang === "bn" ? "নির্বাচিত জেলার সাম্প্রতিক প্রতিবেদন" : "Recent Verified Reports in Selected District"}
            </h3>

            {districtReports.length === 0 ? (
              <p style={{ color: "var(--ink-muted)", marginBottom: 0 }}>
                {lang === "bn"
                  ? "এই জেলায় এখনো কোনো অনুমোদিত নাগরিক প্রতিবেদন নেই।"
                  : "No active approved community reports for this district yet."}
              </p>
            ) : (
              <div style={{ display: "grid", gap: 12, marginTop: 12 }}>
                {districtReports.map((r) => (
                  <div
                    key={r.id}
                    style={{
                      padding: 14,
                      border: "1px solid var(--border-subtle)",
                      background: "#fafafb",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                      <strong className="mono" style={{ fontSize: "0.85rem" }}>
                        {r.report_type}
                      </strong>
                      <span className="meta-label">
                        {r.district_name} · {new Date(r.created_at).toLocaleDateString()}
                      </span>
                    </div>
                    <p style={{ margin: "8px 0 4px", fontSize: "0.92rem" }}>{r.description}</p>
                    <div className="meta-label">
                      {lang === "bn" ? "অবস্থান (গোপনীয়তা সুরক্ষিত):" : "Approx. Location:"} {r.latitude}, {r.longitude}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div
            className="card"
            style={{
              marginTop: 20,
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 12,
              background: "#fafafb",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <ShieldCheck size={20} />
              <span>
                {lang === "bn"
                  ? "সম্পূর্ণ মানচিত্র, প্রতিবেদন জমা এবং টেলিগ্রাম সতর্কতার জন্য সাইন ইন করুন বা নতুন অ্যাকাউন্ট তৈরি করুন।"
                  : "Sign in or register to access the interactive map, submit local reports, and enable Telegram/Email alerts."}
              </span>
            </div>
            <div style={{ display: "flex", gap: 10 }}>
              <Link to="/login" className="btn btn-primary">
                {lang === "bn" ? "সাইন ইন" : "Sign In"}
              </Link>
              <Link to="/register" className="btn btn-secondary">
                {lang === "bn" ? "নিবন্ধন করুন" : "Register"}
              </Link>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
