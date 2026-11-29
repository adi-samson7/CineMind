from __future__ import annotations

import re

from fastapi import APIRouter, File, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse

from app.api.deps import DB, SESSION_COOKIE, CurrentUser, rate_limit
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.schemas.auth import DeleteAccountRequest, ProfileUpdate, UserOut
from app.services.user_service import MAX_AVATAR_BYTES, UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/profile")
def profile(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)


@router.put("/profile")
def update_profile(body: ProfileUpdate, user: CurrentUser, db: DB) -> UserOut:
    if body.display_name and body.display_name.strip():
        user.display_name = body.display_name.strip()
    if body.bio is not None:
        user.profile.bio = body.bio.strip()
    if body.region:
        user.profile.region = body.region.upper()
    return UserOut.from_user(user)


@router.post("/avatar", dependencies=[rate_limit("avatar", 20, 3600)])
def upload_avatar(user: CurrentUser, db: DB, file: UploadFile = File(...)) -> UserOut:
    UserService(db).set_avatar(user, file.file.read(MAX_AVATAR_BYTES + 1))
    return UserOut.from_user(user)


@router.delete("/avatar")
def delete_avatar(user: CurrentUser, db: DB) -> UserOut:
    UserService(db).remove_avatar(user)
    return UserOut.from_user(user)


@router.get("/avatar/{filename}")
def avatar(filename: str, user: CurrentUser) -> FileResponse:
    # A user may only fetch their own picture.
    if not re.fullmatch(r"[a-f0-9]{32}\.jpg", filename) or user.profile.avatar_filename != filename:
        raise NotFoundError("Image not found.")
    path = get_settings().uploads_dir / "avatars" / filename
    if not path.is_file():
        raise NotFoundError("Image not found.")
    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400"})


@router.get("/export", dependencies=[rate_limit("export", 10, 3600)])
def export(user: CurrentUser, db: DB) -> JSONResponse:
    return JSONResponse(
        jsonable_encoder(UserService(db).export_data(user)),
        headers={"Content-Disposition": 'attachment; filename="cinemind-export.json"'},
    )


@router.delete("/account", status_code=204, dependencies=[rate_limit("delete", 10, 900)])
def delete_account(body: DeleteAccountRequest, user: CurrentUser, db: DB) -> Response:
    UserService(db).delete_account(user, body.password)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response
