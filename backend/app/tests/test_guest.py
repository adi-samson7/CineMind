from datetime import timedelta

from sqlalchemy import func, select, update

from app.database.base import utcnow
from app.models.activity import UserRating
from app.models.user import User, UserSession
from app.services.user_service import UserService
from app.tests.conftest import PASSWORD, make_client, ok, register


def upgrade(client, email):
    return client.post("/api/auth/guest/upgrade", json={
        "email": email, "password": PASSWORD, "display_name": "Kept"})


def test_guest_can_use_the_app_then_keep_everything(app, titles):
    movie = titles["Paper Memory"]
    with make_client(app) as client:
        guest = ok(client.post("/api/auth/guest"), 201)
        assert guest["is_guest"] and not guest["is_admin"]
        ok(client.put(f"/api/ratings/{movie}", json={"rating": 5}))
        ok(client.get("/api/recommendations/home"))
        saved = ok(client.put(f"/api/reviews/{movie}",
                              json={"body": "A great story.", "is_public": True}))
        assert saved["review"]["is_public"] is False
        assert client.post("/api/system/jobs", json={"job_type": "cleanup"}).status_code == 403

        full = ok(upgrade(client, "kept@example.com"))
        assert full["id"] == guest["id"] and not full["is_guest"]
        assert ok(client.get(f"/api/titles/{movie}/state"))["rating"] == 5
        assert upgrade(client, "other@example.com").status_code == 409
        client.cookies.clear()
        ok(client.post("/api/auth/login",
                       json={"email": "kept@example.com", "password": PASSWORD}))


def test_guest_is_not_the_first_admin_and_cannot_take_an_email(app):
    with make_client(app) as guest, make_client(app) as owner:
        ok(guest.post("/api/auth/guest"), 201)
        assert register(owner, "owner@example.com")["is_admin"] is True
        assert upgrade(guest, "owner@example.com").status_code == 409


def test_guest_deletes_without_password_and_inactive_guests_expire(app, db, titles):
    with make_client(app) as client:
        ok(client.post("/api/auth/guest"), 201)
        assert client.request("DELETE", "/api/users/account", json={}).status_code == 204
    with make_client(app) as idle, make_client(app) as active, make_client(app) as member:
        old = ok(idle.post("/api/auth/guest"), 201)
        ok(idle.put(f"/api/ratings/{titles['Glass Hour']}", json={"rating": 4}))
        busy = ok(active.post("/api/auth/guest"), 201)
        kept = register(member)
        assert member.request("DELETE", "/api/users/account", json={}).status_code == 422
        long_ago = utcnow() - timedelta(days=45)
        db.execute(update(User).values(created_at=long_ago))
        db.execute(update(UserSession).where(UserSession.user_id != busy["id"])
                   .values(last_seen_at=long_ago))
        db.commit()
        assert UserService(db).delete_inactive_guests() == 1
        db.commit()
        remaining = set(db.scalars(select(User.id)))
        assert old["id"] not in remaining and {busy["id"], kept["id"]} <= remaining
        assert db.scalar(select(func.count()).select_from(UserRating)) == 0
