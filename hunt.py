#!/usr/bin/env python3
"""
CrossFlow · 国内外双向信息差工作台 (Gemini 精读润色 + 原帖实图杂志海报版)
Zero external pip dependencies (100% Python 3 stdlib).

Core Capabilities:
  1. 🌍 ⇄ 🇨🇳 国内外双向对搬 (海外 PH/GitHub/HN/Dev.to ⇄ 国内 V2EX创造/掘金/少数派/科技快讯)
  2. 🖼 自动深挖原帖/GitHub README 真实产品截图 + SSRF 安全图片代理 + 3 套杂志级图文混排海报 (浅色杂志 / 暗黑极客 / 大字封面)
  3. ✨ Google Gemini 官方接口精读原文润色 (自动爬数千字原文喂给 Gemini 2.5 Flash，彻底告别机翻与模板腔)
  4. 🔍 自定义话题双向实时抓取 + 极简左列表·右工作台 (Master-Detail Studio)
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import functools
import hashlib
import hmac
import html
import http.server
import ipaddress
import json
import mimetypes
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"

AI_KEYWORDS = (
    "ai", "llm", "agent", "gpt", "claude", "mcp", "rag", "voice", "video",
    "code", "browser", "automation", "workflow", "ocr", "tts", "prompt",
    "copilot", "open-source", "saas", "deepseek", "qwen", "robot",
)
CN_TECH_SIGNALS = (
    "ai", "大模型", "开源", "agent", "智能体", "deepseek", "千问", "qwen", "机器人",
    "宇树", "大疆", "独立开发", "工具", "插件", "自动化", "芯片", "算力", "出海", "跨境", "效率", "mac",
)
GROWTH_RE = re.compile(
    r"\b(seo|shopify|ecommerce|e-commerce|marketing|landing\s+page|conversion|lead\s+gen|newsletter|cold\s+email|outbound|crm|tiktok)\b",
    re.I,
)
CREATOR_NICHE_RE = re.compile(
    r"(video|tts|voice|audio|speech|subtitle|caption|dubbing|podcast|avatar|lip[\s-]?sync|clip|short[\s-]?drama|reel|tiktok|youtube|comfyui|flux|sora|wan2|seedance|kling|higgsfield|libtv|opentv|poster|slide|ppt|xiaohongshu|bilibili|creator|screen\s*record|animation|motion\s*comic|视频|短剧|漫剧|剪辑|配音|语音|字幕|数字人|播客|生图|海报|小红书|自媒体|图文|口播|混剪|切片|成片|录屏)",
    re.I,
)
HOLIDAY_NOISE_RE = re.compile(r"\b(merry\s+christmas|happy\s+holidays|happy\s+new\s+year)\b", re.I)
BAD_IMG_RE = re.compile(
    r"(shields\.io|badge|travis-ci|codecov|coveralls|capsule-render\.vercel\.app|readme-typing-svg|github\.com/.*/workflows|avatar|gravatar|favicon|logo|icon|emoji|1x1|pixel|sponsor|donate|buymeacoffee|ko-fi|patreon|alipay|wxpay|qrcode|wechat[-_]?group|wx[-_]?group|(?:^|[-_/])qr(?:[-_.]|$)|star-history|\.svg(?:\?|$))",
    re.I,
)
AGGREGATOR_HOSTS = {
    "producthunt.com", "github.com", "news.ycombinator.com", "dev.to",
    "huggingface.co", "lobste.rs", "v2ex.com", "juejin.cn", "sspai.com", "ithome.com",
}

CATEGORIES: dict[str, str] = {
    "creator": "视频与自媒体 ★",
    "workflow": "AI工作流",
    "tools": "神器与开源",
    "indie": "一人搞钱拆解",
    "growth": "出海与增长",
    "trends": "前沿与热议",
}


def apply_creator_niche_boost(item: dict) -> dict:
    """Prioritize our single core vertical (AI video / short drama / voice / creator media automation)."""
    hay = f"{item.get('name', '')} {item.get('full_name', '')} {item.get('tagline', '')}"
    if CREATOR_NICHE_RE.search(hay):
        item["category"] = "creator"
        item["niche_hit"] = True
        item["raw_score"] = int(item.get("raw_score") or 350) + 320
    return item


def extract_author_hint(url: str) -> str:
    m_gh = re.match(r"^https?://github\.com/([^/\"#?]+)/", url or "", re.I)
    if m_gh:
        return m_gh.group(1)
    m_hf = re.match(r"^https?://huggingface\.co/spaces/([^/\"#?]+)/", url or "", re.I)
    if m_hf:
        return m_hf.group(1)
    return ""

COMPLIANCE_REDLINES: list[tuple[str, re.Pattern[str]]] = [
    ("翻墙/代理", re.compile(
        r"(\bvpn\b|\bproxy\b|shadowsocks|v2ray|xray|trojan|\bclash\b|sing-box|wireguard|hysteria|tuic|\btor\b|circumvent|censorship|\bgfw\b|翻墙|科学上网|机场节点)", re.I
    )),
    ("虚拟币/博彩", re.compile(
        r"(\bcrypto\b|cryptocurrency|bitcoin|\bbtc\b|ethereum|solana|\bweb3\b|\bdefi\b|\bnft\b|memecoin|airdrop|binance|casino|gambling|betting|polymarket|炒币|合约交易|空投撸毛)", re.I
    )),
    ("NSFW/换脸", re.compile(
        r"(\bnsfw\b|\bporn\b|hentai|nudify|undress|deepfake|onlyfans|erotic|sex\s*bot|uncensored|no[-_\s]?filter|成人色情|AI脱衣)", re.I
    )),
    ("黑灰产/涉政", re.compile(
        r"(\bcrack\b|keygen|piracy|paywall\s*bypass|exploit\s*kit|ransomware|malware|stealer|\bddos\b|botnet|tiananmen|falun|uyghur|taiwan\s+independence)", re.I
    )),
]

HUNT_LOCK = threading.Lock()
ENV_LOCK = threading.Lock()
LAST_REFRESH_TS = 0.0


# ==============================================================================
# .ENV LOADER & SSRF-SAFE NETWORK HELPERS
# ==============================================================================

def load_dotenv(env_path: Path, override: bool = False) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip("'\"")
        if k and (override or k not in os.environ):
            os.environ[k] = v


def save_dotenv_vars(env_path: Path, updates: dict[str, str]) -> None:
    with ENV_LOCK:
        existing: dict[str, str] = {}
        if env_path.is_file():
            for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw_line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    existing[k.strip()] = v.strip()
        for k, v in updates.items():
            clean_v = re.sub(r"[\r\n]", "", str(v)).strip()
            existing[k] = clean_v
            os.environ[k] = clean_v
        body = "\n".join(f"{k}={v}" for k, v in existing.items()) + "\n"
        env_path.write_text(body, encoding="utf-8")
        try:
            os.chmod(env_path, 0o600)
        except OSError:
            pass


def load_monetize_config(base_dir: Path) -> dict[str, str]:
    cfg_path = base_dir / "monetize.json"
    defaults = {
        "affiliate_rules": os.environ.get("AFFILIATE_RULES", "").strip(),
        "global_cta": os.environ.get("GLOBAL_CTA", "").strip(),
        "cn_cta": os.environ.get("CN_CTA", "").strip(),
    }
    if not cfg_path.is_file():
        return defaults
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for k in defaults:
                if raw.get(k):
                    defaults[k] = str(raw[k]).strip()
    except Exception:
        pass
    return defaults


def save_monetize_config(base_dir: Path, updates: dict[str, str]) -> dict[str, str]:
    with ENV_LOCK:
        cur = load_monetize_config(base_dir)
        for k in ("affiliate_rules", "global_cta", "cn_cta"):
            if k in updates and updates[k] is not None:
                cur[k] = str(updates[k]).strip()[:4000]
        cfg_path = base_dir / "monetize.json"
        cfg_path.write_text(json.dumps(cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return cur


def parse_affiliate_rules(raw_rules: str) -> list[tuple[str, str]]:
    rules: list[tuple[str, str]] = []
    for raw_line in (raw_rules or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        sep = "=" if "=" in line else ("->" if "->" in line else "")
        if not sep:
            continue
        kw, link = line.split(sep, 1)
        kw, link = kw.strip().lower(), link.strip()
        if kw and link.startswith(("https://", "http://")):
            rules.append((kw, link))
    return rules


def apply_monetization(item: dict, mon_cfg: dict[str, str] | None) -> dict:
    """Swap matched product URLs for user affiliate links in overseas copy & append CTAs safely."""
    cfg = mon_cfg or {}
    orig_url = str(item.get("orig_url") or item.get("url") or "").strip()
    prev_aff = str(item.get("matched_affiliate_url") or "").strip()
    prev_g_cta = str(item.get("_applied_global_cta") or "").strip()
    prev_cn_cta = str(item.get("_applied_cn_cta") or "").strip()
    item["orig_url"] = orig_url

    haystack = " ".join(
        str(item.get(k) or "") for k in ("name", "full_name", "orig_url", "en_title", "display_title")
    ).lower()
    matched_kw, matched_url = "", ""
    for kw, link in parse_affiliate_rules(cfg.get("affiliate_rules", "")):
        if kw in haystack:
            matched_kw, matched_url = kw, link
            break

    target_url = matched_url or orig_url
    for field in ("x_en", "threads_en", "reddit_body"):
        val = str(item.get(field) or "")
        if not val:
            continue
        if prev_g_cta and val.endswith("\n\n" + prev_g_cta):
            val = val[: -len("\n\n" + prev_g_cta)]
        if prev_aff and prev_aff != target_url:
            val = val.replace(prev_aff, target_url)
        if orig_url and orig_url != target_url:
            val = val.replace(orig_url, target_url)
        item[field] = val

    for field in ("xhs_body", "geek_post"):
        val = str(item.get(field) or "")
        if prev_cn_cta and val.endswith("\n\n" + prev_cn_cta):
            item[field] = val[: -len("\n\n" + prev_cn_cta)]

    g_cta = str(cfg.get("global_cta") or "").strip()
    if g_cta:
        for field in ("x_en", "threads_en"):
            val = str(item.get(field) or "").strip()
            if val and g_cta not in val:
                item[field] = f"{val}\n\n{g_cta}"

    # Enforce zero external links in domestic CTA for Xiaohongshu safety
    cn_cta = re.sub(r"https?://\S+", "", str(cfg.get("cn_cta") or "")).strip()
    if cn_cta:
        for field in ("xhs_body", "geek_post"):
            val = str(item.get(field) or "").strip()
            if val and cn_cta not in val:
                item[field] = f"{val}\n\n{cn_cta}"

    item["url"] = orig_url
    item["out_url"] = target_url
    item["has_affiliate_match"] = bool(matched_url)
    item["matched_affiliate_kw"] = matched_kw
    item["matched_affiliate_url"] = matched_url
    item["_applied_global_cta"] = g_cta
    item["_applied_cn_cta"] = cn_cta
    return item


def is_safe_public_url(url: str) -> bool:
    """Block loopback, RFC1918 private, link-local, metadata & non-HTTP schemes (SSRF defense)."""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in ("localhost", "0.0.0.0") or host.endswith(".local") or host.endswith(".internal"):
            return False
        infos = socket.getaddrinfo(host, None)
        if not infos:
            return False
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                    or ip.is_reserved or ip.is_unspecified):
                return False
        return True
    except Exception:
        return False


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        if not is_safe_public_url(resolved):
            raise urllib.error.URLError("Blocked redirect to non-public host")
        return super().redirect_request(req, fp, code, msg, headers, resolved)


SAFE_OPENER = urllib.request.build_opener(SafeRedirectHandler)


def http_req(url: str, data: bytes | None = None, timeout: int = 11, headers: dict[str, str] | None = None) -> str:
    req_headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7"}
    gh_tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if gh_tok and url.startswith("https://api.github.com/"):
        req_headers["Authorization"] = f"Bearer {gh_tok}"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(600_000).decode("utf-8", errors="replace")


def strip_tags(raw: str) -> str:
    text = re.sub(r"<(?:script|style|noscript)[^>]*>.*?</(?:script|style|noscript)>", " ", raw or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def truncate_text(text: str, max_chars: int = 38) -> str:
    text = (text or "").strip()
    if len(text) <= max_chars:
        return text
    if " " in text[:max_chars]:
        cut = text[:max_chars].rsplit(" ", 1)[0].strip()
        if len(cut) >= max_chars // 2:
            return cut.rstrip(".,;:-–—") + "…"
    return text[:max_chars].rstrip(".,;:-–—，。；：") + "…"


def check_compliance(item: dict) -> tuple[bool, str]:
    haystack = " ".join(str(item.get(k, "")) for k in ("name", "full_name", "url", "tagline"))
    for label, pattern in COMPLIANCE_REDLINES:
        if pattern.search(haystack):
            return False, label
    return True, ""


def extract_first_good_img(html_fragment: str, base_url: str = "") -> str:
    for m in re.finditer(r"<img[^>]+(?:data-src|src)=[\"']([^\"']+)[\"']", html_fragment or "", re.I):
        cand = html.unescape(m.group(1).strip())
        if cand.startswith("//"):
            cand = "https:" + cand
        elif base_url and not cand.startswith(("http://", "https://", "data:")):
            cand = urllib.parse.urljoin(base_url, cand)
        if cand.startswith(("http://", "https://")) and not BAD_IMG_RE.search(cand):
            return cand
    return ""


def fetch_hero_and_context(url: str, need_full_text: bool = False) -> tuple[str, str]:
    """Extract (hero_image_url, clean_body_text) from GitHub repos or external articles safely."""
    if not url or not is_safe_public_url(url):
        return "", ""

    # 1. Special fast path for GitHub Repositories: inspect raw README.md for real product screenshots!
    m_gh = re.match(r"^https?://github\.com/([^/\"#?]+)/([^/\"#?]+)", url, re.I)
    if m_gh:
        owner, repo = m_gh.group(1), m_gh.group(2)
        raw_base = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/"
        readme_text = ""
        hero = ""
        try:
            req = urllib.request.Request(raw_base + "README.md", headers={"User-Agent": UA})
            with SAFE_OPENER.open(req, timeout=6) as resp:
                readme_text = resp.read(120_000).decode("utf-8", errors="replace")
            # Look for Markdown ![alt](url) or HTML <img src="url"> screenshots
            candidates = re.findall(r"!\[[^\]]*\]\(([^)\s]+)", readme_text)
            candidates += re.findall(r"<img[^>]+src=[\"']([^\"']+)[\"']", readme_text, re.I)
            for c in candidates:
                c = html.unescape(c.strip().strip("'\""))
                if c.startswith("data:") or BAD_IMG_RE.search(c):
                    continue
                if c.startswith("https://github.com/") and "/blob/" in c:
                    c = c.replace("https://github.com/", "https://raw.githubusercontent.com/").replace("/blob/", "/")
                elif not c.startswith(("http://", "https://")):
                    c = urllib.parse.urljoin(raw_base, c.lstrip("/"))
                if c.startswith(("http://", "https://")):
                    hero = c
                    break
        except Exception:
            pass
        if not hero:
            # Fallback to GitHub page og:image preview card
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with SAFE_OPENER.open(req, timeout=6) as resp:
                    head_html = resp.read(80_000).decode("utf-8", errors="replace")
                m_og = re.search(r"<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']+)[\"']", head_html, re.I)
                if m_og:
                    hero = html.unescape(m_og.group(1))
            except Exception:
                pass
        clean_md = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", readme_text)
        clean_md = strip_tags(clean_md)[: (3600 if need_full_text else 1200)]
        return hero, clean_md

    # 2. General web page: extract og:image / twitter:image / article image + clean paragraphs
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
        with SAFE_OPENER.open(req, timeout=7) as resp:
            ctype = resp.headers.get("Content-Type", "")
            if "text/html" not in ctype and "application/xhtml" not in ctype:
                return "", ""
            page_html = resp.read(320_000 if need_full_text else 120_000).decode("utf-8", errors="replace")

        hero = ""
        for pat in (
            r"<meta[^>]+(?:property|name)=[\"'](?:og:image|twitter:image:src|twitter:image)[\"'][^>]+content=[\"']([^\"']+)[\"']",
            r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name)=[\"'](?:og:image|twitter:image)[\"']",
        ):
            m = re.search(pat, page_html, re.I)
            if m:
                cand = urllib.parse.urljoin(url, html.unescape(m.group(1).strip()))
                if cand.startswith(("http://", "https://")) and not BAD_IMG_RE.search(cand):
                    hero = cand
                    break
        if not hero:
            hero = extract_first_good_img(page_html, base_url=url)

        m_art = re.search(r"<(?:article|main)[^>]*>(.*?)</(?:article|main)>", page_html, re.S | re.I)
        chunk = m_art.group(1) if m_art else page_html
        body_text = strip_tags(chunk)[: (3600 if need_full_text else 1200)]
        return hero, body_text
    except Exception:
        return "", ""


@functools.lru_cache(maxsize=64)
def fetch_proxied_image_bytes(url: str) -> tuple[bytes, str]:
    """SSRF-safe image fetcher with hotlink-friendly headers and 5MB cap."""
    if not is_safe_public_url(url):
        raise ValueError("Blocked non-public image URL")
    parsed = urllib.parse.urlparse(url)
    origin_ref = f"{parsed.scheme}://{parsed.netloc}/"
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Referer": origin_ref,
    })
    with SAFE_OPENER.open(req, timeout=9) as resp:
        ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if not ctype.startswith("image/"):
            raise ValueError(f"Non-image content-type: {ctype}")
        data = resp.read(5_000_001)
        if len(data) > 5_000_000:
            raise ValueError("Image exceeds 5MB limit")
        return data, ctype


def localize_hero_images(items: list[dict], out_dir: Path) -> None:
    """Download remote hero images into out_dir/imgs/ so static GitHub Pages renders untainted 1080x1440 Canvas & ZIPs."""
    imgs_dir = out_dir / "imgs"
    imgs_dir.mkdir(parents=True, exist_ok=True)
    ext_map = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

    def _dl(it: dict) -> None:
        u = str(it.get("hero_image") or "").strip()
        if not u.startswith(("http://", "https://")):
            return
        try:
            data, ctype = fetch_proxied_image_bytes(u)
            if ctype == "image/svg+xml":
                return
            ext = ext_map.get(ctype, ".png")
            fname = f"hero-{int(it.get('rank') or 0):02d}-{hashlib.sha1(u.encode('utf-8')).hexdigest()[:8]}{ext}"
            (imgs_dir / fname).write_bytes(data)
            it["local_hero"] = f"imgs/{fname}"
        except Exception:
            pass

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(_dl, items))

def translate_text(text: str, target_lang: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", text))
    if target_lang == "zh-CN" and has_cjk and len(re.findall(r"[\u4e00-\u9fff]", text)) > len(text) * 0.35:
        return polish_zh(text)
    if target_lang == "en" and not has_cjk:
        return text
    sl = "en" if target_lang == "zh-CN" else "zh-CN"
    try:
        q = urllib.parse.quote(text[:480])
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl={sl}&tl={target_lang}&dt=t&q={q}"
        data = json.loads(http_req(url, timeout=6))
        out = "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
        return polish_zh(out) if target_lang == "zh-CN" else out
    except Exception:
        return text


def polish_zh(zh: str) -> str:
    for pat, rep in [
        (r"您", "你"),
        (r"人工智能代理|AI\s*代理", "AI Agent"),
        (r"开放计算机代理", "开源桌面操控 Agent"),
        (r"计算机使用代理", "Computer-Use 电脑操控 Agent"),
        (r"人工智能实验室", "AI 实验室"),
        (r"Mac\s*中的", "Mac 原生"),
        (r"^明星\s+", ""),
    ]:
        zh = re.sub(pat, rep, zh)
    return re.sub(r"\s{2,}", " ", zh).strip(" 。.")


def call_gemini_json(prompt: str, api_key: str, model: str = "gemini-2.5-flash") -> dict:
    """Call official Google Gemini generateContent API using x-goog-api-key header (zero pip deps)."""
    clean_model = re.sub(r"[^a-zA-Z0-9._-]", "", model or "gemini-2.5-flash")
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.75,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key.strip(),
            "User-Agent": UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=35) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Gemini API HTTP {e.code}: {err_body}") from e

    candidates = raw.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini 未返回生成内容（可能触发安全过滤）")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S).strip()
    return json.loads(text)


def gemini_polish_item(item: dict, human_note: str = "", persona_prompt: str = "", api_key: str | None = None, model: str | None = None) -> dict:
    """Scrape full source page/README + hero image, then deep-rewrite posts around the active creator persona."""
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise ValueError("尚未配置 GEMINI_API_KEY，请先点击右上角「⚙️ Gemini / 变现设置」填入 API Key")
    mdl = (model or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    note = (human_note or item.get("human_note") or "").strip()
    persona_desc = (persona_prompt or "").strip() or (
        "国内主阵地（小红书图文号 + 视频号/抖音）：专注「AI 视频 / 短剧 / 配音字幕 / 自媒体内容自动化与一人副业提效」的实战测评博主；"
        "海外主阵地（X 英文号）：专门把中国与全球新爆出的 AI 创作工具用硅谷 Builder 口吻做一手拆解。"
    )

    hero, full_context = fetch_hero_and_context(item.get("url", ""), need_full_text=True)
    if hero and not item.get("hero_image"):
        item["hero_image"] = hero

    is_g2c = item.get("direction") == "global_to_cn"
    author_hint = item.get("author_hint") or extract_author_hint(item.get("url", ""))
    card_lang_rule = (
        "card_headline(14字内极具冲击力的中文海报短标题)、card_body(38字内大白话痛点提炼)、card_bullets(3条每条20字内的具体干货细节数组)"
        if is_g2c else
        "card_headline(punchy 4-7 word English poster headline)、card_body(crisp 1-sentence English value prop under 120 chars)、card_bullets(array of 3 specific English signal bullets under 55 chars each)"
    )
    human_block = (
        f"\n【博主亲自试玩的一手实测感受（必须自然融进小红书开头、视频口播稿与 X 英文推文中，形成强烈活人感！）】\n“{note}”\n"
        if note else ""
    )

    prompt = f"""【当前博主人设与目标受众定位】
{persona_desc}

请仔细阅读下方抓取到的【原帖真实正文/README细节】，彻底抛弃机翻腔与AI套话（严禁“总而言之”、“在这个快节奏的时代”、“效率直接拉满”、“家人们”、“game-changer”、“delve”），完全站在上述博主人设视角，拆解这个项目具体能帮你的目标读者解决什么痛点、省多少时间或金钱，并点出真实优缺点或门槛。
{human_block}
【选题元数据】
- 搬运方向：{"海外抓数据 → 编译发国内小红书/视频号" if is_g2c else "国内抓数据 → 编译成地道英文发海外 X (破冰吸粉)"}
- 分类：{item.get("cat_label")} | 来源：{item.get("source")} ({item.get("metric")})
- 原标题：{item.get("full_name")}
- 原摘要：{item.get("tagline")}
- 原链接：{item.get("url")}
- 原项目作者标识：{author_hint or "未知"}
- 匹配 Reddit 版块：{item.get("subreddit")}

【抓取到的原网页 / GitHub README 正文节选】
{full_context or "（原文较短，请基于标题与摘要结合自媒体与AI创作场景做具象化实战拆解）"}

请输出严格合法的 JSON 对象，必须且仅包含以下字段：
- display_title: 列表展示用精炼标题（{"中文为主，保留专有产品名" if is_g2c else "清晰中文标题"}，26字内）
- zh_summary: 一针见血的中文核心价值提炼（45字内，讲人话，突出对创作者/普通人的实际用处）
- en_title: 地道硅谷英文标题（65 chars 内）
- {card_lang_rule}
- xhs_title: 小红书爆款标题（严格 ≤19 个字！突出自媒体/做视频/省钱平替/实测反差感，不带“标题：”前缀）
- xhs_body: 小红书正文+精准标签（开头直接抛真实创作痛点或你的亲自试玩体感，中间讲清 3 个具体能干嘛及客观小门槛，结尾留一个互动问题；**严禁出现任何 http 网址外链，严禁提翻墙**）
- video_title: 视频号/抖音短标题 + 3个精准标签（如 #AI视频 #自媒体工具 #效率神器）
- video_script: 35秒一鱼两吃口播提词稿（分段标明【前3秒痛点/实测反差钩子】【中间22秒大白话演示拆解】【结尾5秒收藏防丢钩子】，口语化极强，直接照着念就能录！）
- article_md: 公众号/知乎深度测评段落（Markdown格式，0外链）
- geek_post: 即刻/掘金内行克制短评
- x_en: 发往 X (Twitter) 的纯英文推文（Silicon Valley builder 口吻，第一句点出信号与痛点，2-3个具体亮点，若有真人试玩体验自然融入成 first-hand take，末尾附上原链接 {item.get("url")}）
- threads_en: 发往 Threads/Bluesky 的英文轻量互动帖（末尾附原链接 {item.get("url")}）
- reddit_title: 发往 {item.get("subreddit")} 的克制真实技术标题（绝不像营销号，120 chars 内）
- reddit_body: Reddit 养号期安全讨论贴正文（客观技术拆解、附原链接 {item.get("url")}、诚恳请教社区看法）"""

    res = call_gemini_json(prompt, api_key=key, model=mdl)
    required_keys = (
        "card_headline", "card_body", "card_bullets",
        "xhs_title", "xhs_body", "video_title", "video_script",
        "article_md", "geek_post", "x_en", "threads_en", "reddit_title", "reddit_body",
    )
    for k in required_keys:
        if k in res and res[k]:
            item[k] = res[k]
    for opt_k in ("display_title", "zh_summary", "en_title"):
        if res.get(opt_k):
            item[opt_k] = res[opt_k]
    if isinstance(item.get("card_bullets"), list):
        item["card_bullets"] = [str(x) for x in item["card_bullets"][:3]]
    item["xhs_title"] = str(item["xhs_title"])[:20]
    # Enforce zero URLs in Xiaohongshu body
    item["xhs_body"] = re.sub(r"https?://\S+", "", str(item["xhs_body"])).strip()
    if note:
        item["human_note"] = note
    item["ai_polished"] = True
    item["ai_model"] = mdl
    return item


def gemini_polish_roundup(items: list[dict], human_note: str = "", persona_prompt: str = "", mon_cfg: dict[str, str] | None = None, api_key: str | None = None, model: str | None = None) -> dict:
    """Use Gemini to weave 2-8 selected items into a cohesive persona-tailored Xiaohongshu carousel post, 45s script, and X Thread."""
    key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise ValueError("尚未配置 GEMINI_API_KEY，请先点击右上角「⚙️ Gemini / 变现设置」填入 API Key")
    mdl = (model or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    cfg = mon_cfg or {}
    note = (human_note or "").strip()
    persona_desc = (persona_prompt or "").strip() or "专注「AI 视频 / 短剧 / 配音字幕 / 自媒体创作提效与一人副业工具」的实战博主"

    brief_lines = []
    for idx, it in enumerate(items[:8], 1):
        out_u = it.get("matched_affiliate_url") or it.get("out_url") or it.get("url") or ""
        brief_lines.append(
            f"{idx}. 名称：{it.get('display_title')} | 英文：{it.get('en_title')} | 来源：{it.get('source')} ({it.get('metric')})\n"
            f"   核心价值：{it.get('zh_summary')} / {it.get('en_summary')}\n"
            f"   海外推广链接：{out_u}"
        )
    human_block = f"\n【博主亲自实测总评（必须自然融入小红书开头、45s口播开场与 X Thread 首条推文中）】\n“{note}”\n" if note else ""

    prompt = f"""【当前博主人设与受众定位】{persona_desc}
请站在该人设视角，将以下精选的 {len(brief_lines)} 个高潜项目串联成一套极具收藏欲的爆款盘点合集（严禁AI套话、严禁空洞吹捧，每条点出对你的目标受众具体解决什么痛点）。
{human_block}
【入选项目清单】
{chr(10).join(brief_lines)}

请输出严格合法的 JSON 对象，必须且仅包含以下字段：
- cover_kicker: 合集封面顶部短标签（14字内，如“硅谷本周飙升榜 · 精选盘点”）
- cover_headline: 合集封面大标题（16字内极具收藏欲的中文标题，带数字 {len(brief_lines)}）
- cover_sub: 合集封面副标题（28字内点明共同主题或筛选标准）
- xhs_title: 小红书合集爆款标题（严格 ≤19 个字！突出“盘点/合集/私藏”反差感）
- xhs_body: 小红书多图盘点正文+标签（开头2句交代筛选门槛，中间按 P2、P3... 顺序用大白话逐个点出亮点与适用人群，结尾引导收藏与评论；**严禁出现任何 http 链接或翻墙字眼**）
- x_tweets: 英文 X Thread 字符串数组，长度必须为 {len(brief_lines) + 1}：
  - 第 1 条为强钩子开场推文（1/{len(brief_lines) + 1}，点出共同趋势，不放外链，吸引往下滑）
  - 第 2 到 {len(brief_lines) + 1} 条逐一对应上面每个项目（标注 2/{len(brief_lines) + 1}...，用真实 Silicon Valley builder 口吻讲清亮点，并在该条末尾原样附上该项目的【海外推广链接】）
