#!/usr/bin/env python3
"""Auto-updater for Selene TV / TVBox direct-accessible VOD & IPTV subscriptions.

Fetches upstream LunaTV config, applies the TV-direct verified whitelist & overrides,
validates each VOD search API (must return valid JSON with list items, catching dead
or search-disabled sites like yayazy), validates IPTV M3U mirrors, and writes:
  - sub-direct.txt  (base58 MoonTV/Selene config: TV-direct VOD + China-direct IPTV)
  - sub.txt         (base58 MoonTV/Selene config: full fast VOD + China-direct IPTV)
  - tvbox.json      (TVBox-compatible JSON for fast VOD sites)
  - status.md       (human-readable health report)
"""
import datetime
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM = "https://raw.githubusercontent.com/hafrey1/LunaTV-config/refs/heads/main/jin18.txt"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

# China-direct IPTV M3U playlists (Android 6.0.1 CA trusted, standalone on TV)
LIVES = {
    "iptv_cn":   {"name": "IPTV 中国大陆", "url": "https://gcore.jsdelivr.net/gh/iptv-org/iptv@master/streams/cn.m3u"},
    "iptv_hk":   {"name": "IPTV 香港",     "url": "https://gcore.jsdelivr.net/gh/iptv-org/iptv@master/streams/hk.m3u"},
    "iptv_tw":   {"name": "IPTV 台湾",     "url": "https://gcore.jsdelivr.net/gh/iptv-org/iptv@master/streams/tw.m3u"},
    "vbskycn":   {"name": "vbskycn IPv4",  "url": "https://gcore.jsdelivr.net/gh/vbskycn/iptv@master/tv/iptv4.m3u"},
    "suxuang":   {"name": "suxuang IPv4",  "url": "https://gcore.jsdelivr.net/gh/suxuang/myIPTV@main/ipv4.m3u"},
    "guovin":    {"name": "Guovin 精选",   "url": "https://gcore.jsdelivr.net/gh/Guovin/iptv-api@gd/output/result.m3u"},
    "chinaiptv": {"name": "ChinaIPTV 实时", "url": "https://gcore.jsdelivr.net/gh/hujingguang/ChinaIPTV@main/cnTV_AutoUpdate.m3u8"},
}

# Verified fast non-adult VOD sites not in jin18.txt
EXTRA_SITES = {
    "1080zyk4.com":    {"name": "🎬优质资源", "api": "https://api.yzzy-api.com/inc/apijson.php"},
    "www.huyaapi.com": {"name": "🎬虎牙资源", "api": "https://www.huyaapi.com/api.php/provide/vod"},
    "kuaichezy.com":   {"name": "🎬快车资源", "api": "https://caiji.kuaichezy.org/api.php/provide/vod"},
    "shandianzy.com":  {"name": "🎬闪电资源", "api": "https://xsd.sdzyapi.com/api.php/provide/vod"},
}

# Full speed-ranked order from on-TV .ts benchmark (all >= 195 KB/s)
FAST_ORDER = [
    "cj.lzcaiji.com",
    "1080zyk4.com",
    "www.ryzyw.com",
    "ikunzy.com",
    "caiji.moduapi.cc",
    "api.ukuapi88.com",
    "www.huyaapi.com",
    "www.subozy.com",
    "dyttzyapi.com",
    "bfzy.tv",
    "www.hongniuzy.com",
    "kuaichezy.com",
    "iqiyizyapi.com",
    "api.guangsuapi.com",
    "shandianzy.com",
    "ffzyapi.com",
    "www.moduzy.net",
]

