# 有云导航 · ywsj-nav

[![GitHub](https://img.shields.io/github/stars/yyzq-cf/ywsj-nav?style=flat-square&logo=github)](https://github.com/yyzq-cf/ywsj-nav)
[![Docker Pulls](https://img.shields.io/docker/pulls/ywsj/ywsj-nav?style=flat-square&logo=docker)](https://hub.docker.com/r/ywsj/ywsj-nav)
[![License](https://img.shields.io/badge/license-MIT-6366f1?style=flat-square)](LICENSE)

一个干净、快速、可自托管的个人网址导航站。后端 **Flask 3 + SQLite(WAL)**，前端原生 HTML / CSS / JS，没有 Node 构建链，一条 Docker 命令即可运行。

![首页预览](docs/screenshot.png)

<details>
<summary>暗色主题预览</summary>

![暗色主题预览](docs/screenshot-dark.png)

</details>

## 功能

- **站点导航**：最多 5 级父子分类树、卡片网格/列表/紧凑三种视图、关键词搜索、标签筛选、收藏与最近访问；侧栏分类树可折叠并汇总子树站点数；悬浮按钮快速添加站点（含排序字段，数字越大越靠前）
- **多引擎搜索**：顶部搜索框内置百度、Bing、Google、DuckDuckGo、GitHub、知乎、B站 7 个引擎，选项带官方品牌图标；支持 `Ctrl K` 命令面板与 `/` 快捷聚焦
- **首页小组件**：本地时间卡（数字时钟 + 农历 + 指针式动态表盘）、天气卡（当前天气与三日预报）、秒表卡（游客可用，支持计时/计次/清零、毫秒、紧凑模式、样式与强调色）、**计算器卡**（4×5 键，连续运算、百分比、正负号、除零提示、键盘输入）与**万年历卡**（年月下拉快速跳转、农历日期、中国法定节假日与调休补班标注）；计算器与万年历的宽度（240–560px）、高度（0=自适应，180–900px 等比缩放）可在后台调节；所有组件均可后台单独开关
- **后台管理**：分类（1–5 级父子结构、父级路径与层级徽标、非法父级自动禁用）与站点增删改、拖拽排序、批量操作、单条/批量健康检测；修改管理员用户名需验证当前密码
- **书签导入导出**：支持 Chrome / Edge / Firefox 导出的 HTML 书签、通用 JSON 与 OneNav `onenav.db3`；可自动把书签文件夹转为分类，或开启**智能归类**按域名与关键词自动匹配已有分类；支持反向导出 HTML 书签
- **私有内容**：分类或站点可设为私有，由后端 SQL 强制过滤，只有管理员和所有者可见；支持带 token 的分享页
- **账号安全**：首次运行初始化向导、scrypt 密码哈希、TOTP 两步验证、登录限流、会话管理
- **开放能力**：可创建 API Token 供第三方读取公开站点，内置 102 个 TVBox 接口（全新安装默认写入 `settings.tvbox_json`，可在后台编辑或清空）与健康检测
- **现代体验**：浅色/深色主题、毛玻璃质感、全局 Toast、骨架屏、右键菜单、PWA 图标与响应式移动端；支持主题色自定义与页脚 ICP 备案号展示
- **版本可追溯**：首页内容底部显示当前镜像版本号；每次构建自动生成中文 GitHub Release 说明

## 快速开始

镜像支持 `linux/amd64` 与 `linux/arm64`，版本号按镜像打包时间命名（`vYYYYMMDD-HHMM`，UTC+8）。

### Docker Compose

```bash
git clone https://github.com/yyzq-cf/ywsj-nav.git
cd ywsj-nav
docker compose up -d
```

### Docker Run

```bash
docker run -d \
  --name ywsj-nav \
  --restart always \
  -p 8080:8080 \
  -v ./data:/data \
  -e TZ=Asia/Shanghai \
  ywsj/ywsj-nav:latest
```

启动后打开 `http://localhost:8080`，首次访问会自动跳转到 `/setup`：

1. 创建管理员账号（用户名、邮箱、密码）
2. 选择初始内容：
   - **空白站点**：只保留一个「默认分类」，从零开始添加
   - **内置常用公开网址**：写入 8 个分类、41 个知名公开站点，可自由编辑或删除
3. 创建完成后自动进入后台

> 项目**不内置默认管理员密码**，也不读取密码环境变量。管理员账号只保存在你的 `data/` 目录里。

## 数据与持久化

容器内数据统一放在 `/data`：

| 路径 | 内容 |
| --- | --- |
| `/data/nav.db3` | SQLite 数据库（分类、站点、用户、设置、访问统计） |
| `/data/favicons/` | 自动缓存的站点图标 |
| `/data/secret.key` | 首次启动生成的 Flask 会话密钥 |

请把 `/data` 挂载到宿主机并定期备份，升级镜像不会影响已有数据。

## 常用环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `TZ` | `Asia/Shanghai` | 时区，影响日志与镜像打包版本号 |
| `DATA_DIR` | `/data` | 数据目录 |
| `APP_VERSION` | 打包时间 | 由 Docker 构建注入，升级镜像后页面版本号自动更新 |

## 升级

```bash
docker compose pull
docker compose up -d
```

数据库结构在启动时自动平滑迁移。升级前建议先备份 `docker cp ywsj-nav:/data ./data-backup`。

## 版本与镜像

- Git tag / GitHub Release / Docker 镜像 tag 使用同一规则：**镜像打包时间** `vYYYYMMDD-HHMM`（UTC+8）
- 每次推送 `main` 分支，GitHub Actions 会分别构建 `amd64` 和 `arm64` 镜像，再合并为多架构 manifest 并推送：
  - `ywsj/ywsj-nav:latest`
  - `ywsj/ywsj-nav:vYYYYMMDD-HHMM`
- 发布记录见 [GitHub Releases](https://github.com/yyzq-cf/ywsj-nav/releases)

## 本地开发

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m flask --app app run --host 0.0.0.0 --port 8080
```

默认会在项目目录下创建 `data/`（已被 `.gitignore` 忽略）。可用 `DATA_DIR=/tmp/nav-dev` 指向临时目录测试全新安装。

## 目录结构

```
app.py            Flask 应用工厂、数据库与全局配置
auth.py           初始化向导、登录、TOTP、会话与限流
public.py         首页、分类、搜索、分享页、TVBox、关于
admin.py          后台页面与 API
category_tree.py  分类 1–5 级树构建、校验与扁平化
api.py            开放 API 与 Token 校验
services.py       元信息抓取、favicon、导入导出、健康检测
seed_data.py      安装向导可选的公开站点示例
schema.sql        SQLite 表结构
templates/        Jinja2 模板
static/           样式、脚本、图标与 PWA 资源
```

## 许可证

[MIT](LICENSE)
