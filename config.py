import os
import secrets

from sqlalchemy.engine import URL


_configured_secret = os.getenv("SECRET_KEY", "").strip()
if _configured_secret.lower() in {
    "",
    "development-only-change-me",
    "replace_with_a_secure_random_value",
}:
    _configured_secret = secrets.token_hex(32)
elif len(_configured_secret) < 32:
    raise RuntimeError("SECRET_KEY must contain at least 32 characters.")


class Config:
    SECRET_KEY = _configured_secret
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = os.getenv("DB_PORT", "3306")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "pharmacy_management")
    USE_SQLITE = os.getenv("USE_SQLITE", "1") == "1"

    if USE_SQLITE:
        SQLALCHEMY_DATABASE_URI = os.getenv(
            "DATABASE_URL", "sqlite:///medistock.db"
        )
    else:
        SQLALCHEMY_DATABASE_URI = URL.create(
            "mysql+mysqlconnector",
            username=DB_USER,
            password=DB_PASSWORD,
            host=DB_HOST,
            port=int(DB_PORT),
            database=DB_NAME,
        )

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
