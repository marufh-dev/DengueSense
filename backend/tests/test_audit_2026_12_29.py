import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.routes.reports import _detect_image_mime
from app.district_lookup import is_uuid

def test_photo_magic_bytes():
    assert _detect_image_mime(b"\xff\xd8\xff\xe0x") == "image/jpeg"
    assert _detect_image_mime(b"\x89PNG\r\n\x1a\nx") == "image/png"
    assert _detect_image_mime(b"RIFFxxxxWEBP") == "image/webp"
    assert _detect_image_mime(b"<html>") is None

def test_uuid_guard():
    assert is_uuid("11111111-1111-1111-1111-111111111111")
    assert not is_uuid("not-a-uuid")
    assert not is_uuid("")

def test_frontend_csp_and_routes():
    root = Path(__file__).resolve().parents[2]
    vercel = (root/"frontend/vercel.json").read_text()
    assert "nominatim.openstreetmap.org" in vercel
    assert "/((?!api/).*)" not in vercel
    assert (root/"frontend/public/404.html").exists()
    assert (root/"frontend/public/site.webmanifest").exists()

def test_signup_not_auto_confirmed():
    src = (Path(__file__).resolve().parents[1]/"app/routes/auth_routes.py").read_text()
    assert "email_confirm" not in src
    assert "auth.sign_up" in src

def test_telegram_rate_limited():
    src = (Path(__file__).resolve().parents[1]/"app/routes/alerts.py").read_text()
    assert 'key_prefix="test_telegram"' in src

def test_ci_runs_all_backend_tests():
    ci = (Path(__file__).resolve().parents[2]/".github/workflows/ci.yml").read_text()
    assert "pytest backend/tests -v" in ci
