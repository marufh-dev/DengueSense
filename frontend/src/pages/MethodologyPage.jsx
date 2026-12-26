import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { useLanguage } from "../context/LanguageContext";

export default function MethodologyPage() {
  const { t, lang } = useLanguage();
  const bn = lang === "bn";
  const [health, setHealth] = useState(null);

  useEffect(() => {
    apiRequest("/api/data-health").then(setHealth).catch(() => {});
  }, []);

  return (
    <div className="container">
      <h1>{t.methodology.title}</h1>
      <p className="subtitle">{t.methodology.subtitle}</p>

      <div className="two-col-grid" style={{ marginTop: 20 }}>
        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t.methodology.edsiTitle}</h2>
          <p>{t.methodology.edsiIntro}</p>
          <ul>
            <li>{t.methodology.rainRule}</li>
            <li>{t.methodology.tempRule}</li>
            <li>{t.methodology.humidityRule}</li>
          </ul>
          <p style={{ color: "var(--ink-secondary)" }}>{t.methodology.missingRule}</p>
        </div>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t.methodology.commTitle}</h2>
          <p>{t.methodology.commBody}</p>
        </div>
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <h2 style={{ marginTop: 0 }}>{t.methodology.inundationTitle}</h2>
        <p style={{ lineHeight: 1.6 }}>{t.methodology.inundationBody}</p>
      </div>

      <div className="card" style={{ marginTop: 20 }}>
        <h2 style={{ marginTop: 0 }}>
          {bn ? "DGHS ভর্তির বিপরীতে যাচাইকরণ" : "Validation against DGHS admissions"}
        </h2>
        <p style={{ lineHeight: 1.6 }}>
          {bn
            ? "EDSI-কে ৬৪ জেলার DGHS হাসপাতাল ভর্তির তথ্যের বিপরীতে ব্যাকটেস্ট করা হয়েছে (২০২২–২০২৬): লিড-টাইম সম্পর্ক, প্রাদুর্ভাব-সপ্তাহ AUC বনাম বেসলাইন, টিয়ার ক্যালিব্রেশন ও সীমাবদ্ধতা — যেখানে EDSI হারে, সেটাসহ।"
            : "EDSI has been backtested against DGHS hospital admissions across all 64 districts (2022–2026): lead-time correlation, outbreak-week AUC vs baselines, tier calibration, and limitations — including where EDSI loses."}
        </p>
        <p>
          <Link to="/validation">
            {bn ? "যাচাইকরণ ল্যাব দেখুন" : "Open the validation lab"} →
          </Link>
        </p>
      </div>

      <div className="card" style={{ marginTop: 24 }}>
        <h2 style={{ marginTop: 0 }}>{t.methodology.sourcesTitle}</h2>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>{t.methodology.colSource}</th>
                <th>{t.methodology.colDataset}</th>
                <th>{t.methodology.colLicense}</th>
                <th>{t.methodology.colAttr}</th>
              </tr>
            </thead>
            <tbody>
              {(health?.data_sources || []).map((s) => (
                <tr key={s.id}>
                  <td><strong>{s.source_name}</strong></td>
                  <td>{s.dataset_name}</td>
                  <td><span className="mono">{s.license}</span></td>
                  <td>{s.attribution}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
