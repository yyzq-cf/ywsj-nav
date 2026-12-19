#!/bin/bash
# 根据自上一个 tag 以来的提交，自动生成中文 Release 说明
TAG="$1"
PREV=$(git tag --sort=-creatordate | grep -v "^${TAG}$" | head -1)
if [ -n "$PREV" ]; then
  LOG=$(git log --pretty=format:'%s' "${PREV}..HEAD")
  CHANGELOG="**Full Changelog**: https://github.com/yyzq-cf/ywsj-nav/compare/${PREV}...${TAG}"
else
  LOG=$(git log --pretty=format:'%s' -30)
  CHANGELOG="**Full Changelog**: https://github.com/yyzq-cf/ywsj-nav/tree/${TAG}"
fi

section() {
  local prefix="$1" out=""
  while IFS= read -r subject; do
    case "$subject" in
      "${prefix}"*)
        out+="- ${subject#${prefix}}"$'\n'
        ;;
    esac
  done <<< "$LOG"
  printf '%s' "$out"
}

FEAT=$(section "feat:")
FIX=$(section "fix:")
CHORE=$(section "chore:")

OUT="## ✨ 更新内容

"
[ -n "$FEAT" ] && OUT+="### ✨ 新增功能

${FEAT}

"
[ -n "$FIX" ] && OUT+="### 🐛 Bug 修复

${FIX}

"
[ -n "$CHORE" ] && OUT+="### 🔧 其他

${CHORE}

"
OUT+="## 🐳 镜像

\`\`\`bash
docker pull ywsj/ywsj-nav:${TAG}
\`\`\`

- 架构：amd64 + arm64（linux）
- 与 ywsj/ywsj-nav:latest 一致

${CHANGELOG}"

printf '%s' "$OUT"
