import io
import re

from PIL import Image
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.base import Base
from app.models.user import PasswordResetToken, User, UserSession
from app.tests.conftest import HEADERS, PASSWORD, make_client, ok, register


def test_register_login_logout(client, db):
    user = register(client)
    assert user["email"] == "viewer@example.com" and "password" not in str(user).lower()
    assert ok(client.get("/api/auth/me"))["id"] == user["id"]
    stored = db.get(User, user["id"])
    assert stored.password_hash.startswith("$argon2") and PASSWORD not in stored.password_hash
    session = db.scalar(select(UserSession))
    assert client.cookies["cinemind_session"] != session.token_hash

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    ok(client.post("/api/auth/login",
                   json={"email": "VIEWER@example.com ", "password": PASSWORD}))
    assert client.get("/api/auth/me").status_code == 200


def test_session_cookie_flags(client):
    response = client.post("/api/auth/register", json={
        "email": "c@example.com", "password": PASSWORD, "display_name": "C"})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_registration_validation(client):
    for password in ("short1", "alllettersonly", "password123", "viewerperson1"):
        response = client.post("/api/auth/register", json={
            "email": "viewerperson@example.com", "password": password, "display_name": "V"})
        assert response.status_code == 422, password
        assert password not in response.text
    assert client.post("/api/auth/register", json={
        "email": "not-an-email", "password": PASSWORD, "display_name": "V"}).status_code == 422
    register(client)
    duplicate = client.post("/api/auth/register", json={
        "email": "Viewer@Example.com", "password": PASSWORD, "display_name": "V"})
    assert duplicate.status_code == 409


def test_bad_credentials_look_identical(client):
    register(client)
    client.cookies.clear()
    wrong = client.post("/api/auth/login",
                        json={"email": "viewer@example.com", "password": "nope-nope-1"})
    unknown = client.post("/api/auth/login",
                          json={"email": "ghost@example.com", "password": "nope-nope-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_csrf_protection(app):
    with make_client(app) as client:
        body = {"email": "x@example.com", "password": PASSWORD, "display_name": "X"}
        missing = client.post("/api/auth/register", json=body,
                              headers={"X-Requested-With": ""})
        assert missing.status_code == 403
        foreign = client.post("/api/auth/register", json=body,
                              headers={**HEADERS, "Origin": "https://evil.example"})
        assert foreign.status_code == 403
        allowed = client.post("/api/auth/register", json=body,
                              headers={**HEADERS, "Origin": "http://localhost:5173"})
        assert allowed.status_code == 201


def test_login_rate_limit(client, monkeypatch):
    register(client)
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    statuses = [
        client.post("/api/auth/login", json={"email": "viewer@example.com",
                                             "password": "wrong-pass-1"}).status_code
        for _ in range(10)
    ]
    assert statuses[:8] == [401] * 8 and statuses[-1] == 429


def test_password_reset_flow(client, db):
    register(client)
    outbox = get_settings().outbox_dir
    before = set(outbox.glob("*.txt"))
    unknown = ok(client.post("/api/auth/password/forgot", json={"email": "ghost@example.com"}))
    assert set(outbox.glob("*.txt")) == before
    known = ok(client.post("/api/auth/password/forgot", json={"email": "viewer@example.com"}))
    assert unknown == known and "token" not in str(known).lower()
    (message,) = set(outbox.glob("*.txt")) - before
    token = re.search(r"#token=([\w-]+)", message.read_text()).group(1)
    assert db.scalar(select(PasswordResetToken)).token_hash != token

    ok(client.post("/api/auth/password/reset",
                   json={"token": token, "password": "brand-new-pass-9"}))
    assert client.get("/api/auth/me").status_code == 401, "old sessions are revoked"
    reused = client.post("/api/auth/password/reset",
                         json={"token": token, "password": "another-pass-10"})
    assert reused.status_code == 422
    ok(client.post("/api/auth/login",
                   json={"email": "viewer@example.com", "password": "brand-new-pass-9"}))


def test_change_password_revokes_other_sessions(app):
    with make_client(app) as first, make_client(app) as second:
        register(first)
        ok(second.post("/api/auth/login",
                       json={"email": "viewer@example.com", "password": PASSWORD}))
        ok(first.post("/api/auth/password/change", json={
            "current_password": PASSWORD, "new_password": "changed-pass-22"}))
        assert first.get("/api/auth/me").status_code == 200
        assert second.get("/api/auth/me").status_code == 401


def test_profile_and_avatar(user_client):
    updated = ok(user_client.put("/api/users/profile",
                                 json={"display_name": "New Name", "region": "gb"}))
    assert updated["display_name"] == "New Name" and updated["region"] == "GB"
    bad = user_client.post("/api/users/avatar",
                           files={"file": ("a.png", b"<svg onload=x>", "image/png")})
    assert bad.status_code == 422
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), "red").save(buffer, "PNG")
    profile = ok(user_client.post(
        "/api/users/avatar", files={"file": ("a.png", buffer.getvalue(), "image/png")}))
    image = user_client.get(profile["avatar_url"])
    assert image.status_code == 200
    assert Image.open(io.BytesIO(image.content)).size == (320, 320)
    assert ok(user_client.delete("/api/users/avatar"))["avatar_url"] is None


