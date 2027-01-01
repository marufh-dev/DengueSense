import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Droplets,
  Map as MapIcon,
  ShieldCheck,
  Thermometer,
} from "lucide-react";
import { apiRequest } from "../api/client";
import RiskBadge from "../components/RiskBadge";
import ForecastStrip from "../components/ForecastStrip";
import { useLanguage } from "../context/LanguageContext";
import { districtPath, tierForScore } from "../lib/edsi";

// Phase 1 public proof: this page is fully public and aggregate-only.
// It never requests or renders individual community reports.
export default function PublicSummaryPage() {
  const { lang, setLang } = useLanguage();
  const [districts, setDistricts] = useState([]);
  const [summary, setSummary] = useState({});
  const [status, setStatus] = useState(null);
  const [impact, setImpact] = useState(null);
  const [selectedDistrictId, setSelectedDistrictId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.allSettled([
      apiRequest("/api/districts/risk"),
      apiRequest("/api/public/status"),
      apiRequest("/api/public/impact"),
    ])
      .then(([riskRes, statusRes, impactRes]) => {
        if (!active) return;
        if (riskRes.status === "fulfilled") {
          const list = (riskRes.value.districts || [])
            .slice()
            .sort((a, b) => a.name_en.localeCompare(b.name_en));
          setDistricts(list);
          setSummary(riskRes.value.summary || {});
          const dhaka = list.find((d) => d.name_en === "Dhaka") || list[0];
          if (dhaka) setSelectedDistrictId(dhaka.id);
        } else {
          setError(
            lang === "bn"
              ? "জেলার তথ্য লোড করা যায়নি। পরে আবার চেষ্টা করুন।"
              : "Could not load district data. Please try again later."
          );
        }
        if (statusRes.status === "fulfilled") {
          setStatus(statusRes.value);
        }
        if (impactRes.status === "fulfilled") {
          setImpact(impactRes.value);
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectedDistrict = useMemo(
    () => districts.find((d) => d.id === selectedDistrictId) || null,
    [districts, selectedDistrictId]
  );

  const topRiskDistricts = useMemo(
    () =>
      districts
        .filter((d) => d.environmental_score != null)
        .slice()
        .sort((a, b) => b.environmental_score - a.environmental_score)
        .slice(0, 8),
    [districts]
  );

  const highCriticalCount = districts.length
    ? districts.filter((d) => ["HIGH", "CRITICAL"].includes(tierForScore(d.environmental_score))).length
    : (summary.HIGH || 0) + (summary.CRITICAL || 0);
  const ingestion = status?.latest_ingestion;
  const lastUpdated = ingestion?.completed_at
    ? new Date(ingestion.completed_at).toLocaleString(
        lang === "bn" ? "bn-BD" : "en-GB",
        { timeZone: "Asia/Dhaka" }
      )
    : null;

  const bn = lang === "bn";

  return (
    <div className="container" style={{ paddingTop: 28, paddingBottom: 48 }}>
      <div className="page-header" style={{ flexWrap: "wrap", gap: 16 }}>
        <div>
          <span className="meta-label" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Activity size={14} />
            {bn ? "সর্বজনীন জেলা সারসংক্ষেপ" : "PUBLIC DISTRICT SUMMARY — NO SIGN-IN NEEDED"}
          </span>
          <h1 style={{ marginTop: 6 }}>
            {bn
              ? "ডেঙ্গুসেন্স বাংলাদেশ — ৬৪ জেলার সারসংক্ষেপ"
              : "DengueSense Bangladesh — 64-District Summary"}
          </h1>
          <p className="subtitle">
            {bn
              ? "লগইন ছাড়াই সব জেলার আবহাওয়া-ভিত্তিক ডেঙ্গু উপযোগিতা (EDSI) দেখুন। এটি পরিবেশগত উপযোগিতার সূচক — নিশ্চিত রোগীর সংখ্যার পূর্বাভাস নয়।"
              : "Environmental dengue suitability (EDSI) for every district, no sign-in needed. EDSI is a suitability index backtested against DGHS admissions — not a forecast of confirmed cases."}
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
          <Link to="/map" className="btn btn-secondary" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <MapIcon size={15} />
            {bn ? "ঝুঁকি মানচিত্র" : "Risk Map"}
          </Link>
          <Link to="/login" className="btn btn-primary" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            {bn ? "সাইন ইন করুন" : "Sign In"}
            <ArrowRight size={15} />
          </Link>
        </div>
      </div>

      {/* Status strip: aggregate freshness/health only */}
      <div
        className="card"
        style={{
          marginTop: 16,
          display: "flex",
          flexWrap: "wrap",
          gap: "8px 24px",
          alignItems: "center",
          background: "#fafafb",
        }}
        aria-label={bn ? "সিস্টেমের অবস্থা" : "System status"}
      >
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <CheckCircle2 size={15} color={status?.status === "ok" ? "#15803d" : "#b91c1c"} />
          <strong>{bn ? "API অবস্থা:" : "API:"}</strong>{" "}
          {status ? (status.status === "ok" ? (bn ? "সচল" : "Operational") : bn ? "সমস্যা" : "Degraded") : "…"}
        </span>
        <span>
          <strong>{bn ? "সর্বশেষ তথ্য হালনাগাদ:" : "Last data update:"}</strong>{" "}
          {lastUpdated || status?.latest_score_date || "—"}
        </span>
        <span>
          <strong>{bn ? "হালনাগাদকৃত জেলা:" : "Districts updated:"}</strong>{" "}
          {ingestion?.districts_updated != null
            ? `${ingestion.districts_updated} / ${status?.districts_count ?? 64}`
            : "—"}
        </span>
        <span>
          <strong>{bn ? "তথ্যসহ জেলা:" : "Districts with data:"}</strong>{" "}
          {status ? `${status.districts_with_data} / ${status.districts_count}` : "…"}
        </span>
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
              <div className="meta-label">{bn ? "নজরদারিকৃত জেলা" : "MONITORED DISTRICTS"}</div>
              <div className="kpi-value">{districts.length} / 64</div>
            </div>
            <div className="card">
              <div className="meta-label">{bn ? "উচ্চ / জরুরি উপযোগিতা" : "HIGH / CRITICAL SUITABILITY"}</div>
              <div className="kpi-value" style={{ color: highCriticalCount > 0 ? "#b91c1c" : "inherit" }}>
                {highCriticalCount}
              </div>
            </div>
            <div className="card">
              <div className="meta-label">{bn ? "অনুমোদিত নাগরিক প্রতিবেদন (মোট)" : "APPROVED COMMUNITY REPORTS (TOTAL)"}</div>
              <div className="kpi-value">{status?.approved_reports_count ?? "—"}</div>
            </div>
          </div>

          <div className="two-col-grid" style={{ marginTop: 20 }}>
            <div className="card">
              <h2 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
                <AlertTriangle size={17} />
                {bn ? "সর্বোচ্চ উপযোগিতার জেলা" : "Highest-Suitability Districts"}
              </h2>
              {topRiskDistricts.length === 0 ? (
                <p style={{ color: "var(--ink-muted)" }}>
                  {bn ? "এখনো কোনো জেলার তথ্য নেই।" : "No district data yet."}
                </p>
              ) : (
                <ul className="simple-list">
                  {topRiskDistricts.map((d) => (
                    <li key={d.id} className="simple-list-item">
                      <Link to={districtPath(d)} style={{ fontWeight: 600 }}>
                        {bn ? d.name_bn || d.name_en : d.name_en}
                      </Link>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                        <span className="meta-label">{d.division}</span>
                        <RiskBadge level={d.risk_level} score={d.environmental_score} />
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              <p style={{ marginTop: 12 }}>
                <Link to="/methodology">
                  {bn ? "EDSI কীভাবে হিসাব হয় জানুন" : "How EDSI is calculated"} →
                </Link>
                {" · "}
                <Link to="/validation">
                  {bn ? "DGHS ভর্তির বিপরীতে যাচাইকরণ" : "Validation vs DGHS admissions"} →
                </Link>
              </p>
            </div>

            <div className="card">
              <div className="form-group" style={{ maxWidth: 420 }}>
                <label htmlFor="public-summary-district">
                  {bn ? "আপনার জেলা নির্বাচন করুন" : "Select Your District"}
                </label>
                <select
                  id="public-summary-district"
                  className="input-field"
                  value={selectedDistrictId}
                  onChange={(e) => setSelectedDistrictId(e.target.value)}
                >
                  {districts.map((d) => (
                    <option key={d.id} value={d.id}>
                      {bn ? d.name_bn || d.name_en : d.name_en} ({d.division})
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
                        {bn ? selectedDistrict.name_bn || selectedDistrict.name_en : selectedDistrict.name_en}
                      </h2>
                    </div>
                    <RiskBadge level={selectedDistrict.risk_level} score={selectedDistrict.environmental_score} />
                  </div>

                  <div className="metric-grid" style={{ marginTop: 14 }}>
                    <div className="card" style={{ background: "#fafafb" }}>
                      <div className="meta-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
                        <Thermometer size={13} />
                        {bn ? "তাপমাত্রা (সবশেষ)" : "LATEST TEMP"}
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
                        {bn ? "আর্দ্রতা / ২৮ দিনের বৃষ্টি" : "HUMIDITY / 28D RAIN"}
                      </div>
                      <div style={{ fontSize: "1.15rem", fontWeight: 700, marginTop: 4 }}>
                        {selectedDistrict.score_explanation?.inputs?.latest_humidity_pct != null
                          ? `${selectedDistrict.score_explanation.inputs.latest_humidity_pct}%`
                          : "—"}{" "}
                        ·{" "}
                        {(selectedDistrict.score_explanation?.inputs?.cumulative_rainfall_window_mm ?? selectedDistrict.score_explanation?.inputs?.cumulative_rainfall_21d_mm) != null
                          ? `${selectedDistrict.score_explanation.inputs.cumulative_rainfall_window_mm ?? selectedDistrict.score_explanation.inputs.cumulative_rainfall_21d_mm} mm`
                          : "—"}
                      </div>
                    </div>
                    <div className="card" style={{ background: "#fafafb" }}>
                      <div className="meta-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
                        <AlertTriangle size={13} />
                        {bn ? "জেলার সক্রিয় অনুমোদিত প্রতিবেদন" : "DISTRICT ACTIVE APPROVED REPORTS"}
                      </div>
                      <div style={{ fontSize: "1.15rem", fontWeight: 700, marginTop: 4 }}>
                        {selectedDistrict.approved_reports_count ?? 0}
                      </div>
                    </div>
                  </div>

                  <p style={{ marginTop: 14 }}>
                    <Link to={districtPath(selectedDistrict)}>
                      {bn ? "জেলার বিস্তারিত ও ইতিহাস দেখুন" : "View district detail and history"} →
                    </Link>
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Phase 4 impact strip: live counts, zeros shown honestly */}
          <div className="card" style={{ marginTop: 20 }} aria-label={bn ? "প্রভাবের হিসাব" : "Impact counters"}>
            <h2 style={{ marginTop: 0 }}>
              {bn ? "DengueSense এখন পর্যন্ত" : "DengueSense so far"}
            </h2>
            <div className="kpi-grid">
              <div>
                <div className="meta-label">{bn ? "সতর্কতা গ্রাহক" : "ALERT SUBSCRIBERS"}</div>
                <div className="kpi-value">{impact?.alert_subscribers ?? "—"}</div>
              </div>
              <div>
                <div className="meta-label">{bn ? "যাচাইকৃত নাগরিক প্রতিবেদন" : "VERIFIED COMMUNITY REPORTS"}</div>
                <div className="kpi-value">{impact?.verified_reports ?? "—"}</div>
              </div>
              <div>
                <div className="meta-label">{bn ? "নজরদারিকৃত জেলা" : "DISTRICTS COVERED"}</div>
                <div className="kpi-value">{impact?.districts_covered ?? "—"}</div>
              </div>
              <div>
                <div className="meta-label">{bn ? "সচল দিন (প্রতিদিন হালনাগাদ)" : "DAYS LIVE (DAILY UPDATES)"}</div>
                <div className="kpi-value">{impact?.days_live ?? "—"}</div>
              </div>
            </div>
            <p style={{ color: "var(--ink-muted)", marginBottom: 0 }}>
              {bn
                ? `রেকর্ড করা সতর্কতা বিজ্ঞপ্তি: ${impact?.alerts_delivered ?? "—"} (সিমুলেটেড এন্ট্রি বাইরে পাঠানো হয়নি) · লক করা পূর্বাভাস: ${impact?.forecasts_locked ?? "—"} · সব সংখ্যাই সিস্টেমের রেকর্ড থেকে সরাসরি গণনা — কোনো অনুমান নয়, শূন্য মানে শূন্যই।`
                : `Alert notifications recorded: ${impact?.alerts_delivered ?? "—"} (simulated entries were not delivered externally) · Forecasts locked for prospective scoring: ${impact?.forecasts_locked ?? "—"} · Every number is a live count from system records — no estimates, zero means zero.`}
            </p>
          </div>

          <ForecastStrip />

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
                {bn
                  ? "জলাবদ্ধতার প্রতিবেদন জমা দিতে ও টেলিগ্রাম/ইমেইল সতর্কতা পেতে সাইন ইন করুন। প্রতিবেদনের বিস্তারিত শুধু সাইন-ইন করা ব্যবহারকারীদের জন্য।"
                  : "Sign in to submit waterlogging reports and enable Telegram/Email alerts. Report details are visible to signed-in users only."}
              </span>
            </div>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <Link to="/prevention" className="btn btn-secondary">
                {bn ? "প্রতিরোধ নির্দেশিকা" : "Prevention Guide"}
              </Link>
              <Link to="/login" className="btn btn-primary">
                {bn ? "সাইন ইন" : "Sign In"}
              </Link>
              <Link to="/register" className="btn btn-secondary">
                {bn ? "নিবন্ধন করুন" : "Register"}
              </Link>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
