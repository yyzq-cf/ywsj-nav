"""对外 API（Token 认证）：/api/v1/*"""
from __future__ import annotations

import hashlib
import time

from flask import Blueprint, abort, jsonify, request

from app import (execute, get_db, host_of, now_str, query, safe_url, setting)
from admin import _link_payload, _sync_tags
from services import STATUS_LABEL, run_health_check

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


def _token_row():
    raw = (request.headers.get("X-API-Token")
           or (request.headers.get("Authorization") or "").removeprefix("Bearer ").strip())
    if not raw:
        return None
    return query("SELECT * FROM api_tokens WHERE token_hash = ?",
                 (hashlib.sha256(raw.encode()).hexdigest(),), one=True)


def require_token():
    row = _token_row()
    if not row:
        abort(401, description="无效的 API Token")
    execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (now_str(), row["id"]))
    return row


def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _viewer(token_row) -> int:
    return int(token_row["user_id"] or 0)


def _link_json(row: dict) -> dict:
    row = dict(row)
    row["host"] = host_of(row.get("url", ""))
    row["status_label"] = STATUS_LABEL.get(row.get("status"), row.get("status"))
    row["tags"] = [r["name"] for r in query(
        "SELECT t.name FROM tags t JOIN link_tags lt ON lt.tag_id = t.id "
        "WHERE lt.link_id = ? ORDER BY t.name", (row["id"],))]
    return row


@api_bp.errorhandler(401)
def _unauth(err):
    return jsonify({"code": 401, "msg": str(getattr(err, "description", "未授权"))}), 401


@api_bp.get("/ping")
def ping():
    return jsonify({"code": 0, "pong": True, "version": setting("app_version", "dev"),
                    "time": int(time.time())})


@api_bp.get("/links")
def list_links():
    token = require_token()
    v = _viewer(token)
    q = (request.args.get("q") or "").strip()
    category = request.args.get("category") or ""
    page = max(1, int(request.args.get("page") or 1))
    per_page = min(200, max(1, int(request.args.get("per_page") or 50)))
    where = ["(c.is_private = 0 OR c.owner_user_id = ?)",
             "(l.is_private = 0 OR l.owner_user_id = ?)"]
    args = [v, v]
    if q:
        like = f"%{q}%"
        where.append("(l.title LIKE ? OR l.url LIKE ? OR l.description LIKE ?)")
        args += [like, like, like]
    if category:
        where.append("(l.category_id = ? OR c.name = ?)")
        args += [int(category) if str(category).isdigit() else -1, category]
    clause = " AND ".join(where)
    total = query(f"SELECT COUNT(*) AS n FROM links l JOIN categories c "
                  f"ON c.id = l.category_id WHERE {clause}", args, one=True)["n"]
    rows = query(
        f"SELECT l.*, c.name AS category_name, c.icon AS category_icon FROM links l "
        f"JOIN categories c ON c.id = l.category_id WHERE {clause} "
        f"ORDER BY c.sort DESC, c.id, l.sort DESC, l.id LIMIT ? OFFSET ?",
        args + [per_page, (page - 1) * per_page])
    return jsonify({"code": 0, "total": total, "page": page,
                    "items": [_link_json(r) for r in rows]})


@api_bp.post("/links")
def create_link():
    token = require_token()
    v = _viewer(token)
    data = _body()
    try:
        payload = _link_payload(data)
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    if query("SELECT id FROM links WHERE url = ?", (payload["url"],), one=True):
        return jsonify({"code": 1, "msg": "链接已存在"}), 409
    owner = v if payload["is_private"] else 0
    lid = execute(
        "INSERT INTO links(category_id, title, url, description, icon_url, sort, "
        "is_private, owner_user_id, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (payload["category_id"], payload["title"], payload["url"],
         payload["description"], payload["icon_url"], payload["sort"],
         payload["is_private"], owner, now_str()))
    _sync_tags(lid, payload["tags"])
    return jsonify({"code": 0, "id": lid}), 201


