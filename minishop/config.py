"""Configuration for MiniShop (PostgreSQL on Render / local minishop_pro + SQLite fallback)."""
import os
import secrets
from sqlalchemy.engine import make_url

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def resolve_database_uri() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if os.getenv("RENDER"):
        if not url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            raise RuntimeError("Set DATABASE_URL to the internal Render PostgreSQL URL.")
        if not os.getenv("SECRET_KEY", "").strip():
            raise RuntimeError("Set SECRET_KEY in the Render environment.")
    else:
        url = os.getenv("MINISHOP_PRO_DATABASE_URL", "").strip() or url
    if not url:
        return "sqlite:///" + os.path.join(ROOT_DIR, "minishop_pro.db").replace("\\", "/")

    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]

    # When running locally (not on Render and not in test DB), automatically isolate from
    # the old `minishop` database by using `minishop_pro` so both projects stay separate.
    if not os.getenv("RENDER") and url.startswith("postgresql"):
        u = make_url(url)
        if u.database == "minishop":
            url = u.set(database="minishop_pro").render_as_string(hide_password=False)
    return url


class Config:
    ON_RENDER = bool(os.getenv("RENDER"))
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = resolve_database_uri()
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 64 * 1024
    TEMPLATES_AUTO_RELOAD = os.getenv("FLASK_DEBUG") == "1" or not os.getenv("RENDER")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = ON_RENDER or os.getenv("FORCE_HTTPS") == "1"
    ADMIN_USERNAME = (os.getenv("ADMIN_USERNAME") or "admin").strip()
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
    SEED_SAMPLE_PRODUCTS = os.getenv("SEED_SAMPLE_PRODUCTS", "1").strip() != "0"
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
