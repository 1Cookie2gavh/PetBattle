"""远程接口封装：检查更新与提交反馈（CNB 主源 + Gitee 备用源）。

仅使用 Python 标准库（urllib），避免引入额外依赖。

v1.2.0 起，令牌以 base64 形式硬编码在源码常量中，运行时解码使用。
这样做的原因：打包后的 exe 不包含 .cnb_token（被 .gitignore 排除且未随包分发），
旧运行时读到的是空令牌，导致请求头为 "Bearer "（空值），服务器返回 HTTP 401。
base64 只是编码（不是加密），令牌仍属敏感信息，任何日志/界面/异常信息都不打印令牌。

数据源策略：
- 检查更新：优先 CNB（/-/releases/latest，失败降级 /-/releases），
  遇到网络错误 / 401 / 超时 / 解析失败时自动切换到 Gitee 备用源。
- 反馈：优先在 CNB 建 issue，失败时切换到 Gitee issue。
"""
import base64
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from version import __version__

# ──────────────────────────── 预留常量（base64 编码） ────────────────────────────
# CNB 主源：仓库路径 + 令牌（base64）
CNB_REPO = "RemoteSoftUpdateByCookie/PetBattle"
CNB_TOKEN_B64 = "OGJaZlY2alBlMWQ3NEpUSTdYdThpOHpmYXhm"
# Gitee 备用源：仓库 path + 令牌（base64）
GITEE_REPO = "cookie_main/pet-battle"
GITEE_TOKEN_B64 = "Y2ZkZDU2YThhMzU1NTIwY2I2M2YyNTMyYzc3NWFiOWI="
# ──────────────────────────────────────────────────────────────────────────────

_CNB_API_BASE = "https://api.cnb.cool"
_GITEE_API_BASE = "https://gitee.com/api/v5"
_TIMEOUT = 12  # 秒，避免网络卡住时阻塞 UI 太久


def _decode(value: str) -> str:
    """base64 解码为令牌字符串；解码失败返回空串（不抛异常、不打印内容）。"""
    if not value:
        return ""
    try:
        return base64.b64decode(value.encode("ascii")).decode("utf-8").strip()
    except Exception:
        return ""


CNB_TOKEN = _decode(CNB_TOKEN_B64)
GITEE_TOKEN = _decode(GITEE_TOKEN_B64)


def _load_token() -> str:
    """兼容旧调用：返回当前主源令牌。"""
    return CNB_TOKEN


def _ssl_context():
    """验证服务器证书；不绕过校验，更安全。"""
    return ssl.create_default_context()


