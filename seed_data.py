"""首次安装时可选写入的演示数据。

只包含公开、通用的知名站点，不含任何个人或私有链接；
管理员登录后可在后台自由编辑、删除或替换成自己的收藏。
"""
from __future__ import annotations

from app import get_db, now_str

DEFAULT_CATEGORY = {
    "name": "默认分类",
    "icon": "📁",
    "color": "indigo",
    "description": "在后台创建分类并添加你自己的站点",
}

PUBLIC_SITES = [
    (
        "搜索引擎", "🔍", "cyan", "日常搜索与信息检索",
        [
            ("Google", "https://www.google.com", "全球最大的通用搜索引擎"),
            ("Bing", "https://www.bing.com", "微软必应搜索"),
            ("百度", "https://www.baidu.com", "中文搜索与资讯"),
            ("DuckDuckGo", "https://duckduckgo.com", "注重隐私的搜索引擎"),
        ],
    ),
    (
        "开发技术", "💻", "indigo", "代码托管、文档与开发者社区",
        [
            ("GitHub", "https://github.com", "全球最大的代码托管与开源社区"),
            ("Stack Overflow", "https://stackoverflow.com", "程序员问答社区"),
            ("MDN Web Docs", "https://developer.mozilla.org", "Web 开发权威文档"),
            ("Docker Hub", "https://hub.docker.com", "Docker 官方镜像仓库"),
            ("npm", "https://www.npmjs.com", "JavaScript 包管理平台"),
            ("PyPI", "https://pypi.org", "Python 包索引"),
        ],
    ),
    (
        "AI 工具", "✨", "violet", "人工智能与效率助手",
        [
            ("ChatGPT", "https://chatgpt.com", "OpenAI 对话助手"),
            ("Claude", "https://claude.ai", "Anthropic 对话助手"),
            ("Gemini", "https://gemini.google.com", "Google 多模态助手"),
            ("Hugging Face", "https://huggingface.co", "开源模型与数据集社区"),
            ("Kimi", "https://kimi.moonshot.cn", "月之暗面智能助手"),
        ],
    ),
    (
        "云服务", "☁️", "blue", "服务器、域名与基础设施",
        [
            ("Cloudflare", "https://www.cloudflare.com", "CDN、DNS 与安全防护"),
            ("DigitalOcean", "https://www.digitalocean.com", "面向开发者的云主机"),
            ("Vultr", "https://www.vultr.com", "全球节点云服务器"),
            ("阿里云", "https://www.aliyun.com", "云计算与域名服务"),
            ("腾讯云", "https://cloud.tencent.com", "云计算与云原生服务"),
            ("AWS", "https://aws.amazon.com", "亚马逊云科技"),
        ],
    ),
    (
        "设计资源", "🎨", "rose", "界面设计、图片与图标素材",
        [
            ("Figma", "https://www.figma.com", "在线协作设计工具"),
            ("Canva", "https://www.canva.com", "在线平面设计平台"),
            ("Unsplash", "https://unsplash.com", "高质量免费图片素材"),
            ("Iconify", "https://iconify.design", "统一的开源图标集合"),
            ("Dribbble", "https://dribbble.com", "设计师作品社区"),
        ],
    ),
    (
        "影音娱乐", "🎬", "amber", "视频、音乐与社区",
        [
            ("YouTube", "https://www.youtube.com", "全球视频平台"),
            ("哔哩哔哩", "https://www.bilibili.com", "视频弹幕与创作者社区"),
            ("豆瓣", "https://www.douban.com", "书影音评分与兴趣社区"),
            ("网易云音乐", "https://music.163.com", "在线音乐平台"),
            ("Spotify", "https://open.spotify.com", "全球流媒体音乐服务"),
        ],
    ),
    (
        "学习阅读", "📚", "emerald", "知识库、课程与阅读",
        [
            ("Wikipedia", "https://www.wikipedia.org", "自由开放的网络百科全书"),
            ("知乎", "https://www.zhihu.com", "中文问答社区"),
            ("掘金", "https://juejin.cn", "中文开发者技术社区"),
            ("arXiv", "https://arxiv.org", "开放获取的学术预印本"),
            ("Coursera", "https://www.coursera.org", "在线课程与认证"),
        ],
    ),
    (
        "效率工具", "⚡", "teal", "笔记、翻译与图片处理",
        [
            ("Notion", "https://www.notion.so", "笔记、文档与知识库"),
            ("Excalidraw", "https://excalidraw.com", "手绘风格在线白板"),
            ("DeepL", "https://www.deepl.com/translator", "高质量在线翻译"),
            ("TinyPNG", "https://tinypng.com", "在线图片压缩"),
            ("Squoosh", "https://squoosh.app", "浏览器端图片压缩与格式转换"),
        ],
    ),
]


def create_default_category() -> int:
    """空白安装时保留一个分类，方便管理员直接添加第一个站点。"""
    db = get_db()
    cur = db.execute(
        "INSERT INTO categories(parent_id, name, icon, color, description, sort, "
        "is_private, owner_user_id, created_at, updated_at) "
        "VALUES(0, ?, ?, ?, ?, 0, 0, 0, ?, ?)",
        (
            DEFAULT_CATEGORY["name"],
            DEFAULT_CATEGORY["icon"],
            DEFAULT_CATEGORY["color"],
            DEFAULT_CATEGORY["description"],
            now_str(),
            now_str(),
        ),
    )
    db.commit()
    return int(cur.lastrowid)


def seed_public_sites() -> dict:
    """写入内置的公开站点示例，返回分类数与链接数。"""
    db = get_db()
    now = now_str()
    category_count = 0
    link_count = 0
    for index, (name, icon, color, description, sites) in enumerate(PUBLIC_SITES):
        cur = db.execute(
            "INSERT INTO categories(parent_id, name, icon, color, description, sort, "
            "is_private, owner_user_id, created_at, updated_at) "
            "VALUES(0, ?, ?, ?, ?, ?, 0, 0, ?, ?)",
            (name, icon, color, description, len(PUBLIC_SITES) - index, now, now),
        )
        category_id = int(cur.lastrowid)
        category_count += 1
        for sort, (title, url, desc) in enumerate(sites):
            db.execute(
                "INSERT OR IGNORE INTO links(category_id, title, url, description, "
                "sort, is_private, owner_user_id, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, 0, 0, ?, ?)",
                (category_id, title, url, desc, len(sites) - sort, now, now),
            )
            link_count += 1
    db.commit()
    return {"categories": category_count, "links": link_count}