def _personal_rows(db, user_id: int) -> dict[str, int]:
    out = {}
    for table in Base.metadata.sorted_tables:
        if "user_id" in table.columns and table.name != "audit_logs":
            count = db.scalar(
                select(func.count()).select_from(table).where(table.c.user_id == user_id))
            if count:
                out[table.name] = count
    return out


def _use_everything(client, titles) -> None:
    movie, show = titles["Paper Memory"], titles["Nine Lanterns"]
    ok(client.post("/api/preferences/onboarding", json={
        "genres": {"crime": 1}, "languages": ["ko"], "countries": ["KR"],
        "loved_title_ids": [titles["Night Ledger"]]}))
    ok(client.put(f"/api/ratings/{movie}", json={"rating": 4}))
    ok(client.put(f"/api/titles/{movie}/favorite", json={"value": True}))
    ok(client.put(f"/api/titles/{movie}/note", json={"body": "my private note"}))
    ok(client.put(f"/api/reviews/{movie}", json={"body": "A great and gripping story."}))
    ok(client.put(f"/api/watchlist/{titles['Glass Hour']}"))
    ok(client.put(f"/api/titles/{movie}/status", json={"status": "watched"}))
    ok(client.put(f"/api/titles/{titles['Skinless Night']}/feedback",
                  json={"type": "not_interested"}))
    ok(client.put(f"/api/tv/{show}/seasons/1/watched", json={"value": True}))
    created = ok(client.post("/api/lists", json={"name": "Weekend"}), 201)
    ok(client.put(f"/api/lists/{created['id']}/items/{movie}", json={"value": True}))
    ok(client.get("/api/recommendations/home"))


def test_export_and_delete_account(client, db, titles):
    user = register(client)
    _use_everything(client, titles)
    export = ok(client.get("/api/users/export"))
    text = str(export)
    assert export["account"]["email"] == "viewer@example.com"
    assert export["ratings"][0]["title"] == "Paper Memory"
    assert export["notes"][0]["body"] == "my private note"
    assert export["custom_lists"][0]["items"] and export["recommendations_shown"]
    assert "password_hash" not in text and "argon2" not in text and "token_hash" not in text

    db.commit()
    assert len(_personal_rows(db, user["id"])) > 10
    wrong = client.request("DELETE", "/api/users/account", json={"password": "wrong-pass-1"})
    assert wrong.status_code == 422
    assert client.request(
        "DELETE", "/api/users/account", json={"password": PASSWORD}).status_code == 204
    db.expire_all()
    db.commit()
    assert db.get(User, user["id"]) is None
    assert _personal_rows(db, user["id"]) == {}
    assert client.get("/api/auth/me").status_code == 401


def test_users_cannot_see_each_others_data(app, titles):
    with make_client(app) as owner, make_client(app) as other:
        register(owner, "owner@example.com")
        register(other, "other@example.com")
        movie = titles["Paper Memory"]
        created = ok(owner.post("/api/lists", json={"name": "Private"}), 201)
        ok(owner.post("/api/history", json={"title_id": movie}), 201)
        ok(owner.put(f"/api/titles/{movie}/note", json={"body": "secret"}))
        ok(owner.put(f"/api/reviews/{movie}", json={"body": "A private great review."}))
        event = ok(owner.get(f"/api/titles/{movie}/state"))["viewings"][0]["id"]

        assert other.get(f"/api/lists/{created['id']}").status_code == 404
        assert other.delete(f"/api/lists/{created['id']}").status_code == 404
        assert other.delete(f"/api/history/{event}").status_code == 404
        state = ok(other.get(f"/api/titles/{movie}/state"))
        assert state["note"] == "" and state["viewings"] == [] and state["review"] is None
        assert ok(other.get(f"/api/titles/{movie}/reviews"))["items"] == []
        assert ok(other.get("/api/history"))["items"] == []


def test_protected_routes_require_authentication(client, titles):
    for path in ("/api/recommendations/home", "/api/watchlist", "/api/users/export",
                 f"/api/titles/{titles['Paper Memory']}", "/api/system/status"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "unauthorized"


def test_admin_only_actions(app, titles):
    with make_client(app) as first, make_client(app) as second:
        assert register(first, "first@example.com")["is_admin"] is True  # development default
        assert register(second, "second@example.com")["is_admin"] is False
        assert second.post("/api/system/jobs", json={"job_type": "cleanup"}).status_code == 403
        assert second.post("/api/analytics/evaluate").status_code == 403
        ok(first.post("/api/system/jobs", json={"job_type": "cleanup"}), 202)
        assert ok(second.get("/api/system/status"))["jobs"] == []
