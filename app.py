"""ywsj-nav — 有云导航

Flask + SQLite 自研导航站。前台展示、搜索、收藏、健康检测、
后台管理、开放 API 全部内置。
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse

from flask import (Flask, abort, g, jsonify, redirect, render_template,
                   request, session, url_for)

from tvbox_seed import DEFAULT_TVBOX

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE_DIR, "data"))
DB_PATH = os.path.join(DATA_DIR, "nav.db3")
ICON_DIR = os.path.join(DATA_DIR, "favicons")

SETTING_DEFAULTS = {
    "site_title": "有云导航",
    "site_subtitle": "把常用站点收进一个好看的首页",
    "site_logo": "",
    "site_favicon": "",
    "site_notice": "欢迎来到有云导航，收藏你常用的站点，一键直达。",
    "site_footer": "有云导航 · ywsj-nav · 开源导航站",
    "site_icp": "",
    "site_url": "",
    "accent": "indigo",
    "default_view": "grid",
    "default_sort": "default",
    "weather_enabled": "1",
    "weather_city": "北京",
    "weather_lat": "39.9042",
    "weather_lon": "116.4074",
    "clock_enabled": "1",
    "calculator_enabled": "1",
    "calendar_enabled": "1",
    "calc_width": "320",
    "cal_width": "320",
    "calc_height": "0",
    "cal_height": "0",
    "clock_analog": "1",
    "clock_analog_seconds": "1",
    "home_version_show": "1",
    "stopwatch_enabled": "1",
    "stopwatch_style": "glass",
    "stopwatch_compact": "0",
    "stopwatch_show_ms": "1",
    "stopwatch_accent": "",
    "notice_enabled": "1",
    "stats_enabled": "1",
    "slides_enabled": "1",
    "slides_json": "[]",
    "live2d_enabled": "0",
    "music_embed": "",
    "search_engines": json.dumps([
        {"id": "baidu", "name": "百度", "url": "https://www.baidu.com/s?wd=", "icon": "/static/engines/baidu.svg"},
        {"id": "bing", "name": "Bing", "url": "https://www.bing.com/search?q=", "icon": "/static/engines/bing.svg"},
        {"id": "google", "name": "Google", "url": "https://www.google.com/search?q=", "icon": "/static/engines/google.svg"},
        {"id": "duckduckgo", "name": "DuckDuckGo", "url": "https://duckduckgo.com/?q=", "icon": "/static/engines/duckduckgo.svg"},
        {"id": "github", "name": "GitHub", "url": "https://github.com/search?q=", "icon": "/static/engines/github.svg"},
        {"id": "zhihu", "name": "知乎", "url": "https://www.zhihu.com/search?type=content&q=", "icon": "/static/engines/zhihu.svg"},
        {"id": "bilibili", "name": "B站", "url": "https://search.bilibili.com/all?keyword=", "icon": "/static/engines/bilibili.svg"},
    ], ensure_ascii=False),
    "tvbox_json": json.dumps(DEFAULT_TVBOX, ensure_ascii=False),
    "health_interval": "360",
    "health_timeout": "8",
    "health_workers": "12",
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "bark_url": "",
    "max_sessions": "5",
    "login_max_fail": "5",
    "login_lock_minutes": "15",
    "custom_head": "",
    "custom_body": "",
    "app_version": os.environ.get("APP_VERSION", "dev"),
}

DEFAULT_ENGINES = json.loads(SETTING_DEFAULTS["search_engines"])


# --------------------------------------------------------------------------
# 基础设施
# --------------------------------------------------------------------------

def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def ensure_dirs() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(ICON_DIR, exist_ok=True)


def init_db() -> None:
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.executescript(open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8").read())
    _migrate_db(conn)
    for key, value in SETTING_DEFAULTS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (key, value))
    # 镜像重新打包后，页面上的版本号跟随镜像的 APP_VERSION
    build_version = os.environ.get("APP_VERSION")
    if build_version:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES('app_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (build_version,),
        )
    conn.commit()
    conn.close()


def _migrate_db(conn: sqlite3.Connection) -> None:
    """老库平滑升级：补 owner_user_id / role 等字段，并认领历史私有数据。"""
    wanted = {
        "users": {"role": "TEXT NOT NULL DEFAULT 'user'", "nickname": "TEXT NOT NULL DEFAULT ''"},
        "categories": {"owner_user_id": "INTEGER NOT NULL DEFAULT 0"},
        "links": {"owner_user_id": "INTEGER NOT NULL DEFAULT 0"},
        "api_tokens": {"user_id": "INTEGER NOT NULL DEFAULT 0"},
        "shares": {"user_id": "INTEGER NOT NULL DEFAULT 0"},
    }
    for table, columns in wanted.items():
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if not existing:
            continue
        for column, ddl in columns.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    admin = conn.execute(
        "SELECT id FROM users WHERE role = 'admin' ORDER BY id LIMIT 1"
    ).fetchone()
    if not admin:
        first = conn.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()
        if first:
            conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (first[0],))
            admin = first
    if admin:
        # OneNav 时代的私有分类/链接属于站点所有者（管理员）
        for table in ("categories", "links"):
            conn.execute(
                f"UPDATE {table} SET owner_user_id = ? "
                "WHERE is_private <> 0 AND owner_user_id = 0", (admin[0],)
            )


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=20)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
        g.db.execute("PRAGMA busy_timeout = 15000")
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql: str, args=(), one: bool = False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql: str, args=()) -> int:
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def get_settings() -> dict:
    if "settings" not in g:
        rows = query("SELECT key, value FROM settings")
        g.settings = {r["key"]: r["value"] for r in rows}
    return g.settings


def setting(key: str, default: str = "") -> str:
    return get_settings().get(key, default)


def save_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    g.pop("settings", None)


def secret_key() -> str:
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(DATA_DIR, "secret.key")
    if os.path.exists(path):
        return open(path, encoding="utf-8").read().strip()
    key = secrets.token_urlsafe(48)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(key)
    os.chmod(path, 0o600)
    return key


def csrf_token() -> str:
    token = session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf"] = token
    return token


def check_csrf() -> None:
    token = session.get("csrf", "")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
    if not token or not supplied or not secrets.compare_digest(token, supplied):
        abort(400, "CSRF token 校验失败，请刷新页面重试")


def current_user():
    if "user" in g:
        return g.user
    g.user = None
    sid = session.get("sid")
    if sid:
        row = query(
            "SELECT u.*, s.sid, s.last_seen, s.revoked FROM sessions s "
            "JOIN users u ON u.id = s.user_id WHERE s.sid = ?",
            (sid,), one=True,
        )
        if row and not row["revoked"]:
            g.user = dict(row)
            g.user["display_name"] = (row["nickname"] or "").strip() or row["username"]
            try:
                last = datetime.strptime(row["last_seen"], "%Y-%m-%d %H:%M:%S")
                if (datetime.now() - last).total_seconds() > 300:
                    execute("UPDATE sessions SET last_seen = ? WHERE sid = ?", (now_str(), sid))
            except Exception:
                pass
    return g.user


def is_logged_in() -> bool:
    return current_user() is not None


def audit(action: str, detail: str = "") -> None:
    user = current_user()
    try:
        execute(
            "INSERT INTO audit_log(ts, actor, action, detail, ip) VALUES(?, ?, ?, ?, ?)",
            (int(time.time()), (user or {}).get("username", "anonymous"), action,
             detail[:500], request.remote_addr or ""),
        )
    except Exception:
        pass


def safe_url(url: str) -> str:
    url = (url or "").strip()
    if len(url) > 2048:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    if not url.lower().startswith(("http://", "https://")):
        return ""
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        return ""
    return url if host else ""


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").removeprefix("www.")
    except Exception:
        return ""


def letter_of(title: str, url: str) -> str:
    host = host_of(url) or title
    for ch in host:
        if ch.isalnum():
            return ch.upper()
    return "•"


def fmt_time(value) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromtimestamp(int(value)).strftime("%m-%d %H:%M")
    except Exception:
        return str(value)


def timeago(value) -> str:
    try:
        ts = int(value)
    except Exception:
        return "—"
    diff = int(time.time()) - ts
    if diff < 60:
        return "刚刚"
    if diff < 3600:
        return f"{diff // 60} 分钟前"
    if diff < 86400:
        return f"{diff // 3600} 小时前"
    if diff < 86400 * 30:
        return f"{diff // 86400} 天前"
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def create_app() -> Flask:
    ensure_dirs()
    init_db()

    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.update(
        SECRET_KEY=secret_key(),
        SESSION_COOKIE_NAME="nav_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
        JSON_AS_ASCII=False,
        TEMPLATES_AUTO_RELOAD=True,
    )

    app.teardown_appcontext(close_db)

    from auth import auth_bp
    from public import public_bp
    from admin import admin_bp
    from api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    @app.before_request
    def _bootstrap():
        current_user()
        if request.endpoint in ("static", "auth.setup", "healthz"):
            return None
        if query("SELECT COUNT(*) AS n FROM users", one=True)["n"] == 0:
            if request.path.startswith("/api/"):
                return jsonify({"code": 1, "msg": "站点尚未初始化"}), 503
            return redirect(url_for("auth.setup"))
        return None

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        return resp

    @app.context_processor
    def _inject():
        return {
            "settings": get_settings(),
            "user": current_user(),
            "csrf_token": csrf_token(),
            "current_year": datetime.now().year,
        }

    app.add_template_filter(fmt_time, "fmttime")
    app.add_template_filter(timeago, "timeago")
    app.add_template_filter(host_of, "host")
    app.add_template_filter(letter_of, "letter")

    @app.route("/healthz")
    def healthz():
        return jsonify({"ok": True, "time": now_str(), "version": setting("app_version", "dev")})

    @app.cli.command("init-db")
    def _init_db_cmd():
        init_db()
        print("database ready:", DB_PATH)

    @app.cli.command("fetch-icons")
    def _fetch_icons_cmd():
        from scripts.fetch_icons import fetch_all
        print(fetch_all())

    return app


if __name__ != "__main__":
    app = create_app()


if __name__ == "__main__":
    # 以脚本启动时导入规范模块，避免本文件同时以 __main__ / app 两份模块执行造成循环导入
    from app import app as application
    application.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8082")),
        debug=os.environ.get("FLASK_DEBUG", "").lower() in ("1", "true"),
    )
