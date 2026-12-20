"""登录、初始化向导、两步验证、会话管理。"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from datetime import datetime
from urllib.parse import urlsplit

import pyotp
from flask import (Blueprint, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from app import (check_csrf, current_user, execute, now_str, query, setting,
                 csrf_token)
from seed_data import create_default_category, seed_public_sites

auth_bp = Blueprint("auth", __name__)


def _rate_key() -> str:
    username = (request.form.get("username") or "").strip().lower()
    return f"{request.remote_addr or '-'}|{username}"


def _locked_for(key: str) -> int:
    row = query("SELECT locked_until FROM login_attempts WHERE key = ?", (key,), one=True)
    if row and row["locked_until"] > time.time():
        return int(row["locked_until"] - time.time())
    return 0


def _record_failure(key: str) -> None:
    max_fail = int(setting("login_max_fail", "5") or 5)
    lock_min = int(setting("login_lock_minutes", "15") or 15)
    row = query("SELECT * FROM login_attempts WHERE key = ?", (key,), one=True)
    now = int(time.time())
    if not row:
        execute("INSERT INTO login_attempts(key, count, first_at, locked_until) "
                "VALUES(?, 1, ?, 0)", (key, now))
        return
    count = row["count"] + 1
    locked = row["locked_until"]
    if count >= max_fail:
        locked = now + lock_min * 60
        count = 0
    execute("UPDATE login_attempts SET count = ?, first_at = ?, locked_until = ? "
            "WHERE key = ?", (count, row["first_at"], locked, key))


def _clear_failures(key: str) -> None:
    execute("DELETE FROM login_attempts WHERE key = ?", (key,))


def _start_session(user_id: int) -> str:
    sid = secrets.token_urlsafe(36)
    ua = (request.headers.get("User-Agent") or "")[:300]
    execute("INSERT INTO sessions(sid, user_id, ip, ua, created_at, last_seen) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (sid, user_id, request.remote_addr or "", ua, now_str(), now_str()))
    max_sessions = max(1, int(setting("max_sessions", "5") or 5))
    rows = query("SELECT sid FROM sessions WHERE user_id = ? AND revoked = 0 "
                 "ORDER BY last_seen DESC", (user_id,))
    for row in rows[max_sessions:]:
        execute("UPDATE sessions SET revoked = 1 WHERE sid = ?", (row["sid"],))
    session.clear()
    session["sid"] = sid
    session["csrf"] = secrets.token_urlsafe(32)
    session.permanent = True
    return sid


def _backup_codes(count: int = 10) -> tuple[list[str], list[str]]:
    plain = [secrets.token_hex(4) for _ in range(count)]
    hashed = [hashlib.sha256(c.encode()).hexdigest() for c in plain]
    return plain, hashed


@auth_bp.route("/setup", methods=["GET", "POST"])
def setup():
    if query("SELECT COUNT(*) AS n FROM users", one=True)["n"] > 0:
        return redirect(url_for("auth.login"))
    error = ""
    if request.method == "POST":
        check_csrf()
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        seed_mode = "common" if request.form.get("seed_mode") == "common" else "blank"
        if not (2 <= len(username) <= 32):
            error = "用户名需要 2-32 个字符"
        elif len(password) < 8:
            error = "密码至少 8 位"
        elif password != confirm:
            error = "两次输入的密码不一致"
        elif query("SELECT id FROM users LIMIT 1", one=True):
            error = "站点已经初始化"
        else:
            uid = execute(
                "INSERT INTO users(username, email, password_hash, created_at) "
                "VALUES(?, ?, ?, ?)",
                (username, email, generate_password_hash(password), now_str()))
            execute("UPDATE users SET role = 'admin' WHERE id = ?", (uid,))
            # 老数据里的私有分类/链接归站点所有者，其他登录用户不可见
            for table in ("categories", "links"):
                execute(f"UPDATE {table} SET owner_user_id = ? "
                        "WHERE is_private <> 0 AND owner_user_id = 0", (uid,))
            if seed_mode == "common":
                seeded = seed_public_sites()
                flash(f"初始化完成，已放入 {seeded['links']} 个常用公开站点，可在后台自由编辑")
            else:
                create_default_category()
                flash("初始化完成，登录后台即可添加你的第一个站点")
            _start_session(uid)
            return redirect(url_for("admin.dashboard"))
    return render_template("setup.html", error=error, csrf_token=csrf_token())


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("public.index"))
    error = ""
    if request.method == "POST":
        check_csrf()
        key = _rate_key()
        wait = _locked_for(key)
        if wait:
            error = f"尝试次数过多，请 {max(1, wait // 60)} 分钟后再试"
        else:
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            user = query("SELECT * FROM users WHERE username = ? OR email = ?",
                         (username, username), one=True)
            if user and check_password_hash(user["password_hash"], password):
                _clear_failures(key)
                if user["totp_enabled"]:
                    session.clear()
                    session["pending_2fa"] = user["id"]
                    return redirect(url_for("auth.twofa"))
                _start_session(user["id"])
                nxt = request.form.get("next") or request.args.get("next") or ""
                if (not nxt.startswith("/") or nxt.startswith("//")
                        or "\\" in nxt or urlsplit(nxt).scheme
                        or urlsplit(nxt).netloc):
                    nxt = url_for("public.index")
                return redirect(nxt)
            _record_failure(key)
            error = "用户名或密码不正确"
    return render_template("login.html", error=error, csrf_token=csrf_token(),
                           site_title=setting("site_title", "有云导航"))


@auth_bp.route("/login/2fa", methods=["GET", "POST"])
def twofa():
    uid = session.get("pending_2fa")
    if not uid:
        return redirect(url_for("auth.login"))
    user = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
    if not user:
        return redirect(url_for("auth.login"))
    error = ""
    if request.method == "POST":
        check_csrf()
        code = (request.form.get("code") or "").strip().replace(" ", "")
        ok = False
        secret = user["totp_secret"] or ""
        if secret and pyotp.TOTP(secret).verify(code, valid_window=1):
            ok = True
        else:
            hashed = hashlib.sha256(code.lower().encode()).hexdigest()
            codes = json.loads(user["backup_codes"] or "[]")
            if hashed in codes:
                codes.remove(hashed)
                execute("UPDATE users SET backup_codes = ? WHERE id = ?",
                        (json.dumps(codes), uid))
                ok = True
        if ok:
            _start_session(uid)
            flash("验证成功")
            return redirect(url_for("public.index"))
        error = "验证码不正确"
    return render_template("twofa.html", error=error, csrf_token=csrf_token())


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    sid = session.get("sid")
    if sid:
        execute("UPDATE sessions SET revoked = 1 WHERE sid = ?", (sid,))
    session.clear()
    return redirect(url_for("public.index"))


def password_ok(user, password: str) -> bool:
    return bool(user) and check_password_hash(user["password_hash"], password)


def rotate_password(user_id: int, new_password: str) -> None:
    execute("UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(new_password), user_id))


def enable_totp(user_id: int, secret: str, codes: list[str]) -> None:
    hashed = [hashlib.sha256(c.encode()).hexdigest() for c in codes]
    execute("UPDATE users SET totp_secret = ?, totp_enabled = 1, backup_codes = ? "
            "WHERE id = ?", (secret, json.dumps(hashed), user_id))


def disable_totp(user_id: int) -> None:
    execute("UPDATE users SET totp_secret = '', totp_enabled = 0, backup_codes = '[]' "
            "WHERE id = ?", (user_id,))
