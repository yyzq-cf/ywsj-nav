"""业务服务：元信息抓取、书签解析、图标缓存、健康检测、通知。"""
from __future__ import annotations

import html as html_lib
import ipaddress
import json
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests

from app import (BASE_DIR, DB_PATH, ICON_DIR, execute, get_db, host_of,
                 now_str, query, safe_url, setting)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 ywsj-nav/1.0")


# --------------------------------------------------------------------------
# SSRF 防护
# --------------------------------------------------------------------------

def host_is_public(host: str) -> bool:
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            return False
    return True


def assert_public_url(url: str) -> str:
    safe = safe_url(url)
    if not safe:
        raise ValueError("仅支持 http/https 链接")
    host = urlparse(safe).hostname or ""
    if not host_is_public(host):
        raise ValueError("不允许访问内网或保留地址")
    return safe


# --------------------------------------------------------------------------
# 抓取标题 / 描述 / 图标
# --------------------------------------------------------------------------

def fetch_meta(url: str) -> dict:
    target = assert_public_url(url)
    resp = requests.get(target, headers={"User-Agent": UA}, timeout=8,
                        allow_redirects=True, stream=True)
    assert_public_url(resp.url)
    ctype = resp.headers.get("Content-Type", "")
    if "html" not in ctype.lower() and "text" not in ctype.lower():
        raise ValueError("目标不是网页")
    raw = b""
    for chunk in resp.iter_content(16384):
        raw += chunk
        if len(raw) > 600_000:
            break
    resp.close()
    charset = "utf-8"
    m = re.search(r"charset=([\w-]+)", ctype, re.I)
    if m:
        charset = m.group(1)
    text = raw.decode(charset, errors="ignore")

    def grab(pattern: str) -> str:
        m2 = re.search(pattern, text, re.I | re.S)
        return html_lib.unescape(m2.group(1)).strip() if m2 else ""

    title = grab(r"<title[^>]*>(.*?)</title>") or urlparse(target).netloc
    title = re.sub(r"\s+", " ", title)[:120]
    desc = (grab(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']')
            or grab(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\'](.*?)["\']')
            or grab(r'<meta[^>]+content=["\'](.*?)["\'][^>]+name=["\']description["\']'))
    desc = re.sub(r"\s+", " ", desc)[:300]
    icon = (grab(r'<link[^>]+rel=["\'][^"\']*icon[^"\']*["\'][^>]+href=["\'](.*?)["\']')
            or grab(r'<link[^>]+href=["\'](.*?)["\'][^>]+rel=["\'][^"\']*icon[^"\']*["\']'))
    if icon:
        icon = urljoin(resp.url, icon)
        if icon.startswith("data:"):
            icon = ""
    return {"title": title, "description": desc, "icon_url": icon[:500]}


# --------------------------------------------------------------------------
# 图标本地缓存
# --------------------------------------------------------------------------

def favicon_path(link_id: int) -> str:
    return os.path.join(ICON_DIR, f"{link_id}.bin")


def favicon_meta_path(link_id: int) -> str:
    return os.path.join(ICON_DIR, f"{link_id}.json")


def get_favicon(link_id: int, retry: bool = False) -> tuple[bytes, str] | None:
    path = favicon_path(link_id)
    meta_path = favicon_meta_path(link_id)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        ctype = "image/x-icon"
        if os.path.exists(meta_path):
            try:
                ctype = json.load(open(meta_path, encoding="utf-8")).get("type", ctype)
            except Exception:
                pass
        return open(path, "rb").read(), ctype

    link = query("SELECT id, url, icon_url FROM links WHERE id = ?", (link_id,), one=True)
    if not link:
        return None
    candidates = []
    if link["icon_url"]:
        candidates.append(link["icon_url"])
    origin = f"{urlparse(link['url']).scheme}://{urlparse(link['url']).netloc}"
    candidates.append(origin + "/favicon.ico")
    import base64
    candidates.append("https://favicon.rss.ink/v1/" +
                      base64.urlsafe_b64encode(link["url"].encode()).decode())

    for candidate in candidates:
        try:
            target = assert_public_url(candidate)
            resp = requests.get(target, headers={"User-Agent": UA},
                                timeout=3, stream=True)
            if resp.status_code >= 400:
                resp.close()
                continue
            data = b""
            for chunk in resp.iter_content(8192):
                data += chunk
                if len(data) > 96 * 1024:
                    break
            resp.close()
            if not data:
                continue
            head = data[:12]
            if head.startswith(b"\x89PNG"):
                ctype = "image/png"
            elif head.startswith(b"\xff\xd8"):
                ctype = "image/jpeg"
            elif head[:4] == b"RIFF" and data[8:12] == b"WEBP":
                ctype = "image/webp"
            elif b"<svg" in data[:300].lower():
                ctype = "image/svg+xml"
            else:
                ctype = "image/x-icon"
            with open(path, "wb") as fh:
                fh.write(data)
            with open(meta_path, "w", encoding="utf-8") as fh:
                json.dump({"type": ctype, "src": candidate}, fh)
            return data, ctype
        except Exception:
            continue
    return None


