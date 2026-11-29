from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.infra import AuditLog


def record(
    db: Session, action: str, user_id: int | None = None, ip: str | None = None, **detail
) -> None:
    db.add(AuditLog(action=action, user_id=user_id, ip_address=ip, detail=detail))