- video_title: 抖音/视频号盘点短视频标题 + 3个精准标签
- video_script: 45秒快节奏盘点口播稿（含【前3秒合集钩子】【逐个1句话狠活卡点】【结尾引导收藏防丢】）
- article_md: 公众号/知乎深度盘点长文（Markdown格式，有导语趋势判断、逐项深度拆解、总结选型建议，0外链）"""

    res = call_gemini_json(prompt, api_key=key, model=mdl)
    res["xhs_title"] = str(res.get("xhs_title") or "")[:20]
    res["xhs_body"] = re.sub(r"https?://\S+", "", str(res.get("xhs_body") or "")).strip()
    cn_cta = re.sub(r"https?://\S+", "", str(cfg.get("cn_cta") or "")).strip()
    if cn_cta and cn_cta not in res["xhs_body"]:
        res["xhs_body"] = f"{res['xhs_body']}\n\n{cn_cta}".strip()

    tweets = [str(t).strip() for t in (res.get("x_tweets") or []) if str(t).strip()]
    g_cta = str(cfg.get("global_cta") or "").strip()
    if tweets and g_cta and g_cta not in tweets[-1]:
        tweets[-1] = f"{tweets[-1]}\n\n{g_cta}"
    res["x_tweets"] = tweets
    res["ai_model"] = mdl
    return res


# ==============================================================================
# DATA SOURCES: 🌍 → 🇨🇳 OVERSEAS  &  🇨🇳 → 🌍 DOMESTIC  &  🔍 CUSTOM TOPIC
# ==============================================================================

def parse_github_trending(page_html: str) -> list[dict]:
    items = []
    for block in re.findall(r"<article[^>]*class=\"[^\"]*Box-row[^\"]*\"[^>]*>(.*?)</article>", page_html, re.S):
        m_repo = re.search(r"<h2[^>]*>.*?<a[^>]*href=\"/([^/\"#?]+/[^/\"#?]+)\"", block, re.S)
        if not m_repo:
            continue
        repo = m_repo.group(1).strip()
        m_desc = (
            re.search(r"<p[^>]*class=\"[^\"]*col-9[^\"]*\"[^>]*>(.*?)</p>", block, re.S)
            or re.search(r"<p[^>]*>(.*?)</p>", block, re.S)
        )
        desc = re.sub(r"^Star\s+\S+\s*/\s*\S+\s+", "", strip_tags(m_desc.group(1)) if m_desc else "", flags=re.I).strip()
        m_lang = re.search(r"itemprop=\"programmingLanguage\"[^>]*>(.*?)</span>", block, re.S)
        lang = strip_tags(m_lang.group(1)) if m_lang else "Open Source"
        m_today = re.search(r"([\d,]+)\s+stars\s+today", block, re.I)
        stars_today = int(m_today.group(1).replace(",", "")) if m_today else 0
        m_total = re.search(r"/stargazers\"[^>]*>\s*(?:<svg.*?</svg>)?\s*([\d,]+)\s*</a>", block, re.S)
        stars_total = int(m_total.group(1).replace(",", "")) if m_total else 0

        tagline = desc or f"Trending {lang} repository on GitHub."
        low = (repo + " " + tagline).lower()
        cat = "workflow" if any(w in low for w in ("mcp", "workflow", "skill", "agent", "automate", "prompt")) else "tools"
        items.append({
            "direction": "global_to_cn",
            "category": cat,
            "source": "GitHub",
            "metric": f"今日 +{stars_today:,} ★" if stars_today else f"{stars_total:,} ★",
            "en_metric": f"+{stars_today:,} stars today on GitHub" if stars_today else "Trending on GitHub",
            "name": repo.split("/")[-1],
            "full_name": repo,
            "url": f"https://github.com/{repo}",
            "tagline": tagline,
            "meta": f"{lang} · 总星标 {stars_total:,}" if stars_total else lang,
            "commercial": False,
            "raw_score": 300 + stars_today + (180 if any(k in low for k in AI_KEYWORDS) else 0),
        })
    return items


def parse_hf_spaces(raw_json: list[dict], limit: int = 3) -> list[dict]:
    res: list[dict] = []
    for sp in (raw_json or []):
        sid = str(sp.get("id") or "").strip()
        if not sid or "/" not in sid:
            continue
        card = sp.get("cardData") or {}
        short_name = str(card.get("title") or sid.split("/")[-1]).strip()
        desc = str(
            sp.get("ai_short_description")
            or card.get("short_description")
            or f"Interactive AI demo Space ({sid}) trending on Hugging Face."
        ).strip()
        likes = int(sp.get("likes") or 0)
        t_score = int(float(sp.get("trendingScore") or 0))
        sdk = str(sp.get("sdk") or "Gradio").capitalize()
        low = f"{sid} {short_name} {desc}".lower()
        cat = "workflow" if any(w in low for w in ("agent", "workflow", "video", "audio", "ocr", "tts", "voice")) else "tools"
        res.append({
            "direction": "global_to_cn",
            "category": cat,
            "source": "HF Spaces",
            "metric": f"飙升 {t_score} · {likes} ♥" if t_score else f"{likes} ♥",
            "en_metric": f"Trending Space on Hugging Face ({likes} likes)",
            "name": truncate_text(short_name, 26),
            "full_name": f"{short_name} ({sid})",
            "url": f"https://huggingface.co/spaces/{sid}",
            "tagline": desc,
            "meta": f"{sdk} 在线实测 Demo · {likes} 收藏",
            "commercial": False,
            "raw_score": 410 + t_score * 3 + min(likes, 160),
        })
        if len(res) >= limit:
            break
    return res


def parse_lobsters(raw_json: list[dict], limit: int = 2) -> list[dict]:
    res: list[dict] = []
    for st in (raw_json or []):
        title = str(st.get("title") or "").strip()
        score = int(st.get("score") or 0)
        cmts = int(st.get("comment_count") or 0)
        url = str(st.get("url") or st.get("short_id_url") or "").strip()
        tags = [str(t) for t in (st.get("tags") or [])[:3]]
        if not title or not url or score < 10 or HOLIDAY_NOISE_RE.search(title):
            continue
        tag_str = "/".join(tags) if tags else "geek"
        res.append({
            "direction": "global_to_cn",
            "category": "trends" if cmts >= 18 else "tools",
            "source": "Lobste.rs",
            "metric": f"{score} 赞 · {cmts} 评",
            "en_metric": f"{score} pts · {cmts} comments on Lobste.rs",
            "name": truncate_text(title, 34),
            "full_name": title,
            "url": url,
            "tagline": f"{title} (Tagged: {tag_str})" if tags else title,
            "meta": f"硬核极客精选 · #{tag_str}",
            "commercial": False,
            "raw_score": 355 + score * 2 + cmts,
        })
        if len(res) >= limit:
            break
    return res


def fetch_overseas_default() -> list[dict]:
    out: list[dict] = []

    def _gh():
        try:
            res = parse_github_trending(http_req("https://github.com/trending?since=daily"))
            if res:
                return sorted(res, key=lambda x: x["raw_score"], reverse=True)[:4]
        except Exception:
            pass
        since = (dt.date.today() - dt.timedelta(days=10)).isoformat()
        data = json.loads(http_req(f"https://api.github.com/search/repositories?q=created:>{since}+stars:>60&sort=stars&order=desc&per_page=5"))
        return [{
            "direction": "global_to_cn",
            "category": "tools",
            "source": "GitHub",
            "metric": f"{r.get('stargazers_count', 0):,} ★",
            "en_metric": f"{r.get('stargazers_count', 0):,} GitHub stars",
            "name": r["name"],
            "full_name": r["full_name"],
            "url": r["html_url"],
            "tagline": r.get("description") or "Fast-growing open-source repository.",
            "meta": f"{r.get('language') or 'OSS'} · {r.get('stargazers_count', 0):,} ★",
            "commercial": False,
            "raw_score": 350 + int(r.get("stargazers_count", 0)),
        } for r in data.get("items", [])[:4]]

    def _ph():
        ns = {"a": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(http_req("https://www.producthunt.com/feed"))
        res = []
        for idx, entry in enumerate(root.findall("a:entry", ns)[:6]):
            title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
            link_el = entry.find("a:link[@rel='alternate']", ns)
            if link_el is None:
                link_el = entry.find("a:link", ns)
            url = link_el.attrib.get("href", "").strip() if link_el is not None else ""
            raw_content = entry.findtext("a:content", default="", namespaces=ns) or ""
            hero = extract_first_good_img(raw_content, base_url=url)
            tagline = re.sub(r"\s*Discussion\s*\|\s*Link\s*$", "", strip_tags(raw_content)).strip()
            if not title or not url:
                continue
            low = (title + " " + tagline).lower()
            is_oss = "open source" in low or "open-source" in low or "github.com" in low
            cat = "growth" if GROWTH_RE.search(low) else "tools"
            res.append({
                "direction": "global_to_cn",
                "category": cat,
                "source": "Product Hunt",
                "metric": f"PH 新品 #{idx + 1}",
                "en_metric": f"Featured #{idx + 1} on Product Hunt",
                "name": title,
                "full_name": title,
                "url": url,
                "tagline": tagline or title,
                "meta": "硅谷新品首发",
                "hero_image": hero,
                "commercial": not is_oss,
                "raw_score": 420 - idx * 18,
            })
        return res[:3]

    def _indie_and_workflow():
        res = []
        big_corp = ("samsung", "apple", "meta", "microsoft", "nintendo", "boeing", "court")
        for tag, cat in [("saas", "indie"), ("ai", "workflow")]:
            try:
                arts = json.loads(http_req(f"https://dev.to/api/articles?tag={tag}&top=14&per_page=5", timeout=9))
                for a in arts:
                    t = (a.get("title") or "").strip()
                    d = (a.get("description") or t).strip()
                    if len(t) < 18 or HOLIDAY_NOISE_RE.search(t) or any(c in t.lower() for c in big_corp):
                        continue
                    likes = int(a.get("public_reactions_count") or 0)
                    hero = a.get("cover_image") or a.get("social_image") or ""
                    res.append({
                        "direction": "global_to_cn",
                        "category": cat,
                        "source": "Dev.to",
                        "metric": f"{likes} 赞",
                        "en_metric": f"{likes} developer reactions",
                        "name": truncate_text(t, 34),
                        "full_name": t,
                        "url": a.get("url") or "",
                        "tagline": d,
                        "meta": f"深度拆解 · {a.get('reading_time_minutes', 4)} min",
                        "hero_image": hero,
                        "commercial": False,
                        "raw_score": 320 + likes * 4,
                    })
                    if sum(1 for x in res if x["category"] == cat) >= 2:
                        break
            except Exception:
                pass
        return res

    def _hn_debates():
        ids = json.loads(http_req("https://hacker-news.firebaseio.com/v0/topstories.json"))[:18]
        res = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as p:
            for item_id in ids:
                futures_d = p.submit(http_req, f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json", None, 7)
                try:
                    d = json.loads(futures_d.result())
                    t = (d.get("title") or "").strip()
                    pts, cmts = int(d.get("score") or 0), int(d.get("descendants") or 0)
                    if not t or pts < 70 or cmts < 35 or HOLIDAY_NOISE_RE.search(t):
                        continue
                    res.append({
                        "direction": "global_to_cn",
                        "category": "trends",
                        "source": "Hacker News",
                        "metric": f"{cmts} 热评",
                        "en_metric": f"{pts} pts · {cmts} comments on HN",
                        "name": truncate_text(t, 36),
                        "full_name": t,
                        "url": d.get("url") or f"https://news.ycombinator.com/item?id={item_id}",
                        "tagline": t,
                        "meta": f"HN {pts} 赞 · {cmts} 评论",
                        "commercial": False,
                        "raw_score": 300 + cmts * 2,
                    })
                except Exception:
                    pass
        return sorted(res, key=lambda x: x["raw_score"], reverse=True)[:2]

    def _hf_spaces():
        raw = json.loads(http_req("https://huggingface.co/api/spaces?sort=trendingScore&direction=-1&limit=10", timeout=9))
        return parse_hf_spaces(raw, limit=3)

    def _creator_ai_overseas():
        """Single fast GitHub Search call (stays well under 10/min unauth rate limit) for recent AI video/voice/creator tools."""
        since = (dt.date.today() - dt.timedelta(days=21)).isoformat()
        data = json.loads(http_req(
            f"https://api.github.com/search/repositories?q=video+ai+created:>{since}+stars:>25&sort=stars&order=desc&per_page=5",
            timeout=8,
        ))
        return [{
            "direction": "global_to_cn",
            "category": "creator",
            "source": "GitHub 创作飙升",
            "metric": f"近3周 +{int(r.get('stargazers_count') or 0):,} ★",
            "en_metric": f"+{int(r.get('stargazers_count') or 0):,} GitHub stars in 3 weeks",
            "name": r["name"],
            "full_name": r["full_name"],
            "url": r["html_url"],
            "tagline": r.get("description") or "Fast-growing AI video & creator workflow tool.",
            "meta": f"{r.get('language') or 'AI'} · 创作者新工具 {int(r.get('stargazers_count') or 0):,} ★",
            "commercial": False,
            "raw_score": 680 + min(int(r.get("stargazers_count") or 0), 300),
        } for r in (data.get("items") or [])[:3]]

    def _lobsters():
        raw = json.loads(http_req("https://lobste.rs/hottest.json", timeout=9))
        return parse_lobsters(raw, limit=2)

    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
        for fn in (_creator_ai_overseas, _gh, _ph, _hf_spaces, _lobsters, _indie_and_workflow, _hn_debates):
            try:
                out.extend(pool.submit(fn).result())
            except Exception as e:
                print(f"[warn] overseas source error: {e}", file=sys.stderr)
    return [apply_creator_niche_boost(x) for x in out]


def fetch_domestic_default() -> list[dict]:
    out: list[dict] = []

    def _v2ex_create():
        topics = json.loads(http_req("https://www.v2ex.com/api/topics/show.json?node_name=create", timeout=9))
        res = []
        for t in topics[:8]:
            title = (t.get("title") or "").strip()
            rendered = t.get("content_rendered") or ""
            hero = extract_first_good_img(rendered)
            content = strip_tags(rendered or t.get("content") or "")
            replies = int(t.get("replies") or 0)
            if len(title) < 8:
                continue
            summary = truncate_text(content, 110) if content else title
            res.append({
                "direction": "cn_to_global",
                "category": "indie" if any(w in title for w in ("副业", "变现", "商业", "独立开发", "SaaS")) else "tools",
                "source": "V2EX 创造",
                "metric": f"{replies} 讨论",
                "en_metric": f"Trending launch on V2EX Create ({replies} replies)",
                "name": truncate_text(title, 30),
                "full_name": title,
                "url": t.get("url") or f"https://www.v2ex.com/t/{t.get('id')}",
                "tagline": summary,
                "meta": f"国内独立开发者新作 · {replies} 回复",
                "hero_image": hero,
                "commercial": False,
                "raw_score": 430 + replies * 5,
            })
        return res[:3]

    def _juejin_hot():
        body = json.dumps({"id_type": 2, "client_type": 2608, "sort_type": 3, "cursor": "0", "limit": 12}).encode("utf-8")
        raw = json.loads(http_req(
            "https://api.juejin.cn/recommend_api/v1/article/recommend_all_feed",
            data=body, headers={"Content-Type": "application/json"}, timeout=9,
        ))
        res = []
        for entry in raw.get("data") or []:
            info = (entry.get("item_info") or {}).get("article_info") or {}
            title = (info.get("title") or "").strip()
            brief = (info.get("brief_content") or "").strip()
            cover = (info.get("cover_image") or "").strip()
            aid = info.get("article_id")
            digg = int(info.get("digg_count") or 0)
            view = int(info.get("view_count") or 0)
            if not title or not aid:
                continue
            res.append({
                "direction": "cn_to_global",
                "category": "workflow" if any(k in title.lower() for k in ("agent", "ai", "工作流", "mcp", "自动化")) else "tools",
                "source": "稀土掘金",
                "metric": f"{digg} 赞 · {view:,} 读",
                "en_metric": f"{view:,} views & {digg} upvotes on Juejin",
                "name": truncate_text(title, 30),
                "full_name": title,
                "url": f"https://juejin.cn/post/{aid}",
                "tagline": brief or title,
                "meta": f"掘金技术热榜 · {view:,} 阅读",
                "hero_image": cover,
                "commercial": False,
                "raw_score": 390 + digg * 3,
            })
        return res[:3]

    def _sspai():
        root = ET.fromstring(http_req("https://sspai.com/feed", timeout=9))
        res = []
        for item in root.findall("./channel/item")[:8]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            raw_desc = item.findtext("description") or ""
            hero = extract_first_good_img(raw_desc, base_url=link)
            desc = truncate_text(strip_tags(raw_desc), 110)
            if not title or not link:
                continue
            tech_hit = any(k in (title + desc).lower() for k in (*CN_TECH_SIGNALS, "app", "桌面", "键盘", "笔记", "ai", "数码", "工作", "系统"))
            res.append({
                "direction": "cn_to_global",
                "category": "workflow",
                "source": "少数派",
                "metric": "精选深度",
                "en_metric": "Featured workflow/gear review on SSPai",
                "name": truncate_text(title, 28),
                "full_name": title,
                "url": link,
                "tagline": desc or title,
                "meta": "少数派效率与硬件精选",
                "hero_image": hero,
                "commercial": False,
                "raw_score": 410 if tech_hit else 260,
            })
        return sorted(res, key=lambda x: x["raw_score"], reverse=True)[:2]

    def _ithome_tech():
        root = ET.fromstring(http_req("https://www.ithome.com/rss/", timeout=9))
        res = []
        for item in root.findall("./channel/item")[:40]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            raw_desc = item.findtext("description") or ""
            hero = extract_first_good_img(raw_desc, base_url=link)
            desc = truncate_text(strip_tags(raw_desc), 120)
            low = (title + " " + desc).lower()
            if not title or not any(k in low for k in ("开源", "大模型", "deepseek", "千问", "qwen", "机器人", "宇树", "ai", "智能体", "芯片", "鸿蒙", "小米", "大疆")):
                continue
            res.append({
                "direction": "cn_to_global",
                "category": "trends",
                "source": "国内科技速递",
                "metric": "一线快讯",
                "en_metric": "Breaking China AI & hardware ecosystem update",
                "name": truncate_text(title, 30),
                "full_name": title,
                "url": link,
                "tagline": desc or title,
                "meta": "中国 AI / 硬件生态动态",
                "hero_image": hero,
                "commercial": False,
                "raw_score": 400,
            })
            if len(res) >= 2:
                break
        return res

    def _cn_github_rising():
        since = (dt.date.today() - dt.timedelta(days=21)).isoformat()
        data = json.loads(http_req(
            f"https://api.github.com/search/repositories?q=created:>{since}+stars:>22&sort=stars&order=desc&per_page=40",
            timeout=8,
        ))
        creator_res, general_res = [], []
        for r in data.get("items") or []:
            desc = str(r.get("description") or "").strip()
            full = str(r.get("full_name") or "").strip()
            if not desc or not full:
                continue
            has_cjk = bool(re.search(r"[\u4e00-\u9fff]", desc))
            cn_eco = any(k in (full + " " + desc).lower() for k in ("deepseek", "qwen", "xiaohongshu", "wechat", "feishu", "dingtalk", "bilibili", "douyin", "short drama", "kling", "seedance"))
            if not (has_cjk or cn_eco):
                continue
            stars = int(r.get("stargazers_count") or 0)
            is_creator = bool(CREATOR_NICHE_RE.search(full + " " + desc))
            entry = {
                "direction": "cn_to_global",
                "category": "creator" if is_creator else "tools",
                "source": "GitHub 国产视频/自媒体" if is_creator else "GitHub 国产飙升",
                "metric": f"{stars:,} ★",
                "en_metric": f"Fast-rising open-source repo from China ({stars:,} GitHub stars)",
                "name": str(r.get("name") or full),
                "full_name": f"{full}: {truncate_text(desc, 44)}",
                "url": str(r.get("html_url") or ""),
                "tagline": desc,
                "meta": f"{r.get('language') or 'OSS'} · 新近冲榜 {stars:,} ★",
                "commercial": False,
                "raw_score": (710 if is_creator else 435) + min(stars, 240),
            }
            if is_creator and len(creator_res) < 3:
                creator_res.append(entry)
            elif len(general_res) < 2:
                general_res.append(entry)
        return creator_res + general_res

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for fn in (_cn_github_rising, _v2ex_create, _juejin_hot, _sspai, _ithome_tech):
            try:
                out.extend(pool.submit(fn).result())
            except Exception as e:
                print(f"[warn] domestic source error: {e}", file=sys.stderr)
    return [apply_creator_niche_boost(x) for x in out]


def fetch_custom_topic(topic: str) -> tuple[list[dict], str, str]:
    topic = topic.strip()
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", topic))
    zh_q = topic if has_cjk else (translate_text(topic, "zh-CN") or topic)
    en_q = (translate_text(topic, "en") if has_cjk else topic) or topic
    en_q = re.sub(r"[^\w\s+#.-]", " ", en_q).strip() or topic
    out: list[dict] = []

    def _search_gh():
        q = urllib.parse.quote(f"{en_q} stars:>15")
        data = json.loads(http_req(f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page=5", timeout=10))
        return [{
            "direction": "global_to_cn",
            "category": "tools",
            "source": "GitHub",
            "metric": f"{r.get('stargazers_count', 0):,} ★",
            "en_metric": f"{r.get('stargazers_count', 0):,} GitHub stars",
            "name": r["name"],
            "full_name": r["full_name"],
            "url": r["html_url"],
            "tagline": r.get("description") or f"Open-source project for {en_q}.",
            "meta": f"{r.get('language') or 'OSS'} · {r.get('stargazers_count', 0):,} ★",
            "commercial": False,
            "raw_score": 450 + min(int(r.get("stargazers_count", 0)), 500),
        } for r in data.get("items", [])[:4]]

    def _search_hn():
        q = urllib.parse.quote(en_q)
        data = json.loads(http_req(
            f"https://hn.algolia.com/api/v1/search?query={q}&tags=story&numericFilters=points>10&hitsPerPage=5", timeout=10
        ))
        res = []
        for h in data.get("hits", [])[:4]:
            t = (h.get("title") or "").strip()
            pts, cmts = int(h.get("points") or 0), int(h.get("num_comments") or 0)
            if not t:
                continue
            res.append({
                "direction": "global_to_cn",
                "category": "trends" if cmts > 40 else "indie",
                "source": "Hacker News",
                "metric": f"{pts} 赞 · {cmts} 评",
                "en_metric": f"{pts} pts & {cmts} comments on HN",
                "name": truncate_text(t, 34),
                "full_name": t,
                "url": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                "tagline": t,
                "meta": f"硅谷社区讨论 · {pts} 赞",
                "commercial": "show hn" in t.lower(),
                "raw_score": 400 + pts,
            })
        return res

    def _search_juejin():
        body = json.dumps({
            "key_word": zh_q, "id_type": 2, "cursor": "0", "limit": 8, "search_type": 0, "sort_type": 0
        }).encode("utf-8")
        raw = json.loads(http_req(
            "https://api.juejin.cn/search_api/v1/search",
            data=body, headers={"Content-Type": "application/json"}, timeout=10,
        ))
        res = []
        for entry in raw.get("data") or []:
            info = (entry.get("result_model") or {}).get("article_info") or {}
            title = strip_tags(info.get("title") or "")
            brief = strip_tags(info.get("brief_content") or "")
            cover = (info.get("cover_image") or "").strip()
            aid = info.get("article_id")
            digg = int(info.get("digg_count") or 0)
            view = int(info.get("view_count") or 0)
            if not title or not aid:
                continue
            res.append({
                "direction": "cn_to_global",
                "category": "workflow",
                "source": "稀土掘金",
                "metric": f"{digg} 赞 · {view:,} 读",
                "en_metric": f"{view:,} views & {digg} upvotes in China's Juejin dev community",
                "name": truncate_text(title, 30),
                "full_name": title,
                "url": f"https://juejin.cn/post/{aid}",
                "tagline": brief or title,
                "meta": f"国内实战拆解 · {view:,} 阅读",
                "hero_image": cover,
                "commercial": False,
                "raw_score": 440 + digg * 3,
            })
            if len(res) >= 5:
                break
        return res

    def _search_domestic_feeds():
        res = []
        kws = [k.lower() for k in (zh_q, en_q) if k]
        try:
            root = ET.fromstring(http_req("https://www.ithome.com/rss/", timeout=8))
            for item in root.findall("./channel/item")[:50]:
                t = (item.findtext("title") or "").strip()
                raw_d = item.findtext("description") or ""
                d = truncate_text(strip_tags(raw_d), 110)
                if any(k in (t + " " + d).lower() for k in kws):
                    link = (item.findtext("link") or "").strip()
                    res.append({
                        "direction": "cn_to_global",
                        "category": "trends",
                        "source": "国内产业快讯",
                        "metric": "话题命中",
                        "en_metric": f"China industry update on {en_q}",
                        "name": truncate_text(t, 30),
                        "full_name": t,
                        "url": link,
                        "tagline": d or t,
                        "meta": f"国内「{zh_q}」动态",
                        "hero_image": extract_first_good_img(raw_d, base_url=link),
                        "commercial": False,
                        "raw_score": 420,
                    })
                    if len(res) >= 3:
                        break
        except Exception:
            pass
        return res

    def _search_hf():
        q = urllib.parse.quote(en_q)
        raw = json.loads(http_req(
            f"https://huggingface.co/api/spaces?search={q}&sort=trendingScore&direction=-1&limit=4",
            timeout=9,
        ))
        return parse_hf_spaces(raw, limit=2)

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for fn in (_search_gh, _search_hf, _search_hn, _search_juejin, _search_domestic_feeds):
            try:
                out.extend(pool.submit(fn).result())
            except Exception as e:
                print(f"[warn] custom topic search error: {e}", file=sys.stderr)
    return out, zh_q, en_q


# ==============================================================================
# BASELINE COPYWRITER + HERO SCREENSHOT ENRICHMENT
# ==============================================================================

def suggest_subreddit(cat: str, text: str) -> str:
    low = text.lower()
    if re.search(r"\b(mac|macos)\b", low):
        return "r/macapps"
    if re.search(r"\b(llm|deepseek|qwen|ollama|inference|rag|mcp|local)\b", low):
        return "r/LocalLLaMA"
    if re.search(r"\b(robot|hardware|drone|ev)\b", low):
        return "r/gadgets"
    if cat == "indie":
        return "r/SaaS"
    if cat == "growth":
        return "r/marketing"
    if cat == "trends":
        return "r/technology"
    return "r/SideProject"


def enrich_item(item: dict, rank: int, topic_tag: str = "", fetch_images: bool = True) -> dict:
    item["rank"] = rank
    direction = item.get("direction", "global_to_cn")
    cat = item.get("category", "tools")
    cat_label = CATEGORIES.get(cat, "前沿精选")

    if fetch_images and item.get("url") and (not item.get("hero_image") or not item.get("excerpt")):
        hero, excerpt = fetch_hero_and_context(item["url"], need_full_text=False)
        if hero and not item.get("hero_image"):
            item["hero_image"] = hero
        if excerpt and not item.get("excerpt"):
            item["excerpt"] = excerpt

    if direction == "global_to_cn":
        en_title = item["full_name"]
        en_summary = item["tagline"]
        zh_title = translate_text(en_title, "zh-CN") or en_title
        zh_summary = translate_text(en_summary, "zh-CN") or zh_title
        display_title = item["name"] if (item["source"] == "GitHub" or (cat == "tools" and len(item["name"]) <= 22)) else zh_title
        card_lang = "zh"
        card_kicker = f"海外一手情报 · {cat_label}"
        card_headline = truncate_text(display_title, 24)
        card_body = zh_summary
        card_bullets = [
            f"海外热度：{item['source']}（{item['metric']}）",
            f"核心切点：{truncate_text(zh_summary, 28)}",
            "信息差红利：英文社区刚起势，国内几乎零同质化内容",
        ]
        default_tab = "xhs"
        dir_label = "🌍→🇨🇳 抓国外 · 发国内"
    else:
        zh_title = item["full_name"]
        zh_summary = item["tagline"]
        en_title = translate_text(zh_title, "en") or zh_title
        en_summary = translate_text(zh_summary, "en") or en_title
        display_title = zh_title
        card_lang = "en"
        card_kicker = f"CHINA TECH RADAR · {cat.upper()}"
        card_headline = truncate_text(en_title, 38)
        card_body = truncate_text(en_summary, 130)
        card_bullets = [
            f"Traction: {item['en_metric']}",
            f"Core Idea: {truncate_text(en_summary, 46)}",
            "Arbitrage Edge: Fresh build from China's tech scene",
        ]
        default_tab = "xen"
        dir_label = "🇨🇳→🌍 抓国内 · 发海外"

    subreddit = suggest_subreddit(cat, f"{en_title} {en_summary}")
    author_hint = extract_author_hint(item.get("url", ""))
    short_zh = truncate_text(display_title, 12)
    cat_hash = re.sub(r"[\s★]+", "", cat_label)
    topic_hash = f" #{re.sub(r'\\s+', '', topic_tag)}" if topic_tag else ""

    prefix_map = {
        "creator": "自媒体/做视频省事了",
        "indie": "海外一人搞钱拆解",
        "growth": "出海增长新路子",
        "workflow": "AI工作流抄作业",
        "trends": "硅谷今天吵翻了",
        "tools": "刚从海外扒来的神器",
    }
    xhs_prefix = prefix_map.get(cat, "海外一手情报") if direction == "global_to_cn" else "国内极客圈刚火"
    xhs_title = f"{xhs_prefix}：{short_zh}"[:20]
    xhs_body = (
        f"今天在 {item['source']} 刷到一个热度起得很快的项目（{item['metric']}）：\n"
        f"「{display_title}」\n\n"
        f"💡 它到底解决了什么问题？\n{zh_summary}。\n\n"
        f"✨ 3 个值得存下来的看点：\n"
        f"1️⃣ 社区反馈：{item['source']} {item['metric']}（{item['meta']}）\n"
        f"2️⃣ 切入角度：不做大而全的噱头，专门针对具体高频痛点下手\n"
        f"3️⃣ 实用启发：信息差就是效率差，点右上角「✨ Gemini 精读原文润色」可一键基于原网页全文重写这篇笔记！\n\n"
        f"📌 感兴趣直接搜名字「{item['name']}」就能找到（纯技术分享无广，0外链）。\n\n"
        f"#AI工具 #效率神器 #信息差 #{cat_hash}{topic_hash}"
    )

    video_title = f"{xhs_title} #AI视频 #自媒体工具 #{cat_hash}{topic_hash}"
    video_script = (
        f"【前3秒钩子 · 画面放原网页实测截图】\n"
        f"“今天在 {item['source']} 挖到一个热度飙得很快的新东西——《{display_title}》，三十秒给你讲明白它猛在哪。”\n\n"
        f"【中间20秒核心拆解】\n"
        f"“它最聪明的地方就一件事：{zh_summary}。目前社区反馈非常猛（{item['metric']}），很多一线开发者都在试它的落地玩法。”\n\n"
        f"【结尾5秒互动】\n"
        f"“你觉得这个路子能成吗？怕忘的先点个收藏，每天带你跨语种扒全球一手技术与搞钱情报！”"
    )

    article_md = (
        f"### 【{dir_label} · {cat_label}】{display_title}（{item['source']} {item['metric']}）\n\n"
        f"- **核心摘要**：{zh_summary}。\n"
        f"- **来源与热度**：{item['source']} · {item['meta']}\n"
        f"- **跨市场观察**：{'海外社区刚跑出来的新切口，非常适合国内开发者与创业者提前对标参考。' if direction == 'global_to_cn' else '国内开发者生态跑出的高频实践，编译出海发在 X 与 Reddit 极易获得海外技术圈高赞互动。'}\n"
        f"- **检索词**：`{item['full_name']}`"
    )

    geek_post = (
        f"【{cat_label}】{display_title}（{item['source']} · {item['metric']}）\n\n"
        f"{zh_summary}。\n"
        f"原题：{item['full_name']}\n\n"
        f"大家怎么看这个切入点？"
    )

    if direction == "cn_to_global":
        x_en = (
            f"Spotted this trending in China's tech/indie community ({item['source']}) today 👀\n\n"
            f"{en_title}\n\n"
            f"→ {truncate_text(en_summary, 130)}\n\n"
            f"• {item['en_metric']}\n"
            f"• Rare early look before it hits English feeds\n\n"
            f"Original source:\n{item['url']}"
        )
        threads_en = (
            f"Interesting signal out of China's dev/maker scene today ⚡\n\n"
            f"{en_title}\n\n"
            f"{truncate_text(en_summary, 140)}\n"
            f"({item['en_metric']})\n\n"
            f"Curious if anyone here is building something similar?\n{item['url']}"
        )
        reddit_title = f"[From China's dev community] {en_title}"[:140]
        reddit_body = (
            f"Came across this trending on **{item['source']}** ({item['en_metric']}) and translated the core idea since it hasn't hit English feeds yet:\n\n"
            f"**Title:** {en_title}\n\n"
            f"**What it's about:** {en_summary}\n\n"
            f"**Original link (Chinese):** {item['url']}\n\n"
            f"Thought `{subreddit}` might find the approach interesting—how does this compare to your current stack?"
        )
    else:
        x_en = (
            f"Caught {en_title} gaining traction on {item['source']} today 👀\n\n"
            f"{truncate_text(en_summary, 150)}\n\n"
            f"• {item['en_metric']}\n"
            f"• Clean focus on real workflow leverage\n\n"
            f"Link:\n{item['url']}"
        )
        threads_en = (
            f"Worth a look from {item['source']} today ({item['en_metric']}) ⚡\n\n"
            f"{en_title}\n\n"
            f"{truncate_text(en_summary, 140)}\n\n"
            f"{item['url']}"
        )
        reddit_title = f"{en_title}"[:140]
        reddit_body = (
            f"Saw **{en_title}** trending on {item['source']} ({item['en_metric']}) and thought `{subreddit}` might find it relevant.\n\n"
            f"**Overview:** {en_summary}\n\n"
            f"**Link:** {item['url']}\n\n"
            f"Anyone tested this in production yet?"
        )

    domain = urllib.parse.urlparse(item["url"]).netloc.replace("www.", "").lower()
    aff_q = f'site:{domain} OR "{en_title[:30]}" affiliate program' if (domain and domain not in AGGREGATOR_HOSTS) else f'"{item["name"]}" affiliate OR partner program'

    item.update({
        "id": f"item-{rank}",
        "dir_label": dir_label,
        "cat_label": cat_label,
        "default_tab": default_tab,
        "author_hint": author_hint,
        "human_note": item.get("human_note") or "",
        "zh_title": zh_title,
        "zh_summary": zh_summary,
        "en_title": en_title,
        "en_summary": en_summary,
        "display_title": display_title,
        "subreddit": subreddit,
        "aff_url": f"https://www.google.com/search?q={urllib.parse.quote(aff_q)}",
        "footer_url": (domain + urllib.parse.urlparse(item["url"]).path.rstrip("/"))[:30],
        "hero_image": item.get("hero_image") or "",
        "local_hero": item.get("local_hero") or "",
        "excerpt": item.get("excerpt") or "",
        "ai_polished": bool(item.get("ai_polished")),
        "card_lang": card_lang,
        "card_kicker": card_kicker,
        "card_headline": card_headline,
        "card_body": card_body,
        "card_bullets": card_bullets,
        "xhs_title": xhs_title,
        "xhs_body": xhs_body,
        "video_title": video_title,
        "video_script": video_script,
        "article_md": article_md,
        "geek_post": geek_post,
        "x_en": x_en,
        "threads_en": threads_en,
        "reddit_title": reddit_title,
        "reddit_body": reddit_body,
    })
    return item


def build_roundup_markdown(items: list[dict], title_label: str) -> str:
    g2c = [it for it in items if it.get("direction") == "global_to_cn"]
    c2g = [it for it in items if it.get("direction") == "cn_to_global"]
    parts = [f"# 全球双向科技与搞钱情报日报（{title_label}）\n"]
    if g2c:
        parts.append("## 一、🌍 → 🇨🇳 海外热榜搬国内（硅谷新品与搞钱案例）\n")
        parts.extend(it["article_md"] + "\n" for it in g2c)
    if c2g:
        parts.append("\n## 二、🇨🇳 → 🌍 国内极客搬海外（出海英文 X / Reddit 高潜素材）\n")
        parts.extend(it["article_md"] + "\n" for it in c2g)
    return "\n".join(parts)


def select_balanced_bidirectional(raw_items: list[dict], limit_per_dir: int = 8) -> tuple[list[dict], list[str]]:
    seen_urls: set[str] = set()
    blocked: list[str] = []
    g2c, c2g = [], []

    for it in sorted(raw_items, key=lambda x: x.get("raw_score", 0), reverse=True):
        u = (it.get("url") or "").rstrip("/").lower()
        if not u or u in seen_urls:
            continue
        seen_urls.add(u)
        ok, reason = check_compliance(it)
        if not ok:
            blocked.append(f"{it.get('name', 'item')} ({reason})")
            continue
        if it.get("direction") == "cn_to_global":
            c2g.append(it)
        else:
            g2c.append(it)

    g2c, c2g = g2c[:limit_per_dir], c2g[:limit_per_dir]
    merged: list[dict] = []
    for i in range(max(len(g2c), len(c2g))):
        if i < len(g2c):
            merged.append(g2c[i])
        if i < len(c2g):
            merged.append(c2g[i])
    return merged, blocked


# ==============================================================================
# MASTER-DETAIL STUDIO UI (Gemini Polish + 3 Magazine Screenshot Card Styles)
# ==============================================================================

def render_studio_html(payload: dict) -> str:
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    date_str = html.escape(payload.get("date", ""))

    return f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>CrossFlow · 自媒体跨语种爆款工作台 ({date_str})</title>
  <style>
    :root {{
      --bg: #090b10;
      --surface: #10131a;
      --elevated: #161a24;
      --line: #212634;
      --line-strong: #2f374a;
      --fg: #f3f4f6;
      --fg-2: #9ca3af;
      --fg-3: #6b7280;
      --teal: #14b8a6;
      --amber: #f59e0b;
      --accent: #38bdf8;
      --sparkle: #a78bfa;
      --radius: 10px;
      --target-size: 24px;
      --icon-check: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='3.5' stroke-linecap='round' stroke-linejoin='round'><polyline points='20 6 9 17 4 12'></polyline></svg>");
    }}
    @media (pointer: coarse) {{
      :root {{ --target-size: 44px; }}
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ height: 100%; margin: 0; background: var(--bg); color: var(--fg); }}
    body {{
      font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Inter", "PingFang SC", "Segoe UI", sans-serif;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      overflow-wrap: break-word;
    }}
    :where(a, code) {{ overflow-wrap: anywhere; }}
    @media (max-width: 860px) {{
      html {{ scroll-padding-bottom: calc(3.8rem + env(safe-area-inset-bottom, 0px)); }}
      body {{ height: auto; min-height: 100%; overflow: auto; padding-bottom: calc(3.6rem + env(safe-area-inset-bottom, 0px)); }}
    }}
    h1, h2, h3 {{ text-wrap: balance; margin: 0; font-weight: 600; letter-spacing: -0.01em; }}
    p, li {{ text-wrap: pretty; margin: 0; }}
    .visually-hidden {{
      position: absolute; clip-path: inset(50%); overflow: hidden;
      width: 1px; height: 1px; margin: -1px; padding: 0; border: 0; white-space: nowrap;
    }}

    /* --- 1. Top Studio Bar --- */
    .topbar {{
      flex: none;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem 1.25rem;
      padding: 0.6rem 1.25rem;
      background: var(--surface);
      border-bottom: 1px solid var(--line);
    }}
    .brand {{ display: flex; align-items: center; gap: 0.6rem; }}
    .brand-dot {{ width: 9px; height: 9px; border-radius: 50%; background: var(--teal); box-shadow: 0 0 10px var(--teal); }}
    .brand h1 {{ font-size: 0.96rem; font-weight: 650; }}
    .brand-sub {{ color: var(--fg-3); font-size: 0.78rem; font-variant-numeric: tabular-nums; }}

    search {{ flex: 1; max-width: 500px; min-width: 240px; }}
    .topic-form {{ display: flex; align-items: center; gap: 0.45rem; }}
    .topic-label {{ font-size: 0.78rem; color: var(--fg-2); font-weight: 500; white-space: nowrap; }}
    .topic-input {{
      flex: 1; min-width: 0; min-height: 34px; padding: 0.34rem 0.7rem;
      background: var(--bg); color: var(--fg); border: 1px solid var(--line-strong);
      border-radius: 8px; font: inherit; font-size: max(0.85rem, 14px);
    }}
    .topic-input::placeholder {{ color: var(--fg-3); }}

    .top-actions {{ display: flex; align-items: center; gap: 0.45rem; flex-wrap: wrap; }}
    .day-select {{
      min-height: 32px; padding: 0.28rem 0.55rem; background: var(--bg); color: var(--fg-2);
      border: 1px solid var(--line); border-radius: 8px; font: inherit; font-size: 0.79rem;
    }}

    /* Inline Gemini & Monetization Config Bar */
    .ai-config-bar {{
      flex: none;
      padding: 0.7rem 1.25rem;
      background: #131722;
      border-bottom: 1px solid var(--line-strong);
    }}
    .ai-config-bar[hidden] {{ display: none; }}
    .ai-config-form {{
      display: flex; flex-direction: column; gap: 0.65rem; max-width: 1120px;
    }}
    .ai-config-row {{
      display: flex; flex-wrap: wrap; align-items: center; gap: 0.6rem;
    }}
    .ai-config-row label, .monetize-grid label {{ font-size: 0.77rem; color: var(--fg-2); font-weight: 500; }}
    .ai-key-input {{
      flex: 1; min-width: 220px; min-height: 34px; padding: 0.32rem 0.65rem;
      background: var(--bg); color: var(--fg); border: 1px solid var(--line-strong);
      border-radius: 7px; font: 0.82rem ui-monospace, SFMono-Regular, Menlo, monospace;
    }}
    .monetize-grid {{
      display: grid; grid-template-columns: 1.35fr 1fr 1fr; gap: 0.65rem; align-items: start;
    }}
    @media (max-width: 860px) {{ .monetize-grid {{ grid-template-columns: 1fr; }} }}
    .monetize-field {{ display: flex; flex-direction: column; gap: 0.24rem; }}
    .monetize-field textarea, .monetize-field input {{
      font-size: 0.8rem; padding: 0.4rem 0.6rem; min-height: 34px;
    }}

    /* --- 2. Subbar --- */
    .subbar {{
      flex: none;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.55rem 1rem;
      padding: 0.48rem 1.25rem;
      background: var(--bg);
      border-bottom: 1px solid var(--line);
    }}
    [role="toolbar"] {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.45rem; }}
    [role="toolbar"] [role="group"] {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem; }}
    .sep {{ width: 1px; height: 16px; border-left: 1px solid var(--line-strong); margin: 0 0.2rem; }}
    .pill-btn {{
      min-inline-size: 24px; min-block-size: 30px; padding: 0.22rem 0.65rem;
      border-radius: 7px; border: 1px solid transparent; background: transparent;
      color: var(--fg-2); font: inherit; font-size: 0.79rem; font-weight: 500;
      cursor: pointer; white-space: nowrap; font-variant-numeric: tabular-nums;
    }}
    .pill-btn[aria-pressed="true"] {{ background: var(--elevated); color: var(--fg); border-color: var(--line-strong); }}
    @media (forced-colors: active) {{ .pill-btn[aria-pressed="true"] {{ border-color: Highlight; color: Highlight; }} }}

    .topic-saved {{ display: flex; align-items: center; gap: 0.35rem; flex-wrap: wrap; }}
    .topic-tag, .quick-topic-btn {{
      display: inline-flex; align-items: center; gap: 0.28rem; min-block-size: 26px; padding: 0.16rem 0.58rem;
      border-radius: 999px; background: var(--surface); border: 1px solid var(--line-strong);
      color: var(--fg-2); font: inherit; font-size: 0.75rem; cursor: pointer; white-space: nowrap;
    }}
    .quick-topic-btn {{ border-style: dashed; color: #cbd5e1; }}
    .topic-tag[aria-current="true"], .quick-topic-btn[aria-current="true"] {{
      border-style: solid; border-color: var(--accent); color: var(--accent); background: rgba(56, 189, 248, 0.1);
    }}
    .quota-badge {{
      font-size: 0.74rem; padding: 0.16rem 0.55rem; border-radius: 6px;
      border: 1px solid var(--line); color: var(--fg-2); font-variant-numeric: tabular-nums; white-space: nowrap;
    }}
    .quota-badge[data-warn="true"] {{ border-color: var(--amber); color: var(--amber); }}
    .status-line {{ font-size: 0.77rem; color: var(--teal); min-height: 1.1em; }}

    /* --- 3. Master-Detail Split Workspace --- */
    .workspace {{
      flex: 1; min-height: 0; display: grid; grid-template-columns: 370px minmax(0, 1fr);
    }}
    @media (max-width: 860px) {{ .workspace {{ grid-template-columns: 1fr; }} }}

    .feed-pane {{ border-right: 1px solid var(--line); overflow-y: auto; background: var(--bg); display: flex; flex-direction: column; }}
    @media (max-width: 860px) {{
      html {{ scroll-padding-bottom: calc(4.25rem + env(safe-area-inset-bottom, 0px)); }}
      .feed-pane {{
        border-right: none;
        padding-bottom: calc(4.25rem + env(safe-area-inset-bottom, 0px));
        scroll-padding-bottom: calc(4.25rem + env(safe-area-inset-bottom, 0px));
      }}
      .detail-pane {{
        padding-bottom: calc(5rem + env(safe-area-inset-bottom, 0px));
        scroll-padding-bottom: calc(4.25rem + env(safe-area-inset-bottom, 0px));
      }}
      body[data-mobile-pane="detail"] .feed-pane {{ display: none; }}
      body[data-mobile-pane="feed"] .detail-pane {{ display: none; }}
    }}
    .mobile-tabbar {{ display: none; }}
    @media (max-width: 860px) {{
      .mobile-tabbar {{
        position: fixed; left: 0; right: 0; bottom: 0; z-index: 30;
        display: grid; grid-template-columns: 1fr 1fr; gap: 0.4rem;
        padding: 0.45rem max(0.75rem, env(safe-area-inset-right, 0px)) max(0.55rem, env(safe-area-inset-bottom, 0px)) max(0.75rem, env(safe-area-inset-left, 0px));
        background: rgba(16, 19, 26, 0.96); border-top: 1px solid var(--line-strong); backdrop-filter: blur(8px);
      }}
      .mobile-tabbar button {{ min-block-size: 40px; font-weight: 600; }}
    }}

    /* Native Modal Teleprompter Dialog */
    dialog:modal {{
      overscroll-behavior: contain;
    }}
    dialog::backdrop {{
      overflow: hidden;
      overscroll-behavior: contain;
      background-color: rgba(0, 0, 0, 0.82);
      backdrop-filter: blur(4px);
    }}
    #teleprompter-dialog {{
      width: min(860px, 94vw);
      height: min(82vh, 720px);
      margin: auto;
      padding: 0;
      background: #07090e;
      color: #f8fafc;
      border: 1px solid var(--line-strong);
      border-radius: 14px;
    }}
    #teleprompter-dialog[open] {{
      display: flex;
      flex-direction: column;
    }}
    .tp-header {{
      flex: none; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 0.5rem; padding: 0.75rem 1rem; background: var(--surface); border-bottom: 1px solid var(--line);
    }}
    .tp-header h1 {{ font-size: 0.95rem; font-weight: 650; }}
    .tp-controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.45rem; }}
    .tp-stage {{
      position: relative; flex: 1; min-height: 0; overflow-y: auto;
      padding: 28vh 2.2rem 42vh; scroll-behavior: auto; overscroll-behavior: contain;
    }}
    .tp-stage[data-mirror="true"] {{ transform: scaleX(-1); }}
    .tp-eyeline {{
      position: sticky; top: 18%; left: 0; right: 0; height: 3px;
      background: rgba(20, 184, 166, 0.45); pointer-events: none; margin-bottom: -3px;
    }}
    .tp-text {{
      font-size: var(--tp-font-size, 2rem); font-weight: 650; line-height: 1.72;
      white-space: pre-wrap; color: #f8fafc; max-width: 680px; margin: 0 auto;
    }}
    .batch-bar {{
      position: sticky; top: 0; z-index: 5;
      display: flex; align-items: center; justify-content: space-between; gap: 0.35rem;
      padding: 0.48rem 0.75rem; background: rgba(16, 19, 26, 0.96);
      border-bottom: 1px solid var(--line-strong); backdrop-filter: blur(6px);
    }}
    .batch-bar-left, .batch-bar-right {{ display: flex; align-items: center; gap: 0.35rem; }}
    .feed-entry {{
      display: flex; align-items: stretch; border-bottom: 1px solid var(--line);
    }}
    .feed-entry[data-active="true"] {{ background: var(--surface); box-shadow: inset 3px 0 0 var(--accent); }}
    .feed-entry[data-picked="true"] {{ background: rgba(20, 184, 166, 0.05); }}
    .feed-entry[data-done="true"] .feed-title {{ opacity: 0.45; text-decoration: line-through; }}
    .pick-label {{
      flex: none; display: inline-flex; align-items: center; justify-content: center;
      min-inline-size: 38px; min-block-size: 44px; padding-inline-start: 0.35rem; cursor: pointer;
    }}
    .checkbox-custom {{
      --checkbox-size: 1.12em;
      --checkbox-icon-size: 0.72em;
      appearance: none;
      display: inline-grid;
      place-content: center;
      inline-size: var(--checkbox-size);
      aspect-ratio: 1;
      margin: 0;
      border: 1.75px solid var(--line-strong);
      border-radius: 4px;
      background: var(--bg);
      color: var(--teal);
      cursor: pointer;
    }}
    .checkbox-custom::before {{
      content: "";
      inline-size: var(--checkbox-icon-size);
      aspect-ratio: 1;
      background-color: currentColor;
      -webkit-mask: var(--checkbox-icon) no-repeat center / contain;
      mask: var(--checkbox-icon) no-repeat center / contain;
      scale: 0;
    }}
    @media (prefers-reduced-motion: no-preference) {{
      .checkbox-custom::before {{ transition: scale 140ms ease; }}
    }}
    @media (forced-colors: active) {{
      .checkbox-custom::before {{ background-color: CanvasText; }}
    }}
    .checkbox-custom:checked {{
      --checkbox-icon: var(--icon-check);
      border-color: var(--teal);
      background: rgba(20, 184, 166, 0.16);
    }}
    .checkbox-custom:checked::before {{ scale: 1; }}
    .feed-item {{
      flex: 1; min-width: 0; text-align: left; display: flex; flex-direction: column; gap: 0.28rem;
      padding: 0.76rem 0.95rem 0.76rem 0.25rem; background: transparent; border: none;
      color: inherit; font: inherit; cursor: pointer;
    }}
    .feed-row-top {{
      display: flex; align-items: center; justify-content: space-between; gap: 0.4rem;
      font-size: 0.72rem; color: var(--fg-3); font-variant-numeric: tabular-nums;
    }}
    .dir-tag {{ display: inline-flex; align-items: center; gap: 0.25rem; font-weight: 600; font-size: 0.72rem; }}
    .dir-g2c {{ color: var(--teal); }}
    .dir-c2g {{ color: var(--amber); }}
    .ai-badge {{ color: var(--sparkle); font-weight: 600; font-size: 0.71rem; }}
    .aff-badge {{ color: #34d399; font-weight: 600; font-size: 0.71rem; }}
    .img-dot {{ color: var(--accent); font-size: 0.71rem; }}
    .feed-title {{
      font-size: 0.88rem; font-weight: 600; color: var(--fg); line-height: 1.38;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
    }}
    .feed-sub {{ font-size: 0.75rem; color: var(--fg-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .empty-feed {{ padding: 2.5rem 1.25rem; text-align: center; color: var(--fg-3); font-size: 0.85rem; }}

    /* Right Detail Studio */
    .detail-pane {{ overflow-y: auto; padding: 1.25rem 1.7rem 3rem; background: var(--surface); }}
    .detail-inner {{ max-width: 900px; margin: 0 auto; display: flex; flex-direction: column; gap: 1rem; }}

    .detail-head {{
      display: flex; justify-content: space-between; align-items: flex-start;
      gap: 1.2rem; padding-bottom: 1rem; border-bottom: 1px solid var(--line);
    }}
    @media (max-width: 680px) {{ .detail-head {{ flex-direction: column; }} }}
    .head-main {{ flex: 1; min-width: 0; }}
    .eyebrow {{
      display: flex; align-items: center; gap: 0.5rem; flex-wrap: wrap;
      font-size: 0.75rem; color: var(--fg-2); margin-bottom: 0.4rem;
    }}
    .detail-title {{ font-size: 1.3rem; line-height: 1.32; margin-bottom: 0.42rem; }}
    .detail-summary {{ color: #d1d5db; font-size: 0.9rem; margin-bottom: 0.28rem; }}
    .detail-orig {{ color: var(--fg-3); font-size: 0.79rem; margin-bottom: 0.75rem; }}
    .meta-actions {{ display: flex; align-items: center; gap: 0.45rem; flex-wrap: wrap; }}

    /* Compact Visual Poster Studio Widget */
    .mini-card-box {{
      flex: none;
      display: flex;
      flex-direction: column;
      gap: 0.45rem;
      padding: 0.6rem;
      background: var(--bg);
      border: 1px solid var(--line);
      border-radius: var(--radius);
    }}
    .style-pills {{ display: flex; gap: 0.25rem; }}
    .style-pill {{
      flex: 1; min-inline-size: 24px; min-block-size: 24px; padding: 0.14rem 0.42rem;
      border-radius: 5px; border: 1px solid var(--line); background: transparent;
      color: var(--fg-2); font: inherit; font-size: 0.71rem; cursor: pointer;
    }}
    .style-pill[aria-pressed="true"] {{ background: var(--elevated); color: var(--fg); border-color: var(--accent); }}
    .mini-card-main {{ display: flex; align-items: flex-start; gap: 0.6rem; }}
    .poster-canvas {{
      width: 68px;
      height: 91px;
      border-radius: 5px;
      border: 1px solid var(--line-strong);
      cursor: zoom-in;
      display: block;
      flex: none;
      background: #111;
    }}
    .poster-canvas.is-zoomed {{ width: 225px; height: 300px; cursor: zoom-out; }}
    .mini-card-btns {{ display: flex; flex-direction: column; gap: 0.32rem; }}

    .card-editor-drawer {{
      padding: 0.75rem 0.9rem; background: var(--bg); border: 1px solid var(--line);
      border-radius: var(--radius); display: grid; grid-template-columns: 1fr 1.5fr; gap: 0.75rem;
    }}
    .card-editor-drawer[hidden] {{ display: none; }}
    @media (max-width: 640px) {{ .card-editor-drawer {{ grid-template-columns: 1fr; }} }}

    /* Multi-Slide Roundup Contact Sheet & Thread List */
    .roundup-box {{
      padding: 0.75rem 0.9rem; background: var(--bg); border: 1px solid var(--line);
      border-radius: var(--radius); display: flex; flex-direction: column; gap: 0.6rem;
    }}
    .roundup-strip {{
      display: flex; gap: 0.65rem; overflow-x: auto; padding-bottom: 0.3rem;
      overscroll-behavior-x: contain; touch-action: manipulation;
    }}
    .roundup-tile {{
      flex: none; display: flex; flex-direction: column; align-items: center; gap: 0.3rem;
    }}
    .roundup-tile .poster-canvas {{ width: 74px; height: 99px; }}
    .roundup-tile .poster-canvas.is-zoomed {{ width: 225px; height: 300px; }}
    .roundup-tile-label {{
      max-width: 84px; font-size: 0.7rem; color: var(--fg-2);
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: center;
    }}
    .thread-list {{ display: flex; flex-direction: column; gap: 0.55rem; }}
    .thread-row {{
      display: flex; flex-direction: column; gap: 0.32rem;
      padding: 0.6rem 0.75rem; background: var(--bg); border: 1px solid var(--line); border-radius: 8px;
    }}

    /* Anti-Homogenization Human Verdict Bar */
    .human-bar {{
      display: flex; flex-direction: column; gap: 0.38rem;
      padding: 0.65rem 0.85rem; background: var(--bg);
      border: 1px solid rgba(20, 184, 166, 0.32); border-radius: var(--radius);
    }}
    .human-bar-top {{ display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 0.4rem; }}
    .human-bar-top label {{ font-size: 0.78rem; font-weight: 600; color: var(--teal); }}
    .human-chips {{ display: flex; flex-wrap: wrap; gap: 0.3rem; }}
    .human-chip {{
      min-inline-size: 24px; min-block-size: 24px; padding: 0.12rem 0.48rem;
      border-radius: 999px; border: 1px solid var(--line-strong); background: var(--surface);
      color: var(--fg-2); font: inherit; font-size: 0.72rem; cursor: pointer;
    }}
    .human-row {{ display: flex; gap: 0.45rem; align-items: center; }}
    @media (max-width: 640px) {{ .human-row {{ flex-direction: column; align-items: stretch; }} }}

    /* Tabs */
    .tablist {{
      display: flex; overflow-x: auto; scrollbar-width: none;
      scroll-snap-type: inline proximity; border-bottom: 1px solid var(--line); gap: 0.2rem;
    }}
    .tablist::-webkit-scrollbar {{ display: none; }}
    .plat-tab {{
      flex: none; scroll-snap-align: start; position: relative;
      min-inline-size: 24px; min-block-size: 38px; padding: 0.48rem 0.76rem;
      background: transparent; border: none; color: var(--fg-2);
      font: inherit; font-size: 0.83rem; font-weight: 500; cursor: pointer; white-space: nowrap;
    }}
    .plat-tab-core {{ color: #e5e7eb; font-weight: 600; }}
    .plat-tab-sec {{ color: var(--fg-3); font-size: 0.78rem; }}
    .plat-tab-divider {{ border-inline-start: 1px solid var(--line); margin-inline-start: 0.3rem; padding-inline-start: 0.85rem; }}
    .plat-tab[aria-selected="true"] {{ color: var(--fg); }}
    .plat-tab[aria-selected="true"]::after {{
      content: ""; position: absolute; inset: auto 0 0; border-block-end: 2px solid var(--accent);
    }}
    .panels-stack {{ display: block; }}
    .panels-stack > [role="tabpanel"][hidden] {{ pointer-events: none; }}
    .panel-body {{ padding-top: 0.88rem; display: flex; flex-direction: column; gap: 0.72rem; }}

    .panel-toolbar {{ display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem; }}
    .panel-tag {{ font-size: 0.78rem; color: var(--fg-2); }}
    .field-group {{ display: flex; flex-direction: column; gap: 0.28rem; }}
    .field-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; }}
    .field-head label {{ font-size: 0.78rem; color: var(--fg-2); font-weight: 500; }}
    .text-input, textarea {{
      width: 100%; background: var(--bg); color: var(--fg); border: 1px solid var(--line);
      border-radius: 8px; padding: 0.58rem 0.75rem; font: inherit;
      font-size: max(0.88rem, 14px); line-height: 1.58;
    }}
    textarea {{ resize: vertical; }}

    /* Buttons */
    .btn {{
      display: inline-flex; align-items: center; justify-content: center; gap: 0.32rem;
      min-inline-size: 24px; min-block-size: 32px; padding: 0.32rem 0.7rem;
      border-radius: 7px; border: 1px solid var(--line-strong); background: var(--elevated);
      color: var(--fg); font: inherit; font-size: 0.78rem; font-weight: 500;
      text-decoration: none; cursor: pointer; white-space: nowrap; user-select: none;
    }}
    .btn-accent {{ background: var(--fg); color: #090b10; border-color: transparent; font-weight: 600; }}
    .btn-gemini {{
      background: linear-gradient(135deg, rgba(167, 139, 250, 0.2), rgba(56, 189, 248, 0.2));
      border-color: rgba(167, 139, 250, 0.55); color: #e9d5ff; font-weight: 600;
    }}
    .btn-ghost {{ background: transparent; border-color: var(--line); color: var(--fg-2); }}
    .btn[aria-pressed="true"] {{ border-color: var(--teal); color: var(--teal); background: rgba(20, 184, 166, 0.1); }}
    .btn[aria-disabled="true"] {{ opacity: 0.55; cursor: wait; }}

    @media (hover: hover) {{
      .btn:hover {{ border-color: #4b5563; }}
      .btn-accent:hover {{ opacity: 0.9; }}
      .btn-gemini:hover {{ border-color: #c4b5fd; color: #fff; }}
      .feed-entry:hover {{ background: rgba(255, 255, 255, 0.025); }}
      .pill-btn:hover, .plat-tab:hover {{ color: var(--fg); }}
    }}
    :is(.btn, .pill-btn, .style-pill, .plat-tab, .feed-item, .checkbox-custom, .topic-input, .ai-key-input, .text-input, textarea, .day-select, .topic-tag, .quick-topic-btn, .human-chip):focus-visible {{
      outline: 2px solid var(--accent); outline-offset: 2px;
    }}

    .copy {{ position: relative; display: inline-flex; align-items: center; }}
    .copy-button[data-copied] {{ border-color: var(--teal); color: var(--teal); }}
    .copy-button[data-failed] {{ border-color: #ef4444; color: #fca5a5; }}
    .tip {{
      position: absolute; inset-block-end: calc(100% + 0.3rem); inset-inline-end: 0; z-index: 20;
      white-space: nowrap; font-size: 0.73rem; padding: 0.16rem 0.45rem; border-radius: 5px;
      background: #0f766e; color: #ccfbf1; opacity: 0; pointer-events: none;
    }}
    @media (prefers-reduced-motion: no-preference) {{ .tip {{ transition: opacity .14s; }} }}
    .copy-button[data-failed] + .tip {{ background: #7f1d1d; color: #fecaca; }}
    .copy-button[data-copied] + .tip, .copy-button[data-failed] + .tip {{ opacity: 1; }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <span class="brand-dot" aria-hidden="true"></span>
      <h1>CrossFlow</h1>
      <span class="brand-sub" id="dataset-label">AI视频与自媒体专版 · {date_str}</span>
    </div>

    <search>
      <form id="topic-form" class="topic-form" action="/api/hunt" method="POST">
        <label for="topic-q" class="topic-label">垂直深挖</label>
        <input type="search" id="topic-q" name="topic" class="topic-input"
               placeholder="搜细分痛点（如：短剧分镜、配音克隆、字幕翻译、小红书图文）"
               autocorrect="off" autocapitalize="none" spellcheck="false" enterkeyhint="search" required>
        <button type="submit" id="topic-submit" class="btn btn-accent">双向抓取</button>
      </form>
    </search>

    <div class="top-actions">
      <span id="global-status" class="status-line" role="status"></span>
      <span id="daily-quota-pill" class="quota-badge" title="单兵铁律：每个平台只养1个精品号，每天精发1篇防降权">今日已发 0 篇</span>
      <label for="persona-select" class="visually-hidden">博主赛道人设</label>
      <select id="persona-select" class="day-select" title="切换你的自媒体博主人设：一键抓源词、标签与 Gemini 改写口吻自动同步">
        <option value="ai_video">🎭 人设：AI视频与自媒体</option>
        <option value="biz_money">🎭 人设：商业搞钱与副业</option>
        <option value="office_eff">🎭 人设：职场打工人提效</option>
        <option value="design_art">🎭 人设：设计美学与创意</option>
        <option value="ecom_global">🎭 人设：跨境出海与独立站</option>
        <option value="custom">✏️ 自定义专属人设…</option>
      </select>
      <button type="button" id="btn-ai-settings" class="btn btn-gemini" aria-expanded="false" aria-controls="ai-config-bar">✦ Gemini / 变现设置</button>
      <textarea id="roundup-md" class="visually-hidden" readonly aria-hidden="true"></textarea>
      <span class="copy">
        <button type="button" class="btn copy-button" command="--copy" commandfor="roundup-md">复制合集长文</button>
        <span class="tip" role="status"></span>
      </span>
      <label for="day-select" class="visually-hidden">历史日期</label>
      <select id="day-select" class="day-select">
        <option value="{date_str}">{date_str}</option>
      </select>
      <button type="button" id="btn-refresh" class="btn btn-ghost">刷新榜单</button>
    </div>
  </header>

  <section id="ai-config-bar" class="ai-config-bar" hidden aria-label="Gemini 与带货变现配置">
    <form id="ai-config-form" class="ai-config-form" action="/api/config" method="POST">
      <div class="ai-config-row">
        <label for="gemini-key-input">Gemini API Key</label>
        <input type="password" id="gemini-key-input" name="gemini_api_key" class="ai-key-input"
               placeholder="粘贴 AIza... 开头的 Gemini Key（留空则仅保存下方带货规则）"
               autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false">
        <button type="button" id="btn-unmask-key" class="btn btn-ghost" aria-pressed="false">显示</button>
        <label for="gemini-model-select">模型</label>
        <select id="gemini-model-select" name="gemini_model" class="day-select">
          <option value="gemini-2.5-flash">gemini-2.5-flash (推荐·快且省)</option>
          <option value="gemini-2.5-pro">gemini-2.5-pro (深度长文)</option>
          <option value="gemini-2.0-flash">gemini-2.0-flash</option>
        </select>
        <button type="submit" id="btn-save-ai" class="btn btn-accent">保存配置</button>
      </div>
      <div class="monetize-grid">
        <div class="monetize-field">
          <label for="aff-rules-input">专属带货链接表（每行：关键词 = 推广链接，命中自动替换海外推文链接）</label>
          <textarea id="aff-rules-input" name="affiliate_rules" rows="2"
                    autocorrect="off" autocapitalize="none" spellcheck="false"
                    placeholder="例：cursor = https://cursor.com/?ref=you"></textarea>
        </div>
        <div class="monetize-field">
          <label for="global-cta-input">海外 X / Threads 结尾固定引流签名（可选）</label>
          <input type="text" id="global-cta-input" name="global_cta" class="text-input"
                 placeholder="例：Follow for daily global AI & China tech signals ⚡">
        </div>
        <div class="monetize-field">
          <label for="cn-cta-input">国内小红书 / 即刻结尾引流钩子（自动去外链防限流）</label>
          <input type="text" id="cn-cta-input" name="cn_cta" class="text-input"
                 placeholder="例：每天跨语种扒全球一手神器，主页置顶有工具合集">
        </div>
      </div>
      <div class="monetize-field">
        <label for="custom-persona-input">自定义博主人设与读者定位（当上方选择「✏️ 自定义专属人设」时生效，保存于本机浏览器）</label>
        <input type="text" id="custom-persona-input" name="custom_persona" class="text-input"
               placeholder="例：我是专注宝妈副业与儿童绘本AI制作的博主，语气亲切接地气，重点讲零代码上手与带娃省时间">
      </div>
    </form>
  </section>

  <section class="subbar" aria-label="双向筛选与话题切换">
    <div role="toolbar" focusgroup="toolbar wrap" aria-label="搬运方向与分类筛选">
      <div role="group" aria-label="搬运方向">
        <button type="button" class="pill-btn" data-dir="all" aria-pressed="true" id="dir-all">全部双向</button>
        <button type="button" class="pill-btn" data-dir="global_to_cn" aria-pressed="false" id="dir-g2c">🌍→🇨🇳 抓国外·发国内</button>
        <button type="button" class="pill-btn" data-dir="cn_to_global" aria-pressed="false" id="dir-c2g">🇨🇳→🌍 抓国内·发海外</button>
      </div>
      <span class="sep" role="separator" aria-orientation="vertical"></span>
      <div role="group" aria-label="内容分类">
        <button type="button" class="pill-btn" data-cat="all" aria-pressed="true">全部</button>
        <button type="button" class="pill-btn" data-cat="creator" aria-pressed="false">🎬 视频与自媒体 ★</button>
        <button type="button" class="pill-btn" data-cat="workflow" aria-pressed="false">AI工作流</button>
        <button type="button" class="pill-btn" data-cat="indie" aria-pressed="false">一人搞钱拆解</button>
        <button type="button" class="pill-btn" data-cat="tools" aria-pressed="false">开源神器</button>
      </div>
    </div>

    <div class="topic-saved" aria-label="垂直赛道一键抓源与囤稿箱">
      <span id="persona-quick-pills" style="display:inline-flex;gap:0.35rem;flex-wrap:wrap"></span>
      <button type="button" class="topic-tag" id="btn-backlog-ds" aria-current="false" title="好素材先囤起来，每天取1篇发防刷屏限流">⭐ 待发囤稿箱 (0)</button>
      <span id="saved-topics" style="display:inline-flex;gap:0.35rem;flex-wrap:wrap"></span>
    </div>
  </section>

  <input type="file" id="custom-img-input" accept="image/*" class="visually-hidden" aria-hidden="true" tabindex="-1">

  <dialog id="teleprompter-dialog" closedby="any" aria-labelledby="tp-title">
    <div class="tp-header">
      <h1 id="tp-title">🎥 口播全屏提词器</h1>
      <div class="tp-controls">
        <button type="button" class="btn btn-accent" id="tp-play-btn" autofocus>▶ 开始滚动</button>
        <button type="button" class="btn btn-ghost" id="tp-reset-btn">↺ 重头</button>
        <label for="tp-speed" style="font-size:0.76rem;color:var(--fg-2)">速度</label>
        <select id="tp-speed" class="day-select">
          <option value="0.7">慢速 0.7x</option>
          <option value="1.1" selected>自然 1.0x</option>
          <option value="1.6">快节奏 1.5x</option>
          <option value="2.2">极速 2.0x</option>
        </select>
        <button type="button" class="btn btn-ghost" id="tp-font-inc" title="放大字号">A+</button>
        <button type="button" class="btn btn-ghost" id="tp-font-dec" title="缩小字号">A-</button>
        <button type="button" class="btn btn-ghost" id="tp-mirror-btn" aria-pressed="false">⇄ 镜像</button>
        <form method="dialog" style="margin:0">
          <button type="submit" class="btn">✕ 关闭</button>
        </form>
      </div>
    </div>
    <div class="tp-stage" id="tp-stage" tabindex="0">
      <div class="tp-eyeline" aria-hidden="true"></div>
      <div class="tp-text" id="tp-text"></div>
    </div>
  </dialog>

  <nav class="mobile-tabbar" aria-label="手机端视图切换">
    <button type="button" class="btn" id="mob-tab-feed" aria-pressed="false">📋 选题库</button>
    <button type="button" class="btn btn-accent" id="mob-tab-detail" aria-pressed="true">✍️ 改稿与存图</button>
  </nav>

  <main class="workspace">
    <aside class="feed-pane" id="feed-list" aria-label="选题列表"></aside>

    <section class="detail-pane" id="detail-pane" aria-label="多平台编译与发布工作台">
      <div class="detail-inner" id="detail-inner"></div>
    </section>
  </main>

  <script id="initial-payload" type="application/json">{data_json}</script>
  <script>
    const INITIAL = JSON.parse(document.getElementById('initial-payload').textContent);
    const datasets = new Map([['default', INITIAL]]);
    const heroImgCache = new Map();
    const pickedIds = new Set();
    let currentDatasetKey = 'default';
    let isStaticHost = (
      location.protocol === 'file:' ||
      location.hostname.endsWith('.github.io') ||
      location.hostname.endsWith('.pages.dev') ||
      location.hostname.endsWith('.vercel.app')
    );
    function getLocalStaticCfg() {{
      try {{ return JSON.parse(localStorage.getItem('crossflow_static_cfg') || '{{}}'); }} catch {{ return {{}}; }}
    }}
    function saveLocalStaticCfg(patch) {{
      const next = Object.assign(getLocalStaticCfg(), patch);
      localStorage.setItem('crossflow_static_cfg', JSON.stringify(next));
      return next;
    }}
    let hasGeminiKey = Boolean(INITIAL.has_gemini || getLocalStaticCfg().gemini_api_key);
    let monetizeCfg = Object.assign(
      {{ affiliate_rules: '', global_cta: '', cn_cta: '' }},
      INITIAL.monetize || {{}},
      isStaticHost ? {{
        affiliate_rules: getLocalStaticCfg().affiliate_rules ?? (INITIAL.monetize?.affiliate_rules || ''),
        global_cta: getLocalStaticCfg().global_cta ?? (INITIAL.monetize?.global_cta || ''),
        cn_cta: getLocalStaticCfg().cn_cta ?? (INITIAL.monetize?.cn_cta || ''),
      }} : {{}}
    );
    let state = {{
      dir: 'all',
      cat: 'all',
      mode: 'single', // 'single' | 'roundup'
      selectedId: INITIAL.items[0]?.id || null,
      cardStyle: 'auto', // 'auto' | 'light' | 'notes' | 'dark' | 'cover'
      cardSticker: '',
      personaKey: localStorage.getItem('crossflow_persona') || 'ai_video',
      roundupDraft: null,
      roundupSig: '',
    }};
    document.body.dataset.mobilePane = window.innerWidth <= 860 ? 'feed' : 'detail';

    const PERSONA_PRESETS = {{
      ai_video: {{
        label: 'AI视频与自媒体',
        tags: '#AI视频 #自媒体工具 #效率神器',
        pills: [['🎬 AI视频与短剧', 'AI视频 短剧'], ['🎙️ 配音与字幕', 'TTS 配音 字幕'], ['✍️ 自媒体图文提效', '小红书 自媒体 自动化'], ['💰 一人副业搞钱', '独立开发 副业 SaaS']],
        prompt: '专注「AI视频/短剧/配音字幕/自媒体内容自动化与一人副业提效」的实战测评博主，读者是自媒体创作者与短视频玩家，突出怎么省剪辑时间和会员费。',
      }},
      biz_money: {{
        label: '商业搞钱与副业',
        tags: '#搞钱思路 #一人公司 #副业拆解 #商业思维',
        pills: [['💰 一人公司案例', 'Indie Hacker SaaS'], ['📈 商业变现路子', 'micro saas revenue'], ['🤖 自动化被动收入', 'automation business'], ['🔥 副业新风口', '副业 搞钱 独立开发']],
        prompt: '商业嗅觉敏锐的「一人公司与副业搞钱拆解」博主，不讲枯燥代码，重点拆解它的商业模式、谁在买单、普通人怎么拿来做副业或降本增效。',
      }},
      office_eff: {{
        label: '职场打工人提效',
        tags: '#职场干货 #打工人效率 #办公神器 #早下班技巧',
        pills: [['📊 PPT与文档汇报', 'PPT slide pdf'], ['📝 会议纪要与OCR', 'meeting notes ocr'], ['💻 办公摸鱼利器', 'productivity mac windows'], ['📚 知识库与总结', 'obsidian notion ai']],
        prompt: '帮打工人准点下班的「职场办公效率」博主，用“省掉2小时加班、告别重复改PPT/贴表格”的接地气打工人口吻拆解使用场景。',
      }},
      design_art: {{
        label: '设计美学与创意',
        tags: '#设计师神器 #视觉灵感 #审美积累 #AI设计',
        pills: [['🎨 视觉生成与海报', 'image generation poster'], ['✨ UI交互与动效', 'UI animation figma'], ['📷 摄影修图与3D', 'photo editing 3D'], ['🖌️ 独立设计工具', 'design creative tool']],
        prompt: '审美在线的「视觉设计与创意灵感」博主，重点点评交互细节、出图美感、设计工作流提效与免费可商用属性。',
      }},
      ecom_global: {{
        label: '跨境出海与独立站',
        tags: '#跨境电商 #独立站运营 #TikTok出海 #外贸获客',
        pills: [['🛍️ 独立站与Shopify', 'Shopify ecommerce'], ['📣 TikTok带货素材', 'TikTok video product'], ['🔍 海外SEO与获客', 'SEO lead generation'], ['🌍 跨境出海工具', '跨境 出海 电商']],
        prompt: '一线「跨境电商与出海增长」操盘手，直奔投产比（ROI）、商品带货视频批量制作、海外获客转化率与防封痛点。',
      }},
      custom: {{
        label: '自定义专属人设',
        tags: '#干货分享 #实用工具 #效率提升',
        pills: [['🔥 AI热门新工具', 'AI tool'], ['🎬 视频与图文', 'video content'], ['💼 效率与自动化', 'workflow automation'], ['💡 独立开发新作', 'indie maker']],
        prompt: '',
      }},
    }};

    function getActivePersona() {{
      const base = PERSONA_PRESETS[state.personaKey] || PERSONA_PRESETS.ai_video;
      if (state.personaKey === 'custom') {{
        const customText = (localStorage.getItem('crossflow_custom_persona') || '').trim();
        return Object.assign({{}}, base, {{
          prompt: customText || '真实接地气的垂直领域自媒体博主，用大白话拆解核心痛点、真实优缺点与落地场景。',
        }});
      }}
      return base;
    }}

    function getBacklogList() {{
      try {{ return JSON.parse(localStorage.getItem('crossflow_backlog') || '[]'); }} catch {{ return []; }}
    }}
    function isBacklogged(url) {{
      return getBacklogList().some((x) => x.url === url);
    }}
    function syncBacklogDataset() {{
      const list = getBacklogList();
      datasets.set('backlog', {{
        date: INITIAL.date,
        topic: '⭐ 待发囤稿箱',
        is_backlog: true,
        items: list,
        roundup_md: list.map((x) => x.article_md || '').join('\\n\\n'),
      }});
      const btn = document.getElementById('btn-backlog-ds');
      if (btn) {{
        btn.textContent = `⭐ 待发囤稿箱 (${{list.length}})`;
        btn.setAttribute('aria-current', String(currentDatasetKey === 'backlog'));
      }}
    }}
    function toggleBacklogItem(item) {{
      if (!item?.url) return false;
      const list = getBacklogList();
      const idx = list.findIndex((x) => x.url === item.url);
      let added = false;
      if (idx >= 0) {{
        list.splice(idx, 1);
      }} else {{
        const copy = Object.assign({{}}, item, {{ id: 'backlog-' + Date.now() }});
        // Preserve absolute remote hero_image for cross-date portability
        if (copy.local_hero && copy.hero_image && copy.hero_image.startsWith('http')) {{
          delete copy.local_hero;
        }}
        list.unshift(copy);
        added = true;
      }}
      localStorage.setItem('crossflow_backlog', JSON.stringify(list.slice(0, 60)));
      syncBacklogDataset();
      return added;
    }}

    const urlParams = new URLSearchParams(location.search);
    if (urlParams.get('token')) {{
      localStorage.setItem('hunter_token', urlParams.get('token'));
      history.replaceState(null, '', location.pathname);
    }}

    function esc(s) {{
      return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }}
    function getActiveData() {{ return datasets.get(currentDatasetKey) || INITIAL; }}
    function getDoneMap() {{ return JSON.parse(localStorage.getItem('crossflow_done') || '{{}}'); }}

    // --- Client-Side Affiliate Rule & CTA Sync (mirrors backend apply_monetization) ---
    function parseAffRulesJs(raw) {{
      return String(raw || '').split(/\\r?\\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith('#')).map((l) => {{
        const sep = l.includes('=') ? '=' : (l.includes('->') ? '->' : '');
        if (!sep) return null;
        const idx = l.indexOf(sep);
        const kw = l.slice(0, idx).trim().toLowerCase();
        const link = l.slice(idx + sep.length).trim();
        return (kw && /^https?:\\/\\//i.test(link)) ? [kw, link] : null;
      }}).filter(Boolean);
    }}

    function applyMonetizationClient(item, cfg) {{
      const origUrl = String(item.orig_url || item.url || '').trim();
      const prevAff = String(item.matched_affiliate_url || '').trim();
      const prevGCta = String(item._applied_global_cta || '').trim();
      const prevCnCta = String(item._applied_cn_cta || '').trim();
      item.orig_url = origUrl;

      const hay = [item.name, item.full_name, origUrl, item.en_title, item.display_title].join(' ').toLowerCase();
      let matchedKw = '', matchedUrl = '';
      for (const [kw, link] of parseAffRulesJs(cfg.affiliate_rules)) {{
        if (hay.includes(kw)) {{ matchedKw = kw; matchedUrl = link; break; }}
      }}
      const targetUrl = matchedUrl || origUrl;
      for (const f of ['x_en', 'threads_en', 'reddit_body']) {{
        let val = String(item[f] || '');
        if (!val) continue;
        if (prevGCta && val.endsWith('\\n\\n' + prevGCta)) val = val.slice(0, -(prevGCta.length + 2));
        if (prevAff && prevAff !== targetUrl) val = val.split(prevAff).join(targetUrl);
        if (origUrl && origUrl !== targetUrl) val = val.split(origUrl).join(targetUrl);
        item[f] = val;
      }}
      for (const f of ['xhs_body', 'geek_post']) {{
        let val = String(item[f] || '');
        if (prevCnCta && val.endsWith('\\n\\n' + prevCnCta)) item[f] = val.slice(0, -(prevCnCta.length + 2));
      }}
      const gCta = String(cfg.global_cta || '').trim();
      if (gCta) {{
        for (const f of ['x_en', 'threads_en']) {{
          const val = String(item[f] || '').trim();
          if (val && !val.includes(gCta)) item[f] = `${{val}}\\n\\n${{gCta}}`;
        }}
      }}
      const cnCta = String(cfg.cn_cta || '').replace(/https?:\\/\\/\\S+/gi, '').trim();
      if (cnCta) {{
        for (const f of ['xhs_body', 'geek_post']) {{
          const val = String(item[f] || '').trim();
          if (val && !val.includes(cnCta)) item[f] = `${{val}}\\n\\n${{cnCta}}`;
        }}
      }}
      item.url = origUrl;
      item.out_url = targetUrl;
      item.has_affiliate_match = Boolean(matchedUrl);
      item.matched_affiliate_kw = matchedKw;
      item.matched_affiliate_url = matchedUrl;
      item._applied_global_cta = gCta;
      item._applied_cn_cta = cnCta;
      return item;
    }}

    function applyMonetizationAll(cfg) {{
      for (const ds of datasets.values()) {{
        (ds.items || []).forEach((it) => applyMonetizationClient(it, cfg));
      }}
      state.roundupSig = '';
      state.roundupDraft = null;
    }}

    // --- Pure Vanilla-JS PKZIP (STORE) Multi-Slide Packager (Zero external dependencies!) ---
    const CRC32_TABLE = (() => {{
      const tbl = new Uint32Array(256);
      for (let i = 0; i < 256; i++) {{
        let c = i;
        for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
        tbl[i] = c >>> 0;
      }}
      return tbl;
    }})();

    function crc32Bytes(u8) {{
      let crc = 0xFFFFFFFF;
      for (let i = 0; i < u8.length; i++) crc = CRC32_TABLE[(crc ^ u8[i]) & 0xFF] ^ (crc >>> 8);
      return (crc ^ 0xFFFFFFFF) >>> 0;
    }}

    function buildZipBlob(entries) {{
      const enc = new TextEncoder();
      const localParts = [];
      const centralParts = [];
      let offset = 0;

      for (const entry of entries) {{
        const nameBytes = enc.encode(entry.name);
        const data = entry.bytes;
        const crc = crc32Bytes(data);

        const lh = new Uint8Array(30 + nameBytes.length);
        const lv = new DataView(lh.buffer);
        lv.setUint32(0, 0x04034b50, true);
        lv.setUint16(4, 20, true);
        lv.setUint16(6, 0x0800, true); // UTF-8 filename flag
        lv.setUint16(8, 0, true);      // STORE (PNG is already Deflate-compressed)
        lv.setUint16(10, 0, true);
        lv.setUint16(12, 0x599b, true);
        lv.setUint32(14, crc, true);
        lv.setUint32(18, data.length, true);
        lv.setUint32(22, data.length, true);
        lv.setUint16(26, nameBytes.length, true);
        lv.setUint16(28, 0, true);
        lh.set(nameBytes, 30);
        localParts.push(lh, data);

        const ch = new Uint8Array(46 + nameBytes.length);
        const cv = new DataView(ch.buffer);
        cv.setUint32(0, 0x02014b50, true);
        cv.setUint16(4, 20, true);
        cv.setUint16(6, 20, true);
        cv.setUint16(8, 0x0800, true);
        cv.setUint16(10, 0, true);
        cv.setUint16(12, 0, true);
        cv.setUint16(14, 0x599b, true);
        cv.setUint32(16, crc, true);
        cv.setUint32(20, data.length, true);
        cv.setUint32(24, data.length, true);
        cv.setUint16(28, nameBytes.length, true);
        cv.setUint16(30, 0, true);
        cv.setUint16(32, 0, true);
        cv.setUint16(34, 0, true);
        cv.setUint16(36, 0, true);
        cv.setUint32(38, 0, true);
        cv.setUint32(42, offset, true);
        ch.set(nameBytes, 46);
        centralParts.push(ch);

        offset += lh.length + data.length;
      }}

      const cdSize = centralParts.reduce((s, p) => s + p.length, 0);
      const eocd = new Uint8Array(22);
      const ev = new DataView(eocd.buffer);
      ev.setUint32(0, 0x06054b50, true);
      ev.setUint16(8, entries.length, true);
      ev.setUint16(10, entries.length, true);
      ev.setUint32(12, cdSize, true);
      ev.setUint32(16, offset, true);
      return new Blob([...localParts, ...centralParts, eocd], {{ type: 'application/zip' }});
    }}

    // --- High-Aesthetic 1080x1440 Canvas Magazine Poster Engine (Embeds Real Product Screenshot!) ---
    function roundRect(ctx, x, y, w, h, r) {{
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, r);
      ctx.closePath();
    }}

    function wrapCanvasLines(ctx, text, maxPx, maxLines) {{
      const tokens = String(text || '').trim().match(/[\\u4e00-\\u9fff\\u3000-\\u303f\\uff00-\\uffef]|[A-Za-z0-9_./+#-]+|\\s+|./g) || [];
      const lines = [];
      let cur = '';
      for (const tok of tokens) {{
        if (/^\\s+$/.test(tok)) {{
          if (cur && !cur.endsWith(' ')) cur += ' ';
          continue;
        }}
        const test = cur + tok;
        if (cur && ctx.measureText(test).width > maxPx) {{
          lines.push(cur.trim());
          cur = tok;
          if (lines.length >= maxLines) break;
        }} else {{
          cur = test;
        }}
      }}
      if (cur.trim() && lines.length < maxLines) lines.push(cur.trim());
      return lines.length ? lines : [''];
    }}

    function resolveHeroSrc(item) {{
      if (!item) return '';
      if (item._customHeroSrc) return item._customHeroSrc;
      if (item.local_hero) return item.local_hero;
      const u = item.hero_image || '';
      if (!u) return '';
      if (!isStaticHost && location.protocol.startsWith('http')) {{
        return `/api/img?u=${{encodeURIComponent(u)}}`;
      }}
      return u;
    }}

    function loadProxiedHero(itemOrUrl) {{
      const src = typeof itemOrUrl === 'string'
        ? ((!isStaticHost && location.protocol.startsWith('http') && itemOrUrl.startsWith('http')) ? `/api/img?u=${{encodeURIComponent(itemOrUrl)}}` : itemOrUrl)
        : resolveHeroSrc(itemOrUrl);
      if (!src) return Promise.resolve(null);
      if (heroImgCache.has(src)) return Promise.resolve(heroImgCache.get(src));
      return new Promise((resolve) => {{
        const img = new Image();
        if (/^https?:\\/\\//i.test(src)) img.crossOrigin = 'anonymous';
        img.onload = () => {{
          if (img.naturalWidth >= 160 && img.naturalHeight >= 90) {{
            heroImgCache.set(src, img);
            resolve(img);
          }} else {{
            heroImgCache.set(src, null);
            resolve(null);
          }}
        }};
        img.onerror = () => {{ heroImgCache.set(src, null); resolve(null); }};
        img.src = src;
      }});
    }}

    function drawFramedScreenshot(ctx, img, x, y, w, h, isLight) {{
      ctx.save();
      ctx.shadowColor = isLight ? 'rgba(15, 23, 42, 0.14)' : 'rgba(0, 0, 0, 0.5)';
      ctx.shadowBlur = 28;
      ctx.shadowOffsetY = 12;
      roundRect(ctx, x, y, w, h, 20);
      ctx.fillStyle = isLight ? '#FFFFFF' : '#161B26';
      ctx.fill();
      ctx.restore();

      // Browser window top bar
      const barH = 38;
      ctx.save();
      roundRect(ctx, x, y, w, h, 20);
      ctx.clip();
      ctx.fillStyle = isLight ? '#F1F5F9' : '#1E2534';
      ctx.fillRect(x, y, w, barH);
      [['#EF4444', 24], ['#F59E0B', 44], ['#10B981', 64]].forEach(([col, dx]) => {{
        ctx.beginPath(); ctx.arc(x + dx, y + barH / 2, 6, 0, Math.PI * 2);
        ctx.fillStyle = col; ctx.fill();
      }});

      // Object-fit: cover crop inside window viewport
      const vx = x, vy = y + barH, vw = w, vh = h - barH;
      const scale = Math.max(vw / img.naturalWidth, vh / img.naturalHeight);
      const sw = vw / scale, sh = vh / scale;
      const sx = (img.naturalWidth - sw) / 2;
      const sy = Math.max(0, (img.naturalHeight - sh) * 0.18); // bias toward top UI header
      ctx.drawImage(img, sx, sy, sw, sh, vx, vy, vw, vh);
      ctx.restore();

      roundRect(ctx, x, y, w, h, 20);
      ctx.lineWidth = 2;
      ctx.strokeStyle = isLight ? '#E2E8F0' : '#2A3346';
      ctx.stroke();
    }}

    function drawCornerSticker(ctx, text, isLight) {{
      if (!text) return;
      ctx.save();
      ctx.translate(908, 174);
      ctx.rotate(-0.07);
      const fontStack = '-apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif';
      ctx.font = `800 24px ${{fontStack}}`;
      const w = ctx.measureText(text).width + 44;
      roundRect(ctx, -w / 2, -26, w, 50, 12);
      ctx.fillStyle = isLight ? '#DC2626' : '#F59E0B';
      ctx.shadowColor = 'rgba(0,0,0,0.22)';
      ctx.shadowBlur = 14;
      ctx.fill();
      ctx.fillStyle = isLight ? '#FFFFFF' : '#090C12';
      ctx.textAlign = 'center';
      ctx.fillText(text, 0, 8);
      ctx.restore();
      ctx.textAlign = 'left';
    }}

    function drawNotesPaperChrome(ctx, rightLabel, fontStack) {{
      ctx.fillStyle = '#F5F0E1';
      ctx.fillRect(0, 0, 1080, 1440);
      ctx.save();
      ctx.shadowColor = 'rgba(28, 25, 23, 0.08)';
      ctx.shadowBlur = 28;
      roundRect(ctx, 48, 48, 984, 1344, 28);
      ctx.fillStyle = '#FFFDF7';
      ctx.fill();
      ctx.restore();
      roundRect(ctx, 48, 48, 984, 1344, 28);
      ctx.lineWidth = 2;
      ctx.strokeStyle = '#E7E0CE';
      ctx.stroke();

      // Subtle ruled notebook horizontal lines
      ctx.strokeStyle = '#F1ECE0';
      ctx.lineWidth = 1.5;
      for (let ly = 210; ly < 1260; ly += 54) {{
        ctx.beginPath(); ctx.moveTo(96, ly); ctx.lineTo(984, ly); ctx.stroke();
      }}
      // Apple Notes top header bar
      ctx.font = `700 26px ${{fontStack}}`;
      ctx.fillStyle = '#D97706';
      ctx.fillText('‹ 备忘录', 98, 126);
      ctx.font = '600 22px ui-monospace, Menlo, monospace';
      ctx.fillStyle = '#A8A29E';
      ctx.textAlign = 'right';
      ctx.fillText(rightLabel, 980, 126);
      ctx.textAlign = 'left';
    }}

    async function renderPosterCanvas(canvas, item, opts = {{}}) {{
      if (!canvas || !item) return;
      const ctx = canvas.getContext('2d');
      canvas.width = 1080;
      canvas.height = 1440;

      const isEn = item.card_lang === 'en';
      const resolvedStyle = state.cardStyle === 'auto' ? (isEn ? 'dark' : 'light') : state.cardStyle;
      const isNotes = resolvedStyle === 'notes';
      const isLight = resolvedStyle === 'light' || isNotes;
      const isCover = resolvedStyle === 'cover';
      const heroImg = await loadProxiedHero(item);

      const bg = isLight ? '#F7F5F0' : '#090C12';
      const cardBg = isLight ? '#FFFFFF' : '#111622';
      const borderCol = isNotes ? '#E7E0CE' : (isLight ? '#E5E2DC' : '#222B3D');
      const fg = isNotes ? '#1C1917' : (isLight ? '#111827' : '#F8FAFC');
      const fg2 = isNotes ? '#44403C' : (isLight ? '#4B5563' : '#CBD5E1');
      const muted = isNotes ? '#A8A29E' : (isLight ? '#9CA3AF' : '#64748B');
      const accent = isNotes ? '#B45309' : (isLight ? '#E11D48' : (isEn ? '#F59E0B' : '#14B8A6'));
      const fontStack = '-apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif';

      const rightTag = opts.slideNum
        ? `P0${{opts.slideNum}} / 0${{opts.slideTotal}}  ·  ${{getActiveData().date}}`
        : getActiveData().date;

      if (isNotes) {{
        drawNotesPaperChrome(ctx, rightTag, fontStack);
      }} else {{
        ctx.fillStyle = bg;
        ctx.fillRect(0, 0, 1080, 1440);
        ctx.save();
        ctx.shadowColor = isLight ? 'rgba(17, 24, 39, 0.06)' : 'rgba(0,0,0,0.4)';
        ctx.shadowBlur = 32;
        roundRect(ctx, 52, 52, 976, 1336, 28);
        ctx.fillStyle = cardBg;
        ctx.fill();
        ctx.restore();
        roundRect(ctx, 52, 52, 976, 1336, 28);
        ctx.lineWidth = 2;
        ctx.strokeStyle = borderCol;
        ctx.stroke();

        ctx.fillStyle = accent;
        roundRect(ctx, 52, 52, 976, 10, 5);
        ctx.fill();

        const badgeText = isEn
          ? `${{item.source}} · ${{item.en_metric}}`.slice(0, 34)
          : `${{item.source}} · ${{item.metric}}`.slice(0, 26);
        ctx.font = `600 23px ${{fontStack}}`;
        const pillW = Math.min(540, ctx.measureText(badgeText).width + 66);
        roundRect(ctx, 104, 112, pillW, 48, 24);
        ctx.fillStyle = isLight ? '#FFF1F2' : '#1A2234';
        ctx.fill();
        ctx.beginPath(); ctx.arc(132, 136, 7, 0, Math.PI * 2);
        ctx.fillStyle = accent; ctx.fill();
        ctx.fillStyle = isLight ? '#BE123C' : '#F1F5F9';
        ctx.fillText(badgeText, 152, 144);

        ctx.font = '700 22px ui-monospace, SFMono-Regular, Menlo, monospace';
        ctx.fillStyle = opts.slideNum ? accent : muted;
        ctx.textAlign = 'right';
        ctx.fillText(rightTag, 972, 144);
        ctx.textAlign = 'left';
      }}

      // Headline (with fluorescent highlighter marker stroke in Apple Notes mode!)
      const headline = item.card_headline || item.display_title;
      const headSize = isCover ? 68 : (headline.length > 16 ? 48 : 58);
      ctx.font = `800 ${{headSize}}px ${{fontStack}}`;
      const hLines = wrapCanvasLines(ctx, headline, 868, isCover ? 3 : 2);
      let y = isNotes ? 218 : 236;
      for (const ln of hLines) {{
        if (isNotes && ln) {{
          const lw = Math.min(872, ctx.measureText(ln).width + 16);
          ctx.fillStyle = 'rgba(253, 224, 71, 0.78)';
          roundRect(ctx, 98, y - headSize * 0.42, lw, headSize * 0.52, 6);
          ctx.fill();
        }}
        ctx.fillStyle = fg;
        ctx.fillText(ln, 104, y);
        y += headSize * 1.28;
      }}

      const stickerText = item.card_sticker ?? state.cardSticker;
      drawCornerSticker(ctx, stickerText, isLight);

      // Kicker subtitle
      ctx.font = `600 24px ${{fontStack}}`;
      ctx.fillStyle = accent;
      ctx.fillText(item.card_kicker + (item.ai_polished ? '  ✦ Gemini 精修' : ''), 104, y + 4);
      y += 42;

      if (heroImg && isCover) {{
        // Big Cover Showcase Mode: huge screenshot + concise bottom hook
        drawFramedScreenshot(ctx, heroImg, 104, y + 10, 872, 620, isLight);
        y += 672;
        ctx.font = `600 33px ${{fontStack}}`;
        ctx.fillStyle = fg2;
        const bLines = wrapCanvasLines(ctx, item.card_body || item.zh_summary, 868, 3);
        for (const ln of bLines) {{ ctx.fillText(ln, 104, y); y += 48; }}
      }} else if (heroImg) {{
        // Balanced Magazine Mode: real screenshot window + summary + 3 bullets!
        drawFramedScreenshot(ctx, heroImg, 104, y + 4, 872, 430, isLight);
        y += 478;

        ctx.font = `600 30px ${{fontStack}}`;
        ctx.fillStyle = fg;
        const sumLines = wrapCanvasLines(ctx, item.card_body || item.zh_summary, 868, 2);
        for (const ln of sumLines) {{ ctx.fillText(ln, 104, y); y += 44; }}
        y += 18;

        (item.card_bullets || []).slice(0, 3).forEach((b, i) => {{
          roundRect(ctx, 104, y - 27, 36, 36, 9);
          ctx.fillStyle = isLight ? '#FFE4E6' : 'rgba(56, 189, 248, 0.16)';
          ctx.fill();
          ctx.font = '700 21px ui-monospace, Menlo, monospace';
          ctx.fillStyle = accent;
          ctx.textAlign = 'center';
          ctx.fillText(String(i + 1), 122, y - 2);
          ctx.textAlign = 'left';

          ctx.font = `500 27px ${{fontStack}}`;
          ctx.fillStyle = fg2;
          const bls = wrapCanvasLines(ctx, b, 810, 2);
          for (const bl of bls) {{ ctx.fillText(bl, 156, y); y += 39; }}
          y += 14;
        }});
      }} else {{
        // Editorial Typography Mode when source page has no screenshot
        y += 10;
        ctx.font = `500 34px ${{fontStack}}`;
        const sumLines = wrapCanvasLines(ctx, item.card_body || item.zh_summary, 800, 4);
        const boxH = 74 + sumLines.length * 50;
        roundRect(ctx, 104, y, 872, boxH, 18);
        ctx.fillStyle = isLight ? '#F9FAFB' : '#0B0F19';
        ctx.fill();
        ctx.strokeStyle = borderCol;
        ctx.stroke();
        let sy = y + 58;
        ctx.fillStyle = fg;
        for (const ln of sumLines) {{ ctx.fillText(ln, 140, sy); sy += 50; }}
        y += boxH + 64;

        ctx.font = `700 23px ${{fontStack}}`;
        ctx.fillStyle = muted;
        ctx.fillText(isEn ? 'KEY TAKEAWAYS' : '核心拆解要点', 104, y);
        y += 54;
        (item.card_bullets || []).slice(0, 3).forEach((b, i) => {{
          roundRect(ctx, 104, y - 30, 40, 40, 10);
          ctx.fillStyle = isLight ? '#FFE4E6' : 'rgba(20, 184, 166, 0.16)';
          ctx.fill();
          ctx.font = '700 23px ui-monospace, Menlo, monospace';
          ctx.fillStyle = accent;
          ctx.textAlign = 'center';
          ctx.fillText(String(i + 1), 124, y - 2);
          ctx.textAlign = 'left';

          ctx.font = `500 30px ${{fontStack}}`;
          ctx.fillStyle = fg2;
          const bls = wrapCanvasLines(ctx, b, 804, 2);
          for (const bl of bls) {{ ctx.fillText(bl, 164, y); y += 45; }}
          y += 24;
        }});
      }}

      // Footer Bar
      ctx.beginPath();
      ctx.moveTo(104, 1272); ctx.lineTo(976, 1272);
      ctx.strokeStyle = borderCol; ctx.lineWidth = 2; ctx.stroke();

      ctx.font = '500 22px ui-monospace, Menlo, monospace';
      ctx.fillStyle = muted;
      ctx.fillText(item.footer_url || item.source, 104, 1322);

      ctx.font = `700 23px ${{fontStack}}`;
      ctx.fillStyle = isLight ? '#374151' : '#94A3B8';
      ctx.textAlign = 'right';
      ctx.fillText(isEn ? 'CROSSFLOW · TECH RADAR' : 'CrossFlow · 全球信息差猎人', 976, 1322);
      ctx.textAlign = 'left';
    }}

    async function renderRoundupCoverCanvas(canvas, items, draft) {{
      if (!canvas || !items.length) return;
      const ctx = canvas.getContext('2d');
      canvas.width = 1080;
      canvas.height = 1440;

      const allEn = items.every((x) => x.direction === 'cn_to_global');
      const resolvedStyle = state.cardStyle === 'auto' ? (allEn ? 'dark' : 'light') : state.cardStyle;
      const isNotes = resolvedStyle === 'notes';
      const isLight = resolvedStyle === 'light' || isNotes;
      const bg = isLight ? '#F7F5F0' : '#090C12';
      const cardBg = isLight ? '#FFFFFF' : '#111622';
      const borderCol = isNotes ? '#E7E0CE' : (isLight ? '#E5E2DC' : '#222B3D');
      const fg = isNotes ? '#1C1917' : (isLight ? '#111827' : '#F8FAFC');
      const fg2 = isNotes ? '#44403C' : (isLight ? '#4B5563' : '#CBD5E1');
      const muted = isNotes ? '#A8A29E' : (isLight ? '#9CA3AF' : '#64748B');
      const accent = isNotes ? '#B45309' : (isLight ? '#E11D48' : (allEn ? '#F59E0B' : '#14B8A6'));
      const fontStack = '-apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif';

      if (isNotes) {{
        drawNotesPaperChrome(ctx, `COVER · ${{getActiveData().date}}`, fontStack);
      }} else {{
        ctx.fillStyle = bg;
        ctx.fillRect(0, 0, 1080, 1440);
        roundRect(ctx, 52, 52, 976, 1336, 28);
        ctx.fillStyle = cardBg;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = borderCol;
        ctx.stroke();

        ctx.fillStyle = accent;
        roundRect(ctx, 52, 52, 976, 12, 6);
        ctx.fill();

        const kicker = draft.cover_kicker || (allEn ? `CHINA TECH RADAR · TOP ${{items.length}}` : `全球一手情报盘点 · 精选 ${{items.length}} 款`);
        ctx.font = `700 23px ${{fontStack}}`;
        const pillW = Math.min(580, ctx.measureText(kicker).width + 66);
        roundRect(ctx, 104, 112, pillW, 48, 24);
        ctx.fillStyle = isLight ? '#FFF1F2' : '#1A2234';
        ctx.fill();
        ctx.beginPath(); ctx.arc(132, 136, 7, 0, Math.PI * 2);
        ctx.fillStyle = accent; ctx.fill();
        ctx.fillStyle = isLight ? '#BE123C' : '#F1F5F9';
        ctx.fillText(kicker, 152, 144);

        ctx.font = '700 22px ui-monospace, Menlo, monospace';
        ctx.fillStyle = muted;
        ctx.textAlign = 'right';
        ctx.fillText(`COVER · ${{getActiveData().date}}`, 972, 144);
        ctx.textAlign = 'left';
      }}

      const headline = draft.cover_headline || (allEn ? `${{items.length}} High-Signal Tech Builds Worth Knowing` : `一口气扒完 ${{items.length}} 个刚火的硬核神器`);
      ctx.font = `800 60px ${{fontStack}}`;
      const hLines = wrapCanvasLines(ctx, headline, 868, 2);
      let y = isNotes ? 222 : 240;
      for (const ln of hLines) {{
        if (isNotes && ln) {{
          const lw = Math.min(872, ctx.measureText(ln).width + 16);
          ctx.fillStyle = 'rgba(253, 224, 71, 0.78)';
          roundRect(ctx, 98, y - 26, lw, 32, 6);
          ctx.fill();
        }}
        ctx.fillStyle = fg;
        ctx.fillText(ln, 104, y);
        y += 76;
      }}
      drawCornerSticker(ctx, state.cardSticker, isLight);

      ctx.font = `600 26px ${{fontStack}}`;
      ctx.fillStyle = accent;
      ctx.fillText(draft.cover_sub || (allEn ? 'Swipe / read thread for real screenshots & breakdown →' : '左滑看原帖实测图与核心痛点拆解 → 建议先收藏'), 104, y + 2);
      y += 46;

      // Load up to 2 real product screenshots for a clean side-by-side preview strip on the cover
      const heroCandidates = items.filter((x) => x._customHeroSrc || x.local_hero || x.hero_image).slice(0, 2);
      const heroImgs = (await Promise.all(heroCandidates.map((x) => loadProxiedHero(x)))).filter(Boolean);
      if (heroImgs.length === 2) {{
        drawFramedScreenshot(ctx, heroImgs[0], 104, y, 424, 270, isLight);
        drawFramedScreenshot(ctx, heroImgs[1], 552, y, 424, 270, isLight);
        y += 316;
      }} else if (heroImgs.length === 1) {{
        drawFramedScreenshot(ctx, heroImgs[0], 104, y, 872, 280, isLight);
        y += 326;
      }} else {{
        y += 18;
      }}

      // Directory List 01..0N
      const maxRows = Math.min(items.length, 6);
      const rowGap = heroImgs.length ? 112 : 138;
      items.slice(0, maxRows).forEach((it, idx) => {{
        roundRect(ctx, 104, y, 872, rowGap - 16, 16);
        ctx.fillStyle = isLight ? '#F9FAFB' : '#0D121D';
        ctx.fill();
        ctx.strokeStyle = borderCol;
        ctx.lineWidth = 1.5;
        ctx.stroke();

        roundRect(ctx, 126, y + 20, 52, 52, 12);
        ctx.fillStyle = isLight ? '#FFE4E6' : 'rgba(20, 184, 166, 0.16)';
        ctx.fill();
        ctx.font = '800 24px ui-monospace, Menlo, monospace';
        ctx.fillStyle = accent;
        ctx.textAlign = 'center';
        ctx.fillText(`0${{idx + 1}}`, 152, y + 54);
        ctx.textAlign = 'left';

        const rowTitle = allEn ? (it.en_title || it.display_title) : it.display_title;
        ctx.font = `700 28px ${{fontStack}}`;
        ctx.fillStyle = fg;
        ctx.fillText(wrapCanvasLines(ctx, rowTitle, 540, 1)[0], 198, y + 44);

        const rowSub = allEn ? it.en_summary : it.zh_summary;
        ctx.font = `500 22px ${{fontStack}}`;
        ctx.fillStyle = fg2;
        ctx.fillText(wrapCanvasLines(ctx, rowSub, 630, 1)[0], 198, y + 78);

        ctx.font = `600 20px ${{fontStack}}`;
        ctx.fillStyle = muted;
        ctx.textAlign = 'right';
        ctx.fillText(`${{it.source}}`, 952, y + 44);
        ctx.textAlign = 'left';

        y += rowGap;
      }});

      ctx.beginPath();
      ctx.moveTo(104, 1272); ctx.lineTo(976, 1272);
      ctx.strokeStyle = borderCol; ctx.lineWidth = 2; ctx.stroke();
      ctx.font = '600 22px ui-monospace, Menlo, monospace';
      ctx.fillStyle = muted;
      ctx.fillText(`00 / 0${{items.length}} SLIDE DECK`, 104, 1322);
      ctx.font = `700 23px ${{fontStack}}`;
      ctx.fillStyle = isLight ? '#374151' : '#94A3B8';
      ctx.textAlign = 'right';
      ctx.fillText(allEn ? 'SWIPE FOR BREAKDOWN →' : 'CrossFlow · 左滑查看逐个实测 →', 976, 1322);
      ctx.textAlign = 'left';
    }}

    function buildRoundupDefaultCopy(items) {{
      const n = items.length;
      const dateStr = getActiveData().date;
      const topicLabel = getActiveData().topic || 'AI与效率工具';
      const cnCta = String(monetizeCfg.cn_cta || '').replace(/https?:\\/\\/\\S+/gi, '').trim();
      const gCta = String(monetizeCfg.global_cta || '').trim();

      const xhsLines = items.map((it, i) =>
        `📍 P${{i + 2}}｜${{it.display_title}}（${{it.source}} ${{it.metric}}）\\n👉 解决痛点：${{it.zh_summary}}。`
      ).join('\\n\\n');
      let xhsBody = `今天把国内外刚冲上热榜的 ${{n}} 个高潜新工具/项目筛了一遍，剔除套壳噱头，只留真正能落地的狠活（左滑看每个项目的原帖实测图）：\\n\\n${{xhsLines}}\\n\\n💡 这 ${{n}} 个里面你最想先试第几个？怕忘建议先收藏，评论区聊聊你的使用场景！（纯干货整理无广，0外链）\\n\\n${{getActivePersona().tags}} #工具合集 #信息差`;
      if (cnCta && !xhsBody.includes(cnCta)) xhsBody += `\\n\\n${{cnCta}}`;

      const totalTweets = n + 1;
      const tweets = [
        `Spent the morning filtering global dev & maker feeds (${{dateStr}}) 👀\\n\\nHere are ${{n}} high-signal builds & tools gaining real traction right now (1/${{totalTweets}}) 🧵👇`
      ];
      items.forEach((it, i) => {{
        const link = it.matched_affiliate_url || it.out_url || it.url;
        let tw = `${{i + 2}}/${{totalTweets}} — ${{it.en_title}}\\n\\n→ ${{it.en_summary.slice(0, 140)}}\\n• ${{it.en_metric}}\\n\\n${{link}}`;
        if (i === n - 1 && gCta) tw += `\\n\\n${{gCta}}`;
        tweets.push(tw);
      }});

      const vidPoints = items.map((it, i) =>
        `“第 ${{i + 1}} 个，《${{it.display_title}}》（${{it.source}} ${{it.metric}}）：一句话讲透，它能帮你${{it.zh_summary}}。”`
      ).join('\\n');
      const videoScript = `【前3秒合集强钩子 · 画面放00号合集封面】\\n“别再盲目找工具了！今天一口气给你扒完国内外刚火起来的 ${{n}} 个神仙项目，45秒全讲透，建议先收藏！”\\n\\n【中间35秒快节奏卡点 · 依次切 P1-P${{n}} 海报】\\n${{vidPoints}}\\n\\n【结尾5秒互动】\\n“这 ${{n}} 个新路子你最看好哪一个？关注我，每天跨语种扒全球一手技术与搞钱情报！”`;

      const articleMd = `# 精选盘点：${{dateStr}} 最值得关注的 ${{n}} 个跨国高潜工具与项目\\n\\n` +
        items.map((it, i) => `## 0${{i + 1}}. ${{it.display_title}}（${{it.source}} · ${{it.metric}}）\\n\\n- **核心切口**：${{it.zh_summary}}\\n- **原始信号**：${{it.meta}}\\n- **检索关键词**：\\`${{it.full_name}}\\`\\n`).join('\\n');

      return {{
        cover_kicker: getActiveData().topic ? `#${{topicLabel}} · 精选 ${{n}} 款盘点` : `全球一手情报 · 精选 ${{n}} 款盘点`,
        cover_headline: `一口气扒完 ${{n}} 个刚火的高潜神器`,
        cover_sub: '左滑查看原帖真实截图与痛点拆解 · 建议先收藏',
        xhs_title: `私藏盘点：刚火的${{n}}个AI效率神器`.slice(0, 20),
        xhs_body: xhsBody,
        x_tweets: tweets,
        video_title: `一口气扒完${{n}}个刚火的高潜神器 #AI工具 #效率神器 #信息差`,
        video_script: videoScript,
        article_md: articleMd,
      }};
    }}

    // --- Feed & Studio Rendering ---
    function filteredItems() {{
      return getActiveData().items.filter((it) => {{
        const okD = state.dir === 'all' || it.direction === state.dir;
        const okC = state.cat === 'all' || it.category === state.cat;
        return okD && okC;
      }});
    }}

    function getPickedItems() {{
      const all = getActiveData().items;
      return all.filter((it) => pickedIds.has(it.id));
    }}

    function pickTop5() {{
      pickedIds.clear();
      const pool = filteredItems();
      // Prioritize items with real hero screenshots so carousel slides look great
      const ranked = [...pool].sort((a, b) => (Boolean(b.hero_image) - Boolean(a.hero_image)) || ((b.raw_score || 0) - (a.raw_score || 0)));
      ranked.slice(0, 5).forEach((it) => pickedIds.add(it.id));
      state.roundupSig = '';
      state.roundupDraft = null;
    }}

    function updateAiBtnBadge() {{
      const btn = document.getElementById('btn-ai-settings');
      const affCount = parseAffRulesJs(monetizeCfg.affiliate_rules).length;
      const affSuffix = affCount ? ` · 💰${{affCount}}链` : '';
      btn.textContent = (hasGeminiKey ? '🟢 Gemini 已就绪' : '✦ Gemini / 变现设置') + affSuffix;
    }}

    function renderPersonaPills() {{
      const wrap = document.getElementById('persona-quick-pills');
      if (!wrap) return;
      const activeTopic = getActiveData().topic || '';
      wrap.innerHTML = getActivePersona().pills.map(([label, q]) =>
        `<button type="button" class="quick-topic-btn" data-quick-topic="${{esc(q)}}" aria-current="${{q === activeTopic ? 'true' : 'false'}}">${{esc(label)}}</button>`
      ).join('');
    }}

    function renderSavedTopics() {{
      renderPersonaPills();
      syncBacklogDataset();
      const box = document.getElementById('saved-topics');
      const quickSet = new Set(getActivePersona().pills.map((p) => p[1]));
      const pills = [];
      if (datasets.size > 2 || currentDatasetKey !== 'default') {{
        pills.push(`<button type="button" class="topic-tag" data-ds-key="default" aria-current="${{currentDatasetKey === 'default' ? 'true' : 'false'}}">今日默认榜 (${{INITIAL.items.length}})</button>`);
      }}
      for (const [key, ds] of datasets.entries()) {{
        if (key === 'default' || key === 'backlog' || quickSet.has(ds.topic)) continue;
        pills.push(`<button type="button" class="topic-tag" data-ds-key="${{esc(key)}}" aria-current="${{key === currentDatasetKey ? 'true' : 'false'}}">#${{esc(ds.topic)}} (${{ds.items.length}})</button>`);
      }}
      box.innerHTML = pills.join('');
    }}

    function updateCounts() {{
      const all = getActiveData().items;
      const g2c = all.filter((x) => x.direction === 'global_to_cn').length;
      const c2g = all.filter((x) => x.direction === 'cn_to_global').length;
      document.getElementById('dir-all').textContent = `全部双向 (${{all.length}})`;
      document.getElementById('dir-g2c').textContent = `🌍→🇨🇳 抓国外·发国内 (${{g2c}})`;
      document.getElementById('dir-c2g').textContent = `🇨🇳→🌍 抓国内·发海外 (${{c2g}})`;
      document.getElementById('roundup-md').value = getActiveData().roundup_md || '';
      document.getElementById('dataset-label').textContent = getActiveData().topic
        ? `${{getActiveData().is_backlog ? '' : '垂直深挖「'}}${{getActiveData().topic}}${{getActiveData().is_backlog ? '' : '」'}} · ${{all.length}} 条`
        : `${{getActivePersona().label}}专版 · ${{getActiveData().date}}`;
      const mobFeedBtn = document.getElementById('mob-tab-feed');
      if (mobFeedBtn) mobFeedBtn.textContent = `📋 选题库 (${{all.length}})`;

      const datePrefix = `${{getActiveData().date}}:`;
      const doneToday = Object.entries(getDoneMap()).filter(([k, v]) => v && k.startsWith(datePrefix)).length;
      const quotaEl = document.getElementById('daily-quota-pill');
      if (quotaEl) {{
        quotaEl.dataset.warn = String(doneToday >= 3);
        quotaEl.textContent = doneToday >= 3
          ? `⚠️ 今日已发 ${{doneToday}} 篇（同平台勿刷屏防降权）`
          : `今日已发 ${{doneToday}} 篇（同平台日限1篇）`;
      }}
      updateAiBtnBadge();
    }}

    function renderHumanVerdictBar(savedNote) {{
      return `<div class="human-bar">
        <div class="human-bar-top">
          <label for="human-note-input">🗣️ 30秒真人实测大实话（破除 90% 同质化搬运的核心 · 自动织入三端文案）</label>
          <div class="human-chips" role="group" aria-label="真人实测快捷句式">
            <button type="button" class="human-chip" data-human-chip="刚点开试了1分钟，免费免登录就能跑，对做视频省时间很明显">+ 免费免登录·实测顺手</button>
            <button type="button" class="human-chip" data-human-chip="开源能本地跑，直接省掉同类商业软件每月几十刀的会员费">+ 开源本地跑·省会员费</button>
            <button type="button" class="human-chip" data-human-chip="效果确实超预期，不过长视频处理稍微有点慢，适合拿来做短视频切片">+ 效果猛但有小门槛</button>
          </div>
        </div>
        <div class="human-row">
          <input type="text" id="human-note-input" name="human_note" class="text-input"
                 value="${{esc(savedNote || '')}}"
                 placeholder="点开原帖/Demo试30秒，写1句你的真实体感或吐槽（点右侧套入，或直接点上方 ✨ Gemini 润色深度融合）">
          <button type="button" class="btn" id="btn-apply-human">套入三端开头</button>
        </div>
      </div>`;
    }}

    function renderFeed() {{
      updateCounts();
      renderSavedTopics();
      const list = filteredItems();
      const feedEl = document.getElementById('feed-list');
      const doneMap = getDoneMap();

      if (!list.length) {{
        const emptyMsg = currentDatasetKey === 'backlog'
          ? '待发囤稿箱暂无条目：点上方「今日默认榜」挑选好选题并点「☆ 囤入待发箱」，每天取 1 篇精发防限流。'
          : '当前筛选下暂无条目，请切换上方方向或分类。';
        feedEl.innerHTML = `<div class="empty-feed">${{emptyMsg}}</div>`;
        document.getElementById('detail-inner').innerHTML = '';
        return;
      }}
      if (!list.some((x) => x.id === state.selectedId)) state.selectedId = list[0].id;

      const pickCount = getPickedItems().length;
      const clearBtn = pickCount ? `<button type="button" class="btn btn-ghost" id="btn-clear-picks">清空</button>` : '';
      const batchBarHtml = `<div class="batch-bar">
        <div class="batch-bar-left">
          <button type="button" class="btn btn-ghost" id="btn-pick-top5" title="自动勾选当前列表前5个高潜带图项目并生成套卡">★ 智选 Top 5</button>
          ${{clearBtn}}
        </div>
        <div class="batch-bar-right">
          <button type="button" class="btn ${{state.mode === 'roundup' ? 'btn-gemini' : 'btn-accent'}}" id="btn-open-roundup">📦 合集套卡 (${{pickCount || 5}})</button>
        </div>
      </div>`;

      const rowsHtml = list.map((it) => {{
        const isG2C = it.direction === 'global_to_cn';
        const doneKey = `${{getActiveData().date}}:${{it.url}}`;
        const isDone = !!doneMap[doneKey];
        const active = state.mode === 'single' && it.id === state.selectedId;
        const picked = pickedIds.has(it.id);
        const aiTag = it.ai_polished ? '<span class="ai-badge">✦精修</span>' : '';
        const affTag = it.has_affiliate_match ? '<span class="aff-badge" title="已自动替换为你的专属带货链接">💰带货</span>' : '';
        const starTag = isBacklogged(it.url) ? '<span class="dir-c2g" title="已在待发囤稿箱中">★已囤</span>' : '';
        const imgTag = (it._customHeroSrc || it.local_hero || it.hero_image) ? '<span class="img-dot" title="已抓取或上传配图">🖼实图</span>' : '';
        const chkId = `chk-${{it.id}}`;
        return `<div class="feed-entry" data-active="${{active ? 'true' : 'false'}}" data-picked="${{picked ? 'true' : 'false'}}" data-done="${{isDone ? 'true' : 'false'}}">
          <label class="pick-label" for="${{esc(chkId)}}" title="勾选加入多图合集套卡 / X Thread">
            <input type="checkbox" class="checkbox-custom pick-check" id="${{esc(chkId)}}" data-pick-id="${{esc(it.id)}}" ${{picked ? 'checked' : ''}}>
            <span class="visually-hidden">勾选 ${{esc(it.display_title)}} 加入合集</span>
          </label>
          <button type="button" class="feed-item" data-select-id="${{esc(it.id)}}" aria-current="${{active ? 'true' : 'false'}}">
            <div class="feed-row-top">
              <span class="dir-tag ${{isG2C ? 'dir-g2c' : 'dir-c2g'}}">${{isG2C ? '🌍→🇨🇳 海外搬国内' : '🇨🇳→🌍 国内搬海外'}}</span>
              <span>${{starTag}} ${{affTag}} ${{imgTag}} ${{aiTag}} ${{esc(it.source)}} · ${{esc(it.metric)}} ${{isDone ? '✓' : ''}}</span>
            </div>
            <div class="feed-title">${{esc(it.display_title)}}</div>
            <div class="feed-sub">${{esc(it.cat_label)}} · ${{esc(isG2C ? it.zh_summary : it.en_title)}}</div>
          </button>
        </div>`;
      }}).join('');

      feedEl.innerHTML = batchBarHtml + rowsHtml;

      if (state.mode === 'roundup' && getPickedItems().length >= 2) {{
        renderRoundup(getPickedItems());
      }} else {{
        state.mode = 'single';
        renderDetail(list.find((x) => x.id === state.selectedId) || list[0]);
      }}
    }}

    function renderRoundup(items) {{
      const sig = items.map((x) => `${{x.id}}:${{x.out_url || x.url}}`).join('|');
      if (!state.roundupDraft || state.roundupSig !== sig) {{
        state.roundupDraft = buildRoundupDefaultCopy(items);
        state.roundupSig = sig;
      }}
      const draft = state.roundupDraft;
      const allEn = items.every((x) => x.direction === 'cn_to_global');
      const effStyle = state.cardStyle === 'auto' ? (allEn ? 'dark' : 'light') : state.cardStyle;
      const slideCount = items.length + 1;
      const fullThreadText = (draft.x_tweets || []).join('\\n\\n---\\n\\n');

      const tilesHtml = [
        `<div class="roundup-tile">
          <canvas id="ru-canvas-0" class="poster-canvas roundup-slide-canvas" data-slide-idx="0" data-slide-name="00-cover.png" width="1080" height="1440" title="点击放大/缩小封面预览"></canvas>
          <span class="roundup-tile-label">00 · 合集封面</span>
          <button type="button" class="btn btn-ghost" data-copy-slide="ru-canvas-0" style="padding:0.15rem 0.45rem;min-block-size:24px;font-size:0.7rem">复制图</button>
        </div>`,
        ...items.map((it, i) => {{
          const cid = `ru-canvas-${{i + 1}}`;
          const slug = (it.name || `slide-${{i + 1}}`).replace(/[^a-zA-Z0-9\\u4e00-\\u9fa5_-]+/g, '_').slice(0, 22);
          return `<div class="roundup-tile">
            <canvas id="${{cid}}" class="poster-canvas roundup-slide-canvas" data-slide-idx="${{i + 1}}" data-slide-name="0${{i + 1}}-${{esc(slug)}}.png" width="1080" height="1440" title="点击放大/缩小 P${{i + 1}} 预览"></canvas>
            <span class="roundup-tile-label">P${{i + 1}} · ${{esc(it.display_title)}}</span>
            <button type="button" class="btn btn-ghost" data-copy-slide="${{cid}}" style="padding:0.15rem 0.45rem;min-block-size:24px;font-size:0.7rem">复制图</button>
          </div>`;
        }})
      ].join('');

      const tweetRowsHtml = (draft.x_tweets || []).map((tw, idx) => {{
        const tid = `f-ru-tw-${{idx}}`;
        return `<div class="thread-row">
          <div class="field-head">
            <label for="${{tid}}">Tweet ${{idx + 1}} / ${{(draft.x_tweets || []).length}} ${{idx === 0 ? '（开场强钩子 · 自动带封面图）' : `（对应 P${{idx}} 海报）`}}</label>
            <div style="display:flex;gap:0.35rem;align-items:center">
              <button type="button" class="btn btn-ghost" data-intent="x" data-text-id="${{tid}}" data-canvas-id="ru-canvas-${{idx}}">跳 X 发此条 ↗</button>
              <span class="copy">
                <button type="button" class="btn copy-button" command="--copy" commandfor="${{tid}}">复制此条</button>
                <span class="tip" role="status"></span>
              </span>
            </div>
          </div>
          <textarea id="${{tid}}" rows="4">${{esc(tw)}}</textarea>
        </div>`;
      }}).join('');

      document.getElementById('detail-inner').innerHTML = `
        <div class="detail-head" style="padding-bottom:0.85rem">
          <div class="head-main">
            <div class="eyebrow">
              <button type="button" class="btn btn-ghost" id="btn-exit-roundup" style="min-block-size:26px;padding:0.15rem 0.55rem">← 返回单品工作台</button>
              <span class="dir-tag dir-g2c">📦 多图套卡 & X Thread 合集模式</span>
              <span>·</span>
              <span>已选 ${{items.length}} 款（共生成 ${{slideCount}} 张 1080×1440 海报）</span>
              ${{draft.ai_model ? `<span class="ai-badge">✦ Gemini (${{esc(draft.ai_model)}}) 已串联精修</span>` : ''}}
            </div>
            <h2 class="detail-title">${{esc(draft.cover_headline)}}</h2>
            <p class="detail-summary">${{esc(draft.cover_sub)}}</p>
            <div class="meta-actions" style="margin-top:0.55rem">
              <button type="button" class="btn btn-accent" id="btn-share-roundup" title="手机端免解压直接呼出系统菜单批量存相册/发小红书">📱 手机一键存套卡 (${{slideCount}}张)</button>
              <button type="button" class="btn" id="btn-dl-zip">⬇ 电脑下载 ZIP 套卡</button>
              <button type="button" class="btn btn-gemini" id="btn-polish-roundup">✨ ${{draft.ai_model ? 'Gemini 重新串联精修' : 'Gemini 串联精修合集文案'}}</button>
              <div class="style-pills" role="group" aria-label="套卡统一视觉风格">
                <button type="button" class="style-pill" data-card-style="light" aria-pressed="${{effStyle === 'light'}}">浅色杂志</button>
                <button type="button" class="style-pill" data-card-style="notes" aria-pressed="${{effStyle === 'notes'}}">备忘录爆款</button>
                <button type="button" class="style-pill" data-card-style="dark" aria-pressed="${{effStyle === 'dark'}}">暗黑极客</button>
                <button type="button" class="style-pill" data-card-style="cover" aria-pressed="${{effStyle === 'cover'}}">大字封面</button>
              </div>
            </div>
          </div>
        </div>

        <div class="roundup-box" aria-label="多图套卡预览条">
          <div class="field-head">
            <span class="panel-tag">套卡缩略预览（00封面 + P1~P${{items.length}} 原帖实测图卡 · 点击任意缩略图可放大检查）</span>
          </div>
          <div class="roundup-strip">${{tilesHtml}}</div>
        </div>

        ${{renderHumanVerdictBar(draft.human_note || '')}}

        <div class="tabs-wrap">
          <div class="tablist" role="tablist" focusgroup="tablist nomemory" aria-label="一鱼三吃核心主航道与备用平台切换">
            <button type="button" role="tab" class="plat-tab plat-tab-core" id="tab-ru-xhs" data-panel="panel-ru-xhs" aria-selected="${{!allEn ? 'true' : 'false'}}"${{!allEn ? ' focusgroupstart' : ''}}>① 小红书主号套卡 ★</button>
            <button type="button" role="tab" class="plat-tab plat-tab-core" id="tab-ru-video" data-panel="panel-ru-video" aria-selected="false">② 视频号 / 抖音 45s 盘点 ★</button>
            <button type="button" role="tab" class="plat-tab plat-tab-core" id="tab-ru-thread" data-panel="panel-ru-thread" aria-selected="${{allEn ? 'true' : 'false'}}"${{allEn ? ' focusgroupstart' : ''}}>③ X 英文主号 (Thread) ★</button>
            <button type="button" role="tab" class="plat-tab plat-tab-sec plat-tab-divider" id="tab-ru-article" data-panel="panel-ru-article" aria-selected="false">备用：知乎/公众号长文</button>
          </div>

          <div class="panels-stack">
            <div role="tabpanel" id="panel-ru-xhs" aria-labelledby="tab-ru-xhs"${{!allEn ? '' : ' hidden="until-found"'}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">上传上方 ZIP 解压后的 ${{slideCount}} 张套卡 · 正文严格 0 外链防限流（工具盘点类收藏率极高）</span>
                  <button type="button" class="btn btn-accent" data-copy-open="https://creator.xiaohongshu.com/publish/publish?source=official" data-text-id="f-ru-xhs-body">🚀 复制正文并打开小红书后台 ↗</button>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-ru-xhs-title">小红书合集标题（≤20字）</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-ru-xhs-title">复制标题</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <input type="text" id="f-ru-xhs-title" class="text-input" value="${{esc(draft.xhs_title)}}">
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-ru-xhs-body">小红书多图盘点正文（与 P2~P${{slideCount}} 一一对应）</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-ru-xhs-body">复制正文</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-ru-xhs-body" rows="11">${{esc(draft.xhs_body)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-ru-thread" aria-labelledby="tab-ru-thread"${{allEn ? '' : ' hidden="until-found"'}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">海外 X 涨粉与 Affiliate 带货转化率最高体裁 · 已自动注入匹配带货链接</span>
                  <span class="copy">
                    <button type="button" class="btn btn-accent copy-button" command="--copy" commandfor="f-ru-thread-all">复制完整 Thread 全文</button>
                    <span class="tip" role="status"></span>
                  </span>
                </div>
                <textarea id="f-ru-thread-all" class="visually-hidden" readonly aria-hidden="true">${{esc(fullThreadText)}}</textarea>
                <div class="thread-list">${{tweetRowsHtml}}</div>
              </div>
            </div>

            <div role="tabpanel" id="panel-ru-video" aria-labelledby="tab-ru-video" hidden="until-found">
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">45 秒快节奏盘点口播稿（直接把套卡拖进剪映，点右侧全屏提词器直接对着念）</span>
                  <div style="display:flex;gap:0.4rem;flex-wrap:wrap">
                    <button type="button" class="btn btn-gemini" data-teleprompter="f-ru-vid-script">🎥 全屏大字提词器</button>
                    <button type="button" class="btn btn-accent" data-copy-open="https://creator.douyin.com/creator-micro/content/upload" data-text-id="f-ru-vid-title">🚀 跳抖音发布 ↗</button>
                    <button type="button" class="btn" data-copy-open="https://channels.weixin.qq.com/platform/post/create" data-text-id="f-ru-vid-title">跳视频号 ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-ru-vid-title">短视频盘点标题</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-ru-vid-title">复制标题</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <input type="text" id="f-ru-vid-title" class="text-input" value="${{esc(draft.video_title)}}">
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-ru-vid-script">45 秒多款卡点口播台词</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-ru-vid-script">复制台词</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-ru-vid-script" rows="9">${{esc(draft.video_script)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-ru-article" aria-labelledby="tab-ru-article" hidden="until-found">
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">精选主题深读合集（适配知乎专栏 / 公众号文章）</span>
                  <div style="display:flex;gap:0.4rem">
                    <button type="button" class="btn btn-accent" data-copy-open="https://zhuanlan.zhihu.com/write" data-text-id="f-ru-art">🚀 跳知乎写文章 ↗</button>
                    <button type="button" class="btn" data-copy-open="https://mp.weixin.qq.com/" data-text-id="f-ru-art">跳公众号 ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-ru-art">Markdown 合集正文</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-ru-art">复制长文</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-ru-art" rows="11">${{esc(draft.article_md)}}</textarea>
                </div>
              </div>
            </div>
          </div>
        </div>`;

      wireDetailTabs();
      renderRoundupCoverCanvas(document.getElementById('ru-canvas-0'), items, draft);
      items.forEach((it, i) => {{
        renderPosterCanvas(document.getElementById(`ru-canvas-${{i + 1}}`), it, {{ slideNum: i + 1, slideTotal: items.length }});
      }});
    }}

    function renderDetail(it) {{
      if (!it) return;
      const isG2C = it.direction === 'global_to_cn';
      const doneKey = `${{getActiveData().date}}:${{it.url}}`;
      const isDone = !!getDoneMap()[doneKey];
      const effStyle = state.cardStyle === 'auto' ? (it.card_lang === 'en' ? 'dark' : 'light') : state.cardStyle;

      const g2cOrder = [
        ['xhs', '① 小红书主号 ★', true],
        ['video', '② 视频号 / 抖音口播 ★', true],
        ['xen', '③ X 英文主号 ★', true],
        ['reddit', 'Reddit (每周2篇养号)', false],
        ['threads', 'Threads / Bluesky', false],
        ['article', '公众号 / 知乎', false],
        ['geek', '即刻 / 掘金', false],
      ];
      const c2gOrder = [
        ['xen', '① X 英文主号 (@作者破冰) ★', true],
        ['xhs', '② 小红书主号 ★', true],
        ['video', '③ 视频号 / 抖音口播 ★', true],
        ['reddit', 'Reddit (每周2篇养号)', false],
        ['threads', 'Threads / Bluesky', false],
        ['article', '公众号 / 知乎', false],
        ['geek', '即刻 / 掘金', false],
      ];
      const tabsOrder = isG2C ? g2cOrder : c2gOrder;
      const defTab = it.default_tab || tabsOrder[0][0];

      let seenSec = false;
      const tabsHtml = tabsOrder.map(([id, label, isCore]) => {{
        const sel = id === defTab;
        let cls = 'plat-tab ' + (isCore ? 'plat-tab-core' : 'plat-tab-sec');
        if (!isCore && !seenSec) {{ cls += ' plat-tab-divider'; seenSec = true; }}
        return `<button type="button" role="tab" class="${{cls}}" id="tab-${{id}}" data-panel="panel-${{id}}" aria-selected="${{sel ? 'true' : 'false'}}"${{sel ? ' focusgroupstart' : ''}}>${{esc(label)}}</button>`;
      }}).join('');

      const hideAttr = (id) => (id === defTab ? '' : ' hidden="until-found"');
      const rawHeroHref = resolveHeroSrc(it);
      const rawImgBtn = rawHeroHref
        ? `<a href="${{esc(rawHeroHref)}}" download="raw-${{esc(it.name)}}.png" target="_blank" rel="noopener" class="btn btn-ghost" title="下载原网页真实产品截图作为第2张配图">下载原帖实图</a>`
        : '';
      const authorSearchBtn = it.author_hint
        ? `<a href="https://x.com/search?q=${{encodeURIComponent(it.author_hint)}}&f=user" target="_blank" rel="noopener noreferrer" class="btn btn-ghost" title="0粉破冰神技：搜原作者X账号并在推文末尾 cc @他，极易获原作者转发">🔍 搜原作者 @${{esc(it.author_hint)}} 求转发 ↗</a>`
        : '';
      const redditSafeBtn = it.has_affiliate_match
        ? `<button type="button" class="btn btn-ghost" id="btn-reddit-safe" title="Reddit Karma<100 养号期严禁挂分佣链接，点此一键还原成纯开源原链">🛡️ 还原纯原链防封</button>`
        : '';

      document.getElementById('detail-inner').innerHTML = `
        <div class="detail-head">
          <div class="head-main">
            <div class="eyebrow">
              <span class="dir-tag ${{isG2C ? 'dir-g2c' : 'dir-c2g'}}">${{esc(it.dir_label)}}</span>
              <span>·</span>
              <span>${{esc(it.cat_label)}}</span>
              <span>·</span>
              <span>${{esc(it.source)}} (${{esc(it.metric)}})</span>
              ${{it.ai_polished ? '<span class="ai-badge">✦ Gemini 已深读精修</span>' : ''}}
              ${{it.has_affiliate_match ? `<span class="aff-badge">💰 已自动注入专属推广链 (${{esc(it.matched_affiliate_kw)}})</span>` : ''}}
            </div>
            <h2 class="detail-title">${{esc(it.display_title)}}</h2>
            <p class="detail-summary">${{esc(isG2C ? it.zh_summary : it.en_title)}}</p>
            <p class="detail-orig">${{esc(isG2C ? it.en_title : it.en_summary)}}</p>
            <div class="meta-actions">
              <button type="button" class="btn btn-gemini" id="btn-polish-item">✨ ${{it.ai_polished ? '用 Gemini 重新润色' : 'Gemini 精读原文润色'}}</button>
              <a href="${{esc(it.url)}}" target="_blank" rel="noopener noreferrer" class="btn">打开原帖 ↗</a>
              <a href="${{esc(it.aff_url)}}" target="_blank" rel="noopener noreferrer" class="btn btn-ghost">查 Affiliate 分佣 ↗</a>
              <input type="text" id="cur-url" class="visually-hidden" value="${{esc(it.url)}}" readonly aria-hidden="true">
              <span class="copy">
                <button type="button" class="btn btn-ghost copy-button" command="--copy" commandfor="cur-url">复制链接</button>
                <span class="tip" role="status"></span>
              </span>
              <button type="button" class="btn" id="btn-star-item" aria-pressed="${{isBacklogged(it.url) ? 'true' : 'false'}}" title="好选题先囤进待发箱，每天取1篇发防限流">${{isBacklogged(it.url) ? '★ 已囤待发' : '☆ 囤入待发箱'}}</button>
              <button type="button" class="btn" id="btn-done-toggle" aria-pressed="${{isDone ? 'true' : 'false'}}">${{isDone ? '✓ 已发布' : '○ 标记已发'}}</button>
            </div>
          </div>

          <div class="mini-card-box">
            <div class="style-pills" role="group" aria-label="海报视觉风格">
              <button type="button" class="style-pill" data-card-style="light" aria-pressed="${{effStyle === 'light'}}">浅色杂志</button>
              <button type="button" class="style-pill" data-card-style="notes" aria-pressed="${{effStyle === 'notes'}}">备忘录</button>
              <button type="button" class="style-pill" data-card-style="dark" aria-pressed="${{effStyle === 'dark'}}">暗黑极客</button>
              <button type="button" class="style-pill" data-card-style="cover" aria-pressed="${{effStyle === 'cover'}}">大字封面</button>
            </div>
            <div class="mini-card-main">
              <canvas id="active-poster-canvas" class="poster-canvas" width="1080" height="1440" title="点击放大/缩小预览（可直接按 ⌘V 粘贴你自己的截图替换配图！）"></canvas>
              <div class="mini-card-btns">
                <button type="button" class="btn btn-accent" id="btn-share-single" title="手机免解压直接存相册/分享，电脑直接下载">📱 存图/分享</button>
                <button type="button" class="btn" id="btn-copy-card">复制海报</button>
                <button type="button" class="btn btn-ghost" id="btn-upload-shot" title="点此上传本地截图，或在页面任意空白处按 ⌘V 粘贴剪贴板截图">📷 换自有图</button>
                ${{it._customHeroSrc ? '<button type="button" class="btn btn-ghost" id="btn-reset-shot">↺ 还原原图</button>' : rawImgBtn}}
                <button type="button" class="btn btn-ghost" id="btn-toggle-edit" aria-expanded="false">改字/角标</button>
              </div>
            </div>
          </div>
        </div>

        <div class="card-editor-drawer" id="card-drawer" hidden>
          <div class="field-group">
            <label for="edit-card-title">海报大标题（${{isG2C ? '中文卡' : '英文出海卡'}}）</label>
            <input type="text" id="edit-card-title" class="text-input" value="${{esc(it.card_headline)}}">
          </div>
          <div class="field-group">
            <label for="edit-card-body">海报核心金句</label>
            <input type="text" id="edit-card-body" class="text-input" value="${{esc(it.card_body)}}">
          </div>
          <div class="field-group" style="grid-column:1 / -1">
            <label for="edit-card-sticker">右上角吸睛角标贴纸（可点选快捷角标或自由输入，留空无角标）</label>
            <div style="display:flex;gap:0.35rem;flex-wrap:wrap;align-items:center">
              <input type="text" id="edit-card-sticker" class="text-input" style="max-width:190px" placeholder="如：🔥 亲测免费" value="${{esc(it.card_sticker ?? state.cardSticker)}}">
              <button type="button" class="human-chip" data-sticker-val="">无角标</button>
              <button type="button" class="human-chip" data-sticker-val="🔥 亲测免费">🔥 亲测免费</button>
              <button type="button" class="human-chip" data-sticker-val="⚡ 开源平替">⚡ 开源平替</button>
              <button type="button" class="human-chip" data-sticker-val="💰 副业利器">💰 副业利器</button>
              <button type="button" class="human-chip" data-sticker-val="🎯 保姆级实测">🎯 保姆级实测</button>
            </div>
          </div>
        </div>

        ${{renderHumanVerdictBar(it.human_note || '')}}

        <div class="tabs-wrap">
          <div class="tablist" role="tablist" focusgroup="tablist nomemory" aria-label="一鱼三吃主航道与备用平台切换">${{tabsHtml}}</div>

          <div class="panels-stack">
            <div role="tabpanel" id="panel-xen" aria-labelledby="tab-xen"${{hideAttr('xen')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">${{isG2C ? '海外 X 同步（0成本一鱼三吃）' : '🇨🇳→🌍 蓝海主阵地：发帖顺手 cc @原作者，极易获转发破冰'}}</span>
                  <div style="display:flex;gap:0.4rem;flex-wrap:wrap">
                    ${{authorSearchBtn}}
                    <button type="button" class="btn btn-accent" data-intent="x" data-text-id="f-xen">🚀 复制海报并直达 X 发帖 ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-xen">X (Twitter) English Post</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-xen">复制推文</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-xen" rows="9">${{esc(it.x_en)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-reddit" aria-labelledby="tab-reddit"${{hideAttr('reddit')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">匹配版块：<strong>${{esc(it.subreddit)}}</strong> · ⚠️ 养号期每周限发 2～3 篇（Karma&lt;100 切勿带分佣链）</span>
                  <div style="display:flex;gap:0.4rem;flex-wrap:wrap">
                    ${{redditSafeBtn}}
                    <button type="button" class="btn btn-accent" data-intent="reddit" data-sub="${{esc(it.subreddit)}}" data-title-id="f-rd-title" data-text-id="f-rd-body">🚀 带标题正文跳 ${{esc(it.subreddit)}} ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-rd-title">Reddit Title</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-rd-title">复制标题</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <input type="text" id="f-rd-title" class="text-input" value="${{esc(it.reddit_title)}}">
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-rd-body">Reddit Markdown Body</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-rd-body">复制正文</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-rd-body" rows="8">${{esc(it.reddit_body)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-threads" aria-labelledby="tab-threads"${{hideAttr('threads')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">零粉冷启动友好，一键弹窗直发</span>
                  <div style="display:flex;gap:0.4rem">
                    <button type="button" class="btn btn-accent" data-intent="threads" data-text-id="f-threads">🚀 直达 Threads ↗</button>
                    <button type="button" class="btn" data-intent="bsky" data-text-id="f-threads">直达 Bluesky ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-threads">Threads / Bluesky Post</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-threads">复制文案</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-threads" rows="8">${{esc(it.threads_en)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-xhs" aria-labelledby="tab-xhs"${{hideAttr('xhs')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">标题 ≤20 字独立拆分 · 正文 0 外链防限流</span>
                  <button type="button" class="btn btn-accent" data-copy-open="https://creator.xiaohongshu.com/publish/publish?source=official" data-text-id="f-xhs-body">🚀 复制正文并打开小红书后台 ↗</button>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-xhs-title">小红书标题</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-xhs-title">复制标题</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <input type="text" id="f-xhs-title" class="text-input" value="${{esc(it.xhs_title)}}">
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-xhs-body">小红书正文 + 标签</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-xhs-body">复制正文</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-xhs-body" rows="9">${{esc(it.xhs_body)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-video" aria-labelledby="tab-video"${{hideAttr('video')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">35 秒三段式口播稿（点右侧全屏大字提词器可直接架手机/电脑开录）</span>
                  <div style="display:flex;gap:0.4rem;flex-wrap:wrap">
                    <button type="button" class="btn btn-gemini" data-teleprompter="f-vid-script">🎥 全屏大字提词器</button>
                    <button type="button" class="btn btn-accent" data-copy-open="https://creator.douyin.com/creator-micro/content/upload" data-text-id="f-vid-title">🚀 跳抖音发布 ↗</button>
                    <button type="button" class="btn" data-copy-open="https://channels.weixin.qq.com/platform/post/create" data-text-id="f-vid-title">跳视频号 ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-vid-title">短视频标题 + 标签</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-vid-title">复制标题</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <input type="text" id="f-vid-title" class="text-input" value="${{esc(it.video_title)}}">
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-vid-script">分镜与口播台词</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-vid-script">复制台词</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-vid-script" rows="8">${{esc(it.video_script)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-article" aria-labelledby="tab-article"${{hideAttr('article')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">深度解读段（整篇合集可点右上角按钮一键复制）</span>
                  <div style="display:flex;gap:0.4rem">
                    <button type="button" class="btn btn-accent" data-copy-open="https://zhuanlan.zhihu.com/write" data-text-id="f-art">🚀 跳知乎写文章 ↗</button>
                    <button type="button" class="btn" data-copy-open="https://mp.weixin.qq.com/" data-text-id="f-art">跳公众号 ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-art">公众号 / 知乎专栏段落</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-art">复制段落</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-art" rows="9">${{esc(it.article_md)}}</textarea>
                </div>
              </div>
            </div>

            <div role="tabpanel" id="panel-geek" aria-labelledby="tab-geek"${{hideAttr('geek')}}>
              <div class="panel-body">
                <div class="panel-toolbar">
                  <span class="panel-tag">克制极客讨论体</span>
                  <div style="display:flex;gap:0.4rem">
                    <button type="button" class="btn btn-accent" data-copy-open="https://web.okjike.com/" data-text-id="f-geek">🚀 跳即刻 Web ↗</button>
                    <button type="button" class="btn" data-copy-open="https://juejin.cn/pins" data-text-id="f-geek">跳掘金沸点 ↗</button>
                  </div>
                </div>
                <div class="field-group">
                  <div class="field-head">
                    <label for="f-geek">即刻 / 掘金动态</label>
                    <span class="copy">
                      <button type="button" class="btn copy-button" command="--copy" commandfor="f-geek">复制动态</button>
                      <span class="tip" role="status"></span>
                    </span>
                  </div>
                  <textarea id="f-geek" rows="7">${{esc(it.geek_post)}}</textarea>
                </div>
              </div>
            </div>
          </div>
        </div>`;

      wireDetailTabs();
      renderPosterCanvas(document.getElementById('active-poster-canvas'), it);
    }}

    function wireDetailTabs() {{
      const tablist = document.querySelector('#detail-inner [role="tablist"]');
      if (!tablist) return;
      const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
      function activate(tab) {{
        tabs.forEach((t) => {{
          const on = t === tab;
          t.setAttribute('aria-selected', on ? 'true' : 'false');
          t.toggleAttribute('focusgroupstart', on);
          if (!('focusGroup' in HTMLElement.prototype)) t.tabIndex = on ? 0 : -1;
          const p = document.getElementById(t.dataset.panel);
          if (p) {{ if (on) p.removeAttribute('hidden'); else p.setAttribute('hidden', 'until-found'); }}
        }});
      }}
      if (!('focusGroup' in HTMLElement.prototype)) {{
        tabs.forEach((t) => (t.tabIndex = t.getAttribute('aria-selected') === 'true' ? 0 : -1));
        tablist.addEventListener('keydown', (e) => {{
          const i = tabs.indexOf(document.activeElement);
          if (i < 0) return;
          let n = -1;
          if (e.key === 'ArrowRight') n = (i + 1) % tabs.length;
          else if (e.key === 'ArrowLeft') n = (i - 1 + tabs.length) % tabs.length;
          else if (e.key === 'Home') n = 0;
          else if (e.key === 'End') n = tabs.length - 1;
          if (n >= 0) {{ e.preventDefault(); tabs[n].focus(); activate(tabs[n]); }}
        }});
      }}
      tablist.addEventListener('click', (e) => {{ const t = e.target.closest('[role="tab"]'); if (t) activate(t); }});
      tablist.addEventListener('focusin', (e) => {{ const t = e.target.closest('[role="tab"]'); if (t && t.getAttribute('aria-selected') !== 'true') activate(t); }});
      document.querySelectorAll('#detail-inner [role="tabpanel"]').forEach((p) => {{
        p.addEventListener('beforematch', () => {{ const t = document.getElementById(p.getAttribute('aria-labelledby')); if (t) activate(t); }});
      }});
    }}

    // --- Clipboard, Canvas Export & Actions ---
    const timers = new WeakMap();
    const handledStamp = new WeakMap();
    let lastMessage = '';

    function legacyCopy(text) {{
      const prev = document.activeElement;
      const f = Object.assign(document.createElement('textarea'), {{ value: text }});
      f.setAttribute('readonly', '');
      f.style.cssText = 'position:fixed;inset-block-start:0;opacity:0';
      document.body.append(f);
      f.select();
      try {{ return document.execCommand('copy'); }} catch {{ return false; }}
      finally {{ f.remove(); prev?.focus({{ preventScroll: true }}); }}
    }}

    async function writeText(text) {{
      if (!window.isSecureContext || !navigator.clipboard?.writeText) return legacyCopy(text);
      try {{ await navigator.clipboard.writeText(text); return true; }} catch {{ return legacyCopy(text); }}
    }}

    function reportCopy(button, ok) {{
      const tip = button.nextElementSibling;
      if (!tip) return;
      clearTimeout(timers.get(button));
      button.removeAttribute('data-copied');
      button.removeAttribute('data-failed');
      let msg = ok ? '已复制' : '请按 ⌘C';
      if (msg === lastMessage) msg += '\u00A0';
      lastMessage = msg;
      tip.textContent = '';
      void button.offsetWidth;
      button.setAttribute(ok ? 'data-copied' : 'data-failed', '');
      requestAnimationFrame(() => (tip.textContent = msg));
      timers.set(button, setTimeout(() => {{
        button.removeAttribute('data-copied');
        button.removeAttribute('data-failed');
        tip.textContent = '';
      }}, 2000));
    }}

    async function handleCopyBtn(button, target) {{
      if (!button || !target) return;
      const now = Date.now();
      if (now - (handledStamp.get(button) || 0) < 120) return;
      handledStamp.set(button, now);
      const val = target.matches('input, textarea') ? target.value : target.innerText.trim();
      if (!val) return;
      const ok = await writeText(val);
      reportCopy(button, ok);
    }}

    document.addEventListener('command', (e) => {{
      if (e.command?.startsWith('--copy')) handleCopyBtn(e.source || e.invoker, e.target);
    }}, true);

    function canvasToBlob(canvas) {{
      return new Promise((resolve, reject) => {{
        canvas.toBlob((b) => b ? resolve(b) : reject(new Error('PNG encode failed')), 'image/png');
      }});
    }}

    function flashStatus(msg) {{
      const el = document.getElementById('global-status');
      el.textContent = msg;
      setTimeout(() => {{ if (el.textContent === msg) el.textContent = ''; }}, 3600);
    }}

    async function copyCanvasPngById(canvasId) {{
      const canvas = document.getElementById(canvasId || 'active-poster-canvas');
      if (!canvas || !navigator.clipboard?.write || typeof ClipboardItem === 'undefined') return false;
      try {{
        const blob = await canvasToBlob(canvas);
        await navigator.clipboard.write([new ClipboardItem({{ 'image/png': blob }})]);
        return true;
      }} catch {{ return false; }}
    }}

    async function copyActivePosterPng() {{
      return copyCanvasPngById('active-poster-canvas');
    }}

    function setMobilePane(pane) {{
      document.body.dataset.mobilePane = pane;
      const fBtn = document.getElementById('mob-tab-feed');
      const dBtn = document.getElementById('mob-tab-detail');
      if (fBtn) {{
        fBtn.setAttribute('aria-pressed', String(pane === 'feed'));
        fBtn.classList.toggle('btn-accent', pane === 'feed');
      }}
      if (dBtn) {{
        dBtn.setAttribute('aria-pressed', String(pane === 'detail'));
        dBtn.classList.toggle('btn-accent', pane === 'detail');
      }}
    }}

    function applyCustomHeroFile(file) {{
      if (!file || !String(file.type || '').startsWith('image/')) return;
      const reader = new FileReader();
      reader.onload = () => {{
        const dataUrl = String(reader.result || '');
        if (!dataUrl) return;
        const target = state.mode === 'roundup'
          ? getPickedItems()[0]
          : getActiveData().items.find((x) => x.id === state.selectedId);
        if (!target) return;
        target._customHeroSrc = dataUrl;
        renderFeed();
        flashStatus('✓ 已嵌入你上传/粘贴的自有实测截图（海报已实时重绘）！');
      }};
      reader.readAsDataURL(file);
    }}

    async function downloadCanvasPng(canvas, filename) {{
      const blob = await canvasToBlob(canvas);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2500);
    }}

    async function shareOrSaveCanvases(canvases, names, title, copyTextId, preferNativeShare) {{
      if (!canvases.length) return;
      if (copyTextId) {{
        const txt = document.getElementById(copyTextId)?.value || '';
        if (txt) await writeText(txt);
      }}
      const files = [];
      for (let i = 0; i < canvases.length; i++) {{
        const blob = await canvasToBlob(canvases[i]);
        files.push(new File([blob], names[i] || `slide-${{i + 1}}.png`, {{ type: 'image/png' }}));
      }}
      const isTouchDevice = window.matchMedia('(pointer: coarse)').matches || /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
      if ((preferNativeShare || isTouchDevice) && navigator.canShare && navigator.canShare({{ files }})) {{
        try {{
          await navigator.share({{ files, title: title || 'CrossFlow 海报' }});
          flashStatus(`✓ 已呼出系统存图/分享菜单（共 ${{files.length}} 张高清图，文案已同步复制）`);
          return;
        }} catch (err) {{
          if (err && err.name === 'AbortError') return;
        }}
      }}
      if (files.length === 1) {{
        await downloadCanvasPng(canvases[0], files[0].name);
        flashStatus('✓ 已下载 1080×1440 高清海报 PNG');
      }} else {{
        const entries = [];
        for (const f of files) {{
          entries.push({{ name: f.name, bytes: new Uint8Array(await f.arrayBuffer()) }});
        }}
        const zipBlob = buildZipBlob(entries);
        const url = URL.createObjectURL(zipBlob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `CrossFlow-${{getActiveData().date}}-合集套卡-${{entries.length}}P.zip`;
        document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 2500);
        flashStatus(`✓ 当前桌面浏览器不支持多图系统分享面板，已自动打包下载 ${{entries.length}} 张套卡 ZIP`);
      }}
    }}

    async function callGeminiBrowserJson(prompt, explicitKey, explicitModel) {{
      const cfg = getLocalStaticCfg();
      const key = (explicitKey || cfg.gemini_api_key || '').trim();
      const mdl = (explicitModel || cfg.gemini_model || 'gemini-2.5-flash').replace(/[^a-zA-Z0-9._-]/g, '');
      if (!key) throw new Error('请先在上方设置中填入你的 Gemini API Key（仅保存在当前浏览器本地）');
      const resp = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${{mdl}}:generateContent`, {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json', 'x-goog-api-key': key }},
        body: JSON.stringify({{
          contents: [{{ parts: [{{ text: prompt }}] }}],
          generationConfig: {{ temperature: 0.75, responseMimeType: 'application/json' }},
        }}),
      }});
      const raw = await resp.json().catch(() => ({{}}));
      if (!resp.ok) throw new Error(`Gemini HTTP ${{resp.status}}: ${{raw?.error?.message || '调用失败'}}`);
      const text = (raw?.candidates?.[0]?.content?.parts || []).map((p) => p.text || '').join('').trim();
      return JSON.parse(text.replace(/^```(?:json)?\\s*|\\s*```$/gs, '').trim());
    }}

    async function polishItemBrowser(item, human_note) {{
      const isG2C = item.direction === 'global_to_cn';
      const personaDesc = getActivePersona().prompt;
      const noteLine = human_note ? `\\n【博主亲自试玩的一手感受（必须自然融进小红书开头、口播稿与X推文中）】：“${{human_note}}”\\n` : '';
      const cardRule = isG2C
        ? 'card_headline(14字内中文海报短标题)、card_body(38字内大白话痛点提炼)、card_bullets(3条20字内干货细节数组)'
        : 'card_headline(punchy 4-7 word English headline)、card_body(1-sentence English value prop <120 chars)、card_bullets(3 English bullets <55 chars)';
      const prompt = `【当前博主人设定位】${{personaDesc}}\\n请基于以下原帖真实摘录重写多端文案，严禁机翻套话与AI八股文。${{noteLine}}
【选题】方向：${{item.dir_label}} | 来源：${{item.source}} (${{item.metric}}) | 标题：${{item.full_name}} | 摘要：${{item.tagline}} | 链接：${{item.url}} | 版块：${{item.subreddit}}
【原帖正文摘录】${{item.excerpt || item.tagline}}
请输出严格JSON，包含：display_title, zh_summary, en_title, ${{cardRule}}, xhs_title(≤19字), xhs_body(严禁任何http网址外链，带贴合该人设的#标签), video_title, video_script(35秒口播稿), article_md(0外链), geek_post, x_en(末尾附 ${{item.url}}), threads_en(末尾附 ${{item.url}}), reddit_title, reddit_body(附 ${{item.url}})。`;
      const res = await callGeminiBrowserJson(prompt);
      Object.assign(item, res);
      if (Array.isArray(item.card_bullets)) item.card_bullets = item.card_bullets.slice(0, 3).map(String);
      item.xhs_title = String(item.xhs_title || '').slice(0, 20);
      item.xhs_body = String(item.xhs_body || '').replace(/https?:\\/\\/\\S+/gi, '').trim();
      if (human_note) item.human_note = human_note;
      item.ai_polished = true;
      item.ai_model = getLocalStaticCfg().gemini_model || 'gemini-2.5-flash';
      return applyMonetizationClient(item, monetizeCfg);
    }}

    async function polishRoundupBrowser(items, human_note) {{
      const n = items.length;
      const brief = items.slice(0, 8).map((it, i) =>
        `${{i + 1}}. ${{it.display_title}} (${{it.en_title}}) | ${{it.source}} ${{it.metric}} | ${{it.zh_summary}} | Link: ${{it.matched_affiliate_url || it.out_url || it.url}}`
      ).join('\\n');
      const noteLine = human_note ? `\\n【博主亲自实测总评（必须自然融入开头）】：“${{human_note}}”\\n` : '';
      const prompt = `【当前博主人设定位】${{getActivePersona().prompt}}\\n请将以下 ${{n}} 个高潜项目串联成合集套卡文案与英文 X Thread，严禁套话。${{noteLine}}
${{brief}}
输出严格JSON，含：cover_kicker(14字内), cover_headline(16字内带数字${{n}}), cover_sub(28字内), xhs_title(≤19字), xhs_body(按P2..P${{n + 1}}拆解，严禁http外链), x_tweets(长度${{n + 1}}的英文推文数组，第1条强钩子无外链，后${{n}}条逐个带对应Link), video_title, video_script(45秒卡点口播), article_md(0外链)。`;
      const res = await callGeminiBrowserJson(prompt);
      res.xhs_title = String(res.xhs_title || '').slice(0, 20);
      res.xhs_body = String(res.xhs_body || '').replace(/https?:\\/\\/\\S+/gi, '').trim();
      res.ai_model = getLocalStaticCfg().gemini_model || 'gemini-2.5-flash';
      return res;
    }}

    async function huntTopicBrowser(topic) {{
      const badRe = /(vpn|proxy|shadowsocks|v2ray|clash|crypto|bitcoin|web3|nft|casino|nsfw|porn|hentai|nudify|deepfake|uncensored|no[-_\\s]?filter|crack|keygen)/i;
      if (badRe.test(topic)) throw new Error('该话题触及合规过滤项，请更换其他话题');
      const dateStr = getActiveData().date;
      const [ghResp, hfResp, hnResp] = await Promise.allSettled([
        fetch(`https://api.github.com/search/repositories?q=${{encodeURIComponent(topic + ' stars:>12')}}&sort=stars&order=desc&per_page=10`).then((r) => r.ok ? r.json() : {{}}),
        fetch(`https://huggingface.co/api/spaces?search=${{encodeURIComponent(topic)}}&sort=trendingScore&direction=-1&limit=4`).then((r) => r.ok ? r.json() : []),
        fetch(`https://hn.algolia.com/api/v1/search?query=${{encodeURIComponent(topic)}}&tags=story&numericFilters=points>10&hitsPerPage=4`).then((r) => r.ok ? r.json() : {{}}),
      ]);
      const raw = [];
      for (const r of (ghResp.value?.items || [])) {{
        const desc = String(r.description || `Open-source project for ${{topic}}`);
        if (badRe.test(r.full_name + ' ' + desc)) continue;
        const isCn = /[\\u4e00-\\u9fff]/.test(desc);
        const stars = Number(r.stargazers_count || 0);
        raw.push({{
          direction: isCn ? 'cn_to_global' : 'global_to_cn',
          category: 'creator',
          source: isCn ? 'GitHub 国产创作' : 'GitHub',
          metric: `${{stars.toLocaleString()}} ★`,
          en_metric: `${{stars.toLocaleString()}} GitHub stars`,
          name: r.name,
          full_name: r.full_name,
          url: r.html_url,
          tagline: desc,
          meta: `${{r.language || 'AI'}} · ${{stars.toLocaleString()}} ★`,
          hero_image: `https://opengraph.githubassets.com/1/${{r.full_name}}`,
        }});
      }}
      for (const sp of (Array.isArray(hfResp.value) ? hfResp.value : []).slice(0, 3)) {{
        if (!sp?.id || badRe.test(sp.id)) continue;
        const likes = Number(sp.likes || 0);
        raw.push({{
          direction: 'global_to_cn',
          category: 'creator',
          source: 'HF Spaces',
          metric: `${{likes}} ♥`,
          en_metric: `Trending Space on Hugging Face (${{likes}} likes)`,
          name: sp.id.split('/').pop(),
          full_name: sp.id,
          url: `https://huggingface.co/spaces/${{sp.id}}`,
          tagline: sp.ai_short_description || `Interactive AI Space (${{sp.id}}) for ${{topic}}`,
          meta: `HF 在线 Demo · ${{likes}} 收藏`,
          hero_image: `https://cdn-thumbnails.huggingface.co/social-thumbnails/spaces/${{sp.id}}.png`,
        }});
      }}
      for (const h of (hnResp.value?.hits || []).slice(0, 3)) {{
        if (!h?.title || badRe.test(h.title)) continue;
        const pts = Number(h.points || 0), cmts = Number(h.num_comments || 0);
        raw.push({{
          direction: 'global_to_cn',
          category: 'indie',
          source: 'Hacker News',
          metric: `${{pts}} 赞 · ${{cmts}} 评`,
          en_metric: `${{pts}} pts & ${{cmts}} comments on HN`,
          name: h.title.slice(0, 32),
          full_name: h.title,
          url: h.url || `https://news.ycombinator.com/item?id=${{h.objectID}}`,
          tagline: h.title,
          meta: `硅谷社区热议 · ${{pts}} 赞`,
          hero_image: '',
        }});
      }}
      const items = raw.slice(0, 12).map((it, idx) => {{
        const isG2C = it.direction === 'global_to_cn';
        const author = (it.url.match(/github\\.com\\/([^/]+)/) || it.url.match(/spaces\\/([^/]+)/) || [])[1] || '';
        const built = Object.assign(it, {{
          id: `topic-item-${{idx + 1}}`,
          rank: idx + 1,
          dir_label: isG2C ? '🌍→🇨🇳 抓国外 · 发国内' : '🇨🇳→🌍 抓国内 · 发海外',
          cat_label: '视频与自媒体 ★',
          default_tab: isG2C ? 'xhs' : 'xen',
          author_hint: author,
          human_note: '',
          zh_title: it.full_name,
          zh_summary: it.tagline,
          en_title: it.full_name,
          en_summary: it.tagline,
          display_title: it.name,
          subreddit: 'r/SideProject',
          aff_url: `https://www.google.com/search?q=${{encodeURIComponent('"' + it.name + '" affiliate program')}}`,
          footer_url: it.source,
          excerpt: it.tagline,
          card_lang: isG2C ? 'zh' : 'en',
          card_kicker: isG2C ? `海外一手情报 · ${{topic}}` : `CHINA TECH RADAR · CREATOR`,
          card_headline: it.name.slice(0, 24),
          card_body: it.tagline.slice(0, 110),
          card_bullets: [
            isG2C ? `热度：${{it.source}} (${{it.metric}})` : `Traction: ${{it.en_metric}}`,
            `核心：${{it.tagline.slice(0, 36)}}`,
            isG2C ? '点右上角 ✨ Gemini 可直接浏览器精修中文笔记' : 'Tap ✨ Gemini to rewrite into native English post',
          ],
          xhs_title: `自媒体/提效省事了：${{it.name}}`.slice(0, 20),
          xhs_body: `今天围绕「${{topic}}」在 ${{it.source}} 挖到一个高热度项目（${{it.metric}}）：\\n「${{it.name}}」\\n\\n💡 核心功能：\\n${{it.tagline}}\\n\\n📌 感兴趣搜名字「${{it.name}}」即可（纯技术分享无广，0外链）。\\n\\n${{getActivePersona().tags}}`,
          video_title: `提效省事了：${{it.name}} ${{getActivePersona().tags}}`,
          video_script: `【前3秒钩子】\\n“做「${{topic}}」的朋友看过来，今天在 ${{it.source}} 挖到《${{it.name}}》（${{it.metric}}）！”\\n\\n【中间20秒核心拆解】\\n“它主打的就是：${{it.tagline}}。”\\n\\n【结尾5秒互动】\\n“怕忘先点收藏，点 ✨ Gemini 润色可一键转成大白话口播稿！”`,
          article_md: `### ${{it.name}}（${{it.source}} ${{it.metric}}）\\n\\n- **核心**：${{it.tagline}}\\n- **检索词**：\\`${{it.full_name}}\\``,
          geek_post: `【${{topic}}】${{it.name}}（${{it.source}} · ${{it.metric}}）\\n\\n${{it.tagline}}`,
          x_en: `Spotted ${{it.full_name}} gaining traction on ${{it.source}} (${{it.en_metric}}) 👀\\n\\n→ ${{it.tagline.slice(0, 140)}}\\n\\n${{it.url}}`,
          threads_en: `Worth checking out for ${{topic}}: ${{it.full_name}} (${{it.en_metric}}) ⚡\\n\\n${{it.tagline.slice(0, 130)}}\\n\\n${{it.url}}`,
          reddit_title: it.full_name.slice(0, 130),
          reddit_body: `Came across **${{it.full_name}}** (${{it.en_metric}}):\\n\\n${{it.tagline}}\\n\\nLink: ${{it.url}}`,
        }});
        return applyMonetizationClient(built, monetizeCfg);
      }});
      return {{
        date: dateStr,
        topic,
        items,
        roundup_md: items.map((x) => x.article_md).join('\\n\\n'),
      }};
    }}

    async function authedPost(url, bodyObj) {{
      let token = localStorage.getItem('hunter_token') || '';
      let resp = await fetch(url, {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json', 'X-Hunter-Token': token }},
        body: JSON.stringify(bodyObj || {{}})
      }});
      if (resp.status === 401) {{
        token = window.prompt('请输入工作台操作口令 (HUNTER_TOKEN)：') || '';
        if (token) {{
          localStorage.setItem('hunter_token', token);
          resp = await fetch(url, {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json', 'X-Hunter-Token': token }},
            body: JSON.stringify(bodyObj || {{}})
          }});
        }}
      }}
      return resp;
    }}

    document.addEventListener('click', async (e) => {{
      const copyBtn = e.target.closest('button[command^="--copy"]');
      if (copyBtn && !e.defaultPrevented) {{
        const t = document.getElementById(copyBtn.getAttribute('commandfor'));
        if (t) handleCopyBtn(copyBtn, t);
        return;
      }}

      if (e.target.closest('#btn-ai-settings')) {{
        const btn = e.target.closest('#btn-ai-settings');
        const barEl = document.getElementById('ai-config-bar');
        barEl.hidden = !barEl.hidden;
        btn.setAttribute('aria-expanded', String(!barEl.hidden));
        if (!barEl.hidden) document.getElementById('gemini-key-input').focus();
        return;
      }}

      if (e.target.closest('#btn-unmask-key')) {{
        const btn = e.target.closest('#btn-unmask-key');
        const inp = document.getElementById('gemini-key-input');
        const show = inp.type === 'password';
        inp.type = show ? 'text' : 'password';
        btn.setAttribute('aria-pressed', String(show));
        btn.textContent = show ? '隐藏' : '显示';
        return;
      }}

      if (e.target.closest('#mob-tab-feed')) {{
        setMobilePane('feed');
        return;
      }}
      if (e.target.closest('#mob-tab-detail')) {{
        setMobilePane('detail');
        return;
      }}

      if (e.target.closest('#btn-backlog-ds')) {{
        syncBacklogDataset();
        if (!getBacklogList().length && currentDatasetKey !== 'backlog') {{
          flashStatus('⭐ 待发囤稿箱还是空的：在好选题里点「☆ 囤入待发箱」即可跨日期暂存');
          return;
        }}
        currentDatasetKey = currentDatasetKey === 'backlog' ? 'default' : 'backlog';
        pickedIds.clear();
        state.mode = 'single';
        state.roundupDraft = null;
        state.selectedId = getActiveData().items[0]?.id || null;
        renderFeed();
        return;
      }}

      if (e.target.closest('#btn-star-item')) {{
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (!cur) return;
        const added = toggleBacklogItem(cur);
        if (!added && currentDatasetKey === 'backlog') {{
          state.selectedId = getActiveData().items[0]?.id || null;
        }}
        renderFeed();
        flashStatus(added
          ? `⭐ 已囤入待发箱（当前共 ${{getBacklogList().length}} 篇存粮，每天取 1 篇精发防刷屏限流）`
          : '已从待发囤稿箱移除');
        return;
      }}

      const stickerChip = e.target.closest('[data-sticker-val]');
      if (stickerChip) {{
        const val = stickerChip.dataset.stickerVal || '';
        state.cardSticker = val;
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (cur) cur.card_sticker = val;
        const inp = document.getElementById('edit-card-sticker');
        if (inp) inp.value = val;
        renderPosterCanvas(document.getElementById('active-poster-canvas'), cur);
        return;
      }}

      if (e.target.closest('#btn-upload-shot')) {{
        document.getElementById('custom-img-input')?.click();
        return;
      }}

      if (e.target.closest('#btn-reset-shot')) {{
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (cur && cur._customHeroSrc) {{
          delete cur._customHeroSrc;
          renderFeed();
          flashStatus('↺ 已还原为原帖默认配图');
        }}
        return;
      }}

      const tpTrigger = e.target.closest('[data-teleprompter]');
      if (tpTrigger) {{
        const srcEl = document.getElementById(tpTrigger.dataset.teleprompter);
        const tpDialog = document.getElementById('teleprompter-dialog');
        if (srcEl && tpDialog) {{
          document.getElementById('tp-text').textContent = srcEl.value || '暂无口播稿内容';
          const stage = document.getElementById('tp-stage');
          if (stage) stage.scrollTop = 0;
          tpDialog.showModal();
        }}
        return;
      }}

      if (e.target.closest('#btn-share-single')) {{
        const btn = e.target.closest('#btn-share-single');
        if (btn.getAttribute('aria-disabled') === 'true') return;
        const canvas = document.getElementById('active-poster-canvas');
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (!canvas || !cur) return;
        btn.setAttribute('aria-disabled', 'true');
        try {{
          await renderPosterCanvas(canvas, cur);
          const slug = (cur.name || 'poster').replace(/[^a-zA-Z0-9\\u4e00-\\u9fa5_-]+/g, '_');
          const copyId = cur.direction === 'global_to_cn' ? 'f-xhs-body' : 'f-xen';
          await shareOrSaveCanvases([canvas], [`${{getActiveData().date}}-${{slug}}.png`], cur.display_title, copyId, false);
        }} catch (err) {{
          flashStatus('⚠️ 存图失败：' + (err.message || '未知错误'));
        }} finally {{
          btn.removeAttribute('aria-disabled');
        }}
        return;
      }}

      if (e.target.closest('#btn-share-roundup')) {{
        const btn = e.target.closest('#btn-share-roundup');
        if (btn.getAttribute('aria-disabled') === 'true') return;
        const canvases = Array.from(document.querySelectorAll('.roundup-slide-canvas'));
        if (!canvases.length) return;
        btn.setAttribute('aria-disabled', 'true');
        const origText = btn.textContent;
        btn.textContent = '📱 正在合成高清多图…';
        try {{
          const items = getPickedItems();
          await renderRoundupCoverCanvas(document.getElementById('ru-canvas-0'), items, state.roundupDraft || buildRoundupDefaultCopy(items));
          for (let i = 0; i < items.length; i++) {{
            await renderPosterCanvas(document.getElementById(`ru-canvas-${{i + 1}}`), items[i], {{ slideNum: i + 1, slideTotal: items.length }});
          }}
          const names = canvases.map((cv, idx) => cv.dataset.slideName || `0${{idx}}-slide.png`);
          await shareOrSaveCanvases(canvases, names, (state.roundupDraft || {{}}).cover_headline || 'CrossFlow 合集套卡', 'f-ru-xhs-body', true);
        }} catch (err) {{
          flashStatus('⚠️ 存图失败：' + (err.message || '未知错误'));
        }} finally {{
          btn.removeAttribute('aria-disabled');
          btn.textContent = origText;
        }}
        return;
      }}

      const styleBtn = e.target.closest('[data-card-style]');
      if (styleBtn) {{
        state.cardStyle = styleBtn.dataset.cardStyle;
        document.querySelectorAll('[data-card-style]').forEach((b) => b.setAttribute('aria-pressed', String(b === styleBtn)));
        if (state.mode === 'roundup') {{
          const items = getPickedItems();
          renderRoundupCoverCanvas(document.getElementById('ru-canvas-0'), items, state.roundupDraft || buildRoundupDefaultCopy(items));
          items.forEach((it, i) => renderPosterCanvas(document.getElementById(`ru-canvas-${{i + 1}}`), it, {{ slideNum: i + 1, slideTotal: items.length }}));
        }} else {{
          const cur = getActiveData().items.find((x) => x.id === state.selectedId);
          renderPosterCanvas(document.getElementById('active-poster-canvas'), cur);
        }}
        return;
      }}

      if (e.target.closest('#btn-pick-top5')) {{
        pickTop5();
        if (getPickedItems().length >= 2) {{
          state.mode = 'roundup';
          if (window.innerWidth <= 860) setMobilePane('detail');
          renderFeed();
          flashStatus(`✓ 已智选 ${{getPickedItems().length}} 款高潜项目并生成多图套卡与 X Thread`);
        }} else {{
          flashStatus('当前列表不足 2 条，请切换筛选后再试');
        }}
        return;
      }}

      if (e.target.closest('#btn-open-roundup')) {{
        if (getPickedItems().length < 2) pickTop5();
        if (getPickedItems().length >= 2) {{
          state.mode = 'roundup';
          if (window.innerWidth <= 860) setMobilePane('detail');
          renderFeed();
        }} else {{
          flashStatus('请至少勾选 2 个项目以生成合集套卡');
        }}
        return;
      }}

      if (e.target.closest('#btn-clear-picks')) {{
        pickedIds.clear();
        state.mode = 'single';
        state.roundupDraft = null;
        renderFeed();
        return;
      }}

      if (e.target.closest('#btn-exit-roundup')) {{
        state.mode = 'single';
        renderFeed();
        return;
      }}

      const copySlideBtn = e.target.closest('[data-copy-slide]');
      if (copySlideBtn) {{
        const ok = await copyCanvasPngById(copySlideBtn.dataset.copySlide);
        flashStatus(ok ? '✓ 该张海报已复制到剪贴板，可直接 ⌘V 粘贴' : '当前环境请点上方一键下载 ZIP 套卡');
        return;
      }}

      if (e.target.closest('#btn-dl-zip')) {{
        const btn = e.target.closest('#btn-dl-zip');
        if (btn.getAttribute('aria-disabled') === 'true') return;
        const canvases = Array.from(document.querySelectorAll('.roundup-slide-canvas'));
        if (!canvases.length) return;
        btn.setAttribute('aria-disabled', 'true');
        const origLabel = btn.textContent;
        btn.textContent = '📦 正在合成高清 PNG 并打包 ZIP…';
        try {{
          const items = getPickedItems();
          await renderRoundupCoverCanvas(document.getElementById('ru-canvas-0'), items, state.roundupDraft || buildRoundupDefaultCopy(items));
          for (let i = 0; i < items.length; i++) {{
            await renderPosterCanvas(document.getElementById(`ru-canvas-${{i + 1}}`), items[i], {{ slideNum: i + 1, slideTotal: items.length }});
          }}
          const entries = [];
          for (const cv of canvases) {{
            const blob = await canvasToBlob(cv);
            const buf = await blob.arrayBuffer();
            entries.push({{ name: cv.dataset.slideName || 'slide.png', bytes: new Uint8Array(buf) }});
          }}
          const zipBlob = buildZipBlob(entries);
          const a = document.createElement('a');
          a.href = URL.createObjectURL(zipBlob);
          a.download = `CrossFlow-${{getActiveData().date}}-合集套卡-${{entries.length}}P.zip`;
          document.body.append(a); a.click(); a.remove();
          flashStatus(`✓ 已打包下载 ${{entries.length}} 张 1080×1440 高清套卡 ZIP！`);
        }} catch (err) {{
          flashStatus('⚠️ 打包失败：' + (err.message || '未知错误'));
        }} finally {{
          btn.removeAttribute('aria-disabled');
          btn.textContent = origLabel;
        }}
        return;
      }}

      const humanChip = e.target.closest('[data-human-chip]');
      if (humanChip) {{
        const inp = document.getElementById('human-note-input');
        if (inp) {{ inp.value = humanChip.dataset.humanChip; inp.focus(); }}
        return;
      }}

      if (e.target.closest('#btn-apply-human')) {{
        const note = document.getElementById('human-note-input')?.value.trim() || '';
        if (!note) {{ document.getElementById('human-note-input')?.focus(); return; }}
        const cleanCnNote = note.replace(/https?:\\/\\/\\S+/gi, '').trim();
        if (state.mode === 'roundup') {{
          const draft = state.roundupDraft || buildRoundupDefaultCopy(getPickedItems());
          draft.human_note = cleanCnNote;
          const prefix = `🗣️ 实测真话：${{cleanCnNote}}\\n\\n`;
          draft.xhs_body = prefix + draft.xhs_body.replace(/^🗣️ 实测真话：.*?\\n\\n/s, '');
          draft.video_script = draft.video_script.replace(/【前3秒合集强钩子[^】]*】\\n/, `$&“先说我刚亲自试完的实话：${{cleanCnNote}}！”\\n`);
          renderRoundup(getPickedItems());
        }} else {{
          const cur = getActiveData().items.find((x) => x.id === state.selectedId);
          if (cur) {{
            cur.human_note = cleanCnNote;
            cur.xhs_body = `🗣️ 刚试完说句大实话：${{cleanCnNote}}。\\n\\n` + cur.xhs_body.replace(/^🗣️ 刚试完说句大实话：.*?\\n\\n/s, '');
            cur.video_script = cur.video_script.replace(/【中间20秒核心拆解】\\n/, `【中间20秒核心拆解】\\n“我刚上手试了一下：${{cleanCnNote}}。”\\n`);
            renderDetail(cur);
          }}
        }}
        flashStatus('✓ 已将你的真人实测大实话织入小红书与视频号口播稿！（点 ✨ Gemini 润色可进一步深度融合三端）');
        return;
      }}

      if (e.target.closest('#btn-reddit-safe')) {{
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        const rdEl = document.getElementById('f-rd-body');
        if (cur && rdEl && cur.matched_affiliate_url && cur.orig_url) {{
          rdEl.value = rdEl.value.split(cur.matched_affiliate_url).join(cur.orig_url);
          cur.reddit_body = rdEl.value;
          flashStatus('🛡️ 已将此帖 Reddit 链接还原为纯开源/产品原链，养号期发帖更安全');
        }}
        return;
      }}

      const quickTopicBtn = e.target.closest('[data-quick-topic]');
      if (quickTopicBtn) {{
        const qTopic = quickTopicBtn.dataset.quickTopic;
        const cachedKey = 'topic:' + qTopic;
        if (datasets.has(cachedKey)) {{
          currentDatasetKey = cachedKey;
          pickedIds.clear();
          state.mode = 'single';
          state.selectedId = getActiveData().items[0]?.id || null;
          renderFeed();
          return;
        }}
        document.getElementById('topic-q').value = qTopic;
        document.getElementById('topic-form').requestSubmit();
        return;
      }}

      if (e.target.closest('#btn-polish-roundup')) {{
        const btn = e.target.closest('#btn-polish-roundup');
        if (btn.getAttribute('aria-disabled') === 'true') return;
        const items = getPickedItems();
        if (items.length < 2) return;
        if (!hasGeminiKey) {{
          const barEl = document.getElementById('ai-config-bar');
          barEl.hidden = false;
          document.getElementById('btn-ai-settings').setAttribute('aria-expanded', 'true');
          document.getElementById('gemini-key-input').focus();
          flashStatus('请先填入 Gemini API Key 以启用合集串联精修');
          return;
        }}
        const human_note = document.getElementById('human-note-input')?.value.trim() || '';
        btn.setAttribute('aria-disabled', 'true');
        btn.textContent = '✨ Gemini 正在结合实测感受串联精修…';
        try {{
          let draftObj;
          if (isStaticHost) {{
            draftObj = await polishRoundupBrowser(items, human_note);
          }} else {{
            const resp = await authedPost('/api/polish-roundup', {{ items, human_note, persona_prompt: getActivePersona().prompt }});
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || '合集润色失败');
            draftObj = data.draft || {{}};
          }}
          state.roundupDraft = Object.assign(buildRoundupDefaultCopy(items), draftObj, {{ human_note }});
          renderRoundup(items);
          flashStatus(`✦ Gemini 已完成 ${{items.length}} 款合集多图笔记、45s口播与 X Thread 精修！`);
        }} catch (err) {{
          flashStatus('⚠️ ' + (err.message || '合集润色失败'));
          btn.removeAttribute('aria-disabled');
          btn.textContent = '✨ Gemini 串联精修合集文案';
        }}
        return;
      }}

      if (e.target.closest('#btn-polish-item')) {{
        const btn = e.target.closest('#btn-polish-item');
        if (btn.getAttribute('aria-disabled') === 'true') return;
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (!cur) return;
        if (!hasGeminiKey) {{
          const barEl = document.getElementById('ai-config-bar');
          barEl.hidden = false;
          document.getElementById('btn-ai-settings').setAttribute('aria-expanded', 'true');
          document.getElementById('gemini-key-input').focus();
          flashStatus('请先在上方填入你的 Gemini API Key');
          return;
        }}
        const human_note = document.getElementById('human-note-input')?.value.trim() || cur.human_note || '';
        btn.setAttribute('aria-disabled', 'true');
        btn.textContent = '✨ 正在抓原文并融合实测体感精修…';
        flashStatus('正在调用 Gemini 重写小红书/视频号/X 一鱼三吃文案…');
        try {{
          if (isStaticHost) {{
            await polishItemBrowser(cur, human_note);
          }} else {{
            const resp = await authedPost('/api/polish', {{
              date: getActiveData().date,
              is_default: currentDatasetKey === 'default',
              human_note,
              persona_prompt: getActivePersona().prompt,
              item: cur
            }});
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || '润色失败');
            Object.assign(cur, data.item);
          }}
          renderFeed();
          flashStatus(`✦ Gemini (${{cur.ai_model || '2.5-flash'}}) 精读润色完成！`);
        }} catch (err) {{
          flashStatus('⚠️ ' + (err.message || '润色失败'));
          btn.removeAttribute('aria-disabled');
          btn.textContent = '✨ Gemini 精读原文润色';
        }}
        return;
      }}

      const feedBtn = e.target.closest('[data-select-id]');
      if (feedBtn) {{
        state.selectedId = feedBtn.dataset.selectId;
        state.mode = 'single';
        if (window.innerWidth <= 860) setMobilePane('detail');
        renderFeed();
        return;
      }}

      const dsBtn = e.target.closest('[data-ds-key]');
      if (dsBtn) {{
        currentDatasetKey = dsBtn.dataset.dsKey;
        pickedIds.clear();
        state.mode = 'single';
        state.roundupDraft = null;
        state.selectedId = getActiveData().items[0]?.id || null;
        renderFeed();
        return;
      }}

      if (e.target.closest('.poster-canvas')) {{
        e.target.closest('.poster-canvas').classList.toggle('is-zoomed');
        return;
      }}

      if (e.target.closest('#btn-toggle-edit')) {{
        const btn = e.target.closest('#btn-toggle-edit');
        const dr = document.getElementById('card-drawer');
        dr.hidden = !dr.hidden;
        btn.setAttribute('aria-expanded', String(!dr.hidden));
        return;
      }}

      if (e.target.closest('#btn-copy-card')) {{
        const ok = await copyActivePosterPng();
        flashStatus(ok ? '✓ 图文海报已复制，可直接去发帖框 ⌘V 粘贴' : '请点击下方下载海报');
        return;
      }}

      if (e.target.closest('#btn-dl-card')) {{
        const canvas = document.getElementById('active-poster-canvas');
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        try {{
          const blob = await canvasToBlob(canvas);
          const a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = `${{getActiveData().date}}-${{(cur?.name || 'poster').replace(/[^a-zA-Z0-9\\u4e00-\\u9fa5_-]+/g, '_')}}` + '.png';
          document.body.append(a); a.click(); a.remove();
          flashStatus('✓ 已下载 1080×1440 图文海报 PNG');
        }} catch {{ flashStatus('导出失败'); }}
        return;
      }}

      if (e.target.closest('#btn-done-toggle')) {{
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (!cur) return;
        const map = getDoneMap();
        const k = `${{getActiveData().date}}:${{cur.url}}`;
        map[k] = !map[k];
        localStorage.setItem('crossflow_done', JSON.stringify(map));
        renderFeed();
        return;
      }}

      const intentBtn = e.target.closest('[data-intent]');
      if (intentBtn) {{
        const text = document.getElementById(intentBtn.dataset.textId)?.value || '';
        const copiedImg = await copyCanvasPngById(intentBtn.dataset.canvasId || 'active-poster-canvas');
        let u = '';
        if (intentBtn.dataset.intent === 'x') u = 'https://x.com/intent/post?text=' + encodeURIComponent(text);
        else if (intentBtn.dataset.intent === 'threads') u = 'https://www.threads.net/intent/post?text=' + encodeURIComponent(text);
        else if (intentBtn.dataset.intent === 'bsky') u = 'https://bsky.app/intent/compose?text=' + encodeURIComponent(text);
        else if (intentBtn.dataset.intent === 'reddit') {{
          const sub = (intentBtn.dataset.sub || 'r/SideProject').replace(/^r\\//, '');
          const title = document.getElementById(intentBtn.dataset.titleId)?.value || '';
          u = `https://www.reddit.com/r/${{encodeURIComponent(sub)}}/submit?selftext=true&title=${{encodeURIComponent(title)}}&text=${{encodeURIComponent(text)}}`;
        }}
        if (copiedImg) flashStatus('✓ 海报已复制，新窗口按 ⌘V 即可粘贴');
        if (u) window.open(u, '_blank', 'noopener');
        return;
      }}

      const openBtn = e.target.closest('[data-copy-open]');
      if (openBtn) {{
        const text = document.getElementById(openBtn.dataset.textId)?.value || '';
        if (text) await writeText(text);
        flashStatus('✓ 文案已复制，已打开平台发布后台');
        window.open(openBtn.dataset.copyOpen, '_blank', 'noopener');
      }}
    }});

    document.addEventListener('change', (e) => {{
      if (e.target.id === 'custom-img-input') {{
        const file = e.target.files?.[0];
        if (file) applyCustomHeroFile(file);
        e.target.value = '';
        return;
      }}
      const chk = e.target.closest('.pick-check');
      if (chk) {{
        const pid = chk.dataset.pickId;
        if (chk.checked) pickedIds.add(pid); else pickedIds.delete(pid);
        state.roundupSig = '';
        state.roundupDraft = null;
        if (state.mode === 'roundup' && getPickedItems().length < 2) state.mode = 'single';
        renderFeed();
      }}
    }});

    document.addEventListener('paste', (e) => {{
      const imgItem = Array.from(e.clipboardData?.items || []).find((x) => String(x.type || '').startsWith('image/'));
      if (imgItem) {{
        const file = imgItem.getAsFile();
        if (file) {{
          e.preventDefault();
          applyCustomHeroFile(file);
        }}
      }}
    }});

    document.addEventListener('input', (e) => {{
      if (e.target.matches('#edit-card-title, #edit-card-body, #edit-card-sticker')) {{
        const cur = getActiveData().items.find((x) => x.id === state.selectedId);
        if (!cur) return;
        cur.card_headline = document.getElementById('edit-card-title').value;
        cur.card_body = document.getElementById('edit-card-body').value;
        const st = document.getElementById('edit-card-sticker')?.value ?? '';
        cur.card_sticker = st;
        state.cardSticker = st;
        renderPosterCanvas(document.getElementById('active-poster-canvas'), cur);
      }}
    }});

    // --- Gemini API Key & Monetization Rules Save Form ---
    document.getElementById('ai-config-form').addEventListener('submit', async (e) => {{
      e.preventDefault();
      const saveBtn = document.getElementById('btn-save-ai');
      if (saveBtn.getAttribute('aria-disabled') === 'true') return;
      const key = document.getElementById('gemini-key-input').value.trim();
      const model = document.getElementById('gemini-model-select').value;
      const affiliate_rules = document.getElementById('aff-rules-input').value.trim();
      const global_cta = document.getElementById('global-cta-input').value.trim();
      const cn_cta = document.getElementById('cn-cta-input').value.trim();
      const custom_persona = document.getElementById('custom-persona-input')?.value.trim() || '';
      localStorage.setItem('crossflow_custom_persona', custom_persona);

      saveBtn.setAttribute('aria-disabled', 'true');
      saveBtn.textContent = key ? '验证并保存中…' : '保存中…';
      try {{
        if (isStaticHost) {{
          if (key) {{
            await callGeminiBrowserJson('Return JSON: {{"ok": true}}', key, model);
          }}
          const saved = saveLocalStaticCfg({{
            ...(key ? {{ gemini_api_key: key }} : {{}}),
            gemini_model: model,
            affiliate_rules,
            global_cta,
            cn_cta,
          }});
          hasGeminiKey = Boolean(saved.gemini_api_key);
          if (hasGeminiKey) {{
            document.getElementById('gemini-key-input').value = '';
            const k = saved.gemini_api_key;
            const masked = k.length > 8 ? `${{k.slice(0, 4)}}…${{k.slice(-4)}}` : '****';
            document.getElementById('gemini-key-input').placeholder = `已保存在本机浏览器 (${{masked}}) · 永不上传公开仓库`;
          }}
        }} else {{
          const resp = await authedPost('/api/config', {{
            gemini_api_key: key,
            gemini_model: model,
            affiliate_rules,
            global_cta,
            cn_cta,
          }});
          const data = await resp.json();
          if (!resp.ok) throw new Error(data.error || '保存失败');
          if (data.has_gemini_key) {{
            hasGeminiKey = true;
            document.getElementById('gemini-key-input').value = '';
            if (data.masked_key) {{
              document.getElementById('gemini-key-input').placeholder = `已激活 Key (${{data.masked_key}}) · 留空可仅修改带货规则`;
            }}
          }}
        }}
        monetizeCfg = {{ affiliate_rules, global_cta, cn_cta }};
        applyMonetizationAll(monetizeCfg);
        updateAiBtnBadge();
        renderFeed();
        document.getElementById('ai-config-bar').hidden = true;
        document.getElementById('btn-ai-settings').setAttribute('aria-expanded', 'false');
        const matchedTotal = getActiveData().items.filter((x) => x.has_affiliate_match).length;
        flashStatus(`✓ 配置已保存${{matchedTotal ? `（当前榜单已自动命中并替换 ${{matchedTotal}} 条带货链接）` : '！'}}`);
      }} catch (err) {{
        flashStatus('⚠️ ' + (err.message || '配置保存未通过'));
      }} finally {{
        saveBtn.removeAttribute('aria-disabled');
        saveBtn.textContent = '保存配置';
      }}
    }});

    // --- Toolbar Filtering ---
    const bar = document.querySelector('[role="toolbar"]');
    if (bar) {{
      const allBtns = Array.from(bar.querySelectorAll('.pill-btn'));
      bar.addEventListener('click', (e) => {{
        const dBtn = e.target.closest('[data-dir]');
        if (dBtn) {{
          state.dir = dBtn.dataset.dir;
          bar.querySelectorAll('[data-dir]').forEach((b) => b.setAttribute('aria-pressed', String(b === dBtn)));
          renderFeed();
          return;
        }}
        const cBtn = e.target.closest('[data-cat]');
        if (cBtn) {{
          state.cat = cBtn.dataset.cat;
          bar.querySelectorAll('[data-cat]').forEach((b) => b.setAttribute('aria-pressed', String(b === cBtn)));
          renderFeed();
        }}
      }});
      if (!('focusGroup' in HTMLElement.prototype)) {{
        allBtns.forEach((b, i) => (b.tabIndex = i ? -1 : 0));
        bar.addEventListener('focusin', ({{ target }}) => {{
          if (allBtns.includes(target)) allBtns.forEach((b) => (b.tabIndex = b === target ? 0 : -1));
        }});
        bar.addEventListener('keydown', (e) => {{
          const i = allBtns.indexOf(document.activeElement);
          if (i < 0) return;
          let n = -1;
          if (e.key === 'ArrowRight') n = (i + 1) % allBtns.length;
          else if (e.key === 'ArrowLeft') n = (i - 1 + allBtns.length) % allBtns.length;
          else if (e.key === 'Home') n = 0;
          else if (e.key === 'End') n = allBtns.length - 1;
          if (n >= 0) {{ e.preventDefault(); allBtns[n].focus(); }}
        }});
      }}
    }}

    // --- Custom Topic Bidirectional Hunt ---
    const topicForm = document.getElementById('topic-form');
    const topicInput = document.getElementById('topic-q');
    const topicSubmit = document.getElementById('topic-submit');

    topicForm.addEventListener('submit', async (e) => {{
      e.preventDefault();
      if (topicSubmit.getAttribute('aria-disabled') === 'true') return;
      const topic = topicInput.value.trim();
      if (!topic) {{ topicInput.focus(); return; }}

      topicSubmit.setAttribute('aria-disabled', 'true');
      topicSubmit.textContent = '抓取中…';
      flashStatus(`正在双向抓取「${{topic}}」国内外一手内容与配图…`);
      try {{
        let data;
        if (isStaticHost) {{
          data = await huntTopicBrowser(topic);
        }} else {{
          const resp = await authedPost('/api/hunt', {{ topic }});
          data = await resp.json();
          if (!resp.ok) throw new Error(data.error || '抓取失败');
        }}
        const key = 'topic:' + data.topic;
        datasets.set(key, data);
        currentDatasetKey = key;
        state.dir = 'all'; state.cat = 'all';
        bar.querySelectorAll('[data-dir]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.dir === 'all')));
        bar.querySelectorAll('[data-cat]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.cat === 'all')));
        state.selectedId = data.items[0]?.id || null;
        renderFeed();
        flashStatus(`✓ 已抓回「${{data.topic}}」双向素材共 ${{data.items.length}} 条`);
      }} catch (err) {{
        flashStatus('⚠️ ' + (err.message || '抓取失败'));
      }} finally {{
        topicSubmit.removeAttribute('aria-disabled');
        topicSubmit.textContent = '双向抓取';
      }}
    }});

    // --- Dual-Mode Boot: Server Mode (/api/*) with Automatic Fallback to Static GitHub Pages Mode ---
    function applyLocalStaticBoot() {{
      const lcfg = getLocalStaticCfg();
      hasGeminiKey = Boolean(INITIAL.has_gemini || lcfg.gemini_api_key);
      if (lcfg.gemini_api_key) {{
        const k = lcfg.gemini_api_key;
        const masked = k.length > 8 ? `${{k.slice(0, 4)}}…${{k.slice(-4)}}` : '****';
        document.getElementById('gemini-key-input').placeholder = `已保存在本机浏览器 (${{masked}}) · 永不外泄`;
      }}
      if (lcfg.gemini_model) document.getElementById('gemini-model-select').value = lcfg.gemini_model;
      monetizeCfg = {{
        affiliate_rules: lcfg.affiliate_rules ?? (INITIAL.monetize?.affiliate_rules || ''),
        global_cta: lcfg.global_cta ?? (INITIAL.monetize?.global_cta || ''),
        cn_cta: lcfg.cn_cta ?? (INITIAL.monetize?.cn_cta || ''),
      }};
      document.getElementById('aff-rules-input').value = monetizeCfg.affiliate_rules;
      document.getElementById('global-cta-input').value = monetizeCfg.global_cta;
      document.getElementById('cn-cta-input').value = monetizeCfg.cn_cta;
      applyMonetizationAll(monetizeCfg);
      updateAiBtnBadge();
      renderFeed();
    }}

    document.getElementById('aff-rules-input').value = monetizeCfg.affiliate_rules || '';
    document.getElementById('global-cta-input').value = monetizeCfg.global_cta || '';
    document.getElementById('cn-cta-input').value = monetizeCfg.cn_cta || '';
    setMobilePane(window.innerWidth <= 860 ? 'feed' : 'detail');

    // --- Creator Persona Switcher Boot ---
    const personaSelect = document.getElementById('persona-select');
    const customPersonaInput = document.getElementById('custom-persona-input');
    if (customPersonaInput) {{
      customPersonaInput.value = localStorage.getItem('crossflow_custom_persona') || '';
      customPersonaInput.addEventListener('change', () => {{
        localStorage.setItem('crossflow_custom_persona', customPersonaInput.value.trim());
      }});
    }}
    if (personaSelect) {{
      if (!PERSONA_PRESETS[state.personaKey]) state.personaKey = 'ai_video';
      personaSelect.value = state.personaKey;
      personaSelect.addEventListener('change', () => {{
        state.personaKey = personaSelect.value;
        localStorage.setItem('crossflow_persona', state.personaKey);
        state.roundupSig = '';
        state.roundupDraft = null;
        if (state.personaKey === 'custom') {{
          const barEl = document.getElementById('ai-config-bar');
          barEl.hidden = false;
          document.getElementById('btn-ai-settings').setAttribute('aria-expanded', 'true');
          customPersonaInput?.focus();
        }}
        renderFeed();
        flashStatus(`🎭 已切换至「${{getActivePersona().label}}」赛道：快捷抓源词、标签与 Gemini 改写口吻已同步`);
      }});
    }}

    // --- Native Modal Teleprompter Controller + Safari closedby Fallback ---
    (() => {{
      const tpDialog = document.getElementById('teleprompter-dialog');
      if (!tpDialog) return;
      const stage = document.getElementById('tp-stage');
      const playBtn = document.getElementById('tp-play-btn');
      const resetBtn = document.getElementById('tp-reset-btn');
      const speedSel = document.getElementById('tp-speed');
      const fontInc = document.getElementById('tp-font-inc');
      const fontDec = document.getElementById('tp-font-dec');
      const mirrorBtn = document.getElementById('tp-mirror-btn');
      let rafId = 0;
      let lastTs = 0;
      let fontRem = 2.0;

      function stopTp() {{
        if (rafId) cancelAnimationFrame(rafId);
        rafId = 0;
        lastTs = 0;
        playBtn.textContent = '▶ 开始滚动';
      }}

      function stepTp(ts) {{
        if (!tpDialog.open) {{ stopTp(); return; }}
        if (!lastTs) lastTs = ts;
        const dtMs = Math.min(64, ts - lastTs);
        lastTs = ts;
        const pxPerSec = 52 * Number(speedSel.value || 1.1);
        stage.scrollTop += (pxPerSec * dtMs) / 1000;
        if (stage.scrollTop + stage.clientHeight >= stage.scrollHeight - 2) {{
          stopTp();
          return;
        }}
        rafId = requestAnimationFrame(stepTp);
      }}

      playBtn.addEventListener('click', () => {{
        if (rafId) {{ stopTp(); return; }}
        if (stage.scrollTop + stage.clientHeight >= stage.scrollHeight - 4) stage.scrollTop = 0;
        playBtn.textContent = '⏸ 暂停';
        rafId = requestAnimationFrame(stepTp);
      }});
      resetBtn.addEventListener('click', () => {{ stopTp(); stage.scrollTop = 0; }});
      fontInc.addEventListener('click', () => {{
        fontRem = Math.min(3.4, +(fontRem + 0.25).toFixed(2));
        tpDialog.style.setProperty('--tp-font-size', `${{fontRem}}rem`);
      }});
      fontDec.addEventListener('click', () => {{
        fontRem = Math.max(1.25, +(fontRem - 0.25).toFixed(2));
        tpDialog.style.setProperty('--tp-font-size', `${{fontRem}}rem`);
      }});
      mirrorBtn.addEventListener('click', () => {{
        const next = stage.dataset.mirror !== 'true';
        stage.dataset.mirror = String(next);
        mirrorBtn.setAttribute('aria-pressed', String(next));
      }});
      tpDialog.addEventListener('close', () => {{
        stopTp();
        tpDialog.returnValue = '';
      }});

      if (!('closedBy' in HTMLDialogElement.prototype)) {{
        const isOutside = (ev) => {{
          const r = tpDialog.getBoundingClientRect();
          return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom;
        }};
        let pressedOutside = false;
        tpDialog.addEventListener('pointerdown', (ev) => {{ pressedOutside = ev.target === tpDialog && isOutside(ev); }});
        tpDialog.addEventListener('pointerup', (ev) => {{
          if (pressedOutside && ev.target === tpDialog && isOutside(ev)) tpDialog.close();
          pressedOutside = false;
        }});
      }}
    }})();

    const daySelect = document.getElementById('day-select');
    daySelect.addEventListener('change', () => {{
      location.href = isStaticHost
        ? `../${{encodeURIComponent(daySelect.value)}}/index.html`
        : `/d/${{encodeURIComponent(daySelect.value)}}/index.html`;
    }});

    document.getElementById('btn-refresh').addEventListener('click', async () => {{
      if (isStaticHost) {{
        flashStatus('正在刷新页面（GitHub Actions 每日 08:00 自动更新，也可在仓库 Actions 页一键手动触发）');
        location.reload();
        return;
      }}
      flashStatus('正在刷新今日国内外双向默认榜单…');
      const resp = await authedPost('/api/refresh', {{}}).catch(() => null);
      if (resp?.ok) {{
        const res = await resp.json();
        location.href = `/d/${{encodeURIComponent(res.date)}}/index.html`;
      }} else {{
        const err = resp ? (await resp.json().catch(() => ({{}}))).error : '连接失败';
        flashStatus('⚠️ ' + (err || '刷新失败'));
      }}
    }});

    if (location.protocol.startsWith('http') && !isStaticHost) {{
      fetch('/api/config').then((r) => {{
        if (!r.ok) {{ isStaticHost = true; applyLocalStaticBoot(); return null; }}
        return r.json();
      }}).then((cfg) => {{
        if (!cfg) return;
        hasGeminiKey = Boolean(cfg.has_gemini_key);
        if (cfg.masked_key) {{
          document.getElementById('gemini-key-input').placeholder = `当前已激活 (${{cfg.masked_key}}) · 留空可仅修改下方带货规则`;
        }}
        if (cfg.model) document.getElementById('gemini-model-select').value = cfg.model;
        monetizeCfg = {{
          affiliate_rules: cfg.affiliate_rules || '',
          global_cta: cfg.global_cta || '',
          cn_cta: cfg.cn_cta || '',
        }};
        document.getElementById('aff-rules-input').value = monetizeCfg.affiliate_rules;
        document.getElementById('global-cta-input').value = monetizeCfg.global_cta;
        document.getElementById('cn-cta-input').value = monetizeCfg.cn_cta;
        applyMonetizationAll(monetizeCfg);
        updateAiBtnBadge();
        renderFeed();
      }}).catch(() => {{ isStaticHost = true; applyLocalStaticBoot(); }});

      fetch('/api/days').then((r) => r.ok ? r.json() : fetch('../days.json').then((r2) => r2.ok ? r2.json() : null)).then((d) => {{
        if (!d?.days?.length) return;
        daySelect.innerHTML = d.days.map((x) => `<option value="${{x}}" ${{x === INITIAL.date ? 'selected' : ''}}>${{x}}</option>`).join('');
      }}).catch(() => {{}});
    }} else {{
      applyLocalStaticBoot();
      if (location.protocol.startsWith('http')) {{
        fetch('../days.json').then((r) => r.ok ? r.json() : null).then((d) => {{
          if (!d?.days?.length) return;
          daySelect.innerHTML = d.days.map((x) => `<option value="${{x}}" ${{x === INITIAL.date ? 'selected' : ''}}>${{x}}</option>`).join('');
        }}).catch(() => {{}});
      }}
    }}

    renderFeed();
  </script>
</body>
</html>'''


# ==============================================================================
# PIPELINE & HTTP SERVER (/api/img, /api/config, /api/polish, /api/hunt)
# ==============================================================================

def build_topic_payload(topic: str, date_str: str, base_dir: Path | None = None) -> dict:
    mon_cfg = load_monetize_config(base_dir) if base_dir else {"affiliate_rules": "", "global_cta": "", "cn_cta": ""}
    raw, zh_q, en_q = fetch_custom_topic(topic)
    picked, blocked = select_balanced_bidirectional(raw, limit_per_dir=6)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        enriched = list(pool.map(lambda p: apply_monetization(enrich_item(p[1], p[0], topic_tag=zh_q, fetch_images=True), mon_cfg), enumerate(picked, 1)))
    return {
        "date": date_str,
        "topic": topic,
        "zh_query": zh_q,
        "en_query": en_q,
        "has_gemini": bool(os.environ.get("GEMINI_API_KEY")),
        "monetize": mon_cfg,
        "blocked": blocked,
        "items": enriched,
        "roundup_md": build_roundup_markdown(enriched, f"{date_str} · {topic}"),
    }


def write_static_site_index(output_root: Path) -> None:
    """Write output/days.json, output/.nojekyll, and root output/index.html for zero-server GitHub Pages hosting."""
    output_root.mkdir(parents=True, exist_ok=True)
    days = list_available_days(output_root)
    (output_root / ".nojekyll").write_text("", encoding="utf-8")
    (output_root / "days.json").write_text(
        json.dumps({"days": days, "latest": days[0] if days else None}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if days:
        latest = html.escape(days[0])
        redirect_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta http-equiv="refresh" content="0; url=./{latest}/index.html">
  <title>CrossFlow · 正在进入最新日报 ({latest})</title>
  <script>location.replace("./{latest}/index.html" + location.search + location.hash);</script>
</head>
<body style="background:#090b10;color:#9ca3af;font:14px sans-serif;padding:2rem">
  正在进入最新一期工作台：<a href="./{latest}/index.html" style="color:#38bdf8">{latest}</a>
</body>
</html>
"""
        (output_root / "index.html").write_text(redirect_html, encoding="utf-8")