# Standalone TV-direct VOD sites (no proxy needed, Android 6 TLS/HTTP verified)
# Prioritized by real 22:50 evening-peak TV headroom (sustained speed / actual bitrate)
TV_DIRECT_ORDER = [
    "api.changzhang.tv",  # 厂长资源  2304 KB/s (7.53x headroom, domestic Telecom CDN!)
    "api.ukuapi88.com",   # U酷影视    454 KB/s (1.97x headroom, 1.88 Mbps)
    "ffzyapi.com",        # 非凡资源   652 KB/s (1.81x headroom, 2.95 Mbps)
    "lzizy.net",          # 量子资源   389 KB/s (1.79x headroom, 1.79 Mbps)
    "caiji.moduapi.cc",   # 魔都动漫   592 KB/s (1.74x headroom)
    "www.moduzy.net",     # 魔都资源   513 KB/s (1.48x headroom)
    "dyttzyapi.com",      # 电影天堂   445 KB/s (1.34x headroom, via http://api.dyttcj.com)
    "caiji.mgzyapi.com",  # 芒果木瓜   319 KB/s (1.27x headroom)
    "bfzy.tv",            # 暴风资源   off-peak 2608 KB/s, peak 270 KB/s (via http://apibfzy.com)
    "jszyapi.com",        # 极速资源   off-peak 2980 KB/s (via unblocked www.jisuzy.com)
    "api.guangsuapi.com", # 光速资源   off-peak 1006 KB/s
    "www.huyaapi.com",    # 虎牙资源   off-peak  747 KB/s
    "www.haohuazy.com",   # 豪华资源   off-peak  830 KB/s
    "www.hongniuzy.com",  # 红牛资源   off-peak  812 KB/s
]

# Overrides / extra entries specifically for TV-direct mode
TV_DIRECT_OVERRIDES = {
    "api.changzhang.tv": {"name": "🎬厂长资源", "api": "https://api.changzhang.tv/api.php/provide/vod"},
    "www.huyaapi.com":   {"name": "🎬虎牙资源", "api": "https://www.huyaapi.com/api.php/provide/vod"},
    "lzizy.net":         {"name": "🎬量子资源", "api": "https://lzizy.net/api.php/provide/vod"},
    "caiji.mgzyapi.com": {"name": "🎬芒果木瓜", "api": "https://caiji.mgzyapi.com/api.php/provide/vod"},
    "dyttzyapi.com":     {"name": "🎬电影天堂", "api": "http://api.dyttcj.com/api.php/provide/vod"},
    "bfzy.tv":           {"name": "🎬暴风资源", "api": "http://apibfzy.com/api.php/provide/vod"},
    "www.haohuazy.com":  {"name": "🎬豪华资源", "api": "https://hhzyapi.com/api.php/provide/vod"},
    "jszyapi.com":       {"name": "🎬极速资源", "api": "https://www.jisuzy.com/api.php/provide/vod"},
    "360zy.com":         {"name": "🎬360 资源", "api": "https://360zyzz.com/api.php/provide/vod"},
}

# Verified TV-direct backup domains if primary domain fails health check
TV_DIRECT_FALLBACK_APIS = {
    "jszyapi.com": [
        "https://jisuzy.com/api.php/provide/vod",
        "https://www.jszy666.com/api.php/provide/vod",
        "https://www.jszy333.com/api.php/provide/vod",
        "https://jisuziyuan.com/api.php/provide/vod",
        "https://jisuzy.tv/api.php/provide/vod",
    ],
}

BLOCKED_SITES = {
    # Dead / broken API, broken m3u8, or search disabled
    "dbzy.tv", "wolongzyw.com", "www.maoyanzy.com", "api.wwzy.tv", "wwzy.tv",
    "p2100.net", "bdzy1.com", "lovedan.net", "jinyingzy.com", "yhzy.cc",
    "yayazy3.com",
    # Slow / unstable (<195 KB/s or >1s TTFB) in full fast list
    "mtzy.me", "360zy.com", "wujinzy.me", "suonizy.net",
    "zuida.xyz", "jszyapi.com", "xinlangapi.com", "www.haohuazy.com",
}


def b58decode(s: bytes) -> bytes:
    n = 0
    for c in s.strip().decode():
        n = n * 58 + B58.index(c)
    return n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""


def b58encode(b: bytes) -> bytes:
    n = int.from_bytes(b, "big")
    out = []
    while n:
        n, r = divmod(n, 58)
        out.append(B58[r])
    return "".join(reversed(out)).encode()


def http_get(url: str, timeout: int = 12) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read()


