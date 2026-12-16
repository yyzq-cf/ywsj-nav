"""分类树工具：最多 5 级父子分类的构建、排序与校验。"""
from __future__ import annotations

MAX_CATEGORY_DEPTH = 5


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def build_category_forest(rows) -> list[dict]:
    """把扁平分类行组装成按 sort DESC, id ASC 排序的分类树。

    返回顶层节点列表；每个节点都会带上 level、path_ids、path_names、
    subtree_ids、height 与 children 字段。非法父级/循环引用会被降级为顶级，
    避免历史脏数据导致页面渲染异常。
    """
    items: list[dict] = []
    for row in rows:
        cat = dict(row)
        cat["id"] = _as_int(cat.get("id"))
        cat["parent_id"] = _as_int(cat.get("parent_id"))
        cat["sort"] = _as_int(cat.get("sort"))
        cat["children"] = []
        items.append(cat)

    by_id = {cat["id"]: cat for cat in items}
    children_map: dict[int, list[dict]] = {cat["id"]: [] for cat in items}
    roots: list[dict] = []

    for cat in items:
        parent_id = cat["parent_id"]
        valid = bool(parent_id and parent_id in by_id and parent_id != cat["id"])
        if valid:
            seen = {cat["id"]}
            cur = parent_id
            while cur and cur in by_id:
                if cur in seen:
                    valid = False
                    break
                seen.add(cur)
                cur = _as_int(by_id[cur].get("parent_id"))
        if valid:
            children_map[parent_id].append(cat)
        else:
            cat["parent_id"] = 0
            roots.append(cat)

    def sort_nodes(nodes: list[dict]) -> None:
        nodes.sort(key=lambda c: (-c["sort"], c["id"]))
        for node in nodes:
            sort_nodes(node["children"])

    def attach_children(nodes: list[dict]) -> None:
        for node in nodes:
            node["children"] = children_map.get(node["id"], [])
            attach_children(node["children"])

    attach_children(roots)
    sort_nodes(roots)

    def annotate(node: dict, level: int, path_ids: list[int], path_names: list[str]) -> None:
        node["level"] = level
        node["path_ids"] = path_ids + [node["id"]]
        node["path_names"] = path_names + [node.get("name") or ""]
        subtree_ids = [node["id"]]
        height = 1
        for child in node["children"]:
            annotate(child, level + 1, node["path_ids"], node["path_names"])
            subtree_ids.extend(child["subtree_ids"])
            height = max(height, child["height"] + 1)
        node["subtree_ids"] = subtree_ids
        node["height"] = height

    for root in roots:
        annotate(root, 1, [], [])
    return roots


def flatten_forest(forest: list[dict]) -> list[dict]:
    """深度优先展开分类树，保留 level/path/children 等字段。"""
    flat: list[dict] = []

    def walk(nodes: list[dict]) -> None:
        for node in nodes:
            flat.append(node)
            walk(node.get("children") or [])

    walk(forest)
    return flat


def validate_category_parent(rows, cid, parent_id) -> str | None:
    """校验父分类设置；返回中文错误信息，合法时返回 None。"""
    parent_id = _as_int(parent_id)
    cid = _as_int(cid)
    if parent_id == 0:
        return None

    items = [dict(row) for row in rows]
    by_id = {_as_int(cat.get("id")): cat for cat in items}
    if parent_id not in by_id:
        return "父分类不存在"
    if cid and parent_id == cid:
        return "不能将分类设为自己的父级"

    if cid:
        cur = parent_id
        seen: set[int] = set()
        while cur:
            if cur == cid:
                return "不能把分类移动到自己的子分类下"
            if cur in seen:
                return "分类层级存在循环，请先修复数据"
            seen.add(cur)
            node = by_id.get(cur)
            if not node:
                break
            cur = _as_int(node.get("parent_id"))

    parent_depth = 1
    cur = parent_id
    seen = set()
    while True:
        node = by_id.get(cur)
        if not node:
            break
        p = _as_int(node.get("parent_id"))
        if not p or p not in by_id or p in seen:
            break
        seen.add(p)
        parent_depth += 1
        cur = p

    children_map: dict[int, list[int]] = {}
    for cat in items:
        node_id = _as_int(cat.get("id"))
        p = _as_int(cat.get("parent_id"))
        if p and p in by_id and p != node_id:
            children_map.setdefault(p, []).append(node_id)

    def height(node_id: int, trail: set[int]) -> int:
        if node_id in trail:
            return 0
        trail = trail | {node_id}
        child_heights = [height(ch, trail) for ch in children_map.get(node_id, [])]
        return 1 + (max(child_heights) if child_heights else 0)

    subtree_height = height(cid, set()) if cid else 1
    if parent_depth + subtree_height > MAX_CATEGORY_DEPTH:
        return f"分类最多支持 {MAX_CATEGORY_DEPTH} 级，当前设置会超过层级上限"
    return None
