import { useLanguage } from "../context/LanguageContext";
import { normalizeTier } from "../lib/edsi";

const LEVEL_CLASS = {
  LOW: "badge-low",
  MODERATE: "badge-moderate",
  HIGH: "badge-high",
  CRITICAL: "badge-critical",
  "NO DATA": "badge-nodata",
};

export default function RiskBadge({ level = "NO DATA", score = null }) {
  const { t } = useLanguage();
  const tier = normalizeTier(level, score);
  const cls = LEVEL_CLASS[tier] || "badge-nodata";
  const label = t.risk[tier] || tier;
  return (
    <span className={`badge ${cls}`}>
      <span>{label}</span>
      {score !== null && score !== undefined && (
        <span className="tabular-nums mono" style={{ marginLeft: 6 }}>
          {Number(score).toFixed(1)}
        </span>
      )}
    </span>
  );
}
