import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiRequest } from "../api/client";
import { useLanguage } from "../context/LanguageContext";
import { useAuth } from "../context/AuthContext";
import RiskBadge from "../components/RiskBadge";
import { normalizeTier } from "../lib/edsi";

export default function DistrictDetailPage() {
  const { id } = useParams();
  const { lang, t } = useLanguage();
  const { user, token } = useAuth();
  const [days, setDays] = useState(30);
  const [detail, setDetail] = useState(null);
  const [history, setHistory] = useState(null);
  // C17: detail and history previously shared one error state, so a
  // history failure replaced the whole page even when the detail had
  // loaded (and vice versa). Keep them separate.
  const [detailError, setDetailError] = useState("");
  const [historyError, setHistoryError] = useState("");
  // Retest fix (bug 3): with no loading flags the page first rendered
  // empty charts while the requests were still in flight.
  const [detailLoading, setDetailLoading] = useState(true);
  const [forecast, setForecast] = useState(null);
  const [forecastError, setForecastError] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(true);

  useEffect(() => {
    setDetailError("");
    setDetailLoading(true);
    apiRequest(`/api/districts/${id}`, token ? { token } : {})
      .then(setDetail)
      .catch((e) => setDetailError(e.message))
      .finally(() => setDetailLoading(false));
  }, [id, token]);

  useEffect(() => {
    setHistoryError("");
    setHistoryLoading(true);
    apiRequest(`/api/districts/${id}/history?days=${days}`)
      .then(setHistory)
      .catch((e) => setHistoryError(e.message))
      .finally(() => setHistoryLoading(false));
  }, [id, days]);

  useEffect(() => {
    setForecast(null);
    setForecastError(false);
    apiRequest(`/api/districts/${id}/forecast`)
      .then(setForecast)
      .catch(() => setForecastError(true));
  }, [id]);

  const d = detail?.district;
  // Title effect must run before any early return: hooks after a
  // conditional return crash React when the error state flips.
  useEffect(() => {
    if (d) {
      const name = lang === "bn" ? d.name_bn || d.name_en : d.name_en;
      document.title = `${name} — DengueSense Bangladesh`;
    } else if (detailError) {
      document.title = lang === "bn"
        ? "জেলা পাওয়া যায়নি — DengueSense Bangladesh"
        : "District not found — DengueSense Bangladesh";
    }
  }, [d, lang, detailError]);

  if (detailError) {
    return (
      <div className="container">
        <div className="card" style={{ maxWidth: 560, margin: "48px auto", textAlign: "left" }}>
          <span className="meta-label">404</span>
          <h1 style={{ marginTop: 8, textTransform: "uppercase" }}>
            {lang === "bn" ? "জেলা পাওয়া যায়নি" : "District not found"}
          </h1>
          <p style={{ color: "var(--ink-secondary)" }}>
            {lang === "bn"
              ? "এই নামে কোনো জেলা নেই। ঠিকানাটি যাচাই করুন, অথবা ড্যাশবোর্ড থেকে একটি জেলা বেছে নিন।"
              : "No district matches this address. Check the link, or pick a district from the dashboard."}
          </p>
          <p className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>{detailError}</p>
          <Link to="/" className="btn btn-primary" style={{ display: "inline-flex", alignItems: "center", gap: 6, marginTop: 8 }}>
            <ArrowLeft size={15} /> {t.detail.back}
          </Link>
        </div>
      </div>
    );
  }

  const rk = detail?.latest_risk;
  const weather = history?.weather_history || [];
  const aq = history?.air_quality_history || [];
  const riskHistory = history?.risk_history || [];
  // Retest fix (bug 8): the API already returns approved community
  // reports for the district, but the page never rendered them.
  const approvedReports = detail?.approved_reports || [];
  // Retest fix (bug 4): history only covers the days ingestion actually
  // ran (risk scores exist for 2 days, AQ for ~7), so show the real span
  // instead of letting "Last 30 days" imply a full 30 days of data.
  const coverage = history?.coverage?.weather;
  const riskCoverage = history?.coverage?.risk;

  return (
    <div className="container">
      <div style={{ marginBottom: 16 }}>
        <Link to="/" className="btn btn-secondary">
          <ArrowLeft size={15} /> {t.detail.back}
        </Link>
      </div>

      {d && (
        <div className="page-header">
          <div>
            <h1>
              {lang === "bn" ? d.name_bn || d.name_en : d.name_en}{" "}
              {lang === "en" && d.name_bn && (
                <span style={{ color: "var(--ink-muted)", fontWeight: 400 }}>({d.name_bn})</span>
              )}
            </h1>
            <p className="subtitle">
              {d.division} {t.drawer.division} · <span className="mono">{d.district_code}</span> ·{" "}
              <span className="mono tabular-nums">{d.centroid_lat}, {d.centroid_lon}</span>
            </p>
          </div>
          <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
            <RiskBadge level={rk?.risk_level || "NO DATA"} score={rk?.environmental_score} />
            <select
              aria-label="Date range"
              className="input-field"
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              style={{ width: 150 }}
            >
              <option value={30}>{t.detail.last30}</option>
              <option value={90}>{t.detail.last90}</option>
            </select>
          </div>
        </div>
      )}

      {historyError && (
        <div className="alert-banner alert-error" style={{ marginBottom: 16 }}>
          {historyError}
        </div>
      )}

      {(detailLoading || historyLoading) && (
        <p className="muted-empty">{t.detail.loading}</p>
      )}

      {coverage && (
        <p className="meta-label" style={{ marginBottom: 16 }}>
          {t.detail.coverage.replace("{first}", coverage.first).replace("{last}", coverage.last)}
          {riskCoverage && riskCoverage.days < days && (
            <> · {t.detail.riskHistory}: {riskCoverage.days} {riskCoverage.days === 1 ? "day" : "days"} ({riskCoverage.first} – {riskCoverage.last})</>
          )}
        </p>
      )}


      {/* Phase 3: why-high factor bars + 14-day suitability outlook.
          Outlook failure is isolated: it never replaces the page. */}
      {(() => {
        const expl = rk?.score_explanation || {};
        const contrib =
          expl.factor_contributions ||
          (expl.components && expl.weights
            ? {
                rainfall: 100 * expl.weights.rainfall * expl.components.rainfall_suitability,
                temperature: 100 * expl.weights.temperature * expl.components.temperature_suitability,
                humidity: 100 * expl.weights.humidity * expl.components.humidity_suitability,
              }
            : null);
        const f = t.forecast;
        const outlook = forecast?.outlook || [];
        const scored = outlook.filter((o) => o.environmental_score != null);
        const peak = scored.length
          ? scored.reduce((a, b) => (b.environmental_score > a.environmental_score ? b : a))
          : null;
        const confLabel = { high: f.confHigh, medium: f.confMedium, low: f.confLow };
        return (
          <div className="two-col-grid" style={{ marginBottom: 24 }}>
            <div className="card">
              <h3 style={{ marginTop: 0 }}>{f.whyHigh}</h3>
              {contrib ? (
                <>
                  {["rainfall", "temperature", "humidity"].map((key) => (
                    <div key={key} style={{ marginBottom: 10 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <span>{f[key]}</span>
                        <span className="mono tabular-nums">
                          {contrib[key].toFixed(1)} {f.points}
                        </span>
                      </div>
                      <div style={{ height: 10, background: "#e4e4e7" }}>
                        <div
                          style={{
                            height: "100%",
                            width: `${Math.min(100, contrib[key])}%`,
                            background: "#000000",
                          }}
                        />
                      </div>
                    </div>
                  ))}
                  <p className="meta-label">
                    {f.topDriver}:{" "}
                    {f[expl.why_high?.top_driver ||
                      Object.keys(contrib).reduce((a, b) => (contrib[b] > contrib[a] ? b : a))]}
                    {" · "}
                    {f.today}: {rk?.environmental_score ?? "—"} ({normalizeTier(rk?.risk_level, rk?.environmental_score)})
                  </p>
                </>
              ) : (
                <p className="muted-empty">NO DATA</p>
              )}
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>{f.title}</h3>
              <p className="meta-label">{f.subtitle}</p>
              {forecastError ? (
                <p className="muted-empty">{f.unavailable}</p>
              ) : !forecast ? (
                <p className="muted-empty">{f.loading}</p>
              ) : (
                <>
                  <div style={{ width: "100%", height: 220 }}>
                    <ResponsiveContainer>
                      <LineChart data={outlook}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                        <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" minTickGap={24} />
                        <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" />
                        <Tooltip contentStyle={{ background: "#ffffff", borderColor: "#000000", borderRadius: 0, color: "#000000", boxShadow: "2px 2px 0px #000000", fontFamily: "monospace" }} />
                        <ReferenceLine y={60} stroke="#a1a1aa" strokeDasharray="4 4" />
                        <ReferenceLine y={70} stroke="#52525b" strokeDasharray="4 4" />
                        <ReferenceLine y={95} stroke="#000000" strokeDasharray="4 4" />
                        <Line type="monotone" dataKey="environmental_score" name="EDSI outlook" stroke="#000000" strokeWidth={2} dot={false} connectNulls />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  {peak && (
                    <p className="meta-label">
                      {f.peak}: {peak.environmental_score} ({peak.date}, {normalizeTier(peak.risk_level, peak.environmental_score)}) ·{" "}
                      {f.day14}: {scored[scored.length - 1].environmental_score} ·{" "}
                      {f.confidence}: {confLabel[scored[scored.length - 1].confidence]} ·{" "}
                      {scored[scored.length - 1].observed_rain_days}/29 {f.observedDays}
                    </p>
                  )}
                  <p className="meta-label">
                    <a href="https://open-meteo.com" target="_blank" rel="noreferrer">
                      {f.attribution}
                    </a>
                  </p>
                </>
              )}
            </div>
          </div>
        );
      })()}

      <div className="two-col-grid">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t.detail.tempChart}</h3>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <LineChart data={weather}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(14, 165, 233, 0.12)" />
                <XAxis dataKey="recorded_date" tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" minTickGap={24} />
                <YAxis tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" unit="°" />
                <Tooltip contentStyle={{ background: "#ffffff", borderColor: "#000000", borderRadius: 0, color: "#000000", boxShadow: "2px 2px 0px #000000", fontFamily: "monospace" }} />
                <Line type="monotone" dataKey="temp_mean" name="Mean °C" stroke="#000000" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="temp_max" name="Max °C" stroke="#52525b" strokeWidth={1.5} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t.detail.rainChart}</h3>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={weather}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                <XAxis dataKey="recorded_date" tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" minTickGap={24} />
                <YAxis tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" unit="mm" />
                <Tooltip contentStyle={{ background: "#ffffff", borderColor: "#000000", borderRadius: 0, color: "#000000", boxShadow: "2px 2px 0px #000000", fontFamily: "monospace" }} />
                <Bar dataKey="rainfall_mm" name="Rainfall (mm)" fill="#000000" radius={[0, 0, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t.detail.humidityChart}</h3>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <LineChart data={weather}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                <XAxis dataKey="recorded_date" tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" minTickGap={24} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" unit="%" />
                <Tooltip contentStyle={{ background: "#ffffff", borderColor: "#000000", borderRadius: 0, color: "#000000", boxShadow: "2px 2px 0px #000000", fontFamily: "monospace" }} />
                <Line type="monotone" dataKey="humidity_mean" name="Humidity %" stroke="#000000" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t.detail.aqChart}</h3>
          {aq.length === 0 ? (
            <p className="muted-empty">{t.detail.noAq}</p>
          ) : (
            <div style={{ width: "100%", height: 260 }}>
              <ResponsiveContainer>
                <LineChart data={aq}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                  <XAxis dataKey="recorded_date" tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" minTickGap={24} />
                  <YAxis tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" />
                  <Tooltip contentStyle={{ background: "#ffffff", borderColor: "#000000", borderRadius: 0, color: "#000000", boxShadow: "2px 2px 0px #000000", fontFamily: "monospace" }} />
                  <Line type="monotone" dataKey="pm2_5" name="PM2.5" stroke="#000000" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Retest fix (bug 8): risk history and community reports were
          returned by the API but never shown on this page. */}
      <div className="two-col-grid" style={{ marginTop: 24 }}>
        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t.detail.riskHistory}</h3>
          {riskHistory.length === 0 ? (
            <p className="muted-empty">{t.detail.noRisk}</p>
          ) : (
            <div style={{ width: "100%", height: 260 }}>
              <ResponsiveContainer>
                <LineChart data={riskHistory}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                  <XAxis dataKey="score_date" tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" minTickGap={24} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#000000" }} stroke="#000000" />
                  <Tooltip contentStyle={{ background: "#ffffff", borderColor: "#000000", borderRadius: 0, color: "#000000", boxShadow: "2px 2px 0px #000000", fontFamily: "monospace" }} />
                  <Line type="monotone" dataKey="environmental_score" name="EDSI" stroke="#000000" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>{t.detail.communityReports}</h3>
          {!user ? (
            <p className="muted-empty">
              {lang === "bn"
                ? `${detail?.approved_reports_count ?? 0}টি অনুমোদিত প্রতিবেদন আছে। বিস্তারিত দেখতে সাইন ইন করুন।`
                : `${detail?.approved_reports_count ?? 0} approved reports. Sign in to view report details.`}{" "}
              <Link to="/login">{t.nav.signIn}</Link>
            </p>
          ) : approvedReports.length === 0 ? (
            <p className="muted-empty">{t.detail.noReports}</p>
          ) : (
            <ul className="simple-list">
              {approvedReports.map((r) => (
                <li key={r.id} className="simple-list-item">
                  <div>
                    <strong>{r.report_type.replaceAll("_", " ")}</strong>
                    <div className="meta-label">{r.description}</div>
                  </div>
                  <span className="mono meta-label">{(r.created_at || "").slice(0, 10)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
