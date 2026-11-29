"""Sends e-mail through SMTP, or writes it to a local outbox when SMTP is unset."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings
from app.database.base import utcnow

logger = logging.getLogger(__name__)


def send_mail(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if settings.smtp_host:
        message = EmailMessage()
        message["From"] = settings.smtp_from or settings.smtp_username
        message["To"], message["Subject"] = to, subject
        message.set_content(body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            logger.error("Could not send e-mail: %s", type(exc).__name__)
        return
    if settings.is_production:
        logger.error("SMTP is not configured; the message was not delivered.")
        return
    settings.outbox_dir.mkdir(parents=True, exist_ok=True)
    path = settings.outbox_dir / f"{utcnow():%Y%m%d-%H%M%S-%f}.txt"
    path.write_text(f"To: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
    logger.warning("SMTP not configured. E-mail written to %s", path)
