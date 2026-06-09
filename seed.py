"""
初始化 4 个占位文档（简历中文/英文、AI记忆 Claude/Gemini），让页面一打开就有内容。
直接写文件系统，不经过 HTTP。运行一次即可：python seed.py
之后用 Agent 推送真实内容覆盖。
"""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "docs"


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def seed(doc_id, title, category, versions):
    """versions: list of (version, note, content, is_current)"""
    d = DATA / doc_id
    d.mkdir(parents=True, exist_ok=True)
    from datetime import timedelta
    base = datetime.now(timezone.utc).astimezone()
    entries, current = [], None
    for i, (ver, note, content, is_cur) in enumerate(versions):
        (d / f"{ver}.md").write_text(content, encoding="utf-8")
        ts = (base + timedelta(seconds=i)).isoformat(timespec="seconds")  # 列表靠后=更新更晚
        entries.append({"version": ver, "file": f"{ver}.md", "note": note, "updated": ts})
        if is_cur:
            current = ver
    entries.sort(key=lambda v: v["updated"], reverse=True)
    meta = {"id": doc_id, "title": title, "category": category,
            "current": current or entries[0]["version"], "versions": entries}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("seeded", doc_id)


seed("resume-cn", "个人简历 · 中文版", "个人简历", [
    ("3.0", "上一版", "# 个人简历 · 中文版 v3.0\n\n（占位）旧版本内容。", False),
    ("4.0", "当前版本占位，待 Agent 覆盖", "# 个人简历 · 中文版 v4.0\n\n> 占位内容，用 Agent 推送真实简历覆盖。\n\n## 基本信息\n- ……\n", True),
])

seed("resume-en", "Resume · English", "个人简历", [
    ("2.0", "current placeholder", "# Resume · English v2.0\n\n> Placeholder. Push real content via Agent.\n", True),
])

seed("ai-memory-claude", "AI 记忆系统 · Claude", "AI 记忆系统", [
    ("1.0", "初始", "# AI 记忆系统 · Claude\n\n> 占位。这里放 Claude 的记忆/人格配置文档。\n", True),
])

seed("ai-memory-gemini", "AI 记忆系统 · Gemini", "AI 记忆系统", [
    ("1.0", "初始", "# AI 记忆系统 · Gemini\n\n> 占位。这里放 Gemini 的记忆配置文档。\n", True),
])

print("done.")
