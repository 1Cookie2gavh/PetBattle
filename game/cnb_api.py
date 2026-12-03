"""CNB 远程接口封装：检查更新与提交反馈。

仅使用 Python 标准库（urllib），避免引入额外依赖。
出于安全考虑，令牌不写入公开源码：运行时从环境变量 PETBATTLE_CNB_TOKEN
或项目根目录的 .cnb_token（本地文件，已被 .gitignore 排除）读取。
打包发布时可在构建环境中提供令牌；任何日志/界面/异常信息都不会包含令牌内容。
"""

import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from version import __version__

# ──────────────────────────── 预留常量 ────────────────────────────
CNB_REPO = "RemoteSoftUpdateByCookie/PetBattle"
# ──────────────────────────────────────────────────────────────────

_API_BASE = "https://api.cnb.cool"
_TIMEOUT = 12  # 秒，避免网络卡住时阻塞 UI 太久


def _load_token() -> str:
    """读取本地令牌：环境变量优先，其次是本地文件 .cnb_token（不入库）。"""
    env_token = os.environ.get("PETBATTLE_CNB_TOKEN", "").strip()
    if env_token:
        return env_token
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys._MEIPASS) / ".cnb_token")  # type: ignore[attr-defined]
        candidates.append(Path(sys.executable).parent / ".cnb_token")
    else:
        candidates.append(Path(__file__).resolve().parent.parent / ".cnb_token")
    for path in candidates:
        try:
            if path.is_file():
                value = path.read_text(encoding="utf-8").strip()
                if value:
                    return value
        except OSError:
            pass
    return ""


CNB_TOKEN = _load_token()


def _auth_headers():
    """构造带鉴权的请求头（令牌只在此处出现，绝不外泄）。"""
    return {
        "Authorization": "Bearer " + CNB_TOKEN,
        "Accept": "application/json",
        "User-Agent": "PetBattle/" + __version__,
    }


def _request_json(path):
    """GET 一个返回 JSON 的接口；失败抛 ValueError/URLError。

    错误信息统一做脱敏：不返回 URL、header 或令牌内容。
    """
    url = _API_BASE + path
    req = urllib.request.Request(url, headers=_auth_headers(), method="GET")
    try:
        # 验证服务器证书；失败时不绕过校验，直接报错更安全。
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=ssl.create_default_context()) as resp:
            raw = resp.read()
        return json.loads(raw.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError("服务器返回错误：HTTP {}".format(exc.code)) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("无法连接更新服务器，请检查网络后重试") from None
    except (ValueError, UnicodeDecodeError):
        raise RuntimeError("服务器返回的数据格式无法解析") from None


def _extract_release(data):
    """从 releases/latest 或 releases 列表中取出第一个 release 字典。"""
    if isinstance(data, list):
        return data[0] if data else None
    if isinstance(data, dict):
        return data
    return None


def fetch_latest_release():
    """获取最新 release 信息字典。

    优先 GET /-/releases/latest；若失败（404/不支持）则降级为
    GET /-/releases 列表并取第一个元素。
    返回 dict，至少含 tag_name、body 字段；失败抛 RuntimeError。
    """
    try:
        data = _request_json("/{}/-/releases/latest".format(CNB_REPO))
    except RuntimeError:
        # 降级：获取 releases 列表取第一个
        try:
            data = _request_json("/{}/-/releases".format(CNB_REPO))
        except RuntimeError:
            raise
    release = _extract_release(data)
    if not release:
        raise RuntimeError("未找到任何发布版本")
    return release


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

    资产结构兼容 cnb / github 风格：release['assets'] 为列表，
    每项含 name 与 browser_download_url（或 url）。
    返回 (文件名, 下载URL)；找不到返回 (None, None)。
    """
    assets = (release or {}).get("assets") or []
    for ext in extensions:
        for a in assets:
            name = a.get("name") or ""
            if name.lower().endswith(ext):
                url = a.get("browser_download_url") or a.get("url") or a.get("download_url")
                if url:
                    return name, url
    return None, None


def download_asset(url, dest_dir, filename, progress_cb=None):
    """下载文件到 dest_dir/filename，返回保存后的 Path。

    progress_cb(downloaded, total) 可选，用于刷新进度条；
    异常统一脱敏，不暴露令牌。
    """
    from pathlib import Path

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    # 防止远程文件名包含路径穿越
    safe_name = Path(filename).name or "download.bin"
    dest = dest_dir / safe_name
    req = urllib.request.Request(url, headers={"User-Agent": "PetBattle/" + __version__}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=ssl.create_default_context()) as resp, \
                open(dest, "wb") as f:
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


def submit_feedback(title, content):
    """提交功能反馈，创建 CNB Issue。

    成功返回 True；失败抛 RuntimeError（信息已脱敏，不含令牌）。
    """
    body = "{}\n\n---\n游戏版本：{}\n提交时间：{}".format(
        content or "", __version__, datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    payload = json.dumps({"title": title, "body": body}).encode("utf-8")
    url = "{}/{}/-/issues".format(_API_BASE, CNB_REPO)
    headers = _auth_headers()
    headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT, context=ssl.create_default_context()) as resp:
            status = getattr(resp, "status", resp.getcode())
            if 200 <= status < 300:
                return True
        raise RuntimeError("服务器未接受反馈，请稍后重试")
    except urllib.error.HTTPError as exc:
        raise RuntimeError("提交失败（HTTP {}），请检查权限或稍后重试".format(exc.code)) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("无法连接反馈服务器，请检查网络后重试") from None
