import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { useLanguage } from "../context/LanguageContext";

/** "Rising next 14 days" strip from GET /api/forecast/summary.
 *  Fails silently (renders nothing) so dashboard/summary never break
 *  when the outlook is unavailable. */
export default function ForecastStrip() {
  const { lang, t } = useLanguage();
  const [data, setData] = useState(null);

  useEffect(() => {
    apiRequest("/api/forecast/summary").then(setData).catch(() => setData(null));
  }, []);

  if (!data?.rising?.length) return null;
  const f = t.forecast;
  return (
    <div className="card" style={{ marginTop: 24 }}>
      <h2 style={{ marginTop: 0 }}>{f.risingTitle}</h2>
      <p className="meta-label">{f.risingSub}</p>
      <ul className="simple-list">
        {data.rising.slice(0, 5).map((d) => (
          <li key={d.district_id} className="simple-list-item">
            <Link to={`/districts/${d.district_id}`}>
              {lang === "bn" ? d.name_bn || d.name_en : d.name_en}
            </Link>
            <span className="mono tabular-nums">
              {d.current_score ?? "—"} → {d.day14_score} ({d.delta_14d >= 0 ? "+" : ""}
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