def check_vod_site(api_url: str, retries: int = 2):
    """Verify a MacCMS VOD API supports JSON search and returns playable items."""
    q = urllib.parse.quote("流浪地球")
    sep = "&" if "?" in api_url else "?"
    test_url = f"{api_url}{sep}ac=detail&wd={q}"
    last_err = "unknown"
    for attempt in range(retries):
        t0 = time.monotonic()
        try:
            raw = http_get(test_url, timeout=10).decode("utf-8", "ignore").strip()
            ms = int((time.monotonic() - t0) * 1000)
            if not raw.startswith("{"):
                last_err = f"non-JSON response: {raw[:40]!r}"
                continue
            data = json.loads(raw)
            if not isinstance(data, dict):
                last_err = "JSON root is not object"
                continue
            items = data.get("list")
            if not isinstance(items, list) or len(items) == 0:
                # Fallback check with ac=list in case keyword isn't in catalog
                raw2 = http_get(f"{api_url}{sep}ac=list", timeout=10).decode("utf-8", "ignore").strip()
                d2 = json.loads(raw2)
                if isinstance(d2, dict) and isinstance(d2.get("list"), list) and len(d2["list"]) > 0:
                    return True, ms, f"ok (ac=list={len(d2['list'])})"
                last_err = "empty list"
                continue
            return True, ms, f"ok ({len(items)} hits)"
        except Exception as e:
            last_err = str(e)[:80]
    return False, 0, last_err


def check_live_url(url: str):
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=12, context=SSL_CTX) as resp:
            chunk = resp.read(4096).decode("utf-8", "ignore")
            ms = int((time.monotonic() - t0) * 1000)
            if "#EXTM3U" in chunk or "#EXTINF" in chunk:
                return True, ms, "ok"
            return False, ms, "missing #EXTM3U"
    except Exception as e:
        return False, 0, str(e)[:80]


def load_previous_cfg(path: str):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            return json.loads(b58decode(f.read()))
    except Exception:
        return None


