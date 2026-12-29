import { useEffect, useState } from "react";
import { MapContainer, Marker, TileLayer, useMap, useMapEvents } from "react-leaflet";
import L from "leaflet";
import { CloudRain, Compass, Upload } from "lucide-react";
import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { requestDeviceGps, matchDistrictByCoordinates } from "../lib/geoUtils";

// divIcon pin: Leaflet's default marker PNGs are not bundled by Vite and
// rendered as broken images (audit 2026-12-28). No external image needed.
const pinIcon = L.divIcon({
  className: "report-pin-icon",
  html: '<span style="display:block;width:18px;height:18px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:#14080e;border:2px solid #ffffff;box-shadow:0 1px 4px rgba(0,0,0,0.45)"></span>',
  iconSize: [18, 18],
  iconAnchor: [9, 16],
});

function PinPicker({ position, onChange }) {
  useMapEvents({
    click(e) {
      onChange([e.latlng.lat, e.latlng.lng]);
    },
  });
  return position ? <Marker position={position} icon={pinIcon} /> : null;
}

function MapViewUpdater({ center, zoom }) {
  const map = useMap();
  useEffect(() => {
    if (center && center.length === 2) {
      map.setView(center, zoom || map.getZoom(), { animate: true });
    }
  }, [center, zoom, map]);
  return null;
}

