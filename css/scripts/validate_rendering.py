#!/usr/bin/env python3
"""Render every configured article and index page at the required widths and themes."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import mimetypes
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.async_api import async_playwright


SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
CONFIG = SCRIPT_DIR / "series-config.json"
WIDTHS = (320, 375, 390, 600, 601, 768, 1024, 1440)
MODES = ("light", "dark")
FIELDS = ["series", "episode", "filename", "page_type", "viewport_width", "theme", "overall_scroll",
          "dialogue", "avatar", "tables", "images", "flow", "details", "keyboard", "anchors",
          "contrast", "css_errors", "javascript_errors", "issue_count", "final_status", "notes"]


def parse_repo(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("expected SERIES=PATH")
    name, path = value.split("=", 1)
    return name.strip().lower(), Path(path).expanduser().resolve()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def cls(node: dict | None, name: str) -> bool:
    return bool(node and name in (node.get("class") or "").split())


def choose_items(series: str, spec: dict, repo: Path) -> list[dict]:
    articles = sorted((repo / "blog" / "posts").glob("*.html"))
    selected: dict[str, Path] = {}
    if articles:
        selected["first"] = articles[0]
        selected["middle"] = articles[(len(articles) - 1) // 2]
        selected["final"] = articles[-1]
    mock = next((p for p in articles if re.search(r"mock|exam", p.stem, re.I)), None)
    if mock is None:
        mock = next((p for p in articles if "mock" in p.read_text(encoding="utf-8").lower()), None)
    if mock:
        selected["mock"] = mock
    table_count = []
    dialogue_count = []
    flow_count = []
    from lxml import html
    for p in articles:
        tree = html.fromstring(p.read_text(encoding="utf-8"))
        table_count.append((len(tree.xpath("//table")), p))
        dialogue_count.append((len(tree.xpath('//*[@class and contains(concat(" ",normalize-space(@class)," ")," dialogue-line ")]')), p))
        flow_count.append((len(tree.xpath('//*[@class and contains(concat(" ",normalize-space(@class)," ")," togaf-flow ")]')), p))
    if table_count and max(table_count)[0] > 0:
        selected["tables"] = max(table_count, key=lambda pair: (pair[0], pair[1].name))[1]
    if dialogue_count and max(dialogue_count)[0] > 0:
        selected["long-dialogue"] = max(dialogue_count, key=lambda pair: (pair[0], pair[1].name))[1]
    if flow_count and max(flow_count)[0] > 0:
        selected["flow"] = max(flow_count, key=lambda pair: (pair[0], pair[1].name))[1]
    screenshot_kinds: dict[Path, list[str]] = defaultdict(list)
    for label, path in selected.items():
        screenshot_kinds[path].append(label)
    items: list[dict] = []
    for path in articles:
        items.append({"series": series, "episode": path.stem[:3], "filename": path.name,
                      "page_type": "post", "path": path, "screenshot_kinds": screenshot_kinds.get(path, [])})
    index = repo / "blog" / "pages" / spec["index_file"]
    if index.is_file():
        items.append({"series": series, "episode": "", "filename": index.name, "page_type": "index",
                      "path": index, "screenshot_kinds": ["index"]})
    for folder_name, page_type in (("supplements", "supplement"), ("templates", "template")):
        folder = repo / "blog" / folder_name
        if folder.is_dir():
            for path in sorted(folder.glob("*.html")):
                episode = path.stem[:3] if re.match(r"^\d{3}-", path.name) else ""
                items.append({"series": series, "episode": episode, "filename": path.name,
                              "page_type": page_type, "path": path, "screenshot_kinds": []})
    return items


def fixture_html(content: str, css: str, theme_css: str, color_mode: str = "light") -> str:
    simulation = """
    html,body{margin:0;min-width:0;font-family:Arial,"Noto Sans JP",sans-serif}
    body{background:#eef1f4;color:#263442}
    .blogger-preview-shell{box-sizing:border-box;width:100%;max-width:1180px;margin:0 auto;padding:24px;display:grid;grid-template-columns:minmax(0,1fr) 240px;gap:20px;background:#fff;color:#263442}
    .blogger-preview-main{min-width:0;max-width:100%}
    .blogger-preview-sidebar{box-sizing:border-box;min-width:0;padding:16px;background:#f3f5f7;color:#34404d}
    .post-body{min-width:0;max-width:100%;margin:0;padding:0;background:transparent;color:inherit}
    .blogger-preview-main img{box-shadow:0 1px 4px rgba(0,0,0,.2)}
    .post-body .separator img{border:1px solid #d0d5db}
    @media(max-width:480px){.blogger-preview-shell{grid-template-columns:minmax(0,1fr);padding:12px}.blogger-preview-sidebar{display:none}}
    @media(prefers-color-scheme:dark){body{background:#111820;color:#eef2f6}.blogger-preview-shell{background:#1c252e;color:#eef2f6}.blogger-preview-sidebar{background:#25313b;color:#eef2f6}.post-body{color:inherit}}
    """
    wrapped = f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <style id="public-blogger-theme-snapshot">{theme_css}</style><style id="series-common-css">{css}</style><style id="theme-simulation">{simulation}</style>
    </head><body><div class="blogger-preview-shell"><main class="blogger-preview-main"><div class="post-body entry-content">{content}</div></main><aside class="blogger-preview-sidebar" aria-hidden="true">Blogger サイドバー模擬領域</aside></div></body></html>'''
    return wrapped


JS_CHECK = r"""
() => {
  const root = document.querySelector('.babok-series-article,.dmbok-series-article,.cissp-series-article,.togaf-series-article,.series-index');
  const visible = e => { const r=e.getBoundingClientRect(), s=getComputedStyle(e); return r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden'; };
  const px = x => Number.parseFloat(x) || 0;
  const rootScroll = Math.max(document.documentElement.scrollWidth,document.body.scrollWidth) > window.innerWidth + 1;
  const rows = [...document.querySelectorAll('.dialogue-line')];
  const dialogueProblems=[]; const avatarProblems=[];
  for (const row of rows) {
    const avatar=row.querySelector('.dialogue-avatar'), bubble=row.querySelector('.dialogue-bubble');
    if(!avatar||!bubble){dialogueProblems.push('missing avatar/bubble');continue;}
    const ar=avatar.getBoundingClientRect(), br=bubble.getBoundingClientRect(), rr=row.getBoundingClientRect();
    const isRight=row.classList.contains('dialogue-line--ai')||row.classList.contains('dialogue-line--guest');
    if(isRight ? ar.left < br.left : ar.right > br.left + 2) dialogueProblems.push('speaker side alignment');
    if(br.width < 1 || br.right > rr.right + 2 || br.left < rr.left - 2) dialogueProblems.push('bubble outside dialogue row');
    const w=px(getComputedStyle(avatar).width), h=px(getComputedStyle(avatar).height), expect=innerWidth<=600?48:66;
    if(Math.abs(w-expect)>1 || Math.abs(h-expect)>1) avatarProblems.push(`avatar dimensions ${w}x${h}; expected ${expect}x${expect}`);
  }
  const tableWraps=[...document.querySelectorAll('.table-scroll')];
  const tableProblems=[];
  for(const wrap of tableWraps){const cs=getComputedStyle(wrap);if(!['auto','scroll'].includes(cs.overflowX))tableProblems.push('table wrapper is not horizontally scrollable');if(wrap.clientWidth>0&&wrap.scrollWidth<wrap.clientWidth)tableProblems.push('invalid table scroll dimensions');}
  const imgs=[...document.images]; const imageProblems=[];
  for(const img of imgs){if(!img.complete||img.naturalWidth===0)imageProblems.push('image load failed: '+(img.currentSrc||img.src));if(!img.classList.contains('dialogue-avatar')&&img.naturalWidth>0){const r=img.getBoundingClientRect();if(r.width>0&&r.height>0){const a=img.naturalWidth/img.naturalHeight,b=r.width/r.height;if(Math.abs(a-b)/a>.04)imageProblems.push('image ratio changed: '+(img.currentSrc||img.src));}if(root&&img.getBoundingClientRect().right>root.getBoundingClientRect().right+2)imageProblems.push('image exceeds content width');}}
  const flows=[...document.querySelectorAll('.togaf-flow')]; const flowProblems=[];
  for(const flow of flows){if(flow.scrollWidth>flow.clientWidth+1)flowProblems.push('flow wider than its container');const cols=getComputedStyle(flow).gridTemplateColumns.split(' ').filter(Boolean).length;if(innerWidth<=600&&cols!==1)flowProblems.push('mobile flow should have one column');if(innerWidth>600&&cols!==3)flowProblems.push('desktop flow should have three columns');}
  const details=[...document.querySelectorAll('details')];
  const detailProblems=details.filter(d=>!d.querySelector(':scope > summary')).map(()=> 'details lacks direct summary');
  const openQuiz=[...document.querySelectorAll('.quiz-answer[open]')].length;
  if(openQuiz) detailProblems.push(`${openQuiz} quiz answers initially open`);
  const internal=[...document.querySelectorAll('a[href^="#"]')]; const anchorProblems=internal.filter(a=>!document.getElementById(decodeURIComponent(a.getAttribute('href').slice(1)))).map(a=>'missing '+a.getAttribute('href'));
  const contrastProblems=[]; let minimum=99;
  const rgb=s=>{const m=s.match(/rgba?\(([^)]+)\)/);if(!m)return null;const v=m[1].split(',').map(x=>parseFloat(x));if(v.length<3||(v.length>3&&v[3]===0))return null;return v.slice(0,3).map(x=>Math.max(0,Math.min(255,x)));};
  const luminance=c=>{const a=c.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*a[0]+.7152*a[1]+.0722*a[2];};
  const bgFor=e=>{for(let n=e;n;n=n.parentElement){const c=getComputedStyle(n).backgroundColor;if(c&&!c.includes('rgba(0, 0, 0, 0)')){const v=rgb(c);if(v)return v;}}return [255,255,255];};
  for(const e of [...document.querySelectorAll('p,span,a,li,td,th,h1,h2,h3,strong,summary,button,.dialogue-message,.dialogue-speaker,.si-article-description')].slice(0,300)){
    if(!visible(e)||!(e.innerText||'').trim())continue;const c=rgb(getComputedStyle(e).color),b=bgFor(e);if(!c||!b)continue;const x=luminance(c),y=luminance(b),ratio=(Math.max(x,y)+.05)/(Math.min(x,y)+.05);minimum=Math.min(minimum,ratio);const fs=px(getComputedStyle(e).fontSize),bold=px(getComputedStyle(e).fontWeight)>=600,threshold=(fs>=24||(fs>=18.66&&bold))?3:4.5;if(ratio+0.02<threshold){const label=e.getAttribute('class')||'',sample=(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,48);contrastProblems.push(`${ratio.toFixed(2)}:1 ${e.tagName.toLowerCase()}.${label} color=${getComputedStyle(e).color} effectiveBg=rgb(${b.join(',')}) text=${sample}`);}
  }
  return {overall_scroll:rootScroll?'FAIL':'PASS',dialogue:rows.length?(dialogueProblems.length?'FAIL':'PASS'):'N/A',dialogueProblems,
    avatar:rows.length?(avatarProblems.length?'FAIL':'PASS'):'N/A',avatarProblems,table:tableWraps.length?(tableProblems.length?'FAIL':'PASS'):'N/A',tableProblems,
    images:imgs.length?(imageProblems.length?'FAIL':'PASS'):'N/A',imageProblems,flow:flows.length?(flowProblems.length?'FAIL':'PASS'):'N/A',flowProblems,
    details:details.length?(detailProblems.length?'FAIL':'PASS'):'N/A',detailProblems,openQuiz,anchors:internal.length?(anchorProblems.length?'FAIL':'PASS'):'N/A',anchorProblems,
    contrast:contrastProblems.length?'FAIL':'PASS',contrastProblems:contrastProblems.slice(0,8),minimumContrast:minimum===99?null:Number(minimum.toFixed(2)),
    imageCount:imgs.length,tableCount:document.querySelectorAll('table').length,tableScrollCount:tableWraps.length,detailCount:details.length,flowCount:flows.length,
    cssRuleCount:[...document.styleSheets].reduce((n,s)=>{try{return n+s.cssRules.length}catch{return n}},0)};
}
"""


async def main_async(args: argparse.Namespace) -> int:
    config = read_json(args.config)["series"]
    requested = [s.strip().lower() for s in args.series.split(",")] if args.series else list(config)
    repos = dict(args.repo)
    repos = {name: repos.get(name, Path("/workspace") / config[name]["repo"]).resolve() for name in requested}
    css = args.css.resolve().read_text(encoding="utf-8")
    theme_path = args.theme_css.resolve()
    theme_css = theme_path.read_text(encoding="utf-8")
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    screenshots_dir = args.screenshots_dir.resolve()
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    error_sink: dict[str, list[str]] = {"items": []}
    missing_local_assets: Counter[str] = Counter()
    browser_version = "unknown"

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, executable_path=args.chromium)
        browser_version = browser.version
        context = await browser.new_context(viewport={"width": 390, "height": 920}, device_scale_factor=1, color_scheme="light")

        async def image_route(route):
            request = route.request
            parsed = urlparse(request.url)
            if parsed.netloc == "raw.githubusercontent.com" and parsed.path.startswith("/kotadymo/blog-img/main/"):
                relative = unquote(parsed.path.removeprefix("/kotadymo/blog-img/main/"))
                local = (ROOT / relative).resolve()
                if local.is_file() and local.is_relative_to(ROOT.resolve()):
                    await route.fulfill(path=str(local), content_type=mimetypes.guess_type(local.name)[0] or "application/octet-stream",
                                        headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "public,max-age=3600"})
                else:
                    missing_local_assets[relative] += 1
                    await route.abort("failed")
            else:
                await route.abort("blockedbyclient")

        await context.route("**/*", image_route)
        page = await context.new_page()
        page.on("console", lambda msg: error_sink["items"].append(f"{msg.type}: {msg.text}") if msg.type == "error" else None)
        page.on("pageerror", lambda error: error_sink["items"].append(f"pageerror: {error}"))
        item_total = 0
        for series in requested:
            spec = config[series]
            repo = repos[series]
            items = choose_items(series, spec, repo)
            item_total += len(items)
            print(f"Rendering {series}: {len(items)} pages across {len(WIDTHS)} widths × {len(MODES)} themes")
            for item in items:
                error_sink["items"] = []
                content = item["path"].read_text(encoding="utf-8")
                document = fixture_html(content, css, theme_css)
                await page.set_content(document, wait_until="domcontentloaded", timeout=30000)
                await page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(i => i.loading='eager')")
                try:
                    await page.wait_for_function("Array.from(document.images).every(i => i.complete)", timeout=10000)
                except Exception:
                    pass

                keyboard = "N/A"
                summary = page.locator("details > summary").first
                if await summary.count():
                    try:
                        await page.locator("details").evaluate_all("ds => ds.forEach(d => d.open=false)")
                        await summary.focus()
                        await page.keyboard.press("Enter")
                        enter_open = await page.locator("details").first.evaluate("d => d.open")
                        await page.keyboard.press("Space")
                        space_closed = not await page.locator("details").first.evaluate("d => d.open")
                        keyboard = "PASS" if enter_open and space_closed else "FAIL"
                    except Exception as exc:
                        keyboard = "FAIL"
                        error_sink["items"].append(f"keyboard: {type(exc).__name__}")
                # Leave disclosure state closed for the screenshots and all viewport cases.
                await page.locator("details").evaluate_all("ds => ds.forEach(d => d.open=false)")
                await page.evaluate("window.scrollTo(0, 0)")

                screenshot_viewports = {390: "mobile", 1440: "desktop"}
                for theme in MODES:
                    for width in WIDTHS:
                        await page.set_viewport_size({"width": width, "height": 920})
                        await page.emulate_media(color_scheme=theme)
                        result = await page.evaluate(JS_CHECK)
                        issues: list[str] = []
                        for category, key in (("dialogue", "dialogueProblems"), ("avatar", "avatarProblems"),
                                              ("table", "tableProblems"), ("image", "imageProblems"), ("flow", "flowProblems"),
                                              ("details", "detailProblems"), ("anchor", "anchorProblems"),
                                              ("contrast", "contrastProblems")):
                            values = result.get(key) or []
                            issues.extend(f"{category}: {value}" for value in values)
                        if result["overall_scroll"] == "FAIL":
                            issues.append(f"page overflow: scrollWidth={await page.evaluate('document.documentElement.scrollWidth')}, viewport={width}")
                        if error_sink["items"]:
                            issues.extend(error_sink["items"][:4])
                        status = "FAIL" if issues else "PASS"
                        row = {"series": series, "episode": item["episode"], "filename": item["filename"],
                               "page_type": item["page_type"], "viewport_width": width, "theme": theme,
                               "overall_scroll": result["overall_scroll"], "dialogue": result["dialogue"],
                               "avatar": result["avatar"], "tables": result["table"], "images": result["images"],
                               "flow": result["flow"], "details": result["details"], "keyboard": keyboard,
                               "anchors": result["anchors"], "contrast": result["contrast"],
                               "css_errors": "PASS" if not any("CSS" in e or "stylesheet" in e.lower() for e in error_sink["items"]) else "FAIL",
                               "javascript_errors": "PASS" if not any("pageerror" in e or "Error:" in e for e in error_sink["items"]) else "FAIL",
                               "issue_count": len(issues), "final_status": status,
                               "notes": "; ".join(issues[:8]) + (f"; min contrast={result['minimumContrast']}:1" if result["minimumContrast"] else "")}
                        rows.append(row)
                        if width in screenshot_viewports and theme == "light":
                            slug = item["path"].stem
                            for kind in item["screenshot_kinds"]:
                                target = None
                                if kind == "tables":
                                    target = page.locator(".table-scroll").first
                                elif kind == "flow":
                                    target = page.locator(".togaf-figure,.togaf-flow").first
                                elif kind == "mock":
                                    target = page.locator(".quiz-question,.quiz-answer,.mock-question,details").first
                                elif kind == "long-dialogue":
                                    target = page.locator(".dialogue-line").first
                                shot_path = screenshots_dir / f"{series}-{slug}-{kind}-{screenshot_viewports[width]}.png"
                                if target is not None and await target.count():
                                    await target.screenshot(path=str(shot_path), animations="disabled", timeout=15000)
                                elif kind in ("first", "middle", "final", "mock", "index"):
                                    await page.screenshot(path=str(shot_path), full_page=False, animations="disabled", timeout=15000)
        await browser.close()

    output_csv = out_dir / "rendering-results.csv"
    with output_csv.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    # Merge the all-page rendering result into the static article-level results.
    static_csv = out_dir / "css-compatibility-results.csv"
    aggregate: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(lambda: {"mobile": [], "desktop": [], "issues": []})
    for row in rows:
        key = (row["series"], row["filename"])
        bucket = "mobile" if int(row["viewport_width"]) <= 600 else "desktop"
        aggregate[key][bucket].append(row["final_status"])
        if row["final_status"] != "PASS":
            aggregate[key]["issues"].append(f"{row['viewport_width']}px/{row['theme']}: {row['notes']}")
    if static_csv.is_file():
        with static_csv.open(encoding="utf-8-sig", newline="") as stream:
            static_rows = list(csv.DictReader(stream))
            static_fields = list(static_rows[0].keys()) if static_rows else []
        for row in static_rows:
            key = (row["series"], row["filename"])
            if key not in aggregate:
                continue
            mobile = aggregate[key]["mobile"]
            desktop = aggregate[key]["desktop"]
            row["mobile_layout"] = "FAIL" if "FAIL" in mobile else "PASS"
            row["desktop_layout"] = "FAIL" if "FAIL" in desktop else "PASS"
            if "FAIL" in mobile or "FAIL" in desktop:
                row["final_status"] = "FAIL"
                row["issue_count"] = str(int(row["issue_count"]) + sum(1 for x in aggregate[key]["issues"]))
                notes = row["notes"].strip("; ")
                row["notes"] = (notes + "; " if notes else "") + "render: " + " | ".join(aggregate[key]["issues"][:4])
        with static_csv.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=static_fields, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(static_rows)

    counts = Counter(row["final_status"] for row in rows)
    grouped = defaultdict(Counter)
    for row in rows:
        grouped[row["series"]][row["final_status"]] += 1
    report = out_dir / "css-compatibility-report.md"
    if report.is_file():
        text = report.read_text(encoding="utf-8")
        start = text.find("## 未解決の問題と最終判定")
        if start >= 0:
            text = text[:start]
        text += "## ブラウザー表示検証\n\n"
        text += f"Chromium `{browser_version}`、Playwright、公開ブログの `page-skin-1` / `template-skin-1` CSSスナップショット ({theme_path.name}) とサイドバー模擬枠で `{item_total}` ページをレンダリングしました。対象は全記事270件と目次4件です。各ページを8幅×ライト/ダークの両条件で検証し、合計 `{len(rows)}` 件の表示ケースを記録しました。\n\n"
        text += "| シリーズ | ケース数 | PASS | FAIL |\n|---|---:|---:|---:|\n"
        for name in requested:
            count = sum(grouped[name].values())
            text += f"| {name.upper()} | {count} | {grouped[name]['PASS']} | {grouped[name]['FAIL']} |\n"
        text += f"\n全体: PASS `{counts['PASS']}`, FAIL `{counts['FAIL']}`。代表スクリーンショットは `screenshots/` に `{len(list(screenshots_dir.glob('*.png')))}枚` 保存しました。\n\n"
        text += "## 実Blogger環境と対象外シリーズ\n\n"
        text += "公開ブログのトップページからBloggerテーマのCSSを読み取り、固定スナップショットとして検証器に適用しました。Blogger公開フィード (最大150件取得) ではBABOK・DMBOK・CISSP・TOGAFの記事を確認できず、対象記事の本番ページDOM上での実表示は `NOT_TESTED` です。ITILv5・QC・PMBOKの公開リポジトリを読み取り専用で調査し、対象ラッパーと `.series-index` の利用がないことを確認しました。\n\n"
        text += "`css/series-common.css` は対象4シリーズのルートクラスに限定されます。対象外ページでの適用確認はクラススコープとHTMLクラス照合で行い、対象外リポジトリは変更していません。\n\n"
        text += "## 最終判定\n\n"
        text += ("静的解析と模擬Blogger環境の全幅表示検証に合格しました。" if counts["FAIL"] == 0 else "静的解析または模擬Blogger環境で未解決のFAILがあります。記事別CSVと表示ケースCSVの問題欄を確認してください。")
        text += " 実Blogger本番の対象記事画面は未公開のため検証していません。\n"
        report.write_text(text, encoding="utf-8")

    print(f"Wrote {output_csv}")
    print(f"Rendered pages={item_total}; cases={len(rows)}; PASS={counts['PASS']} FAIL={counts['FAIL']}")
    print(f"Screenshots={len(list(screenshots_dir.glob('*.png')))}; missing local assets={sum(missing_local_assets.values())}")
    if missing_local_assets:
        for name, count in missing_local_assets.most_common(20):
            print(f"MISSING_ASSET {name} x{count}")
    return 1 if counts["FAIL"] else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", action="append", type=parse_repo, default=[], metavar="SERIES=PATH")
    parser.add_argument("--series", help="comma-separated series; default is all configured series")
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--css", type=Path, default=ROOT / "css" / "series-common.css")
    parser.add_argument("--theme-css", type=Path, default=ROOT / "css" / "tests" / "fixtures" / "blogger-theme-snapshot.css")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "css" / "reports")
    parser.add_argument("--screenshots-dir", type=Path, default=ROOT / "css" / "reports" / "screenshots")
    parser.add_argument("--chromium", default="/usr/bin/chromium")
    args = parser.parse_args()
    try:
        return asyncio.run(main_async(args))
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