def save_day_bundle(out_dir: Path, date_str: str, items: list[dict], blocked: list[str] | None = None, topic: str = "") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    mon_cfg = load_monetize_config(out_dir.parent.parent)
    items = [apply_monetization(it, mon_cfg) for it in items]
    payload = {
        "date": date_str,
        "topic": topic,
        "has_gemini": bool(os.environ.get("GEMINI_API_KEY")),
        "monetize": mon_cfg,
        "blocked": blocked or [],
        "items": items,
        "roundup_md": build_roundup_markdown(items, f"{date_str} · {topic}" if topic else date_str),
    }
    (out_dir / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "posts.md").write_text(payload["roundup_md"], encoding="utf-8")
    wb = out_dir / "index.html"
    wb.write_text(render_studio_html(payload), encoding="utf-8")
    write_static_site_index(out_dir.parent)
    return wb


def run_pipeline(base_dir: Path, localize_images: bool = True, custom_topic: str = "") -> Path:
    load_dotenv(base_dir / ".env")
    date_str = dt.date.today().isoformat()
    out_dir = base_dir / "output" / date_str

    if custom_topic.strip():
        print(f"🔍 正在并发抓取自定义垂直话题「{custom_topic}」双向榜单 + 本地固化配图...")
        raw_items, zh_q, _ = fetch_custom_topic(custom_topic.strip())
    else:
        zh_q = ""
        print("🔍 正在并发抓取国内外双向一手榜单 + 原帖真实产品配图...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_overseas = pool.submit(fetch_overseas_default)
            f_domestic = pool.submit(fetch_domestic_default)
            raw_items = f_overseas.result() + f_domestic.result()

    if not raw_items:
        raise RuntimeError("未能获取到任何国内外榜单数据，请检查网络。")

    picked, blocked = select_balanced_bidirectional(raw_items, limit_per_dir=8)
    print(f"✍️  已严选双向素材共 {len(picked)} 条，正在并发抓取原帖主图与双向编译...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        enriched = list(pool.map(lambda p: enrich_item(p[1], p[0], topic_tag=zh_q, fetch_images=True), enumerate(picked, 1)))

    if localize_images:
        print("🖼  正在将原帖截图下载固化至本地同源 imgs/ 目录（保障 GitHub Pages 无跨域导出海报与 ZIP）...")
        localize_hero_images(enriched, out_dir)

    # If GEMINI_API_KEY is already configured in .env or GitHub Secrets, automatically polish top 4 items!
    if os.environ.get("GEMINI_API_KEY"):
        auto_n = min(int(os.environ.get("GEMINI_AUTO_TOP") or 4), len(enriched))
        if auto_n > 0:
            print(f"✨ 检测到 GEMINI_API_KEY，正在用 Gemini 自动精读润色前 {auto_n} 条重点选题...")
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                for idx in range(auto_n):
                    try:
                        enriched[idx] = pool.submit(gemini_polish_item, enriched[idx]).result()
                    except Exception as e:
                        print(f"[warn] auto Gemini polish skipped #{idx + 1}: {e}", file=sys.stderr)

    wb = save_day_bundle(out_dir, date_str, enriched, blocked, topic=custom_topic.strip())
    img_hits = sum(1 for x in enriched if x.get("local_hero") or x.get("hero_image"))
    local_hits = sum(1 for x in enriched if x.get("local_hero"))
    print(f"✅ 双向工作台已生成（提取 {img_hits}/{len(enriched)} 张原帖图，本地同源固化 {local_hits} 张）：{wb}")
    return wb


def list_available_days(output_root: Path) -> list[str]:
    if not output_root.exists():
        return []
    return sorted(
        [p.name for p in output_root.iterdir() if p.is_dir() and re.match(r"^\d{4}-\d{2}-\d{2}$", p.name) and (p / "index.html").exists()],
        reverse=True,
    )


def mask_secret(s: str) -> str:
    s = (s or "").strip()
    if len(s) <= 8:
        return "****" if s else ""
    return f"{s[:4]}…{s[-4:]}"


class HunterRequestHandler(http.server.BaseHTTPRequestHandler):
    base_dir: Path = Path(".")

    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _check_auth(self) -> bool:
        expected = os.environ.get("HUNTER_TOKEN", "").strip()
        client_ip = self.client_address[0]
        if expected:
            provided = (self.headers.get("X-Hunter-Token") or "").strip()
            if not hmac.compare_digest(provided, expected):
                self._send_json(401, {"error": "口令校验未通过"})
                return False
            return True
        if client_ip not in ("127.0.0.1", "::1"):
            self._send_json(403, {"error": "公网环境请配置 HUNTER_TOKEN"})
            return False
        return True

    def _read_json_body(self, max_bytes: int = 32768) -> dict:
        length = min(int(self.headers.get("Content-Length") or 0), max_bytes)
        return json.loads(self.rfile.read(length).decode("utf-8") or "{}") if length else {}

    def _serve_file(self, file_path: Path) -> None:
        if not file_path.is_file():
            self.send_error(404, "File not found")
            return
        data = file_path.read_bytes()
        ctype, _ = mimetypes.guess_type(str(file_path))
        self.send_response(200)
        self.send_header("Content-Type", (ctype or "application/octet-stream") + ("; charset=utf-8" if str(file_path).endswith((".html", ".svg", ".json", ".md")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        out_root = self.base_dir / "output"

        if path == "/api/config":
            key = os.environ.get("GEMINI_API_KEY", "").strip()
            mon_cfg = load_monetize_config(self.base_dir)
            self._send_json(200, {
                "has_gemini_key": bool(key),
                "masked_key": mask_secret(key),
                "model": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
                **mon_cfg,
            })
            return

        if path == "/api/img":
            qs = urllib.parse.parse_qs(parsed.query)
            img_url = (qs.get("u") or [""])[0].strip()
            if not img_url:
                self.send_error(400, "Missing image URL")
                return
            try:
                data, ctype = fetch_proxied_image_bytes(img_url)
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
                self.end_headers()
                self.wfile.write(data)
            except Exception:
                self.send_error(502, "Image proxy fetch failed")
            return

        days = list_available_days(out_root)
        if path == "/api/days":
            self._send_json(200, {"days": days, "latest": days[0] if days else None})
            return

        if path in ("/", "/index.html"):
            if not days:
                self.send_error(404, "No daily output yet")
                return
            qs = f"?{parsed.query}" if parsed.query else ""
            self.send_response(302)
            self.send_header("Location", f"/d/{days[0]}/index.html{qs}")
            self.end_headers()
            return

        m_day = re.match(r"^/d/(\d{4}-\d{2}-\d{2})/((?:imgs/)?[A-Za-z0-9_.-]+)$", path)
        if m_day:
            day_dir = (out_root / m_day.group(1)).resolve()
            target = (day_dir / m_day.group(2)).resolve()
            if day_dir in target.parents:
                self._serve_file(target)
                return

        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        global LAST_REFRESH_TS
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/config":
            if not self._check_auth():
                return
            body = self._read_json_body(16384)
            api_key = str(body.get("gemini_api_key") or "").strip()
            model = str(body.get("gemini_model") or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
            has_mon_fields = any(k in body for k in ("affiliate_rules", "global_cta", "cn_cta"))

            if not api_key and not has_mon_fields:
                self._send_json(400, {"error": "请输入 Gemini API Key 或变现配置"})
                return

            if api_key:
                try:
                    call_gemini_json('Return JSON: {"ok": true}', api_key=api_key, model=model)
                    save_dotenv_vars(self.base_dir / ".env", {"GEMINI_API_KEY": api_key, "GEMINI_MODEL": model})
                except Exception as e:
                    self._send_json(400, {"error": f"Gemini Key 验证失败：{e}"})
                    return
            elif os.environ.get("GEMINI_API_KEY") and model:
                save_dotenv_vars(self.base_dir / ".env", {"GEMINI_MODEL": model})

            mon_cfg = load_monetize_config(self.base_dir)
            if has_mon_fields:
                mon_cfg = save_monetize_config(self.base_dir, {
                    "affiliate_rules": body.get("affiliate_rules", ""),
                    "global_cta": body.get("global_cta", ""),
                    "cn_cta": body.get("cn_cta", ""),
                })
                # Persist updated monetization links into latest daily bundle on disk
                days = list_available_days(self.base_dir / "output")
                if days:
                    latest_dir = self.base_dir / "output" / days[0]
                    items_file = latest_dir / "items.json"
                    if items_file.is_file():
                        saved_items = json.loads(items_file.read_text(encoding="utf-8"))
                        save_day_bundle(latest_dir, days[0], saved_items)

            cur_key = os.environ.get("GEMINI_API_KEY", "").strip()
            self._send_json(200, {
                "ok": True,
                "has_gemini_key": bool(cur_key),
                "masked_key": mask_secret(cur_key),
                "model": model,
                **mon_cfg,
            })
            return

        if path == "/api/polish-roundup":
            if not self._check_auth():
                return
            body = self._read_json_body(131072)
            items = body.get("items")
            human_note = str(body.get("human_note") or "").strip()[:300]
            persona_prompt = str(body.get("persona_prompt") or "").strip()[:500]
            if not isinstance(items, list) or len(items) < 2:
                self._send_json(400, {"error": "请至少选择 2 个项目生成合集"})
                return
            try:
                mon_cfg = load_monetize_config(self.base_dir)
                draft = gemini_polish_roundup(items[:8], human_note=human_note, mon_cfg=mon_cfg, persona_prompt=persona_prompt)
                self._send_json(200, {"ok": True, "draft": draft})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        if path == "/api/polish":
            if not self._check_auth():
                return
            body = self._read_json_body(65536)
            item = body.get("item")
            human_note = str(body.get("human_note") or "").strip()[:300]
            persona_prompt = str(body.get("persona_prompt") or "").strip()[:500]
            date_str = str(body.get("date") or dt.date.today().isoformat())
            if not isinstance(item, dict) or not item.get("url"):
                self._send_json(400, {"error": "无效的选题数据"})
                return
            try:
                mon_cfg = load_monetize_config(self.base_dir)
                polished = apply_monetization(gemini_polish_item(dict(item), human_note=human_note, persona_prompt=persona_prompt), mon_cfg)
                # Persist polished copy back into daily items.json + index.html if on default daily dataset
                if body.get("is_default") and re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
                    day_dir = self.base_dir / "output" / date_str
                    items_file = day_dir / "items.json"
                    if items_file.is_file():
                        saved_items = json.loads(items_file.read_text(encoding="utf-8"))
                        for idx, existing in enumerate(saved_items):
                            if existing.get("id") == polished.get("id") or existing.get("url") == polished.get("url"):
                                saved_items[idx] = polished
                                break
                        save_day_bundle(day_dir, date_str, saved_items)
                self._send_json(200, {"ok": True, "item": polished})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            return

        if path == "/api/hunt":
            if not self._check_auth():
                return
            body = self._read_json_body(4096)
            topic = str(body.get("topic") or "").strip()[:40]
            if not topic:
                self._send_json(400, {"error": "请输入话题关键词"})
                return
            ok, reason = check_compliance({"name": topic, "tagline": topic})
            if not ok:
                self._send_json(400, {"error": f"该话题触及合规过滤项（{reason}），请更换其他话题"})
                return
            if not HUNT_LOCK.acquire(blocking=False):
                self._send_json(429, {"error": "正在执行上一个抓取任务，请稍候"})
                return
            try:
                date_str = dt.date.today().isoformat()
                payload = build_topic_payload(topic, date_str, base_dir=self.base_dir)
                topics_dir = self.base_dir / "output" / "topics"
                topics_dir.mkdir(parents=True, exist_ok=True)
                slug = hashlib.sha1(topic.encode("utf-8")).hexdigest()[:10]
                (topics_dir / f"{date_str}-{slug}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                self._send_json(200, payload)
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            finally:
                HUNT_LOCK.release()
            return

        if path == "/api/refresh":
            if not self._check_auth():
                return
            if not HUNT_LOCK.acquire(blocking=False):
                self._send_json(429, {"error": "后台正在抓取中，请稍候"})
                return
            try:
                if time.time() - LAST_REFRESH_TS < 20:
                    self._send_json(429, {"error": "刚刚已更新过，请 20 秒后再试"})
                    return
                wb = run_pipeline(self.base_dir)
                LAST_REFRESH_TS = time.time()
                self._send_json(200, {"ok": True, "date": wb.parent.name})
            except Exception as e:
                self._send_json(500, {"error": str(e)})
            finally:
                HUNT_LOCK.release()
            return

        self.send_error(404, "Not found")


def serve_app(base_dir: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    load_dotenv(base_dir / ".env")
    if not list_available_days(base_dir / "output"):
        run_pipeline(base_dir)
    HunterRequestHandler.base_dir = base_dir
    with http.server.ThreadingHTTPServer((host, port), HunterRequestHandler) as httpd:
        display_host = "127.0.0.1" if host == "0.0.0.0" else host
        url = f"http://{display_host}:{port}/"
        print(f"🌐 CrossFlow (Gemini + 杂志海报版) 已启动：{url} (监听 {host}:{port})")
        if open_browser:
            webbrowser.open(url)
        httpd.serve_forever()


def install_macos_daily(script_path: Path) -> None:
    plist_path = Path.home() / "Library/LaunchAgents/com.aitoolhunter.daily.plist"
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    log_path = script_path.parent / "output" / "launchd.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.aitoolhunter.daily</string>
  <key>ProgramArguments</key>
  <array>
    <string>{sys.executable}</string>
    <string>{script_path}</string>
    <string>--open</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>30</integer></dict>
  <key>StandardOutPath</key><string>{log_path}</string>
  <key>StandardErrorPath</key><string>{log_path}</string>
</dict>
</plist>"""
    plist_path.write_text(plist, encoding="utf-8")
    subprocess.run(["launchctl", "unload", str(plist_path)], stderr=subprocess.DEVNULL)
    subprocess.run(["launchctl", "load", str(plist_path)], check=True)
    print(f"⏰ 已开启每天早上 08:30 自动抓取并打开工作台：{plist_path}")


def selftest() -> None:
    # 1. SSRF guard verification
    assert not is_safe_public_url("http://127.0.0.1:8080/test.png")
    assert not is_safe_public_url("http://localhost/a.png")
    assert not is_safe_public_url("http://169.254.169.254/latest/meta-data/")
    assert not is_safe_public_url("file:///etc/passwd")

    # 2. Image extractor filter check (blocks badges AND WeChat/donation QR codes to protect Xiaohongshu safety)
    frag = '<img src="https://img.shields.io/badge/build-passing.svg"><img src="https://raw.githubusercontent.com/org/repo/HEAD/docs/wechat-group-qr.jpg"><img src="https://cdn.example.com/shots/ui-demo.png">'
    assert extract_first_good_img(frag) == "https://cdn.example.com/shots/ui-demo.png"

    # 3. Viral source parsers (Hugging Face Spaces + Lobste.rs)
    hf_parsed = parse_hf_spaces([{
        "id": "demo-org/instant-video-agent",
        "likes": 128,
        "trendingScore": 42,
        "sdk": "gradio",
        "ai_short_description": "Turn rough sketches into playable UI prototypes",
    }])
    assert len(hf_parsed) == 1 and hf_parsed[0]["source"] == "HF Spaces"
    assert hf_parsed[0]["url"] == "https://huggingface.co/spaces/demo-org/instant-video-agent"

    lob_parsed = parse_lobsters([{
        "title": "Show Lobsters: Fast SQLite branching in pure C",
        "score": 45,
        "comment_count": 21,
        "url": "https://example.org/sqlite-branch",
        "tags": ["databases", "c"],
    }])
    assert len(lob_parsed) == 1 and lob_parsed[0]["source"] == "Lobste.rs"

    # 4. Affiliate link & CTA auto-injector + Xiaohongshu 0-link red-line check
    g2c = enrich_item({
        "direction": "global_to_cn", "category": "tools", "source": "Product Hunt",
        "metric": "PH #1", "en_metric": "PH #1", "name": "ClipFlow", "full_name": "ClipFlow",
        "url": "https://www.producthunt.com/products/clipflow", "tagline": "Turn clips into docs",
        "meta": "SaaS", "hero_image": "https://cdn.example.com/demo.png", "commercial": True, "raw_score": 400,
    }, 1, fetch_images=False)
    apply_monetization(g2c, {
        "affiliate_rules": "clipflow = https://clipflow.ai/?via=partner88",
        "global_cta": "Follow @builder for daily AI signals",
        "cn_cta": "关注我每天扒一手神器 https://should-be-stripped.example.com",
    })
    assert g2c["has_affiliate_match"] is True
    assert "https://clipflow.ai/?via=partner88" in g2c["x_en"]
    assert "https://clipflow.ai/?via=partner88" in g2c["reddit_body"]
    assert "Follow @builder for daily AI signals" in g2c["x_en"]
    assert "http" not in g2c["xhs_body"] and "关注我每天扒一手神器" in g2c["xhs_body"]

    # Verify removing rule cleanly restores original URL
    apply_monetization(g2c, {"affiliate_rules": "", "global_cta": "", "cn_cta": ""})
    assert g2c["has_affiliate_match"] is False
    assert "https://www.producthunt.com/products/clipflow" in g2c["x_en"]
    assert "Follow @builder" not in g2c["x_en"]

    # 5. Focused Creator/Video Niche Boost & Author Handle Extractor check
    boosted = apply_creator_niche_boost({
        "name": "open-short-drama", "full_name": "studio/open-short-drama",
        "tagline": "AI short drama video & TTS dubbing workflow", "raw_score": 400, "category": "tools",
    })
    assert boosted["category"] == "creator" and boosted["raw_score"] == 720
    assert extract_author_hint("https://github.com/SirilLM/siri-llm") == "SirilLM"
    assert extract_author_hint("https://huggingface.co/spaces/OpenEvals/local-llm-leaderboard") == "OpenEvals"

    page = render_studio_html({
        "date": "2026-12-28", "topic": "", "has_gemini": False,
        "monetize": {"affiliate_rules": "", "global_cta": "", "cn_cta": ""},
        "items": [g2c], "roundup_md": "test",
    })
    assert "active-poster-canvas" in page
    assert "btn-polish-item" in page and "ai-config-form" in page
    assert "btn-pick-top5" in page and "btn-open-roundup" in page
    assert "human-note-input" in page and "data-quick-topic" in page
    assert "callGeminiBrowserJson" in page and "huntTopicBrowser" in page
    assert "buildZipBlob" in page and "aff-rules-input" in page
    assert 'data-card-style="light"' in page and 'data-card-style="cover"' in page
    assert 'data-card-style="notes"' in page and "drawCornerSticker" in page
    assert 'id="persona-select"' in page and "PERSONA_PRESETS" in page
    assert 'id="teleprompter-dialog"' in page and 'closedby="any"' in page and "closedBy" in page
    assert "btn-share-roundup" in page and "btn-share-single" in page
    assert "btn-star-item" in page and "btn-backlog-ds" in page and "mobile-tabbar" in page
    print("SELFTEST OK")


if __name__ == "__main__":
    here = Path(__file__).resolve()
    args = sys.argv[1:]
    if "--selftest" in args:
        selftest()
    elif "--install-cron" in args:
        install_macos_daily(here)
    elif "--serve" in args:
        host = args[args.index("--host") + 1] if "--host" in args else "127.0.0.1"
        port = int(args[args.index("--port") + 1]) if "--port" in args else 8765
        serve_app(here.parent, host=host, port=port, open_browser="--no-open" not in args)
    else:
        topic_arg = args[args.index("--topic") + 1] if ("--topic" in args and args.index("--topic") + 1 < len(args)) else ""
        no_local_img = "--no-local-imgs" in args
        wb = run_pipeline(here.parent, localize_images=not no_local_img, custom_topic=topic_arg)
        if "--open" in args:
            serve_app(here.parent, open_browser=True)
