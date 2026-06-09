"""
向 DocFlow 推送 / 更新文档的客户端示例。
你的 Agent 可以直接 import push() 这个函数，或照着 HTTP 请求自己实现。
"""
import os
import requests

BASE = os.environ.get("DOCFLOW_BASE", "http://127.0.0.1:8000")
TOKEN = os.environ.get("DOCFLOW_TOKEN", "change-me-please")


def push(doc_id, content, version, title=None, category=None, note="", set_current=True):
    """
    创建或更新一份文档的某个版本。
      doc_id     : 文档唯一标识，小写字母/数字/连字符，如 'resume-cn'
      content    : Markdown 正文
      version    : 版本号字符串，如 '4.0'
      title      : 标题（首次创建建议传）
      category   : 分类（首次创建建议传）
      note       : 本次更新说明
      set_current: 是否设为当前展示版本（补录旧版本时传 False）
    """
    r = requests.post(
        f"{BASE}/api/docs/{doc_id}",
        headers={"Authorization": f"Bearer {TOKEN}"},
        json={
            "content": content, "version": version,
            "title": title, "category": category,
            "note": note, "set_current": set_current,
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


if __name__ == "__main__":
    # 示例：推送一份简历的新版本
    md = """# 个人简历 · 中文版

> 这是通过 Agent 推送的示例内容，覆盖即可。

## 基本信息
- 姓名：示例
- 求职方向：AI 落地 / 工作流架构

## 经历
- ……
"""
    print(push("resume-cn", md, "4.0",
               title="个人简历 · 中文版", category="个人简历",
               note="示例推送"))
