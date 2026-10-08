from datetime import UTC, datetime, timedelta

import jwt
from django.conf import settings

ACCESS_LIFETIME = timedelta(minutes=15)
REFRESH_LIFETIME = timedelta(days=7)
ALGORITHM = "HS256"


def create_token(user_id: int, token_type: str) -> str:
    lifetime = ACCESS_LIFETIME if token_type == "access" else REFRESH_LIFETIME
    now = datetime.now(UTC)
    payload = {
        "user_id": user_id,
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def read_token(token: str, token_type: str) -> int | None:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        return None
    if payload.get("type") != token_type:
        return None
    return payload.get("user_id")
