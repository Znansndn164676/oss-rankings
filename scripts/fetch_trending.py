#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
开源榜单更新器（GitHub Actions 版）
抓取 GitHub Trending 各榜单 -> 与上次快照对比 -> 输出 data.json
由 .github/workflows/update.yml 每天北京时间 08:00 / 20:00 触发。
"""
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SNAPSHOT = os.path.join(BASE, "snapshot.json")
OUTPUT = os.path.join(BASE, "data.json")
TZ = timezone(timedelta(hours=8))
NOW = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")

BOARDS = {
    "total": "https://github.com/trending?since=daily",
    "python": "https://github.com/trending/python?since=daily",
    "java": "https://github.com/trending/java?since=daily",
    "go": "https://github.com/trending/go?since=daily",
    "rust": "https://github.com/trending/rust?since=daily",
}

SEARCH_API = "https://api.github.com/search/repositories"


def fetch_android():
    """安卓开源榜：GitHub Search API 取 topic:android 的 Kotlin/Java 高星项目。"""
    import requests

    hdrs = {"Accept": "application/vnd.github+json", "User-Agent": "oss-rankings-bot"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        hdrs["Authorization"] = "Bearer " + token

    merged = {}
    for lang in ("kotlin", "java"):
        q = "topic:android language:%s stars:>3000" % lang
        r = requests.get(
            SEARCH_API,
            params={"q": q, "sort": "stars", "order": "desc", "per_page": 15},
            headers=hdrs,
            timeout=25,
        )
        r.raise_for_status()
        for it in r.json().get("items", []):
            name = it["full_name"]
            if name in merged:
                continue
            stars = it.get("stargazers_count", 0)
            merged[name] = {
                "name": name,
                "desc": (it.get("description") or "").strip(),
                "lang": it.get("language") or "",
                "total": "{:,}".format(stars),
                "today": "",
                "stars": stars,
            }
    return sorted(merged.values(), key=lambda x: x["stars"], reverse=True)[:15]


def fetch(url):
    import requests
    from bs4 import BeautifulSoup

    r = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
        timeout=25,
    )
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for art in soup.select("article.Box-row"):
        a = art.select_one("h2 a")
        if not a:
            continue
        name = "/".join(a.get("href", "").strip().strip("/").split("/")[:2])
        if "/" not in name:
            continue
        p = art.select_one("p")
        desc = p.get_text(" ", strip=True) if p else ""
        lang_el = art.select_one('[itemprop="programmingLanguage"]')
        lang = lang_el.get_text(strip=True) if lang_el else ""
        star_el = art.select_one("a.Link--muted")
        total = star_el.get_text(strip=True) if star_el else ""
        today_el = art.select_one("span.d-inline-block.float-sm-right")
        today = today_el.get_text(strip=True) if today_el else ""
        out.append(
            {"name": name, "desc": desc, "lang": lang, "total": total, "today": today}
        )
    return out


def star_num(s):
    m = re.search(r"([\d,]+)", s or "")
    return int(m.group(1).replace(",", "")) if m else 0


def dedup(lst):
    seen, out = set(), []
    for r in lst:
        if r["name"] in seen:
            continue
        seen.add(r["name"])
        out.append(r)
    return out


def main():
    all_data, errors = {}, []
    for key, url in BOARDS.items():
        try:
            all_data[key] = fetch(url)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{key}: {e}")

    if not all_data or not all(all_data.values()):
        # 全部或部分失败时，若一个榜单都没抓成功就直接退出，避免写坏数据
        if not all_data:
            print("全部抓取失败，跳过本次更新")
            sys.exit(1)
        print("部分榜单失败：", errors)

    # 安卓开源榜（GitHub Search API，独立抓取，失败不影响其它榜）
    try:
        all_data["android"] = fetch_android()
    except Exception as e:  # noqa: BLE001
        errors.append("android: %s" % e)
        print("安卓榜抓取失败：", e)

    old = {}
    if os.path.exists(SNAPSHOT):
        try:
            with open(SNAPSHOT, encoding="utf-8") as f:
                old = json.load(f)
        except Exception:  # noqa: BLE001
            old = {}

    new_repos, movers = [], []
    for key, repos in all_data.items():
        # 新加入的榜单（上次快照里没有）先建立基线，不当作「新上榜」刷屏
        if old and key not in old:
            print(f"新榜单 {key} 建立基线")
            continue
        old_names = {r["name"] for r in old.get(key, [])}
        old_rank = {r["name"]: i + 1 for i, r in enumerate(old.get(key, []))}
        old_stars = {r["name"]: r.get("stars", 0) for r in old.get(key, [])}
        for i, r in enumerate(repos):
            n = r["name"]
            if old and n not in old_names:
                new_repos.append({**r, "board": key})
            if n in old_rank and old_rank[n] > i + 1:
                movers.append({**r, "board": key, "up": old_rank[n] - (i + 1)})
            # 安卓榜有总 Star 数，可直接算 Star 增量当作「today」
            if key == "android" and old_stars.get(n) and r.get("stars", 0) > old_stars[n]:
                r["today"] = "+{:,}".format(r["stars"] - old_stars[n])

    new_repos = dedup(sorted(new_repos, key=lambda x: star_num(x["today"]), reverse=True))[:8]
    movers = dedup(sorted(movers, key=lambda x: x["up"], reverse=True))[:8]

    is_first = not bool(old)
    if is_first:
        summary = "首次建立榜单快照，下次抓取起将提示项目变化"
    else:
        parts = []
        if new_repos:
            parts.append(f"{len(new_repos)} 个新项目上榜")
        if movers:
            parts.append(f"{len(movers)} 个项目排名上升")
        summary = "榜单已更新 · " + ("、".join(parts) if parts else "暂无明显变化")

    data = {
        "lastUpdate": NOW,
        "summary": summary,
        "isFirst": is_first,
        "newRepos": new_repos,
        "movers": movers,
        "errors": errors,
        "boardCounts": {k: len(v) for k, v in all_data.items()},
    }

    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(SNAPSHOT, "w", encoding="utf-8") as f:
        json.dump(all_data, f, ensure_ascii=False, indent=2)

    print(f"[{NOW}] {summary}")
    if errors:
        print("errors:", errors)


if __name__ == "__main__":
    main()