def _request(path: str, source: str = "cnb", method: str = "GET",
             payload: bytes | None = None, extra_headers: dict | None = None,
             use_token_in_query: bool = False):
    """通用 JSON 请求；失败抛 RuntimeError（信息已脱敏，不含令牌/URL）。"""
    if source == "gitee":
        base = _GITEE_API_BASE
        separator = "&" if "?" in path else "?"
        # Gitee 令牌通过 access_token 查询参数传递
        if GITEE_TOKEN and use_token_in_query:
            path = f"{path}{separator}access_token={urllib.parse.quote(GITEE_TOKEN)}"
        headers = {
            "Accept": "application/json",
            "User-Agent": "PetBattle/" + __version__,
        }
    else:
        base = _CNB_API_BASE
        headers = {
            "Authorization": "Bearer " + CNB_TOKEN,
            "Accept": "application/json",
            "User-Agent": "PetBattle/" + __version__,
        }
    if extra_headers:
        headers.update(extra_headers)

    url = base + path
    req = urllib.request.Request(url, data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(
            req, timeout=_TIMEOUT, context=_ssl_context()
        ) as resp:
            raw = resp.read()
            status = getattr(resp, "status", None) or resp.getcode()
        if not raw:
            return status, None
        return status, json.loads(raw.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError("服务器返回错误：HTTP {}".format(exc.code)) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("无法连接更新服务器，请检查网络后重试") from None
    except (ValueError, UnicodeDecodeError):
        raise RuntimeError("服务器返回的数据格式无法解析") from None


def _request_json(path: str, source: str = "cnb"):
    """GET 一个返回 JSON 的接口；仅返回数据部分（兼容旧调用）。"""
    _status, data = _request(path, source=source, method="GET")
    return data


def _extract_release(data):
    """从 release 数据里挑出版本号最大的那一个作为“最新版本”。

    v1.2.1 修复：旧代码在 /-/releases 返回列表时直接取 data[0]，
    但列表顺序不保证是“最新版本”（实测 CNB 首条是 v1.1.0 而非 v1.2.0），
    导致界面显示“最新 v1.1.0”。现在按 tag_name 语义化版本取最大者，
    CNB 主源与 Gitee 备用源都走这里，共用同一套比较逻辑。
    """
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        candidates = [r for r in data if isinstance(r, dict)]
        if not candidates:
            return None
        # 用与 is_newer 相同的 parse_version 语义化比较，取版本号最大者
        return max(candidates, key=lambda r: parse_version(
            r.get("tag_name") or r.get("name") or ""))
    return None


def _fetch_release_from(source: str):
    """从单一数据源获取版本号最大的 release。

    v1.2.1 修复：优先拉取完整 release 列表，用 _extract_release 按语义化版本
    取最大值；列表接口失败时才降级到 /releases/latest 单条接口。
    CNB 主源与 Gitee 备用源共用此逻辑。
    """
    if source == "gitee":
        repo = GITEE_REPO
    else:
        repo = CNB_REPO
    data = None
    try:
        data = _request_json("/{}/-/releases".format(repo), source=source)
    except RuntimeError:
        # 列表接口不可用，降级到 latest 单条接口
        try:
            data = _request_json("/{}/-/releases/latest".format(repo), source=source)
        except RuntimeError:
            pass
    release = _extract_release(data)
    if not release:
        raise RuntimeError("未找到任何发布版本")
    return release


def fetch_latest_release():
    """获取最新 release 信息字典（CNB 主源，失败切 Gitee 备用源）。

    返回 dict，至少含 tag_name、body 字段；两个源都失败时抛 RuntimeError。
    """
    try:
        return _fetch_release_from("cnb")
    except RuntimeError:
        pass
    # 主源失败，切换备用源
    return _fetch_release_from("gitee")


def parse_version(text):
    """把 'v1.2.0' / '1.2' 之类的字符串解析为可比较的元组。"""
    if not text:
        return (0, 0, 0)
    cleaned = str(text).strip().lstrip("vV").split("-")[0].split("+")[0]
    parts = cleaned.split(".")
    nums = []
    for p in parts[:3]:
        digits = "".join(ch for ch in p if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer(remote_version):
    """远程版本是否高于本地版本号。"""
    return parse_version(remote_version) > parse_version(__version__)


def find_asset(release, extensions=(".exe", ".zip")):
    """从 release 资产中挑选可下载项：优先 .exe，其次 .zip。

    资产结构兼容 cnb / github / gitee 风格。
    返回 (文件名, 下载URL)；找不到返回 (None, None)。
    """
    assets = (release or {}).get("assets") or []
    for ext in extensions:
        for a in assets:
            name = a.get("name") or ""
            if name.lower().endswith(ext):
                url = (a.get("browser_download_url") or a.get("url")
                       or a.get("download_url"))
                if url:
                    return name, url
    return None, None


def download_asset(url, dest_dir, filename, progress_cb=None):
    """下载文件到 dest_dir/filename，返回保存后的 Path。"""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name or "download.bin"  # 防路径穿越
    dest = dest_dir / safe_name
    req = urllib.request.Request(
        url, headers={"User-Agent": "PetBattle/" + __version__}, method="GET")
    try:
        with urllib.request.urlopen(
            req, timeout=_TIMEOUT, context=_ssl_context()
        ) as resp, open(dest, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            chunk = 64 * 1024
            while True:
                buf = resp.read(chunk)
                if not buf:
                    break
                f.write(buf)
                downloaded += len(buf)
                if progress_cb:
                    progress_cb(downloaded, total)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("下载失败，请检查网络后重试") from None
    return dest


def _build_feedback_body(content):
    return "{}\n\n---\n游戏版本：{}\n提交时间：{}".format(
        content or "", __version__, datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )


def _submit_issue(source: str, title: str, body: str) -> bool:
    """向单一数据源创建 issue；成功返回 True，失败抛 RuntimeError。"""
    if source == "gitee":
        path = "/repos/{}/issues".format(GITEE_REPO)
        payload = json.dumps({
            "title": title, "body": body, "access_token": GITEE_TOKEN,
        }).encode("utf-8")
        headers = {"Content-Type": "application/json;charset=utf-8"}
        status, _ = _request(path, source="gitee", method="POST",
                             payload=payload, extra_headers=headers)
    else:
        path = "/{}/-/issues".format(CNB_REPO)
        payload = json.dumps({"title": title, "body": body},
                             ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json;charset=utf-8"}
        status, _ = _request(path, source="cnb", method="POST",
                             payload=payload, extra_headers=headers)
    if 200 <= status < 300:
        return True
    raise RuntimeError("服务器未接受反馈，请稍后重试")


def submit_feedback(title, content):
    """提交功能反馈：优先 CNB issue，失败切 Gitee issue。

    成功返回 True；两个源都失败时抛 RuntimeError（信息已脱敏）。
    """
    body = _build_feedback_body(content)
    try:
        return _submit_issue("cnb", title, body)
    except RuntimeError:
        pass
    return _submit_issue("gitee", title, body)
