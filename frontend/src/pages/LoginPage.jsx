import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Activity, Eye, EyeOff } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";

export default function LoginPage() {
  const { signIn, resetPassword, updatePassword, user, loading: authLoading } = useAuth();
  const { t, lang } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const from = location.state?.from || "/";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [mode, setMode] = useState(() =>
    window.location.hash.includes("type=recovery") ? "recovery" : "signin"
  );
  const [notice, setNotice] = useState("");

  // Signed-in users have no business on the login page (except while
  // completing a password-recovery link, which creates a session).
  useEffect(() => {
    if (!authLoading && user && mode === "signin") {
      navigate(from, { replace: true });
    }
  }, [authLoading, user, mode, from, navigate]);

  const handleForgot = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    setSubmitting(true);
    try {
      const { error: resetErr } = await resetPassword(email.trim());
      if (resetErr) throw resetErr;
      setNotice(t.auth.resetSent);
    } catch (err) {
      setError(err.message || "Could not send reset link");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRecovery = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    setSubmitting(true);
    try {
      const { error: updErr } = await updatePassword(password);
      if (updErr) throw updErr;
      setNotice(t.auth.passwordUpdated);
      setMode("signin");
      setPassword("");
      window.history.replaceState(null, "", window.location.pathname);
    } catch (err) {
      setError(err.message || "Could not update password");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const { error: authErr } = await signIn(email.trim(), password);
      if (authErr) throw authErr;
      navigate(from, { replace: true });
    } catch (err) {
      setError(/failed to fetch|network/i.test(err.message||"") ? (lang==="bn" ? "নেটওয়ার্কে সমস্যা — সংযোগ যাচাই করে আবার চেষ্টা করুন।" : "Network problem — check your connection and try again.") : (err.message || "Sign in failed"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth02-stage">
      <section className="auth02-wrap" aria-labelledby="auth02-title">
        <div className="auth02-card">
          <span className="auth02-mark" aria-hidden="true">
            <Activity size={22} color="#ffffff" />
          </span>

          <h1 className="auth02-title" id="auth02-title">
            {mode === "signin" ? t.auth.loginTitle : t.auth.resetTitle}
          </h1>
          <p className="auth02-sub">{mode === "signin" ? t.auth.loginSub : t.auth.resetSub}</p>

          {mode === "signin" && location.state?.from && location.state.from !== "/" && (
            <div className="alert-banner" role="status" style={{ textAlign: "left", border: "1px solid #14080e", background: "#f4f3f6", color: "#14080e", padding: "10px 12px", marginBottom: 12, fontSize: 13 }}>
              {lang === "bn"
                ? `চালিয়ে যেতে সাইন ইন করুন: ${location.state.from}`
                : `Sign in to continue to ${location.state.from}.`}
            </div>
          )}
          {error && (
            <div className="alert-banner alert-error" style={{ textAlign: "left" }}>
              {error}
            </div>
          )}
          {notice && (
            <div className="alert-banner alert-success" style={{ textAlign: "left" }}>
              {notice}
            </div>
          )}

          <form className="auth02-form" onSubmit={mode === "forgot" ? handleForgot : mode === "recovery" ? handleRecovery : handleSubmit}>
            {mode !== "recovery" && (
            <div className="auth02-field">
              <label className="auth02-label" htmlFor="login-email">
                {t.auth.email}
              </label>
              <input
                className="auth02-input"
                id="login-email"
                type="email"
                autoComplete="username"
                required
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            )}

            {mode !== "forgot" && (
            <div className="auth02-field">
              <label className="auth02-label" htmlFor="login-password">
                {mode === "recovery" ? t.auth.newPassword : t.auth.password}
              </label>
              <div className="auth02-pw">
                <input
                  className="auth02-input"
                  id="login-password"
                  type={showPw ? "text" : "password"}
                  autoComplete={mode === "recovery" ? "new-password" : "current-password"}
                  required
                  minLength={mode === "recovery" ? 8 : 6}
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
            )}

            {mode === "signin" && (
              <button
                type="button"
                className="auth02-link"
                style={{ background: "none", border: "none", padding: 0, cursor: "pointer", display: "block", marginBottom: 12, fontSize: 13 }}
                onClick={() => { setMode("forgot"); setError(""); setNotice(""); }}
              >
                {t.auth.forgotPassword}
              </button>
            )}

            <button className="auth02-submit" type="submit" disabled={submitting}>
              {mode === "forgot"
                ? submitting ? t.auth.sendingReset : t.auth.sendResetLink
                : mode === "recovery"
                ? submitting ? t.auth.sendingReset : t.auth.setNewPassword
                : submitting ? t.auth.signingIn : t.auth.signInBtn}
            </button>

            {mode !== "signin" && (
              <button
                type="button"
                className="auth02-link"
                style={{ background: "none", border: "none", padding: 0, cursor: "pointer", display: "block", marginBottom: 12, fontSize: 13 }}
                onClick={() => { setMode("signin"); setError(""); setNotice(""); }}
              >
                {t.auth.backToSignIn}
              </button>
            )}
          </form>
        </div>

        <p className="auth02-foot">
          {t.auth.noAccount}{" "}
          <Link className="auth02-link" to="/register">
            {t.auth.registerLink}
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
