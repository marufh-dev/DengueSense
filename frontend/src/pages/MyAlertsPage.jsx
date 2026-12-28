import { useEffect, useState } from "react";
import { Bell, Mail, Send, Trash2 } from "lucide-react";
import { apiRequest } from "../api/client";
import TelegramHelper, { extractTelegramId } from "../components/TelegramHelper";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { normalizeTier, tierForScore } from "../lib/edsi";

// Derive the displayed tier from the score in the record/message so a
// stale label (e.g. EDSI 66 shown as HIGH) is corrected to MODERATE.
function notificationTier(n) {
  const score = n.environmental_score ?? n.score ?? n.edsi_score ??
    (String(n.message || "").match(/EDSI[^0-9]*(\d+(?:\.\d+)?)/i)?.[1]);
  return score != null ? tierForScore(score) : normalizeTier(n.risk_level, null);
}
function notificationMessage(n) {
  const tier = notificationTier(n);
  const msg = String(n.message || "");
  if (!n.risk_level || n.risk_level === tier) return msg;
  return msg.replace(new RegExp(`\\b${n.risk_level}\\b`, "i"), tier);
}

export default function MyAlertsPage() {
  const { user, token } = useAuth();
  const { lang, t } = useLanguage();
  const [districts, setDistricts] = useState([]);
  const [subscriptions, setSubscriptions] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [districtId, setDistrictId] = useState("");
  const [radiusKm, setRadiusKm] = useState("10");
  const [channels, setChannels] = useState(["email"]);
  const [email, setEmail] = useState(user?.email || "");
  const [telegramChatId, setTelegramChatId] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  // Retest fix (bug 3): no loading flag meant the subscription list
  // first rendered "No active district alert subscriptions yet" while
  // the request was still in flight.
  const [loadingSubs, setLoadingSubs] = useState(true);
  // Retest fix (bug 7): the form never reflected an existing
  // subscription, so re-saving silently overwrote its channels (e.g.
  // dropped Telegram). Track whether the user has edited the form; until
  // then, prefill it from the matching subscription.
  const [formTouched, setFormTouched] = useState(false);

  const applySubToForm = (sub) => {
    if (!sub) return;
    setDistrictId(sub.district_id);
    setRadiusKm(String(sub.radius_km ?? 10));
    setChannels(sub.notification_channels || ["email"]);
    setEmail(sub.email || "");
    setTelegramChatId(sub.telegram_chat_id || "");
  };

  useEffect(() => {
    if (!formTouched && subscriptions.length > 0) {
      applySubToForm(subscriptions[0]);
    }
  }, [subscriptions]);

  useEffect(() => {
    if (user?.email && !email) {
      setEmail(user.email);
    }
  }, [user]);

  const loadAlerts = () => {
    setLoadingSubs(true);
    apiRequest("/api/alerts", { token })
      .then((res) => {
        setSubscriptions(res.subscriptions || []);
        setNotifications(res.notifications || []);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoadingSubs(false));
  };

  useEffect(() => {
    apiRequest("/api/districts")
      .then((res) => {
        const list = res.districts || [];
        setDistricts(list);
        if (list[0]) setDistrictId(list[0].id);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (token) loadAlerts();
  }, [token]);

  const toggleChannel = (ch) => {
    setFormTouched(true);
    setChannels((prev) =>
      prev.includes(ch) ? prev.filter((c) => c !== ch) : [...prev, ch]
    );
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setError("");
    setSuccess("");

    if (!channels || channels.length === 0) {
      setError(t.alerts.channelRequired);
      return;
    }

    if (channels.includes("email") && !email.trim()) {
      setError(t.alerts.emailRequired);
      return;
    }

    if (channels.includes("telegram") && !telegramChatId.trim()) {
      setError(t.alerts.telegramRequired);
      return;
    }

    try {
      await apiRequest("/api/alerts", {
        method: "POST",
        token,
        body: {
          district_id: districtId,
          radius_km: radiusKm ? Number(radiusKm) : null,
          notification_channels: channels,
          email: channels.includes("email") ? email.trim() : null,
          telegram_chat_id: channels.includes("telegram") ? telegramChatId.trim() : null,
          is_active: true,
        },
      });
      setSuccess(t.alerts.savedMsg);
      loadAlerts();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDelete = async (id) => {
    setError("");
    try {
      await apiRequest(`/api/alerts/${id}`, { method: "DELETE", token });
      loadAlerts();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="container">
      <h1>{t.alerts.title}</h1>
      <p className="subtitle">{t.alerts.subtitle}</p>

      {error && <div className="alert-banner alert-error" style={{ marginTop: 12 }}>{error}</div>}
      {success && <div className="alert-banner alert-success" style={{ marginTop: 12 }}>{success}</div>}

      <div className="two-col-grid" style={{ marginTop: 16 }}>
        <form onSubmit={handleSave} className="card form-stack">
          <h2 style={{ marginTop: 0 }}>{t.alerts.formTitle}</h2>
          <div className="form-group">
            <label htmlFor="alert-dist">{t.alerts.district}</label>
            <select
              id="alert-dist"
              className="input-field"
              value={districtId}
              onChange={(e) => {
                const next = e.target.value;
                setFormTouched(true);
                setDistrictId(next);
                // Prefill the form from this district's existing
                // subscription, if any, so saving cannot silently drop
                // a channel (bug 7).
                const existing = subscriptions.find((s) => s.district_id === next);
                if (existing) applySubToForm(existing);
              }}
            >
              {districts.map((d) => (
                <option key={d.id} value={d.id}>
                  {lang === "bn" ? d.name_bn || d.name_en : d.name_en} ({d.division})
                </option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label htmlFor="alert-radius">{t.alerts.radius}</label>
            <input
              id="alert-radius"
              type="number"
              min="1"
              max="100"
              className="input-field"
              value={radiusKm}
              onChange={(e) => {
                setFormTouched(true);
                setRadiusKm(e.target.value);
              }}
            />
          </div>

          <div className="form-group">
            <label>{t.alerts.channels}</label>
            <div style={{ display: "flex", gap: 16 }}>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={channels.includes("email")}
                  onChange={() => toggleChannel("email")}
                />
                {t.alerts.email}
              </label>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={channels.includes("telegram")}
                  onChange={() => toggleChannel("telegram")}
                />
                {t.alerts.telegram}
              </label>
            </div>
          </div>

          {channels.includes("email") && (
            <div className="form-group">
              <label htmlFor="alert-email">{t.alerts.emailAddress}</label>
              <input
                id="alert-email"
                type="email"
                className="input-field"
                value={email}
                onChange={(e) => {
                  setFormTouched(true);
                  setEmail(e.target.value);
                }}
                placeholder={t.alerts.emailPlaceholder}
                required
              />
            </div>
          )}

          {channels.includes("telegram") && (
            <div className="form-group">
              <label htmlFor="alert-tg">{t.alerts.telegramId}</label>
              <input
                id="alert-tg"
                type="text"
                className="input-field"
                value={telegramChatId}
                onChange={(e) => {
                  setFormTouched(true);
                  const cleaned = extractTelegramId(e.target.value);
                  setTelegramChatId(cleaned || e.target.value);
                }}
                onPaste={(e) => {
                  const pasted = e.clipboardData.getData("text");
                  const cleaned = extractTelegramId(pasted);
                  if (cleaned) {
                    e.preventDefault();
                    setTelegramChatId(cleaned);
                  }
                }}
                placeholder={t.alerts.telegramPlaceholder}
                required
              />
              <TelegramHelper
                telegramChatId={telegramChatId}
                onSelectId={setTelegramChatId}
                token={token}
              />
            </div>
          )}

          <button type="submit" className="btn btn-primary">
            <Bell size={14} /> {t.alerts.saveBtn}
          </button>
        </form>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>{t.alerts.activeTitle}</h2>
          <p className="meta-label" style={{ marginTop: 0 }}>{t.alerts.editHint}</p>
          {loadingSubs ? (
            <p className="muted-empty">{t.alerts.loading}</p>
          ) : subscriptions.length === 0 ? (
            <p className="muted-empty">{t.alerts.noSubs}</p>
          ) : (
            <ul className="simple-list">
              {subscriptions.map((s) => (
                <li
                  key={s.id}
                  className="simple-list-item"
                  style={{ alignItems: "center", cursor: "pointer" }}
                  onClick={() => {
                    setFormTouched(true);
                    applySubToForm(s);
                  }}
                  title={t.alerts.editHint}
                >
                  <div>
                    <strong>{lang === "bn" ? s.districts?.name_bn || s.districts?.name_en : s.districts?.name_en}</strong> ({s.districts?.division}){" "}
                    {/* Retest fix (bug 1): the list used to present every
                        subscription as active, but the dispatcher only
                        reaches is_active=true rows — the citizen's
                        Bagerhat/Pirojpur rows were inactive, which is why
                        the admin preview found 0 for Bagerhat. Show the
                        real status; saving the form re-activates it. */}
                    <span
                      className={`badge ${s.is_active ? "badge-low" : "badge-critical"}`}
                      style={{ fontSize: "0.7rem", padding: "2px 6px", marginLeft: 6 }}
                    >
                      {s.is_active ? t.alerts.active : t.alerts.inactive}
                    </span>
                    <div className="meta-label" style={{ marginTop: 2 }}>
                      {(s.notification_channels || []).join(", ")}
                      {s.radius_km ? ` · ${s.radius_km} km` : ""}
                    </div>
                    {(s.email || s.telegram_chat_id) && (
                      <div className="meta-label mono" style={{ marginTop: 2, fontSize: 11, display: "flex", alignItems: "center", gap: 10 }}>
                        {s.email && <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}><Mail size={12} /> {s.email}</span>}
                        {s.telegram_chat_id && <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}><Send size={12} /> {t.alerts.telegramIdLabel}: {s.telegram_chat_id}</span>}
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    aria-label={`Remove ${s.districts?.name_en} alert`}
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDelete(s.id);
                    }}
                  >
                    <Trash2 size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}

          <h3 style={{ marginTop: 20 }}>{t.alerts.historyTitle}</h3>
          <p className="meta-label" style={{ marginTop: 0 }}>{t.alerts.simulatedNote}</p>
          {notifications.length === 0 ? (
            <p className="muted-empty">{t.alerts.noNotifs}</p>
          ) : (
            <ul className="simple-list">
              {notifications.map((n) => (
                <li key={n.id} className="simple-list-item">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <strong>{notificationTier(n)}</strong>
                      <span className="badge" style={{ fontSize: "0.72rem", padding: "2px 6px", display: "inline-flex", alignItems: "center", gap: 4 }}>
                        {n.channel === "telegram" ? <><Send size={11} /> Telegram</> : n.channel === "sms" ? <>SMS</> : <><Mail size={11} /> Email</>}
                      </span>
                      <span className="badge badge-low" style={{
                        fontSize: "0.7rem",
                        padding: "2px 6px",
                        background: n.status === "sent" ? "rgba(22, 163, 74, 0.15)" : "rgba(2, 132, 199, 0.15)",
                        color: n.status === "sent" ? "#16a34a" : "#0284c7"
                      }}>
                        {n.status === "sent" ? t.alerts.recordedBadge : t.alerts.simulatedBadge}
                      </span>
                    </div>
                    <div className="meta-label" style={{ marginTop: 4 }}>{notificationMessage(n)}</div>
                  </div>
                  <span className="mono meta-label">{n.alert_date}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
