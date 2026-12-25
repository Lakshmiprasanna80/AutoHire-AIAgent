import secrets
from fastapi import Header, HTTPException, status
from backend.app.config import get_settings


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """
    Checks X-API-Key header when API_SECRET_KEY is configured in environment.
    In local development with empty API_SECRET_KEY, access is permitted.
    """
    settings = get_settings()
    if not settings.API_SECRET_KEY or not settings.API_SECRET_KEY.strip():
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, settings.API_SECRET_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )
