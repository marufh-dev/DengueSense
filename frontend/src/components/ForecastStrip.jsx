import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { useLanguage } from "../context/LanguageContext";
import { districtPath } from "../lib/edsi";

/** "Rising next 14 days" strip from GET /api/forecast/summary.
 *  Only strictly positive deltas are "rising" (audit 2026-12-28: negative
 *  deltas were listed under Rising). If none rise, the strip is relabelled
 *  as a plain outlook. Fails silently when unavailable. */
export default function ForecastStrip() {
  const { lang, t } = useLanguage();
  const [data, setData] = useState(null);

  useEffect(() => {
    apiRequest("/api/forecast/summary").then(setData).catch(() => setData(null));
  }, []);

  const all = data?.rising || [];
  if (!all.length) return null;
  const rising = all.filter((d) => Number(d.delta_14d) > 0);
  const shown = (rising.length ? rising : all).slice(0, 5);
  const f = t.forecast;
  return (
    <div className="card" style={{ marginTop: 24 }}>
      <h2 style={{ marginTop: 0 }}>{rising.length ? f.risingTitle : f.outlookTitle}</h2>
      <p className="meta-label">{rising.length ? f.risingSub : f.outlookSub}</p>
      <ul className="simple-list">
        {shown.map((d) => (
          <li key={d.district_id} className="simple-list-item">
            <Link to={districtPath(d)}>
              {lang === "bn" ? d.name_bn || d.name_en : d.name_en}
            </Link>
            <span className="mono tabular-nums">
              {d.current_score ?? "—"} → {d.day14_score} ({Number(d.delta_14d) > 0 ? "+" : ""}
              {d.delta_14d})
            </span>
          </li>
        ))}
      </ul>
      <p className="meta-label">
        <a href="https://open-meteo.com" target="_blank" rel="noreferrer">
          {f.attribution}
        </a>
      </p>
    </div>
  );
}
