"""前台：首页、分类、标签、搜索、跳转计数、TVBox、图标缓存、分享页。"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from datetime import datetime

from flask import (Blueprint, Response, abort, jsonify, make_response, redirect,
                   render_template, request, send_file, session, url_for)
import qrcode
import qrcode.image.svg

from app import (check_csrf, current_user, execute, host_of, letter_of, now_str,
                 query, safe_url, setting)
from services import STATUS_LABEL, check_url, get_favicon, public_links
from category_tree import build_category_forest, flatten_forest

public_bp = Blueprint("public", __name__)

_color_cache: dict[str, str] = {}


def _cat_color(name: str, icon: str = "") -> str:
    palette = ["indigo", "violet", "cyan", "emerald", "amber", "rose", "blue", "teal"]
    key = name or icon or "x"
    if key not in _color_cache:
        h = int(hashlib.md5(key.encode()).hexdigest(), 16)
        _color_cache[key] = palette[h % len(palette)]
    return _color_cache[key]


def _viewer_id() -> int:
    """当前查看者 id；游客为 0。私有内容只对 owner_user_id 匹配的人可见。"""
    user = current_user()
    return int(user["id"]) if user else 0


def _visible_category_data(viewer_id: int = 0) -> tuple[list[dict], list[dict]]:
    cats = [dict(r) for r in query(
        "SELECT * FROM categories WHERE is_private = 0 OR owner_user_id = ? "
        "ORDER BY sort DESC, id ASC", (viewer_id,))]
    counts = {r["category_id"]: r["n"] for r in query(
        "SELECT l.category_id, COUNT(*) AS n FROM links l "
        "JOIN categories c ON c.id = l.category_id "
        "WHERE (c.is_private = 0 OR c.owner_user_id = ?) "
        "AND (l.is_private = 0 OR l.owner_user_id = ?) "
        "GROUP BY l.category_id", (viewer_id, viewer_id))}
    for cat in cats:
        cat["color"] = cat["color"] or _cat_color(cat["name"], cat["icon"])
        cat["count"] = counts.get(cat["id"], 0)
    forest = build_category_forest(cats)

    def accumulate(node: dict) -> int:
        total = int(node.get("count") or 0)
        for child in node.get("children") or []:
            total += accumulate(child)
        node["total_count"] = total
        return total

    for root in forest:
        accumulate(root)

    def prune(nodes: list[dict]) -> list[dict]:
        kept = []
        for node in nodes:
            node["children"] = prune(node.get("children") or [])
            if node.get("total_count", 0) > 0:
                kept.append(node)
        return kept

    forest = prune(forest)
    return flatten_forest(forest), forest


def _visible_categories(viewer_id: int = 0) -> list[dict]:
    return _visible_category_data(viewer_id)[0]


def _visible_links(viewer_id: int = 0) -> list[dict]:
    rows = public_links(viewer_id)
    for link in rows:
        link["letter"] = letter_of(link["title"], link["url"])
        link["host"] = host_of(link["url"])
        link["status_label"] = STATUS_LABEL.get(link["status"], link["status"])
        tags = query(
            "SELECT t.name FROM tags t JOIN link_tags lt ON lt.tag_id = t.id "
            "WHERE lt.link_id = ? ORDER BY t.name", (link["id"],))
        link["tag_list"] = [t["name"] for t in tags]
    return rows


def _stats(links: list[dict], cats: list[dict]) -> dict:
    total_clicks = sum(int(l.get("clicks") or 0) for l in links)
    healthy = sum(1 for l in links if l["status"] == "ok")
    return {
        "links": len(links),
        "categories": len(cats),
        "clicks": total_clicks,
        "healthy": healthy,
        "checked": sum(1 for l in links if l["status"] != "unknown"),
    }


def _share_access() -> dict | None:
    token = request.args.get("share") or ""
    if not token:
        return None
    row = query("SELECT * FROM shares WHERE token = ?", (token,), one=True)
    if not row:
        return None
    if row["expires_at"] and row["expires_at"] < time.time():
        return None
    return dict(row)


def _render_index(category_id: int | None = None, share: dict | None = None,
                  query_text: str = "", tag_name: str = ""):
    # 分享链接永远按游客视角渲染：只含公开分类/公开链接，不因登录或 token 提升权限。
    viewer = 0 if share else _viewer_id()
    cats, cat_tree = _visible_category_data(viewer)
    link_rows = _visible_links(viewer)
    if share:
        if share["scope"] == "category" and share["category_id"]:
            category_id = int(share["category_id"])
            node = next((c for c in cats if c["id"] == category_id), None)
            if not node:
                abort(404)
            subtree = set(node["subtree_ids"])
            cats = [c for c in cats if c["id"] in subtree]
            cat_tree = build_category_forest(cats)
            link_rows = [l for l in link_rows if l["category_id"] in subtree]
        elif share["scope"] != "all":
            abort(404)
    grouped: dict[int, list] = {}
    for link in link_rows:
        grouped.setdefault(link["category_id"], []).append(link)
    live_counts: dict[int, int] = {}
    for link in link_rows:
        live_counts[link["category_id"]] = live_counts.get(link["category_id"], 0) + 1
    for cat in cats:
        cat["count"] = live_counts.get(cat["id"], 0)
    engines = []
    try:
        engines = json.loads(setting("search_engines") or "[]")
    except Exception:
        engines = []
    slides = []
    try:
        slides = json.loads(setting("slides_json") or "[]")
    except Exception:
        slides = []
    active_cat = next((c for c in cats if c["id"] == category_id), None)
    if tag_name:
        active_cat = {"name": f"#{tag_name}", "id": 0}
    return render_template(
        "index.html",
        categories=cats, cat_tree=cat_tree, grouped=grouped, links=link_rows,
        stats=_stats(link_rows, cats),
        engines=engines, slides=slides if setting("slides_enabled") == "1" else [],
        active_cat=active_cat, active_cat_id=(category_id if not tag_name else None),
        active_tag=tag_name,
        share_token=(share or {}).get("token", ""), query_text=query_text,
        page_title=(active_cat["name"] + " - " if active_cat else ""),
        status_labels=STATUS_LABEL,
    )


@public_bp.route("/")
def index():
    return _render_index()


@public_bp.route("/c/<int:cid>")
def category(cid: int):
    share = _share_access()
    viewer = 0 if share else _viewer_id()
    cat = query("SELECT * FROM categories WHERE id = ?", (cid,), one=True)
    if not cat or (cat["is_private"] and cat["owner_user_id"] != viewer):
        abort(404)
    return _render_index(category_id=cid, share=share)


@public_bp.route("/search")
def search_page():
    q = (request.args.get("q") or "").strip()
    if not q:
        return redirect(url_for("public.index"))
    return _render_index(query_text=q)


@public_bp.route("/tag/<name>")
def tag_page(name: str):
    tag = query("SELECT id FROM tags WHERE name = ?", (name,), one=True)
    if not tag:
        abort(404)
    return _render_index(tag_name=name)


@public_bp.route("/s/<token>")
def shared(token: str):
    row = query("SELECT * FROM shares WHERE token = ?", (token,), one=True)
    if not row or (row["expires_at"] and row["expires_at"] < time.time()):
        abort(404)
    return _render_index(share=dict(row))


@public_bp.route("/go/<int:lid>")
def go(lid: int):
    link = query("SELECT * FROM links WHERE id = ?", (lid,), one=True)
    if not link:
        abort(404)
    share = _share_access()
    viewer = 0 if share else _viewer_id()
    cat = query("SELECT is_private, owner_user_id FROM categories WHERE id = ?",
                (link["category_id"],), one=True)
    if (link["is_private"] and link["owner_user_id"] != viewer) or (
            cat and cat["is_private"] and cat["owner_user_id"] != viewer):
        abort(404)
    target = safe_url(link["url"])
    if not target:
        abort(400)
    ip = request.remote_addr or ""
    ip_hash = hashlib.sha256((ip + setting("app_version", "")).encode()).hexdigest()[:16]
    try:
        execute("INSERT INTO click_events(link_id, ts, ip_hash, ref, ua) "
                "VALUES(?, ?, ?, ?, ?)",
                (lid, int(time.time()), ip_hash, (request.referrer or "")[:300],
                 (request.headers.get("User-Agent") or "")[:300]))
        execute("UPDATE links SET clicks = clicks + 1 WHERE id = ?", (lid,))
    except Exception:
        pass
    return redirect(target, code=302)


@public_bp.route("/api/public/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"items": [], "categories": []})
    viewer = 0 if _share_access() else _viewer_id()
    like = f"%{q}%"
    sql = ("SELECT l.id, l.title, l.url, l.description, l.icon_url, l.status, "
           "c.name AS category_name, c.icon AS category_icon "
           "FROM links l JOIN categories c ON c.id = l.category_id "
           "WHERE (l.title LIKE ? OR l.description LIKE ? OR l.url LIKE ?) "
           "AND (c.is_private = 0 OR c.owner_user_id = ?) "
           "AND (l.is_private = 0 OR l.owner_user_id = ?) "
           "ORDER BY l.clicks DESC LIMIT 20")
    items = [dict(r) for r in query(sql, (like, like, like, viewer, viewer))]
    cats = []
    for r in query("SELECT id, name, icon FROM categories "
                   "WHERE name LIKE ? AND (is_private = 0 OR owner_user_id = ?) "
                   "ORDER BY sort DESC LIMIT 6", (like, viewer)):
        cats.append(dict(r))
    return jsonify({"items": items, "categories": cats})


@public_bp.route("/api/public/favorites")
def api_favorites():
    """返回当前登录用户的收藏站点 id 列表（游客返回空）。"""
    user = current_user()
    if not user:
        return jsonify({"items": [], "loggedIn": False})
    rows = query("SELECT link_id FROM favorites WHERE user_id = ? "
                 "ORDER BY created_at DESC, link_id DESC", (user["id"],))
    return jsonify({"items": [int(r["link_id"]) for r in rows], "loggedIn": True})


@public_bp.route("/api/public/favorites/<int:link_id>", methods=["POST", "DELETE"])
def api_favorite_toggle(link_id: int):
    """收藏 / 取消收藏。收藏记录绑定账号，需登录并校验 CSRF。"""
    user = current_user()
    if not user:
        return jsonify({"code": 1, "msg": "请先登录后再收藏"}), 401
    check_csrf()
    if request.method == "POST":
        # 只允许收藏当前用户可见的站点（公开或自己私有）
        row = query("SELECT l.id, l.is_private, l.owner_user_id, c.is_private AS cat_private, "
                    "c.owner_user_id AS cat_owner FROM links l JOIN categories c "
                    "ON c.id = l.category_id WHERE l.id = ?", (link_id,), one=True)
        if not row:
            return jsonify({"code": 1, "msg": "站点不存在"}), 404
        if ((row["is_private"] and row["owner_user_id"] != user["id"]) or
                (row["cat_private"] and row["cat_owner"] != user["id"])):
            return jsonify({"code": 1, "msg": "站点不存在"}), 404
        execute("INSERT OR IGNORE INTO favorites(user_id, link_id, created_at) "
                "VALUES(?, ?, ?)", (user["id"], link_id, now_str()))
        action, msg = "fav", "已收藏，可在左侧「我的收藏」查看"
    else:
        execute("DELETE FROM favorites WHERE user_id = ? AND link_id = ?",
                (user["id"], link_id))
        action, msg = "unfav", "已取消收藏"
    rows = query("SELECT link_id FROM favorites WHERE user_id = ? "
                 "ORDER BY created_at DESC, link_id DESC", (user["id"],))
    return jsonify({"code": 0, "action": action, "msg": msg,
                    "items": [int(r["link_id"]) for r in rows]})


@public_bp.route("/api/public/check")
def api_check():
    url = request.args.get("url") or ""
    try:
        status, code, elapsed = check_url(url, timeout=6)
    except Exception as exc:
        return jsonify({"status": "other", "label": "检测失败", "code": 0,
                        "ms": 0, "msg": str(exc)}), 400
    return jsonify({"status": status, "label": STATUS_LABEL.get(status, status),
                    "code": code, "ms": elapsed})


@public_bp.route("/qr")
def qr_svg():
    text = (request.args.get("text") or "").strip()[:2048]
    if not text:
        abort(400)
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage,
                      box_size=10, border=2)
    data = img.to_string()
    return Response(data, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


@public_bp.route("/favicon/<int:lid>")
def favicon(lid: int):
    viewer = 0 if _share_access() else _viewer_id()
    row = query(
        "SELECT l.is_private, l.owner_user_id, c.is_private AS cat_private, "
        "c.owner_user_id AS cat_owner FROM links l JOIN categories c "
        "ON c.id = l.category_id WHERE l.id = ?", (lid,), one=True)
    if not row or (row["is_private"] and row["owner_user_id"] != viewer) or (
            row["cat_private"] and row["cat_owner"] != viewer):
        abort(404)
    try:
        got = get_favicon(lid)
    except Exception:
        got = None
    if got:
        data, ctype = got
        resp = make_response(data)
        resp.headers["Content-Type"] = ctype
        resp.headers["Cache-Control"] = "public, max-age=604800"
        return resp
    link = query("SELECT title, url FROM links WHERE id = ?", (lid,), one=True)
    letter = letter_of(link["title"], link["url"]) if link else "N"
    hue = int(hashlib.md5((link["url"] if link else "nav").encode()).hexdigest()[:4], 16) % 360
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
           f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
           f'<stop offset="0" stop-color="hsl({hue},72%,58%)"/>'
           f'<stop offset="1" stop-color="hsl({(hue + 40) % 360},72%,48%)"/>'
           f'</linearGradient></defs><rect width="64" height="64" rx="16" fill="url(#g)"/>'
           f'<text x="32" y="42" font-family="Inter,system-ui,sans-serif" font-size="30" '
           f'font-weight="700" fill="#fff" text-anchor="middle">{letter}</text></svg>')
    resp = make_response(svg)
    resp.headers["Content-Type"] = "image/svg+xml"
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@public_bp.route("/tvbox")
def tvbox():
    items = []
    try:
        items = json.loads(setting("tvbox_json") or "[]")
    except Exception:
        items = []
    return render_template("tvbox.html", items=items,
                           page_title="TVBox 接口 - ")


@public_bp.route("/about")
def about():
    viewer = _viewer_id()
    links = _visible_links(viewer)
    cats = [c for c in _visible_categories(viewer) if c["count"] > 0]
    return render_template("about.html", page_title="关于 - ",
                           stats=_stats(links, cats))


@public_bp.route("/robots.txt")
def robots():
    lines = ["User-agent: *", "Allow: /", "Disallow: /admin/", "Disallow: /go/"]
    return Response("\n".join(lines), mimetype="text/plain")


@public_bp.route("/sitemap.xml")
def sitemap():
    base = (setting("site_url") or request.url_root).rstrip("/")
    urls = [f"{base}/", f"{base}/tvbox", f"{base}/about"]
    for cat in query("SELECT id FROM categories WHERE is_private = 0"):
        urls.append(f"{base}/c/{cat['id']}")
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
            "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>")
    return Response(body, mimetype="application/xml")
