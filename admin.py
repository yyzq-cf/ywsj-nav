"""后台：页面 + 管理 API。"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import re
import secrets
import threading
import time

import pyotp
import qrcode
import qrcode.image.svg
from flask import (Blueprint, abort, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from werkzeug.security import generate_password_hash

from app import (BASE_DIR, DB_PATH, audit, check_csrf, current_user, execute,
                 get_db, is_logged_in, now_str, query, safe_url, setting,
                 save_setting, get_settings)
from auth import disable_totp, enable_totp, password_ok, rotate_password
from category_tree import build_category_forest, flatten_forest, validate_category_parent
from services import (STATUS_LABEL, check_url, clear_favicon, click_trend, fetch_meta,
                      get_favicon, import_links, parse_import, run_health_check,
                      notify)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
_health_thread = None

SETTING_KEYS = {
    "site_title", "site_subtitle", "site_logo", "site_favicon", "site_notice",
    "site_footer", "site_icp", "site_url", "accent", "default_view", "default_sort",
    "weather_enabled", "weather_city", "weather_lat", "weather_lon",
    "clock_enabled", "calculator_enabled", "calendar_enabled",
    "calc_width", "cal_width", "calc_height", "cal_height",
    "clock_analog", "clock_analog_seconds", "home_version_show",
    "stopwatch_enabled", "stopwatch_style", "stopwatch_compact",
    "stopwatch_show_ms", "stopwatch_accent",
    "notice_enabled", "stats_enabled", "slides_enabled",
    "slides_json", "live2d_enabled", "music_embed", "search_engines",
    "tvbox_json", "health_interval", "health_timeout", "health_workers",
    "telegram_bot_token", "telegram_chat_id", "bark_url", "max_sessions",
    "login_max_fail", "login_lock_minutes", "custom_head", "custom_body",
}


@admin_bp.before_request
def _guard():
    if not is_logged_in():
        if request.path.startswith("/admin/api/"):
            return jsonify({"code": 401, "msg": "请先登录"}), 401
        return redirect(url_for("auth.login", next=request.path))
    user = current_user()
    if user["role"] != "admin":
        if request.path.startswith("/admin/api/"):
            return jsonify({"code": 403, "msg": "需要管理员权限"}), 403
        abort(403)
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        check_csrf()


def _json() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _tags_for(link_id: int) -> list[str]:
    return [r["name"] for r in query(
        "SELECT t.name FROM tags t JOIN link_tags lt ON lt.tag_id = t.id "
        "WHERE lt.link_id = ? ORDER BY t.name", (link_id,))]


def _sync_tags(link_id: int, raw) -> None:
    if isinstance(raw, (list, tuple)):
        names = [str(n).strip()[:30] for n in raw if str(n).strip()]
    else:
        names = [n.strip()[:30] for n in re.split(r"[,，\s]+", str(raw or "")) if n.strip()]
    db = get_db()
    db.execute("DELETE FROM link_tags WHERE link_id = ?", (link_id,))
    for name in dict.fromkeys(names):
        row = db.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
        tag_id = row["id"] if row else db.execute(
            "INSERT INTO tags(name, created_at) VALUES(?, ?)", (name, now_str())).lastrowid
        db.execute("INSERT OR IGNORE INTO link_tags(link_id, tag_id) VALUES(?, ?)",
                   (link_id, tag_id))
    db.commit()


def _link_payload(data: dict, existing=None) -> dict:
    url = safe_url(data.get("url") or (existing["url"] if existing else ""))
    title = (data.get("title") or (existing["title"] if existing else "") or "").strip()
    if not url:
        raise ValueError("请填写合法的 http/https 链接")
    if not title:
        title = re.sub(r"^https?://", "", url)[:80]
    category_id = int(data.get("category_id") or (existing["category_id"] if existing else 0))
    if not query("SELECT id FROM categories WHERE id = ?", (category_id,), one=True):
        raise ValueError("请选择分类")
    return {
        "title": title[:200],
        "url": url[:2048],
        "category_id": category_id,
        "description": (data.get("description") if data.get("description") is not None
                        else (existing["description"] if existing else ""))[:500],
        "icon_url": (data.get("icon_url") if data.get("icon_url") is not None
                     else (existing["icon_url"] if existing else ""))[:500],
        "is_private": 1 if data.get("is_private") in (1, "1", True, "true", "on") else 0,
        "sort": int(data.get("sort") or 0),
        "tags": data.get("tags") if data.get("tags") is not None else (
            ",".join(_tags_for(existing["id"])) if existing else ""),
    }


# --------------------------------------------------------------------------
# 页面
# --------------------------------------------------------------------------

@admin_bp.route("/")
def dashboard():
    stats = {
        "links": query("SELECT COUNT(*) AS n FROM links", one=True)["n"],
        "categories": query("SELECT COUNT(*) AS n FROM categories", one=True)["n"],
        "clicks": query("SELECT COALESCE(SUM(clicks), 0) AS n FROM links", one=True)["n"],
        "today": query("SELECT COUNT(*) AS n FROM click_events WHERE ts >= ?",
                       (int(time.time()) - 86400,), one=True)["n"],
        "health": {r["status"]: r["n"] for r in query(
            "SELECT status, COUNT(*) AS n FROM links GROUP BY status")},
    }
    stats["dead"] = stats["health"].get("dead", 0) + stats["health"].get("error", 0)
    stats["healthy"] = stats["health"].get("ok", 0)
    trend = click_trend(14)
    trend_max = max([t["n"] for t in trend] + [1])
    top_links = [dict(r) for r in query(
        "SELECT l.id, l.title, l.url, l.clicks, c.name AS category_name "
        "FROM links l JOIN categories c ON c.id = l.category_id "
        "ORDER BY l.clicks DESC LIMIT 8")]
    recent = [dict(r) for r in query(
        "SELECT e.ts, l.title, l.url FROM click_events e JOIN links l ON l.id = e.link_id "
        "ORDER BY e.ts DESC LIMIT 8")]
    cat_dist = [dict(r) for r in query(
        "SELECT c.name, c.icon, COUNT(l.id) AS n FROM categories c "
        "LEFT JOIN links l ON l.category_id = c.id GROUP BY c.id "
        "ORDER BY n DESC LIMIT 6")]
    cat_total = sum(c["n"] for c in cat_dist) or 1
    audits = [dict(r) for r in query(
        "SELECT * FROM audit_log ORDER BY ts DESC LIMIT 8")]
    health_total = sum(stats["health"].values()) or 1
    return render_template("admin/dashboard.html", page="dashboard", stats=stats,
                           trend=trend, trend_max=trend_max, top_links=top_links,
                           recent=recent, cat_dist=cat_dist, cat_total=cat_total,
                           audits=audits, health_total=health_total,
                           status_labels=STATUS_LABEL)


def _category_admin_list() -> list[dict]:
    rows = [dict(r) for r in query(
        "SELECT c.*, COUNT(l.id) AS n FROM categories c "
        "LEFT JOIN links l ON l.category_id = c.id GROUP BY c.id "
        "ORDER BY c.sort DESC, c.id")]
    cats = flatten_forest(build_category_forest(rows))
    by_id = {c["id"]: c for c in cats}
    for cat in cats:
        cat["total_n"] = sum(by_id[i]["n"] for i in cat["subtree_ids"] if i in by_id)
    return cats


def _category_parent_error(cid, parent_id) -> str | None:
    rows = query("SELECT id, parent_id, name FROM categories")
    return validate_category_parent(rows, cid, parent_id)


@admin_bp.route("/links")
def links_page():
    cats = _category_admin_list()
    return render_template("admin/links.html", page="links", cats=cats,
                           status_labels=STATUS_LABEL)


@admin_bp.route("/categories")
def categories_page():
    return render_template("admin/categories.html", page="categories",
                           cats=_category_admin_list())


@admin_bp.route("/health")
def health_page():
    counts = {r["status"]: r["n"] for r in query(
        "SELECT status, COUNT(*) AS n FROM links GROUP BY status")}
    total = sum(counts.values()) or 1
    problems = [dict(r) for r in query(
        "SELECT l.*, c.name AS category_name FROM links l "
        "JOIN categories c ON c.id = l.category_id "
        "WHERE l.status NOT IN ('ok', 'unknown') "
        "ORDER BY CASE l.status WHEN 'dead' THEN 0 WHEN 'error' THEN 1 ELSE 2 END, "
        "l.checked_at DESC LIMIT 300")]
    return render_template("admin/health.html", page="health", counts=counts,
                           total=total, problems=problems,
                           status_labels=STATUS_LABEL)


@admin_bp.route("/import")
def import_page():
    return render_template("admin/import.html", page="import")


@admin_bp.route("/settings")
def settings_page():
    raw_engines = setting("search_engines") or "[]"
    try:
        engines = json.loads(raw_engines)
    except Exception:
        engines = []
    return render_template("admin/settings.html", page="settings", engines=engines)


@admin_bp.route("/security")
def security_page():
    user = current_user()
    sessions = [dict(r) for r in query(
        "SELECT * FROM sessions WHERE user_id = ? AND revoked = 0 "
        "ORDER BY last_seen DESC", (user["id"],))]
    return render_template("admin/security.html", page="security", user=user,
                           sessions=sessions, current_sid=session.get("sid"))


@admin_bp.route("/api-page")
def api_page():
    tokens = [dict(r) for r in query("SELECT * FROM api_tokens ORDER BY id DESC")]
    return render_template("admin/api.html", page="api", tokens=tokens)


@admin_bp.route("/backup")
def backup_page():
    counts = {
        "categories": query("SELECT COUNT(*) AS n FROM categories", one=True)["n"],
        "links": query("SELECT COUNT(*) AS n FROM links", one=True)["n"],
        "clicks": query("SELECT COUNT(*) AS n FROM click_events", one=True)["n"],
    }
    return render_template("admin/backup.html", page="backup", counts=counts)


# --------------------------------------------------------------------------
# 链接 API
# --------------------------------------------------------------------------

@admin_bp.route("/api/links")
def api_links():
    q = (request.args.get("q") or "").strip()
    category = request.args.get("category") or ""
    status = request.args.get("status") or ""
    page = max(1, int(request.args.get("page") or 1))
    per_page = min(100, max(10, int(request.args.get("per_page") or 25)))
    where, args = ["1=1"], []
    if q:
        like = f"%{q}%"
        where.append("(l.title LIKE ? OR l.url LIKE ? OR l.description LIKE ? "
                     "OR EXISTS (SELECT 1 FROM link_tags lt JOIN tags t ON t.id = lt.tag_id "
                     "WHERE lt.link_id = l.id AND t.name LIKE ?))")
        args += [like, like, like, like]
    if category:
        where.append("l.category_id = ?")
        args.append(int(category))
    if status:
        where.append("l.status = ?")
        args.append(status)
    clause = " AND ".join(where)
    total = query(f"SELECT COUNT(*) AS n FROM links l WHERE {clause}", args, one=True)["n"]
    rows = query(
        f"SELECT l.*, c.name AS category_name FROM links l "
        f"JOIN categories c ON c.id = l.category_id WHERE {clause} "
        f"ORDER BY c.sort DESC, c.id, l.sort DESC, l.id LIMIT ? OFFSET ?",
        args + [per_page, (page - 1) * per_page])
    items = []
    for r in rows:
        item = dict(r)
        item["tags"] = _tags_for(item["id"])
        items.append(item)
    return jsonify({"items": items, "total": total, "page": page,
                    "pages": max(1, (total + per_page - 1) // per_page)})


@admin_bp.route("/api/links", methods=["POST"])
def api_link_create():
    try:
        payload = _link_payload(_json())
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    if query("SELECT id FROM links WHERE url = ?", (payload["url"],), one=True):
        return jsonify({"code": 1, "msg": "这个链接已经存在"}), 409
    try:
        owner = int(current_user()["id"]) if payload["is_private"] else 0
        lid = execute(
            "INSERT INTO links(category_id, title, url, description, icon_url, sort, "
            "is_private, owner_user_id, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (payload["category_id"], payload["title"], payload["url"],
             payload["description"], payload["icon_url"], payload["sort"],
             payload["is_private"], owner, now_str()))
    except Exception as exc:
        return jsonify({"code": 1, "msg": f"保存失败：{exc}"}), 400
    _sync_tags(lid, payload["tags"])
    audit("link.create", f"{payload['title']} {payload['url']}")
    return jsonify({"code": 0, "id": lid})


@admin_bp.route("/api/links/<int:lid>", methods=["PUT"])
def api_link_update(lid: int):
    existing = query("SELECT * FROM links WHERE id = ?", (lid,), one=True)
    if not existing:
        abort(404)
    try:
        payload = _link_payload(_json(), existing)
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    dup = query("SELECT id FROM links WHERE url = ? AND id <> ?",
                (payload["url"], lid), one=True)
    if dup:
        return jsonify({"code": 1, "msg": "这个链接已经存在"}), 409
    owner = (existing["owner_user_id"] or int(current_user()["id"])) \
        if payload["is_private"] else 0
    execute(
        "UPDATE links SET title = ?, url = ?, category_id = ?, description = ?, "
        "icon_url = ?, is_private = ?, owner_user_id = ?, sort = ?, updated_at = ? "
        "WHERE id = ?",
        (payload["title"], payload["url"], payload["category_id"],
         payload["description"], payload["icon_url"], payload["is_private"],
         owner, payload["sort"], now_str(), lid))
    _sync_tags(lid, payload["tags"])
    if payload["url"] != existing["url"] or payload["icon_url"] != existing["icon_url"]:
        clear_favicon(lid)
    audit("link.update", f"{payload['title']} {payload['url']}")
    return jsonify({"code": 0})


@admin_bp.route("/api/links/<int:lid>", methods=["DELETE"])
def api_link_delete(lid: int):
    link = query("SELECT title, url FROM links WHERE id = ?", (lid,), one=True)
    if not link:
        abort(404)
    execute("DELETE FROM links WHERE id = ?", (lid,))
    clear_favicon(lid)
    audit("link.delete", f"{link['title']} {link['url']}")
    return jsonify({"code": 0})


@admin_bp.route("/api/links/reorder", methods=["POST"])
def api_links_reorder():
    ids = _json().get("ids") or []
    if not isinstance(ids, list):
        return jsonify({"code": 1, "msg": "参数错误"}), 400
    db = get_db()
    total = len(ids)
    for index, lid in enumerate(ids):
        db.execute("UPDATE links SET sort = ? WHERE id = ?", (total - index, int(lid)))
    db.commit()
    audit("link.reorder", f"{total} 条")
    return jsonify({"code": 0})


@admin_bp.route("/api/meta", methods=["POST"])
def api_meta():
    url = (_json().get("url") or "").strip()
    if not url:
        return jsonify({"code": 1, "msg": "请先填写链接地址"}), 400
    try:
        meta = fetch_meta(url)
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    return jsonify({"code": 0, "meta": meta})


@admin_bp.route("/api/links/<int:lid>/fetch-meta", methods=["POST"])
def api_link_meta(lid: int):
    link = query("SELECT * FROM links WHERE id = ?", (lid,), one=True)
    if not link:
        abort(404)
    try:
        meta = fetch_meta(link["url"])
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    execute("UPDATE links SET title = ?, description = ?, icon_url = ?, updated_at = ? "
            "WHERE id = ?",
            (meta["title"] or link["title"], meta["description"] or link["description"],
             meta["icon_url"] or link["icon_url"], now_str(), lid))
    clear_favicon(lid)
    return jsonify({"code": 0, "meta": meta})


@admin_bp.route("/api/links/<int:lid>/refresh-icon", methods=["POST"])
def api_link_icon(lid: int):
    clear_favicon(lid)
    got = get_favicon(lid, retry=True)
    if not got:
        return jsonify({"code": 1, "msg": "没有取到图标"}), 404
    return jsonify({"code": 0})


# --------------------------------------------------------------------------
# 分类 API
# --------------------------------------------------------------------------

@admin_bp.route("/api/categories")
def api_categories():
    return jsonify({"items": _category_admin_list()})


def _cat_payload(data: dict, existing=None) -> dict:
    name = (data.get("name") if data.get("name") is not None
            else (existing["name"] if existing else "")).strip()
    if not name:
        raise ValueError("分类名称不能为空")
    return {
        "name": name[:60],
        "icon": (data.get("icon") or (existing["icon"] if existing else "📁") or "📁")[:8],
        "color": (data.get("color") or (existing["color"] if existing else ""))[:20],
        "description": (data.get("description") if data.get("description") is not None
                        else (existing["description"] if existing else ""))[:300],
        "parent_id": int(data.get("parent_id") or 0),
        "sort": int(data.get("sort") or 0),
        # 父级校验在 create/update 路由里统一做
        "is_private": 1 if data.get("is_private") in (1, "1", True, "true", "on") else 0,
        "is_collapsed": 1 if data.get("is_collapsed") in (1, "1", True, "true", "on") else 0,
    }


@admin_bp.route("/api/categories", methods=["POST"])
def api_category_create():
    try:
        payload = _cat_payload(_json())
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    err = _category_parent_error(0, payload["parent_id"])
    if err:
        return jsonify({"code": 1, "msg": err}), 400
    owner = int(current_user()["id"]) if payload["is_private"] else 0
    cid = execute(
        "INSERT INTO categories(parent_id, name, icon, color, description, sort, "
        "is_private, owner_user_id, is_collapsed, created_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (payload["parent_id"], payload["name"], payload["icon"], payload["color"],
         payload["description"], payload["sort"], payload["is_private"], owner,
         payload["is_collapsed"], now_str()))
    audit("category.create", payload["name"])
    return jsonify({"code": 0, "id": cid})


@admin_bp.route("/api/categories/<int:cid>", methods=["PUT"])
def api_category_update(cid: int):
    existing = query("SELECT * FROM categories WHERE id = ?", (cid,), one=True)
    if not existing:
        abort(404)
    try:
        payload = _cat_payload(_json(), existing)
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    err = _category_parent_error(cid, payload["parent_id"])
    if err:
        return jsonify({"code": 1, "msg": err}), 400
    owner = (existing["owner_user_id"] or int(current_user()["id"])) \
        if payload["is_private"] else 0
    execute(
        "UPDATE categories SET parent_id = ?, name = ?, icon = ?, color = ?, "
        "description = ?, sort = ?, is_private = ?, owner_user_id = ?, "
        "is_collapsed = ?, updated_at = ? WHERE id = ?",
        (payload["parent_id"], payload["name"], payload["icon"], payload["color"],
         payload["description"], payload["sort"], payload["is_private"], owner,
         payload["is_collapsed"], now_str(), cid))
    audit("category.update", payload["name"])
    return jsonify({"code": 0})


@admin_bp.route("/api/categories/<int:cid>", methods=["DELETE"])
def api_category_delete(cid: int):
    cat = query("SELECT * FROM categories WHERE id = ?", (cid,), one=True)
    if not cat:
        abort(404)
    child_n = query("SELECT COUNT(*) AS n FROM categories WHERE parent_id = ?",
                    (cid,), one=True)["n"]
    if child_n:
        return jsonify({"code": 1,
                        "msg": f"该分类下还有 {child_n} 个子分类，请先移动或删除子分类"}), 409
    n = query("SELECT COUNT(*) AS n FROM links WHERE category_id = ?", (cid,), one=True)["n"]
    if n:
        return jsonify({"code": 1, "msg": f"分类下还有 {n} 个链接，请先移动或删除"}), 409
    execute("DELETE FROM categories WHERE id = ?", (cid,))
    audit("category.delete", cat["name"])
    return jsonify({"code": 0})


@admin_bp.route("/api/categories/reorder", methods=["POST"])
def api_categories_reorder():
    ids = _json().get("ids") or []
    if not isinstance(ids, list):
        return jsonify({"code": 1, "msg": "参数错误"}), 400
    db = get_db()
    total = len(ids)
    for index, cid in enumerate(ids):
        db.execute("UPDATE categories SET sort = ? WHERE id = ?", (total - index, int(cid)))
    db.commit()
    audit("category.reorder", f"{total} 个")
    return jsonify({"code": 0})


# --------------------------------------------------------------------------
# 设置 / 安全 / 令牌 / 备份 / 健康
# --------------------------------------------------------------------------

@admin_bp.route("/api/settings", methods=["POST"])
def api_settings_save():
    data = _json()
    changed = []
    for key, value in data.items():
        if key not in SETTING_KEYS:
            continue
        value = str(value if value is not None else "")
        if len(value) > 200_000:
            return jsonify({"code": 1, "msg": f"{key} 内容过长"}), 400
        if key in ("slides_json", "tvbox_json", "search_engines"):
            try:
                json.loads(value or "[]")
            except Exception:
                return jsonify({"code": 1, "msg": f"{key} 不是合法 JSON"}), 400
        if key in ("calc_width", "cal_width", "calc_height", "cal_height"):
            try:
                num = int(float(value or 0))
            except Exception:
                num = 0
            if key.endswith("_height"):
                value = str(max(180, min(900, num))) if num > 0 else "0"
            else:
                value = str(max(240, min(560, num)))
        save_setting(key, value)
        changed.append(key)
    audit("settings.save", ",".join(changed)[:300])
    return jsonify({"code": 0, "changed": len(changed)})


@admin_bp.route("/api/password", methods=["POST"])
def api_password():
    data = _json()
    user = current_user()
    if not password_ok(user, data.get("current") or ""):
        return jsonify({"code": 1, "msg": "当前密码不正确"}), 400
    new = data.get("new") or ""
    if len(new) < 8:
        return jsonify({"code": 1, "msg": "新密码至少 8 位"}), 400
    if new != (data.get("confirm") or ""):
        return jsonify({"code": 1, "msg": "两次输入不一致"}), 400
    rotate_password(user["id"], new)
    execute("UPDATE sessions SET revoked = 1 WHERE user_id = ? AND sid <> ?",
            (user["id"], session.get("sid")))
    audit("security.password", "")
    return jsonify({"code": 0})


@admin_bp.route("/api/username", methods=["POST"])
def api_username():
    data = _json()
    user = current_user()
    username = (data.get("username") or "").strip()
    if not 2 <= len(username) <= 32:
        return jsonify({"code": 1, "msg": "用户名需要 2-32 个字符"}), 400
    if re.search(r"\s", username):
        return jsonify({"code": 1, "msg": "用户名不能包含空格"}), 400
    if username == user["username"]:
        return jsonify({"code": 1, "msg": "新用户名与当前用户名相同"}), 400
    if not password_ok(user, data.get("password") or ""):
        return jsonify({"code": 1, "msg": "当前密码不正确"}), 400
    if query("SELECT id FROM users WHERE lower(username) = lower(?) AND id <> ?",
             (username, user["id"]), one=True):
        return jsonify({"code": 1, "msg": "用户名已被使用"}), 409
    execute("UPDATE users SET username = ? WHERE id = ?", (username, user["id"]))
    audit("security.username", f"{user['username']} -> {username}")
    return jsonify({"code": 0, "username": username})


@admin_bp.route("/api/nickname", methods=["POST"])
def api_nickname():
    data = _json()
    user = current_user()
    nickname = (data.get("nickname") or "").strip()
    if len(nickname) > 24:
        return jsonify({"code": 1, "msg": "昵称最多 24 个字符"}), 400
    if re.search(r"[\r\n\t]", nickname):
        return jsonify({"code": 1, "msg": "昵称不能包含换行或制表符"}), 400
    execute("UPDATE users SET nickname = ? WHERE id = ?", (nickname, user["id"]))
    audit("security.nickname", f"{user['username']} -> {nickname or '(空)'}")
    return jsonify({"code": 0, "nickname": nickname})


@admin_bp.route("/api/totp/init", methods=["POST"])
def api_totp_init():
    user = current_user()
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=f"{user['username']}@ywsj-nav", issuer_name=setting("site_title", "有云导航"))
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    qr = "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()
    codes = [secrets.token_hex(4) for _ in range(10)]
    return jsonify({"code": 0, "secret": secret, "uri": uri, "qr": qr, "codes": codes})


@admin_bp.route("/api/totp/enable", methods=["POST"])
def api_totp_enable():
    data = _json()
    secret = data.get("secret") or ""
    code = (data.get("code") or "").replace(" ", "")
    codes = data.get("codes") or []
    if not secret or not pyotp.TOTP(secret).verify(code, valid_window=1):
        return jsonify({"code": 1, "msg": "验证码不正确"}), 400
    enable_totp(current_user()["id"], secret, codes)
    audit("security.totp_enable", "")
    return jsonify({"code": 0})


@admin_bp.route("/api/totp/disable", methods=["POST"])
def api_totp_disable():
    if not password_ok(current_user(), _json().get("password") or ""):
        return jsonify({"code": 1, "msg": "密码不正确"}), 400
    disable_totp(current_user()["id"])
    audit("security.totp_disable", "")
    return jsonify({"code": 0})


@admin_bp.route("/api/sessions")
def api_sessions():
    rows = query("SELECT * FROM sessions WHERE user_id = ? AND revoked = 0 "
                 "ORDER BY last_seen DESC", (current_user()["id"],))
    return jsonify({"items": [dict(r) for r in rows], "current": session.get("sid")})


@admin_bp.route("/api/sessions/<sid>", methods=["DELETE"])
def api_session_kill(sid: str):
    execute("UPDATE sessions SET revoked = 1 WHERE sid = ? AND user_id = ?",
            (sid, current_user()["id"]))
    if sid == session.get("sid"):
        session.clear()
    audit("security.kick_session", sid[:8])
    return jsonify({"code": 0})


@admin_bp.route("/api/tokens")
def api_tokens_list():
    rows = query("SELECT * FROM api_tokens ORDER BY id DESC")
    return jsonify({"items": [dict(r) for r in rows]})


@admin_bp.route("/api/tokens", methods=["POST"])
def api_tokens_create():
    name = (_json().get("name") or "默认令牌").strip()[:60]
    token = "nav_" + secrets.token_urlsafe(30)
    execute("INSERT INTO api_tokens(name, user_id, token_hash, prefix, created_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (name, int(current_user()["id"]),
             hashlib.sha256(token.encode()).hexdigest(), token[:12], now_str()))
    audit("api.token_create", name)
    return jsonify({"code": 0, "token": token, "name": name})


@admin_bp.route("/api/tokens/<int:tid>", methods=["DELETE"])
def api_tokens_delete(tid: int):
    execute("DELETE FROM api_tokens WHERE id = ?", (tid,))
    audit("api.token_delete", str(tid))
    return jsonify({"code": 0})


@admin_bp.route("/api/share", methods=["POST"])
def api_share():
    data = _json()
    cid = int(data.get("category_id") or 0)
    if cid and not query("SELECT id FROM categories WHERE id = ?", (cid,), one=True):
        return jsonify({"code": 1, "msg": "分类不存在"}), 400
    days = int(data.get("days") or 0)
    token = secrets.token_urlsafe(9)
    execute("INSERT INTO shares(token, user_id, scope, category_id, expires_at, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (token, int(current_user()["id"]), "category" if cid else "all", cid,
             int(time.time()) + days * 86400 if days > 0 else 0, now_str()))
    url = url_for("public.shared", token=token, _external=True)
    audit("share.create", url)
    return jsonify({"code": 0, "token": token, "url": url})


@admin_bp.route("/api/health/run", methods=["POST"])
def api_health_run():
    global _health_thread
    if _health_thread and _health_thread.is_alive():
        return jsonify({"code": 0, "msg": "already"})
    limit = _json().get("limit")
    _health_thread = threading.Thread(
        target=run_health_check, kwargs={"limit": int(limit) if limit else None},
        daemon=True)
    _health_thread.start()
    return jsonify({"code": 0, "started": True})


@admin_bp.route("/api/health/status")
def api_health_status():
    counts = {r["status"]: r["n"] for r in query(
        "SELECT status, COUNT(*) AS n FROM links GROUP BY status")}
    last = query("SELECT MAX(checked_at) AS ts FROM links", one=True)["ts"]
    return jsonify({"counts": counts, "last": last})


@admin_bp.route("/api/health/check/<int:lid>", methods=["POST"])
def api_health_check_one(lid: int):
    link = query("SELECT id, url FROM links WHERE id = ?", (lid,), one=True)
    if not link:
        abort(404)
    timeout = max(3, min(30, int(setting("health_timeout", "8") or 8)))
    status, code, elapsed = check_url(link["url"], timeout)
    execute("UPDATE links SET status = ?, http_code = ?, response_time = ?, "
            "checked_at = ? WHERE id = ?", (status, code, elapsed, int(time.time()), lid))
    return jsonify({"code": 0, "status": status, "label": STATUS_LABEL.get(status, status),
                    "http_code": code, "response_time": elapsed})


@admin_bp.route("/api/health/notify-test", methods=["POST"])
def api_health_notify():
    ok = notify(f"{setting('site_title', '有云导航')}：通知测试成功 ✅")
    return jsonify({"code": 0 if ok else 1,
                    "msg": "已发送" if ok else "未配置渠道或发送失败"})


@admin_bp.route("/api/import", methods=["POST"])
def api_import():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"code": 1, "msg": "请选择文件"}), 400
    raw = file.read()
    if len(raw) > 16 * 1024 * 1024:
        return jsonify({"code": 1, "msg": "文件超过 16MB"}), 400
    try:
        parsed = parse_import(raw, file.filename)
        auto_classify = (request.form.get("auto_classify") or "") in ("1", "on", "true")
        result = import_links(parsed, request.form.get("mode") or "merge",
                              auto_classify=auto_classify)
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    except Exception as exc:
        return jsonify({"code": 1, "msg": f"导入失败：{exc}"}), 400
    audit("import", f"{file.filename} +{result['added']} / skip {result['skipped']}")
    return jsonify({"code": 0, "result": result})


def _export_payload() -> dict:
    cats = query("SELECT id, name, icon, color, description, sort, is_private, "
                 "parent_id FROM categories ORDER BY sort DESC, id")
    cat_name = {c["id"]: c["name"] for c in cats}
    links = query("SELECT * FROM links ORDER BY category_id, sort DESC, id")
    return {
        "app": "ywsj-nav",
        "version": 1,
        "exported_at": now_str(),
        "settings": {k: v for k, v in get_settings().items() if k in SETTING_KEYS},
        "categories": [dict(c) for c in cats],
        "links": [{
            "title": l["title"], "url": l["url"], "description": l["description"],
            "icon_url": l["icon_url"], "category": cat_name.get(l["category_id"], ""),
            "is_private": l["is_private"], "clicks": l["clicks"], "sort": l["sort"],
            "tags": ",".join(_tags_for(l["id"])),
        } for l in links],
    }


@admin_bp.route("/api/export")
def api_export():
    payload = _export_payload()
    fmt = (request.args.get("format") or "json").lower()
    stamp = time.strftime("%Y%m%d-%H%M")
    if fmt == "html":
        rows = []
        for c in payload["categories"]:
            if c["is_private"]:
                continue
            rows.append(f'    <DT><H3>{html.escape(c["name"])}</H3>')
            rows.append("    <DL><p>")
            for l in payload["links"]:
                if l["category"] == c["name"] and not l["is_private"]:
                    title = html.escape(l["title"] or l["url"])
                    url = html.escape(l["url"], quote=True)
                    rows.append(f'        <DT><A HREF="{url}">{title}</A>')
            rows.append("    </DL><p>")
        body = ('<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<META HTTP-EQUIV="Content-Type" '
                'CONTENT="text/html; charset=UTF-8">\n<TITLE>Bookmarks</TITLE>\n'
                '<H1>Bookmarks</H1>\n<DL><p>\n' + "\n".join(rows) + "\n</DL><p>\n")
        return send_file(io.BytesIO(body.encode()), mimetype="text/html",
                         as_attachment=True, download_name=f"nav-bookmarks-{stamp}.html")
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    return send_file(io.BytesIO(data), mimetype="application/json",
                     as_attachment=True, download_name=f"ywsj-nav-{stamp}.json")


@admin_bp.route("/api/backup-db")
def api_backup_db():
    db = get_db()
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.commit()
    return send_file(DB_PATH, as_attachment=True,
                     download_name=f"nav-{time.strftime('%Y%m%d-%H%M')}.db3")