def clear_favicon(link_id: int) -> None:
    for path in (favicon_path(link_id), favicon_meta_path(link_id)):
        try:
            os.remove(path)
        except OSError:
            pass


# --------------------------------------------------------------------------
# 书签导入
# --------------------------------------------------------------------------

class _BookmarkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.folders = []
        self._in_h3 = False
        self._next_folder = None
        self._h3 = ""
        self._anchor = None
        self._anchor_text = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "h3":
            self._in_h3 = True
            self._h3 = ""
        elif tag == "dl":
            if self._next_folder is not None:
                self.folders.append(self._next_folder)
                self._next_folder = None
        elif tag == "a" and attrs.get("href"):
            self._anchor = attrs["href"]
            self._anchor_text = ""
        elif tag == "dd" and self._anchor is None:
            self._anchor_text = ""

    def handle_endtag(self, tag):
        if tag == "h3" and self._in_h3:
            self._in_h3 = False
            self._next_folder = self._h3.strip()[:60] or "未分类"
        elif tag == "dl":
            if self.folders:
                self.folders.pop()
        elif tag == "a" and self._anchor:
            self.items.append({
                "title": (self._anchor_text or "").strip()[:200],
                "url": self._anchor.strip(),
                "folder": self.folders[-1] if self.folders else "未分类",
            })
            self._anchor = None

    def handle_data(self, data):
        if self._in_h3:
            self._h3 += data
        if self._anchor:
            self._anchor_text += data


def parse_import(raw: bytes, filename: str = "") -> dict:
    """支持 Chrome/Edge 书签 HTML、通用 JSON、ywsj-nav 备份 JSON。"""
    text = raw.decode("utf-8", errors="ignore")
    parsed = {"categories": [], "links": []}

    if filename.lower().endswith(".json") or text.lstrip().startswith(("{", "[")):
        data = json.loads(text)
        if isinstance(data, dict) and "links" in data:
            for cat in data.get("categories", data.get("categorys", [])):
                parsed["categories"].append({
                    "name": (cat.get("name") or "").strip(),
                    "icon": cat.get("icon") or "📁",
                })
            for item in data.get("links", []):
                parsed["links"].append({
                    "title": (item.get("title") or item.get("name") or "").strip(),
                    "url": (item.get("url") or "").strip(),
                    "description": (item.get("description") or "").strip()[:500],
                    "folder": (item.get("category") or item.get("folder") or "未分类").strip(),
                    "icon_url": (item.get("icon_url") or "").strip(),
                })
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, str):
                    item = {"url": item}
                if not isinstance(item, dict):
                    continue
                parsed["links"].append({
                    "title": (item.get("title") or item.get("name") or "").strip(),
                    "url": (item.get("url") or "").strip(),
                    "description": (item.get("description") or "").strip()[:500],
                    "folder": (item.get("category") or item.get("folder") or "未分类").strip(),
                    "icon_url": (item.get("icon_url") or "").strip(),
                })
        else:
            raise ValueError("无法识别的 JSON 结构")
    else:
        parser = _BookmarkParser()
        parser.feed(text)
        parsed["links"] = parser.items

    cleaned = []
    seen = set()
    for item in parsed["links"]:
        url = safe_url(item["url"])
        if not url or url in seen:
            continue
        seen.add(url)
        item["url"] = url
        item["title"] = item["title"] or host_of(url)
        item["folder"] = item["folder"] or "未分类"
        cleaned.append(item)
    parsed["links"] = cleaned
    if not cleaned:
        raise ValueError("没有解析到有效链接")
    return parsed


def import_links(parsed: dict, mode: str = "merge") -> dict:
    db = get_db()
    cats = {r["name"]: r["id"] for r in query("SELECT id, name FROM categories")}
    created_cats = 0
    for name in {item["folder"] for item in parsed["links"]} | {
            c["name"] for c in parsed["categories"] if c.get("name")}:
        name = (name or "未分类").strip()[:60] or "未分类"
        if name not in cats:
            cur = db.execute(
                "INSERT INTO categories(parent_id, name, icon, sort, created_at) "
                "VALUES(0, ?, '📁', 0, ?)", (name, now_str()))
            cats[name] = cur.lastrowid
            created_cats += 1
    db.commit()

    added = skipped = 0
    for item in parsed["links"]:
        folder = (item.get("folder") or "未分类").strip()[:60] or "未分类"
        cat_id = cats.get(folder) or cats.get("未分类") or next(iter(cats.values()), None)
        if not cat_id:
            continue
        existing = db.execute("SELECT id FROM links WHERE url = ?", (item["url"],)).fetchone()
        if existing:
            skipped += 1
            continue
        db.execute(
            "INSERT INTO links(category_id, title, url, description, icon_url, sort, created_at) "
            "VALUES(?, ?, ?, ?, ?, 0, ?)",
            (cat_id, (item["title"] or host_of(item["url"]))[:200], item["url"],
             (item.get("description") or "")[:500], item.get("icon_url") or "", now_str()))
        added += 1
    db.commit()
    return {"added": added, "skipped": skipped, "categories": created_cats}