@api_bp.put("/links/<int:lid>")
def update_link(lid: int):
    token = require_token()
    v = _viewer(token)
    existing = query("SELECT * FROM links WHERE id = ?", (lid,), one=True)
    if not existing or (existing["is_private"] and existing["owner_user_id"] != v):
        return jsonify({"code": 1, "msg": "链接不存在"}), 404
    try:
        payload = _link_payload(_body(), existing)
    except ValueError as exc:
        return jsonify({"code": 1, "msg": str(exc)}), 400
    owner = (existing["owner_user_id"] or v) if payload["is_private"] else 0
    execute("UPDATE links SET title = ?, url = ?, category_id = ?, description = ?, "
            "icon_url = ?, is_private = ?, owner_user_id = ?, sort = ?, updated_at = ? "
            "WHERE id = ?",
            (payload["title"], payload["url"], payload["category_id"],
             payload["description"], payload["icon_url"], payload["is_private"],
             owner, payload["sort"], now_str(), lid))
    _sync_tags(lid, payload["tags"])
    return jsonify({"code": 0})


@api_bp.delete("/links/<int:lid>")
def delete_link(lid: int):
    token = require_token()
    v = _viewer(token)
    row = query("SELECT l.id FROM links l JOIN categories c ON c.id = l.category_id "
                "WHERE l.id = ? AND (c.is_private = 0 OR c.owner_user_id = ?) "
                "AND (l.is_private = 0 OR l.owner_user_id = ?)",
                (lid, v, v), one=True)
    if not row:
        return jsonify({"code": 1, "msg": "链接不存在"}), 404
    execute("DELETE FROM links WHERE id = ?", (lid,))
    return jsonify({"code": 0})


@api_bp.get("/categories")
def list_categories():
    token = require_token()
    v = _viewer(token)
    rows = query(
        "SELECT c.*, (SELECT COUNT(*) FROM links l WHERE l.category_id = c.id "
        "AND (l.is_private = 0 OR l.owner_user_id = ?)) AS count FROM categories c "
        "WHERE (c.is_private = 0 OR c.owner_user_id = ?) "
        "ORDER BY c.sort DESC, c.id", (v, v))
    return jsonify({"code": 0, "items": [dict(r) for r in rows]})


@api_bp.get("/search")
def search():
    token = require_token()
    v = _viewer(token)
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"code": 0, "items": []})
    like = f"%{q}%"
    rows = query(
        "SELECT l.*, c.name AS category_name FROM links l "
        "JOIN categories c ON c.id = l.category_id "
        "WHERE (l.title LIKE ? OR l.description LIKE ? OR l.url LIKE ?) "
        "AND (c.is_private = 0 OR c.owner_user_id = ?) "
        "AND (l.is_private = 0 OR l.owner_user_id = ?) "
        "ORDER BY l.clicks DESC LIMIT 30", (like, like, like, v, v))
    return jsonify({"code": 0, "items": [_link_json(r) for r in rows]})


@api_bp.get("/stats")
def stats():
    token = require_token()
    v = _viewer(token)
    scope = ("FROM links l JOIN categories c ON c.id = l.category_id "
             "WHERE (c.is_private = 0 OR c.owner_user_id = ?) "
             "AND (l.is_private = 0 OR l.owner_user_id = ?)")
    return jsonify({
        "code": 0,
        "links": query(f"SELECT COUNT(*) AS n {scope}", (v, v), one=True)["n"],
        "categories": query("SELECT COUNT(*) AS n FROM categories "
                            "WHERE is_private = 0 OR owner_user_id = ?", (v,), one=True)["n"],
        "clicks": query(f"SELECT COALESCE(SUM(l.clicks),0) AS n {scope}", (v, v), one=True)["n"],
        "health": {r["status"]: r["n"] for r in query(
            f"SELECT l.status, COUNT(*) AS n {scope} GROUP BY l.status", (v, v))},
    })


@api_bp.get("/health")
def health():
    token = require_token()
    v = _viewer(token)
    rows = query("SELECT l.id, l.title, l.url, l.status, l.http_code, l.response_time, "
                 "l.checked_at FROM links l JOIN categories c ON c.id = l.category_id "
                 "WHERE l.status <> 'ok' AND (c.is_private = 0 OR c.owner_user_id = ?) "
                 "AND (l.is_private = 0 OR l.owner_user_id = ?) "
                 "ORDER BY l.checked_at DESC LIMIT 200", (v, v))
    return jsonify({"code": 0, "items": [dict(r) for r in rows]})


@api_bp.post("/health/run")
def health_run():
    require_token()
    result = run_health_check(limit=int(_body().get("limit") or 0) or None)
    return jsonify({"code": 0, "result": result})
