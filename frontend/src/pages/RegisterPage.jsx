import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Activity, Eye, EyeOff } from "lucide-react";
import { apiRequest } from "../api/client";
import { supabase } from "../lib/supabase";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";

export default function RegisterPage() {
  const { signUp, user, loading: authLoading } = useAuth();
  const { t, lang } = useLanguage();
  const navigate = useNavigate();
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [confirmPassword, setConfirmPassword] = useState("");
  const [termsAccepted, setTermsAccepted] = useState(false);

  // Already signed in: no need to register again.
  useEffect(() => {
    if (!authLoading && user) navigate("/", { replace: true });
  }, [authLoading, user, navigate]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError("");
    setSuccess("");
    if (password !== confirmPassword) {
      setError(t.auth.passwordMismatch);
      return;
    }
    if (!termsAccepted) {
      setError(t.auth.termsRequired);
      return;
    }
    setSubmitting(true);
    try {
      // Register with email verification; no auto-confirm.
      const res = await apiRequest("/api/auth/register", {
        method: "POST",
        body: {
          email: email.trim(),
          password,
          display_name: displayName.trim(),
        },
      });
      const registered = Boolean(res && res.status === "success");

      if (registered && res.verification_required) {
        setSuccess(t.auth.regSuccess);
        return;
      }
      if (registered) {
        const { error: loginErr } = await supabase.auth.signInWithPassword({
          email: email.trim(),
          password,
        });
        if (!loginErr) {
          navigate("/", { replace: true });
          return;
        }
        // C19: previously ANY sign-in failure still showed the generic
        // success message, including the email-confirmation case where
        // the account exists but cannot sign in yet. Tell the user what
        // actually happened instead.
        const loginMsg = (loginErr.message || "").toLowerCase();
        if (loginMsg.includes("confirm")) {
          setSuccess(
            "Account created. Please confirm your email using the link sent to your inbox, then sign in."
          );
        } else {
          setError(
            `Account created, but automatic sign-in failed (${loginErr.message}). Please sign in manually.`
          );
        }
      }
    } catch (err) {
      setError(err.message || "Registration failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth02-stage">
      <section className="auth02-wrap" aria-labelledby="auth02-reg-title">
        <div className="auth02-card">
          <span className="auth02-mark" aria-hidden="true">
            <Activity size={22} color="#ffffff" />
          </span>

          <h1 className="auth02-title" id="auth02-reg-title">
            {t.auth.regTitle}
          </h1>
          <p className="auth02-sub">{t.auth.regSub}</p>

          {error && <div className="alert-banner alert-error" style={{ textAlign: "left" }}>{error}</div>}
          {success && <div className="alert-banner alert-success" style={{ textAlign: "left" }}>{success}</div>}

          <form className="auth02-form" onSubmit={handleSubmit}>
            <div className="auth02-field">
              <label className="auth02-label" htmlFor="reg-name">
                {t.auth.displayName}
              </label>
              <input
                className="auth02-input"
                id="reg-name"
                type="text"
                required
                minLength={2}
                placeholder={lang === "bn" ? "আপনার নাম" : "Your name"}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
              />
            </div>

            <div className="auth02-field">
              <label className="auth02-label" htmlFor="reg-email">
                {t.auth.email}
              </label>
              <input
                className="auth02-input"
                id="reg-email"
                type="email"
                autoComplete="email"
                required
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="auth02-field">
              <label className="auth02-label" htmlFor="reg-password">
                {t.auth.passMin}
              </label>
              <div className="auth02-pw">
                <input
                  className="auth02-input"
                  id="reg-password"
                  type={showPw ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="auth02-eye"
                  aria-label={showPw ? "Hide password" : "Show password"}
                  aria-pressed={showPw}
                  onClick={() => setShowPw((v) => !v)}
                >
                  {showPw ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            <div className="auth02-field">
              <label className="auth02-label" htmlFor="reg-confirm-password">
                {t.auth.confirmPassword}
              </label>
              <input
                className="auth02-input"
                id="reg-confirm-password"
                type={showPw ? "text" : "password"}
                autoComplete="new-password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
              />
            </div>

            <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 13, lineHeight: 1.45, cursor: "pointer" }}>
              <input
                type="checkbox"
                required
                checked={termsAccepted}
                onChange={(e) => setTermsAccepted(e.target.checked)}
                style={{ marginTop: 2 }}
              />
              <span>{t.auth.termsLabel}</span>
            </label>

            <button className="auth02-submit" type="submit" disabled={submitting}>
              {submitting ? t.auth.creating : t.auth.regBtn}
            </button>
          </form>
        </div>

        <p className="auth02-foot">
          {t.auth.haveAccount}{" "}
          <Link className="auth02-link" to="/login">
            {t.auth.signInLink}
          </Link>
        </p>
        <p className="auth02-foot" style={{ marginTop: 8 }}>
          <Link className="auth02-link" to="/summary">
            {lang === "bn" ? "সর্বজনীন জেলা ঝুঁকি ও রিপোর্ট সারসংক্ষেপ দেখুন →" : "View Public District Risk & Report Summary →"}
          </Link>
        </p>
      </section>
    </div>
  );
}