export default function SubmitReportPage() {
  const { token } = useAuth();
  const { lang, t } = useLanguage();
  const [districts, setDistricts] = useState([]);
  const [districtId, setDistrictId] = useState("");
  const [geojson, setGeojson] = useState(null);
  const [reportType, setReportType] = useState("WATERLOGGING");
  const [congestionLevel, setCongestionLevel] = useState("NONE");
  const [isRainEvent, setIsRainEvent] = useState(false);
  const [description, setDescription] = useState("");
  const [pin, setPin] = useState([23.8103, 90.4125]);
  const [mapZoom, setMapZoom] = useState(11);
  const [photo, setPhoto] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [locating, setLocating] = useState(false);

  useEffect(() => {
    apiRequest("/api/districts")
      .then((res) => {
        const list = res.districts || [];
        setDistricts(list);
        const dhaka = list.find((d) => d.name_en === "Dhaka") || list[0];
        if (dhaka) {
          setDistrictId(dhaka.id);
          setPin([dhaka.centroid_lat, dhaka.centroid_lon]);
        }
      })
      .catch(() => {});

    fetch("/data/bangladesh_districts.geojson")
      .then((r) => r.json())
      .then((data) => setGeojson(data))
      .catch(() => {});
  }, []);

  const handlePinChange = (newCoords) => {
    setPin(newCoords);
    if (districts.length > 0 && geojson) {
      const match = matchDistrictByCoordinates(newCoords[0], newCoords[1], geojson, districts);
      if (match?.district) {
        setDistrictId(match.district.id);
        setError("");
      } else {
        // C7: previously the previous district was silently kept when
        // the pin matched no district, so a report could be filed under
        // the wrong district. Clear it and warn the user.
        setDistrictId("");
        setError("This pin is outside every district. Please place it inside a district in Bangladesh.");
      }
    }
  };

  const handleUseLocation = async () => {
    setError("");
    setLocating(true);
    try {
      const pos = await requestDeviceGps({ timeout: 15000 });
      const newPin = [pos.latitude, pos.longitude];
      setPin(newPin);
      setMapZoom(14);

      // Auto-detect and select the exact district
      if (districts.length > 0 && geojson) {
        const match = matchDistrictByCoordinates(pos.latitude, pos.longitude, geojson, districts);
        if (match?.district) {
          setDistrictId(match.district.id);
        } else {
          setDistrictId("");
          setError("Your location is outside every district. Please place the pin inside a district in Bangladesh.");
        }
      }
    } catch (err) {
      setError(
        err?.code === 1
          ? "Location permission denied in browser. Please click the map to place your pin."
          : "Unable to acquire high-accuracy GPS fix. Please click the map to place your pin."
      );
    } finally {
      setLocating(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError("");
    setSuccess("");
    setSubmitting(true);
    try {
      const formData = new FormData();
      formData.append("district_id", districtId);
      formData.append("report_type", reportType);
      formData.append("congestion_level", congestionLevel);
      formData.append("is_rain_event", isRainEvent ? "true" : "false");
      formData.append("description", description.trim());
      formData.append("latitude", String(pin[0]));
      formData.append("longitude", String(pin[1]));
      if (photo) {
        if (photo.size > 5 * 1024 * 1024) {
          throw new Error("Photo must be 5 MB or smaller.");
        }
        formData.append("photo", photo);
      }
      await apiRequest("/api/reports", {
        method: "POST",
        body: formData,
        token,
        isFormData: true,
      });
      setSuccess(t.submit.successMsg);
      setDescription("");
      setPhoto(null);
    } catch (err) {
      setError(err.uncertain ? `${err.message} Check Community Reports / My Reports first.` : err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="container">
      <h1>{t.submit.title}</h1>
      <p className="subtitle">{t.submit.subtitle}</p>

      {error && <div className="alert-banner alert-error" style={{ marginTop: 12 }}>{error}</div>}
      {success && <div className="alert-banner alert-success" style={{ marginTop: 12 }}>{success}</div>}

      <div className="split-layout" style={{ marginTop: 16 }}>
        <form onSubmit={handleSubmit} className="card form-stack">
          <div className="form-group">
            <label htmlFor="rep-category">{t.submit.category}</label>
            <select
              id="rep-category"
              className="input-field"
              value={reportType}
              onChange={(e) => setReportType(e.target.value)}
            >
              <option value="WATERLOGGING">{t.submit.types.WATERLOGGING}</option>
              <option value="STAGNANT_WATER">{t.submit.types.STAGNANT_WATER}</option>
              <option value="MOSQUITO_ACTIVITY">{t.submit.types.MOSQUITO_ACTIVITY}</option>
              <option value="SUSPECTED_DENGUE_REPORT">{t.submit.types.SUSPECTED_DENGUE_REPORT}</option>
            </select>
          </div>

          <div className="form-group">
            <label htmlFor="rep-district">{t.submit.district}</label>
            <select
              id="rep-district"
              className="input-field"
              value={districtId}
              onChange={(e) => {
                const id = e.target.value;
                setDistrictId(id);
                const d = districts.find((x) => x.id === id);
                if (d) {
                  setPin([d.centroid_lat, d.centroid_lon]);
                  setMapZoom(12);
                }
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
            <label htmlFor="rep-congestion">{t.submit.congestionLabel}</label>
            <select
              id="rep-congestion"
              className="input-field"
              value={congestionLevel}
              onChange={(e) => setCongestionLevel(e.target.value)}
            >
              <option value="NONE">{t.submit.congestionNone}</option>
              <option value="MODERATE">{t.submit.congestionModerate}</option>
              <option value="SEVERE_STANDSTILL">{t.submit.congestionSevere}</option>
            </select>
            <small style={{ display: "block", color: "var(--ink-secondary)", fontSize: "0.82rem", marginTop: 4, lineHeight: 1.4 }}>
              {t.submit.congestionHint}
            </small>
          </div>

          <div className="form-group">
            <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: "0.88rem" }}>
              <input
                type="checkbox"
                checked={isRainEvent}
                onChange={(e) => setIsRainEvent(e.target.checked)}
              />
              <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                <CloudRain size={15} /> {t.submit.rainObservedLabel}
              </span>
            </label>
          </div>

          {(congestionLevel === "SEVERE_STANDSTILL" || (congestionLevel === "MODERATE" && isRainEvent) || (reportType === "WATERLOGGING" && isRainEvent)) && (
            <div style={{
              background: "rgba(234, 88, 12, 0.1)",
              border: "1px solid rgba(234, 88, 12, 0.3)",
              borderRadius: 8,
              padding: "10px 14px",
              fontSize: "0.84rem",
              color: "var(--color-critical, #c2410c)",
              lineHeight: 1.4,
              marginBottom: 8,
            }}>
              {t.submit.highPriorityElevationNotice}
            </div>
          )}

          <div className="form-group">
            <label htmlFor="rep-desc">{t.submit.description}</label>
            <textarea
              id="rep-desc"
              className="input-field"
              style={{ height: 96, padding: 10, resize: "vertical" }}
              required
              minLength={10}
              maxLength={1000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t.submit.descPlaceholder}
            />
          </div>

          <div className="form-group">
            <label htmlFor="rep-photo">{t.submit.photoLabel}</label>
            <label className="btn btn-secondary" style={{ width: "fit-content" }}>
              <Upload size={14} />
              <span>{photo ? photo.name : t.submit.chooseImage}</span>
              <input
                id="rep-photo"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                style={{ display: "none" }}
                onChange={(e) => setPhoto(e.target.files?.[0] || null)}
              />
            </label>
          </div>

          <div className="meta-label">
            {t.submit.selectedPin}:{" "}
            <span className="mono tabular-nums">{pin[0].toFixed(4)}, {pin[1].toFixed(4)}</span>
          </div>

          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? t.submit.submitting : t.submit.submitBtn}
          </button>
        </form>

        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <strong>{t.submit.mapTitle}</strong>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleUseLocation}
              disabled={locating}
            >
              <Compass size={14} /> {locating ? (lang === "bn" ? "অবস্থান খোঁজা হচ্ছে…" : "LOCATING…") : t.submit.useLocation}
            </button>
          </div>
          <div className="map-wrapper" style={{ height: 380 }}>
            <MapContainer center={pin} zoom={11} style={{ height: "100%", width: "100%" }}>
              <TileLayer
                attribution="&copy; OpenStreetMap contributors"
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <MapViewUpdater center={pin} zoom={mapZoom} />
              <PinPicker position={pin} onChange={handlePinChange} />
            </MapContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