# --------------------------------------------------------------------------
# 健康检测
# --------------------------------------------------------------------------

STATUS_LABEL = {
    "ok": "正常", "dead": "无法访问", "403": "禁止访问", "404": "页面不存在",
    "error": "服务异常", "other": "异常", "unknown": "未检测",
}


def check_url(url: str, timeout: int = 8) -> tuple[str, int, int]:
    started = time.time()
    try:
        target = assert_public_url(url)
    except ValueError:
        return "other", 0, 0
    try:
        resp = requests.get(target, headers={"User-Agent": UA}, timeout=timeout,
                            allow_redirects=True, stream=True)
        elapsed = int((time.time() - started) * 1000)
        code = resp.status_code
        resp.close()
        if 200 <= code < 400:
            return "ok", code, elapsed
        if code in (401, 403, 429):
            return "403", code, elapsed
        if code in (404, 410):
            return "404", code, elapsed
        if code >= 500:
            return "error", code, elapsed
        return "other", code, elapsed
    except requests.exceptions.Timeout:
        return "dead", 0, int((time.time() - started) * 1000)
    except requests.exceptions.SSLError:
        return "other", 0, int((time.time() - started) * 1000)
    except Exception:
        return "dead", 0, int((time.time() - started) * 1000)


def run_health_check(limit: int | None = None, only_public: bool = False) -> dict:
    lock_path = os.path.join(os.path.dirname(DB_PATH), "health.lock")
    lock_fh = open(lock_path, "w")
    try:
        import fcntl
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"error": "已有检测任务在运行"}
        sql = "SELECT id, url, status FROM links"
        args = []
        if only_public:
            sql += " WHERE is_private = 0"
        sql += " ORDER BY checked_at ASC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = query(sql, args)
        workers = max(1, min(32, int(setting("health_workers", "12") or 12)))
        timeout = max(3, min(30, int(setting("health_timeout", "8") or 8)))
        results = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {pool.submit(check_url, row["url"], timeout): row for row in rows}
            for fut in as_completed(future_map):
                row = future_map[fut]
                status, code, elapsed = fut.result()
                results.append((status, code, elapsed, int(time.time()), row["id"],
                                row["status"]))
        db = get_db()
        db.executemany(
            "UPDATE links SET status = ?, http_code = ?, response_time = ?, checked_at = ? "
            "WHERE id = ?",
            [(r[0], r[1], r[2], r[3], r[4]) for r in results])
        db.commit()
        counts = {}
        for r in results:
            counts[r[0]] = counts.get(r[0], 0) + 1
        newly_dead = [r for r in results if r[0] == "dead" and r[5] != "dead"]
        if newly_dead:
            notify(f"有云导航：{len(newly_dead)} 个链接刚刚检测为无法访问")
        return {"checked": len(results), "counts": counts,
                "newly_dead": len(newly_dead)}
    finally:
        try:
            import fcntl
            fcntl.flock(lock_fh, fcntl.LOCK_UN)
        except Exception:
            pass
        lock_fh.close()


def notify(message: str) -> bool:
    token = setting("telegram_bot_token")
    chat_id = setting("telegram_chat_id")
    bark = setting("bark_url")
    sent = False
    if token and chat_id:
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat_id, "text": message[:3900]},
                          timeout=6)
            sent = True
        except Exception:
            pass
    if bark:
        try:
            url = bark.rstrip("/") + "/" + requests.utils.quote(message[:400])
            requests.get(url, timeout=6)
            sent = True
        except Exception:
            pass
    return sent


# --------------------------------------------------------------------------
# 统计
# --------------------------------------------------------------------------

def click_trend(days: int = 14) -> list[dict]:
    since = int(time.time()) - days * 86400
    rows = query(
        "SELECT date(ts, 'unixepoch', 'localtime') AS day, COUNT(*) AS n "
        "FROM click_events WHERE ts >= ? GROUP BY day ORDER BY day", (since,))
    mapping = {r["day"]: r["n"] for r in rows}
    out = []
    for i in range(days - 1, -1, -1):
        day = (time.localtime(time.time() - i * 86400))
        key = time.strftime("%Y-%m-%d", day)
        out.append({"day": key[5:], "n": mapping.get(key, 0)})
    return out


def public_links(viewer_id: int = 0) -> list[dict]:
    """前台可见链接：公开项 + 当前登录用户自己的私有项。viewer_id=0 表示游客。"""
    sql = ("SELECT l.*, c.name AS category_name, c.icon AS category_icon "
           "FROM links l JOIN categories c ON c.id = l.category_id "
           "WHERE (c.is_private = 0 OR c.owner_user_id = ?) "
           "AND (l.is_private = 0 OR l.owner_user_id = ?) "
           "ORDER BY c.sort DESC, c.id ASC, l.sort DESC, l.id ASC")
    return [dict(r) for r in query(sql, (viewer_id, viewer_id))]
