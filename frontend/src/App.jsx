import { Suspense, lazy, useEffect } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { useLanguage } from "./context/LanguageContext";
import Navbar from "./components/Navbar";
import Footer from "./components/Footer";
import ProtectedRoute from "./components/ProtectedRoute";
import PageSkeleton from "./components/PageSkeleton";
import AtmosphericParticles from "./components/AtmosphericParticles";

// Lazy-loaded routes for ultra-fast initial bundle loading
const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const MapPage = lazy(() => import("./pages/MapPage"));
const DistrictDetailPage = lazy(() => import("./pages/DistrictDetailPage"));
const CommunityReportsPage = lazy(() => import("./pages/CommunityReportsPage"));
const SubmitReportPage = lazy(() => import("./pages/SubmitReportPage"));
const TriagePage = lazy(() => import("./pages/TriagePage"));
const PreventionPage = lazy(() => import("./pages/PreventionPage"));
const ModerationPage = lazy(() => import("./pages/ModerationPage"));
const AdminPage = lazy(() => import("./pages/AdminPage"));
const MyAlertsPage = lazy(() => import("./pages/MyAlertsPage"));
const ProfilePage = lazy(() => import("./pages/ProfilePage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));
const PublicSummaryPage = lazy(() => import("./pages/PublicSummaryPage"));
const MethodologyPage = lazy(() => import("./pages/MethodologyPage"));
const ValidationPage = lazy(() => import("./pages/ValidationPage"));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage"));
const ErrorPage = lazy(() => import("./pages/ErrorPage"));

const ROUTE_TITLES = {
  "/": ["Dashboard", "ড্যাশবোর্ড"],
  "/map": ["Risk Map", "ঝুঁকি মানচিত্র"],
  "/summary": ["Public Summary", "সর্বজনীন সারসংক্ষেপ"],
  "/reports": ["Community Reports", "কমিউনিটি রিপোর্ট"],
  "/submit-report": ["Submit Report", "রিপোর্ট জমা দিন"],
  "/triage": ["Dengue Triage", "ডেঙ্গু ট্রায়াজ"],
  "/prevention": ["Prevention", "সাপ্তাহিক প্রতিরোধ"],
  "/my-alerts": ["My Alerts", "আমার সতর্কতা"],
  "/profile": ["Profile", "প্রোফাইল"],
  "/methodology": ["Methodology", "তথ্য ও পদ্ধতি"],
  "/validation": ["Validation", "যাচাইকরণ"],
  "/moderation": ["Moderation", "মডারেশন"],
  "/admin": ["Admin", "প্রশাসন"],
  "/login": ["Sign In", "সাইন ইন"],
  "/register": ["Register", "নিবন্ধন"],
  "/404": ["Page Not Found", "পৃষ্ঠা পাওয়া যায়নি"],
  "/500": ["Something Went Wrong", "কিছু ভুল হয়েছে"],
};

export default function App() {
  const { pathname } = useLocation();
  const { lang } = useLanguage();
  useEffect(() => {
    const bn = lang === "bn";
    let entry = ROUTE_TITLES[pathname];
    if (!entry && pathname.startsWith("/districts/")) {
      const slug = decodeURIComponent(pathname.split("/")[2] || "");
      const name = slug.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
      entry = [name || "District", name || "জেলা"];
    }
    if (!entry) entry = ROUTE_TITLES["/404"];
    document.title = `${entry[bn ? 1 : 0]} — DengueSense Bangladesh`;
  }, [pathname, lang]);
  return (
    <div
      style={{
        position: "relative",
        minHeight: "100vh",
        background: "var(--bg-canvas)",
        display: "flex",
        flexDirection: "column",
      }}
    >
      {/* Dynamic atmospheric particle field */}
      <AtmosphericParticles />

      {/* Floating ambient glow meshes */}
      <div className="ambient-mesh ambient-mesh-1" />
      <div className="ambient-mesh ambient-mesh-2" />

      <Navbar />

      <main style={{ position: "relative", zIndex: 1, flex: 1 }}>
        <Suspense fallback={<PageSkeleton />}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/summary" element={<PublicSummaryPage />} />

            <Route path="/" element={<DashboardPage />} />
            <Route path="/map" element={<MapPage />} />
            <Route path="/districts/:id" element={<DistrictDetailPage />} />
            <Route
              path="/reports"
              element={
                <ProtectedRoute>
                  <CommunityReportsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/submit-report"
              element={
                <ProtectedRoute>
                  <SubmitReportPage />
                </ProtectedRoute>
              }
            />
            <Route path="/triage" element={<TriagePage />} />
            <Route path="/prevention" element={<PreventionPage />} />
            <Route
              path="/my-alerts"
              element={
                <ProtectedRoute>
                  <MyAlertsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/profile"
              element={
                <ProtectedRoute>
                  <ProfilePage />
                </ProtectedRoute>
              }
            />
            <Route path="/methodology" element={<MethodologyPage />} />
            <Route path="/validation" element={<ValidationPage />} />
            <Route
              path="/moderation"
              element={
                <ProtectedRoute allowedRoles={["moderator", "admin"]}>
                  <ModerationPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <AdminPage />
                </ProtectedRoute>
              }
            />

            {/* Error and 404 Pages */}
            <Route path="/404" element={<NotFoundPage />} />
            <Route path="/500" element={<ErrorPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </Suspense>
      </main>

      <Footer />
    </div>
  );
}
