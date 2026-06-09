"""
DocFlow — 极简文档托管 + 版本归档服务
- 文档以 Markdown 存储在 data/docs/<id>/ 下，每个版本一个文件 + meta.json 索引
- 读取公开（点开就能看），写入需 Bearer token（给 Agent 用）
- 每次写入自动归档，前端默认显示当前版本，可加载历史版本
"""
import os
import re
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header, Body
from fastapi.responses import PlainTextResponse, FileResponse, JSONResponse

# ---------- 配置 ----------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data" / "docs"
STATIC_DIR = BASE_DIR / "static"
# 写入 token：部署时用环境变量覆盖。默认值仅用于本地测试。
WRITE_TOKEN = os.environ.get("WRITE_TOKEN", os.environ.get("DOCFLOW_TOKEN", "change-me-please"))

DATA_DIR.mkdir(parents=True, exist_ok=True)

ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,63}$")        # doc id 只允许小写字母/数字/连字符
VER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,31}$")  # 版本号约束，防路径穿越

app = FastAPI(title="DocFlow", docs_url="/api-docs")


# ---------- 工具函数 ----------
def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def doc_dir(doc_id: str) -> Path:
    return DATA_DIR / doc_id


def meta_path(doc_id: str) -> Path:
    return doc_dir(doc_id) / "meta.json"


def load_meta(doc_id: str) -> dict:
    p = meta_path(doc_id)
    if not p.exists():
        raise HTTPException(404, f"文档不存在: {doc_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def save_meta(doc_id: str, meta: dict) -> None:
    """原子写 meta.json，避免半写状态。"""
    d = doc_dir(doc_id)
    d.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(tmp, meta_path(doc_id))


def write_version_file(doc_id: str, version: str, content: str) -> str:
    """写某个版本的 md 文件，返回文件名。原子替换。"""
    fname = f"{version}.md"
    d = doc_dir(doc_id)
    d.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, d / fname)
    return fname


def check_token(authorization: str | None) -> None:
    expected = f"Bearer {WRITE_TOKEN}"
    if not authorization or authorization != expected:
        raise HTTPException(401, "未授权：缺少或错误的 token")


# ---------- 读取接口（公开） ----------
@app.get("/api/docs")
def list_docs():
    """列出所有文档的元数据，供索引页按分类聚合。"""
    out = []
    for d in sorted(DATA_DIR.iterdir()):
        mp = d / "meta.json"
        if not mp.exists():
            continue
        m = json.loads(mp.read_text(encoding="utf-8"))
        cur = next((v for v in m.get("versions", []) if v["version"] == m.get("current")), None)
        out.append({
            "id": m["id"],
            "title": m["title"],
            "category": m.get("category", "未分类"),
            "current": m.get("current"),
            "updated": cur["updated"] if cur else None,
            "version_count": len(m.get("versions", [])),
        })
    return out


@app.get("/api/docs/{doc_id}")
def get_doc_meta(doc_id: str):
    """单文档完整元数据（含版本时间线）。"""
    if not ID_RE.match(doc_id):
        raise HTTPException(400, "非法 doc id")
    return load_meta(doc_id)


@app.get("/api/docs/{doc_id}/raw", response_class=PlainTextResponse)
def get_doc_raw(doc_id: str, version: str | None = None):
    """获取某版本的 Markdown 原文。version 缺省取当前版本。"""
    if not ID_RE.match(doc_id):
        raise HTTPException(400, "非法 doc id")
    meta = load_meta(doc_id)
    ver = version or meta.get("current")
    entry = next((v for v in meta.get("versions", []) if v["version"] == ver), None)
    if not entry:
        raise HTTPException(404, f"版本不存在: {ver}")
    fpath = doc_dir(doc_id) / entry["file"]
    if not fpath.exists():
        raise HTTPException(404, "版本文件丢失")
    return fpath.read_text(encoding="utf-8")


# ---------- 写入接口（Agent 用，需 token） ----------
@app.post("/api/docs/{doc_id}")
def upsert_doc(
    doc_id: str,
    payload: dict = Body(...),
    authorization: str | None = Header(default=None),
):
    """
    创建或更新文档的一个版本。
    body 字段:
      content    (必填) Markdown 正文
      version    (必填) 版本号，如 "4.0"
      title      (可选) 文档标题；首次创建建议带上
      category   (可选) 分类；首次创建建议带上
      note       (可选) 本次更新说明
      set_current(可选, 默认 true) 是否把该版本设为当前展示版本；补录历史时传 false
    """
    check_token(authorization)
    if not ID_RE.match(doc_id):
        raise HTTPException(400, "非法 doc id（仅小写字母/数字/连字符）")

    content = payload.get("content")
    version = payload.get("version")
    if content is None or not version:
        raise HTTPException(400, "content 和 version 为必填")
    if not VER_RE.match(str(version)):
        raise HTTPException(400, "非法 version")

    set_current = payload.get("set_current", True)
    note = payload.get("note", "")

    # 读取或初始化 meta
    if meta_path(doc_id).exists():
        meta = load_meta(doc_id)
        if payload.get("title"):
            meta["title"] = payload["title"]
        if payload.get("category"):
            meta["category"] = payload["category"]
    else:
        meta = {
            "id": doc_id,
            "title": payload.get("title", doc_id),
            "category": payload.get("category", "未分类"),
            "current": None,
            "versions": [],
        }

    fname = write_version_file(doc_id, str(version), content)
    ts = now_iso()

    # 更新或追加版本条目
    existing = next((v for v in meta["versions"] if v["version"] == str(version)), None)
    if existing:
        existing.update({"file": fname, "note": note, "updated": ts})
    else:
        meta["versions"].append({"version": str(version), "file": fname, "note": note, "updated": ts})

    # 版本时间线按更新时间倒序
    meta["versions"].sort(key=lambda v: v["updated"], reverse=True)

    if set_current or meta["current"] is None:
        meta["current"] = str(version)

    save_meta(doc_id, meta)
    return {"ok": True, "id": doc_id, "current": meta["current"], "versions": len(meta["versions"])}


# ---------- 页面路由 ----------
@app.get("/")
def index():
    """根路径直接显示 MAI 心理测评工具箱"""
    fpath = STATIC_DIR / "mai.html"
    if fpath.exists():
        return FileResponse(fpath)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/docs")
def docflow_index():
    """DocFlow 文档库索引页"""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/d/{doc_id}")
def doc_page(doc_id: str):
    return FileResponse(STATIC_DIR / "doc.html")


# ---------- 工具模块 ----------
TOOLS = {
    "mai": {"title": "元认知意识量表 (MAI)", "file": "mai.html"},
}

@app.get("/tools/{tool_id}")
def tool_page(tool_id: str):
    info = TOOLS.get(tool_id)
    if not info:
        raise HTTPException(404, f"工具不存在: {tool_id}")
    fpath = STATIC_DIR / info["file"]
    if not fpath.exists():
        raise HTTPException(404, "工具文件丢失")
    return FileResponse(fpath)


@app.get("/api/tools")
def list_tools():
    """列出所有可用工具模块（给前端用）"""
    return [{"id": tid, "title": info["title"]} for tid, info in TOOLS.items()]


@app.get("/healthz")
def healthz():
    return JSONResponse({"ok": True, "time": now_iso()})

@app.get("/hermes-emojis.tar.gz")
def download_emojis():
    fpath = STATIC_DIR / "hermes-emojis.tar.gz"
    if not fpath.exists():
        raise HTTPException(404, "文件不存在")
    return FileResponse(fpath, media_type="application/gzip", filename="hermes-emojis.tar.gz")