def main() -> int:
    print(f"[update] fetching upstream: {UPSTREAM}")
    try:
        raw = http_get(UPSTREAM, timeout=25)
        upstream_cfg = json.loads(b58decode(raw))
    except Exception as e:
        print(f"[update] upstream fetch failed: {e}", file=sys.stderr)
        prev = load_previous_cfg(os.path.join(HERE, "sub.txt"))
        if not prev:
            return 1
        upstream_cfg = prev

    raw_sites = upstream_cfg.get("api_site", {})
    if not raw_sites:
        print("[update] empty upstream api_site", file=sys.stderr)
        return 1

    # 1. Build candidate pool for full fast list
    fast_pool = {}
    for k, v in raw_sites.items():
        if k not in BLOCKED_SITES:
            fast_pool[k] = dict(v) if isinstance(v, dict) else {"name": k, "api": v}
    for k, v in EXTRA_SITES.items():
        if k not in BLOCKED_SITES:
            fast_pool.setdefault(k, dict(v))

    fast_ordered = {}
    for k in FAST_ORDER:
        if k in fast_pool:
            fast_ordered[k] = fast_pool.pop(k)
    for k, v in fast_pool.items():
        fast_ordered[k] = v

    # 2. Build candidate pool for TV-direct list
    direct_pool = dict(raw_sites)
    for k, v in EXTRA_SITES.items():
        direct_pool.setdefault(k, dict(v))
    for k, v in TV_DIRECT_OVERRIDES.items():
        direct_pool[k] = dict(v)

    # Validate all unique sites once
    checked = {}
    direct_final = {}
    direct_dropped = []
    print("[update] checking TV-direct VOD sites...")
    for k in TV_DIRECT_ORDER:
        if k not in direct_pool:
            continue
        item = dict(direct_pool[k])
        candidates = [item.get("api", "")] + TV_DIRECT_FALLBACK_APIS.get(k, [])
        ok, ms, msg, chosen_api = False, 0, "no api", item.get("api", "")
        for cand_api in candidates:
            if not cand_api:
                continue
            ok, ms, msg = check_vod_site(cand_api)
            checked[cand_api] = (ok, ms, msg)
            if ok:
                chosen_api = cand_api
                break
        item["api"] = chosen_api
        print(f"  [{'OK' if ok else 'DROP'}] {k:20s} {item.get('name','')} ({ms}ms) {msg} [{chosen_api}]")
        if ok:
            direct_final[k] = item
        else:
            direct_dropped.append((k, item.get("name", ""), chosen_api, msg))

    # Safety guard: if CI network had a widespread outage, keep previous sub-direct.txt
    prev_direct = load_previous_cfg(os.path.join(HERE, "sub-direct.txt"))
    if len(direct_final) < 4 and prev_direct and len(prev_direct.get("api_site", {})) >= 4:
        print(f"[update] WARN: only {len(direct_final)} direct sites passed; keeping previous sub-direct.txt")
        direct_final = prev_direct["api_site"]

    fast_final = {}
    print("[update] checking remaining fast VOD sites...")
    for k, item in fast_ordered.items():
        api = item.get("api", "")
        if api in checked:
            ok, ms, msg = checked[api]
        else:
            ok, ms, msg = check_vod_site(api)
            checked[api] = (ok, ms, msg)
            print(f"  [{'OK' if ok else 'DROP'}] {k:20s} {item.get('name','')} ({ms}ms) {msg}")
        if ok:
            fast_final[k] = item

    prev_fast = load_previous_cfg(os.path.join(HERE, "sub.txt"))
    if len(fast_final) < 6 and prev_fast and len(prev_fast.get("api_site", {})) >= 6:
        print(f"[update] WARN: only {len(fast_final)} fast sites passed; keeping previous sub.txt")
        fast_final = prev_fast["api_site"]

    # 3. Validate IPTV live sources (keep all healthy; fallback to full LIVES if CI blocked)
    lives_final = {}
    live_rows = []
    print("[update] checking IPTV live mirrors...")
    for k, item in LIVES.items():
        ok, ms, msg = check_live_url(item["url"])
        print(f"  [{'OK' if ok else 'WARN'}] {k:12s} {item['name']} ({ms}ms) {msg}")
        live_rows.append((k, item["name"], ok, ms, msg))
        if ok:
            lives_final[k] = item
    if len(lives_final) < 3:
        print("[update] WARN: <3 live mirrors passed from CI runner; keeping default LIVES")
        lives_final = dict(LIVES)

    # 4. Write sub-direct.txt, sub.txt, tvbox.json, status.md
    direct_cfg = dict(upstream_cfg)
    direct_cfg["api_site"] = direct_final
    direct_cfg["lives"] = lives_final
    with open(os.path.join(HERE, "sub-direct.txt"), "wb") as f:
        f.write(b58encode(json.dumps(direct_cfg, ensure_ascii=False).encode()))

    fast_cfg = dict(upstream_cfg)
    fast_cfg["api_site"] = fast_final
    fast_cfg["lives"] = lives_final
    with open(os.path.join(HERE, "sub.txt"), "wb") as f:
        f.write(b58encode(json.dumps(fast_cfg, ensure_ascii=False).encode()))

    tvbox_cfg = {
        "sites": [
            {
                "key": f"s{i}",
                "name": v.get("name", k),
                "type": 1,
                "api": v.get("api", ""),
                "searchable": 1,
                "quickSearch": 1,
                "filterable": 1,
            }
            for i, (k, v) in enumerate(direct_final.items())
        ]
    }
    with open(os.path.join(HERE, "tvbox.json"), "w", encoding="utf-8") as f:
        json.dump(tvbox_cfg, f, ensure_ascii=False, indent=2)

    now_bj = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S +08:00")
    lines = [
        "# TV Subscription Auto-Update Status",
        "",
        f"- **Last updated**: `{now_bj}`",
        f"- **TV-direct VOD sites**: `{len(direct_final)}`",
        f"- **Full fast VOD sites**: `{len(fast_final)}`",
        f"- **IPTV live sources**: `{len(lives_final)}`",
        "",
        "## Active TV-Direct VOD Sites (`sub-direct.txt`)",
        "",
        "| # | Key | Name | API |",
        "|---|---|---|---|",
    ]
    for i, (k, v) in enumerate(direct_final.items(), 1):
        lines.append(f"| {i} | `{k}` | {v.get('name','')} | `{v.get('api','')}` |")

    if direct_dropped:
        lines += ["", "## Dropped TV-Direct Sites", ""]
        for k, name, api, msg in direct_dropped:
            lines.append(f"- `{k}` ({name}): `{msg}`")

    lines += [
        "",
        "## IPTV Live Mirrors",
        "",
        "| Key | Name | Status | Latency |",
        "|---|---|---|---|",
    ]
    for k, name, ok, ms, msg in live_rows:
        lines.append(f"| `{k}` | {name} | {'OK' if ok else 'WARN: ' + msg} | {ms}ms |")

    with open(os.path.join(HERE, "status.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"[update] DONE: direct={len(direct_final)}, fast={len(fast_final)}, lives={len(lives_final)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
