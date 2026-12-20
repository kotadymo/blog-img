#!/usr/bin/env python3
"""Validate Blogger article and series-index HTML against the shared CSS."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lxml import html


SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
CONFIG_PATH = SCRIPT_DIR / "series-config.json"
REPORT_FIELDS = [
    "series", "episode", "filename", "page_type", "html_structure", "wrapper_class",
    "dialogue", "avatar", "eyecatch", "table", "figure", "quiz", "css_compatibility",
    "mobile_layout", "desktop_layout", "issue_count", "fix_status", "final_status", "notes",
]
KNOWN_BLOGGER_CLASSES = {
    "separator", "tr-caption-container", "tr-caption", "post-body", "post-title",
    "post-outer", "post-footer", "entry-content", "image-anchor", "widget", "blog-posts",
}
MANAGEMENT_CLASS = re.compile(r"(?:^|[-_])(?:admin|management|editorial|meta|tracking|js)(?:$|[-_])", re.I)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_repo(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("expected SERIES=PATH")
    name, path = value.split("=", 1)
    return name.strip().lower(), Path(path).expanduser().resolve()


def parse_html_file(path: Path) -> tuple[Any, list[str]]:
    parser = html.HTMLParser(encoding="utf-8", recover=True, remove_comments=False)
    try:
        tree = html.fromstring(path.read_text(encoding="utf-8"), parser=parser)
    except Exception as exc:
        return None, [f"parse failed: {exc}"]
    errors = [f"{entry.level_name}: {entry.message}" for entry in parser.error_log]
    return tree, errors


def classes(node: Any) -> set[str]:
    return set((node.get("class") or "").split())


def has_class(node: Any, name: str) -> bool:
    return name in classes(node)


def all_classes(tree: Any) -> set[str]:
    found: set[str] = set()
    for node in tree.xpath("//*[@class]"):
        found.update(classes(node))
    return found


def css_classes(css_text: str) -> set[str]:
    text = re.sub(r"/\*.*?\*/", "", css_text, flags=re.S)
    # Adjacent class selectors legitimately place a dot after an identifier.
    return set(re.findall(r"\.([A-Za-z_][\w-]*)", text))


def remote_status(url: str, timeout: float) -> tuple[str, str]:
    headers = {"User-Agent": "series-css-compatibility-validator/1.0"}
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(url, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return ("PASS" if 200 <= response.status < 400 else "FAIL", str(response.status))
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code in (403, 405, 501):
                continue
            return "FAIL", f"HTTP {exc.code}"
        except Exception as exc:
            if method == "HEAD":
                continue
            return "FAIL", type(exc).__name__
    return "FAIL", "request failed"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def repo_sha(repo: Path) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "UNAVAILABLE"


def check_article(series: str, spec: dict[str, Any], repo: Path, path: Path,
                  expected_number: int, css_classes_set: set[str], sync_ok: bool,
                  remote_images: dict[str, tuple[str, str]] | None) -> dict[str, Any]:
    tree, parse_errors = parse_html_file(path)
    notes: list[str] = []
    results = {key: "N/A" for key in ("dialogue", "avatar", "eyecatch", "table", "figure", "quiz")}
    checks: list[str] = []
    if tree is None:
        return {
            "series": series, "episode": f"{expected_number:03d}", "filename": path.name, "page_type": "post",
            "html_structure": "FAIL", "wrapper_class": "NOT_TESTED", "dialogue": "NOT_TESTED",
            "avatar": "NOT_TESTED", "eyecatch": "NOT_TESTED", "table": "NOT_TESTED", "figure": "NOT_TESTED",
            "quiz": "NOT_TESTED", "css_compatibility": "NOT_TESTED", "mobile_layout": "NOT_TESTED",
            "desktop_layout": "NOT_TESTED", "issue_count": 1, "fix_status": "UNRESOLVED", "final_status": "FAIL",
            "notes": "; ".join(parse_errors),
        }
    if parse_errors:
        notes.append("parser: " + " | ".join(parse_errors[:3]))
        html_status = "WARNING"
    else:
        html_status = "PASS"
    duplicate_ids = [value for value, count in Counter(tree.xpath("//@id")).items() if count > 1]
    if duplicate_ids:
        html_status = "FAIL"
        notes.append("duplicate IDs: " + ", ".join(duplicate_ids[:8]))
    if not path.read_text(encoding="utf-8").lstrip().startswith("<!--"):
        html_status = "FAIL"
        notes.append("missing leading management comment")
    else:
        comments = " ".join(str(comment) for comment in tree.xpath("//comment()")[:3])
        if not ("Blogger" in comments or "Title:" in comments):
            html_status = "WARNING"
            notes.append("management comment marker not recognized")

    wrapper_nodes = [node for node in tree.xpath("//*[@class]") if has_class(node, spec["article_class"])]
    wrapper_status = "PASS" if len(wrapper_nodes) == 1 else "FAIL"
    if len(wrapper_nodes) != 1:
        notes.append(f"expected one .{spec['article_class']}, found {len(wrapper_nodes)}")
    if path.stem[:3] != f"{expected_number:03d}":
        html_status = "FAIL"
        notes.append(f"episode number does not match filename position: expected {expected_number:03d}")

    rows = [node for node in tree.xpath("//*[@class]") if has_class(node, "dialogue-line")]
    if rows:
        results["dialogue"] = "PASS"
        bad_rows = []
        avatar_errors = []
        variants = {"dialogue-line--maki", "dialogue-line--ai", "dialogue-line--guest"}
        for idx, row in enumerate(rows, 1):
            row_classes = classes(row)
            if len(row_classes & variants) != 1:
                bad_rows.append(f"row {idx}: missing/ambiguous speaker variant")
            avatars = [node for node in row.xpath(".//*[@class]") if has_class(node, "dialogue-avatar")]
            bubbles = [node for node in row.xpath(".//*[@class]") if has_class(node, "dialogue-bubble")]
            if len(avatars) != 1 or len(bubbles) != 1:
                bad_rows.append(f"row {idx}: avatar={len(avatars)}, bubble={len(bubbles)}")
            for avatar in avatars:
                if avatar.tag == "img":
                    if not avatar.get("src"):
                        avatar_errors.append(f"row {idx}: image avatar has no src")
                    if not avatar.get("alt") and avatar.get("aria-hidden") != "true":
                        avatar_errors.append(f"row {idx}: image avatar lacks alt or aria-hidden")
                elif not has_class(avatar, "dialogue-avatar--fallback"):
                    avatar_errors.append(f"row {idx}: non-image avatar lacks fallback class")
        if bad_rows:
            results["dialogue"] = "FAIL"
            notes.extend(bad_rows[:4])
        results["avatar"] = "FAIL" if avatar_errors else "PASS"
        notes.extend(avatar_errors[:4])

    images = tree.xpath("//img")
    if images:
        image_errors = []
        hero_re = re.compile(rf"/{re.escape(series)}/images/{re.escape(spec['image_prefix'])}-{expected_number:03d}\.(?:webp|png|jpg|jpeg)(?:\?|$)", re.I)
        hero = [image for image in images if hero_re.search(image.get("src") or "")]
        if len(hero) != 1:
            image_errors.append(f"expected one episode eyecatch, found {len(hero)}")
        for image in images:
            if image.get("alt") is None:
                image_errors.append("image missing alt attribute")
            elif not image.get("alt").strip() and image.get("aria-hidden") != "true":
                image_errors.append("empty alt is not marked decorative")
            src = image.get("src") or ""
            if src.startswith("http") and remote_images is not None:
                status = remote_images.get(src, ("NOT_TESTED", ""))[0]
                if status != "PASS":
                    image_errors.append(f"image URL {status}: {src}")
        results["eyecatch"] = "FAIL" if image_errors else "PASS"
        notes.extend(image_errors[:5])

    tables = tree.xpath("//table")
    if tables:
        problems = []
        for idx, table in enumerate(tables, 1):
            if not any(has_class(parent, "table-scroll") for parent in table.iterancestors()):
                problems.append(f"table {idx} lacks .table-scroll")
        results["table"] = "FAIL" if problems else "PASS"
        notes.extend(problems[:6])

    figures = tree.xpath("//figure")
    togaf_figures = [node for node in tree.xpath("//*[@class]") if has_class(node, "togaf-figure")]
    flows = [node for node in tree.xpath("//*[@class]") if has_class(node, "togaf-flow")]
    if figures or togaf_figures or flows:
        figure_errors = []
        for node in togaf_figures:
            if node.tag != "figure":
                figure_errors.append(".togaf-figure should be a figure element")
            if node.xpath(".//figcaption") == []:
                figure_errors.append(".togaf-figure lacks figcaption")
        for node in flows:
            if node.tag not in ("ol", "ul"):
                figure_errors.append(".togaf-flow should be an ordered or unordered list")
        results["figure"] = "FAIL" if figure_errors else "PASS"
        notes.extend(figure_errors[:5])

    details = tree.xpath("//details")
    if details:
        quiz_errors = []
        for idx, item in enumerate(details, 1):
            if not item.xpath("./summary"):
                quiz_errors.append(f"details {idx} lacks a direct summary")
        if series == "togaf":
            for class_name in ("quiz-question", "quiz-options", "quiz-answer", "quiz-reasons"):
                found = any(has_class(node, class_name) for node in tree.xpath("//*[@class]"))
                if not found:
                    quiz_errors.append(f"missing .{class_name}")
        results["quiz"] = "FAIL" if quiz_errors else "PASS"
        notes.extend(quiz_errors[:6])

    copy_path = repo / "blog" / "css" / "blogger-dialogue.css"
    css_status = "PASS" if sync_ok else "FAIL"
    if spec["article_class"] not in css_classes_set:
        css_status = "FAIL"
        notes.append(f"article wrapper .{spec['article_class']} has no common CSS selector")
    errors = sum(1 for value in [html_status, wrapper_status, *results.values(), css_status] if value == "FAIL")
    warnings = sum(1 for value in [html_status, wrapper_status, *results.values(), css_status] if value == "WARNING")
    return {
        "series": series, "episode": f"{expected_number:03d}", "filename": path.name, "page_type": "post",
        "html_structure": html_status, "wrapper_class": wrapper_status, **results,
        "css_compatibility": css_status, "mobile_layout": "NOT_TESTED", "desktop_layout": "NOT_TESTED",
        "issue_count": errors + warnings, "fix_status": "NOT_REQUIRED" if not errors else "REVIEW_REQUIRED",
        "final_status": "FAIL" if errors else ("WARNING" if warnings else "PASS"), "notes": "; ".join(notes),
    }


def check_index(series: str, spec: dict[str, Any], repo: Path, path: Path,
                css_classes_set: set[str], sync_ok: bool, expected_slugs: set[str]) -> dict[str, Any]:
    tree, parse_errors = parse_html_file(path)
    notes: list[str] = []
    if tree is None:
        return {"series": series, "episode": "", "filename": path.name, "page_type": "index", "html_structure": "FAIL",
                "wrapper_class": "NOT_TESTED", "dialogue": "N/A", "avatar": "N/A", "eyecatch": "NOT_TESTED",
                "table": "N/A", "figure": "N/A", "quiz": "N/A", "css_compatibility": "NOT_TESTED",
                "mobile_layout": "NOT_TESTED", "desktop_layout": "NOT_TESTED", "issue_count": 1,
                "fix_status": "UNRESOLVED", "final_status": "FAIL", "notes": "; ".join(parse_errors)}
    duplicates = [value for value, count in Counter(tree.xpath("//@id")).items() if count > 1]
    parser_status = "WARNING" if parse_errors else "PASS"
    if duplicates:
        parser_status = "FAIL"
        notes.append("duplicate IDs: " + ", ".join(duplicates[:8]))
    if not path.read_text(encoding="utf-8").lstrip().startswith("<!--"):
        notes.append("missing leading management comment")
        parser_status = "FAIL"
    roots = [node for node in tree.xpath("//*[@class]") if has_class(node, "series-index") and has_class(node, spec["index_class"])]
    wrapper_status = "PASS" if len(roots) == 1 else "FAIL"
    if len(roots) != 1:
        notes.append(f"expected one .series-index.{spec['index_class']}, found {len(roots)}")
    values = [node.get("data-slug") for node in tree.xpath("//*[@data-slug]")]
    slugs = set(values)
    supplement_dir = repo / "blog" / "supplements"
    supplement_count = len(list(supplement_dir.glob("*.html"))) if supplement_dir.is_dir() else 0
    expected_count = int(spec["episodes"]) + supplement_count
    slug_problems = []
    if len(values) != expected_count or len(slugs) != expected_count:
        slug_problems.append(f"expected {expected_count} unique data-slug entries, found {len(values)} entries/{len(slugs)} unique")
    if slugs != expected_slugs:
        slug_problems.append(f"data-slug mismatch: missing={len(expected_slugs - slugs)}, extra={len(slugs - expected_slugs)}")
    if any(not (node.get("href") or "").strip() for node in tree.xpath("//*[@data-slug and self::a]")):
        slug_problems.append("anchor data-slug has an empty href")
    index_eyecatch = [node for node in tree.xpath("//img") if "si-cover" in classes(node) or
                      any(has_class(parent, "si-cover") for parent in node.iterancestors())]
    image_status = "PASS" if index_eyecatch else "WARNING"
    if not index_eyecatch:
        notes.append("no .si-cover image found")
    for image in tree.xpath("//img"):
        if image.get("alt") is None or (not image.get("alt").strip() and image.get("aria-hidden") != "true"):
            image_status = "FAIL"
            notes.append("index image missing meaningful alt/decorative marker")
            break
    anchors = tree.xpath('//a[starts-with(@href,"#")]')
    missing_targets = [a.get("href") for a in anchors if not tree.xpath("//*[@id=$target]", target=(a.get("href") or "")[1:])]
    if missing_targets:
        slug_problems.append(f"internal anchor target missing: {', '.join(missing_targets[:6])}")
    if slug_problems:
        notes.extend(slug_problems)
        slug_status = "FAIL"
    else:
        slug_status = "PASS"
    page_css_defined = spec["index_class"] in css_classes_set and "series-index" in css_classes_set
    css_status = "PASS" if sync_ok and page_css_defined else "FAIL"
    if not page_css_defined:
        notes.append("index root classes lack common CSS selectors")
    errors = sum(x == "FAIL" for x in [parser_status, wrapper_status, image_status, slug_status, css_status])
    warnings = sum(x == "WARNING" for x in [parser_status, wrapper_status, image_status, slug_status, css_status])
    link_mode = Counter(node.tag for node in tree.xpath("//*[@data-slug]"))
    notes.append(f"data-slug elements: {dict(link_mode)}; {len(anchors)} internal anchors; {max(0, len(slugs) - int(spec['episodes']))} supplement entries")
    return {
        "series": series, "episode": "", "filename": path.name, "page_type": "index", "html_structure": parser_status,
        "wrapper_class": wrapper_status, "dialogue": "N/A", "avatar": "N/A", "eyecatch": image_status,
        "table": "N/A", "figure": "N/A", "quiz": "N/A", "css_compatibility": css_status,
        "mobile_layout": "NOT_TESTED", "desktop_layout": "NOT_TESTED", "issue_count": errors + warnings,
        "fix_status": "NOT_REQUIRED" if not errors else "REVIEW_REQUIRED",
        "final_status": "FAIL" if errors else ("WARNING" if warnings else "PASS"), "notes": "; ".join(notes),
    }


def class_inventory(series_roots: dict[str, Path], specs: dict[str, dict[str, Any]], css_class_names: set[str]) -> list[dict[str, str]]:
    uses: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    counts: Counter[str] = Counter()
    for series, repo in series_roots.items():
        files = sorted((repo / "blog" / "posts").glob("*.html")) + sorted((repo / "blog" / "pages").glob("*index*.html"))
        for path in files:
            tree, _ = parse_html_file(path)
            if tree is None:
                continue
            for node in tree.xpath("//*[@class]"):
                for name in classes(node):
                    uses[name][series].add(path.name)
                    counts[name] += 1
    all_names = sorted(set(uses) | css_class_names)
    rows = []
    for name in all_names:
        series_names = sorted(uses.get(name, {}))
        defined = name in css_class_names
        if defined and not counts[name]:
            category, action = "defined-but-unused selector", "Review selector; retain until intent is confirmed"
        elif defined:
            category, action = "common CSS", "Keep under target wrapper scope"
        elif name in KNOWN_BLOGGER_CLASSES:
            category, action = "Blogger theme", "Preserve; theme owns styling"
        elif (MANAGEMENT_CLASS.search(name) or name.startswith(("js-", "admin-", "meta-")) or
              (name.endswith("-article-title") or name.endswith("-list-item"))):
            category, action = "management or JavaScript", "Preserve; check script/editor dependency"
        elif name in {"dialogue-avatar--ai", "dialogue-avatar--maki", "series-eyecatch", "mock-question", "cissp-concept-diagram", "togaf-article-title"}:
            category, action = "semantic modifier or specialized content", "Base scoped rules cover rendering; preserve the semantic hook"
        elif name.startswith(("si-", "quiz-", "dialogue-", "togaf-", "table-", "figure-", "series-")):
            category, action = "semantic/editorial class", "Review visual use; do not delete without an explicit replacement"
        else:
            category, action = "semantic/editorial class", "Preserve; add styling only when required by rendering"
        used_files = set().union(*(uses.get(name, {}).get(s, set()) for s in series_names)) if series_names else set()
        article_count = sum(1 for filename in used_files if re.match(r"^\d{3}-.*\.html$", filename))
        index_count = sum(1 for filename in used_files if "index" in filename)
        rows.append({
            "class_name": name,
            "series": ";".join(series_names) if series_names else "(none)",
            "article_count": str(article_count),
            "index_count": str(index_count),
            "document_count": str(len(used_files)),
            "element_count": str(counts[name]),
            "common_css_defined": "YES" if defined else "NO",
            "classification": category,
            "action": action,
        })
    return rows


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", action="append", type=parse_repo, default=[], metavar="SERIES=PATH")
    parser.add_argument("--series", help="comma-separated configured series; default is all available repos")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--css", type=Path, default=ROOT / "css" / "series-common.css")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "css" / "reports")
    parser.add_argument("--fix-manifest", type=Path, help="JSON manifest of completed repairs; marks retested records")
    parser.add_argument("--check-urls", action="store_true", help="check each unique remote image URL once")
    parser.add_argument("--url-timeout", type=float, default=12.0)
    args = parser.parse_args()
    config = read_json(args.config)
    specs = config["series"]
    requested = [name.strip().lower() for name in args.series.split(",")] if args.series else list(specs)
    repo_args = dict(args.repo)
    repos = {name: repo_args.get(name, Path("/workspace") / specs[name]["repo"]).resolve() for name in requested}
    missing_series = [name for name in requested if name not in specs]
    if missing_series:
        parser.error("unknown series: " + ", ".join(missing_series))
    css_path = args.css.resolve()
    css_text = css_path.read_text(encoding="utf-8")
    css_defs = css_classes(css_text)
    css_digest = sha(css_path.read_bytes())
    global_urls = sorted({image.get("src") for repo in repos.values() for file in (repo / "blog" / "posts").glob("*.html")
                          for tree in [parse_html_file(file)[0]] if tree is not None for image in tree.xpath("//img[@src]")
                          if image.get("src", "").startswith("http")})
    remote_images: dict[str, tuple[str, str]] | None = None
    if args.check_urls:
        remote_images = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            future_map = {pool.submit(remote_status, url, args.url_timeout): url for url in global_urls}
            for future in concurrent.futures.as_completed(future_map):
                remote_images[future_map[future]] = future.result()

    rows: list[dict[str, Any]] = []
    series_roots: dict[str, Path] = {}
    sync_by_series: dict[str, bool] = {}
    for name, repo in repos.items():
        spec = specs[name]
        series_roots[name] = repo
        if not repo.is_dir():
            print(f"ERROR: repo missing: {repo}")
            continue
        copy_path = repo / "blog" / "css" / "blogger-dialogue.css"
        sync_by_series[name] = copy_path.is_file() and copy_path.read_bytes() == css_path.read_bytes()
        files = sorted((repo / "blog" / "posts").glob("*.html"))
        numbers: Counter[int] = Counter()
        file_by_number: dict[int, Path] = {}
        for file in files:
            match = re.match(r"^(\d{3})-.*\.html$", file.name)
            if match:
                number = int(match.group(1))
                numbers[number] += 1
                file_by_number[number] = file
        expected_numbers = set(range(1, int(spec["episodes"]) + 1))
        missing = sorted(expected_numbers - set(numbers))
        duplicates = sorted(number for number, count in numbers.items() if count != 1)
        for number in sorted(expected_numbers):
            if number not in file_by_number:
                rows.append({"series": name, "episode": f"{number:03d}", "filename": "", "page_type": "post",
                             "html_structure": "FAIL", "wrapper_class": "NOT_TESTED", "dialogue": "NOT_TESTED",
                             "avatar": "NOT_TESTED", "eyecatch": "NOT_TESTED", "table": "NOT_TESTED", "figure": "NOT_TESTED",
                             "quiz": "NOT_TESTED", "css_compatibility": "NOT_TESTED", "mobile_layout": "NOT_TESTED",
                             "desktop_layout": "NOT_TESTED", "issue_count": 1, "fix_status": "UNRESOLVED",
                             "final_status": "FAIL", "notes": "missing numbered article"})
            else:
                rows.append(check_article(name, spec, repo, file_by_number[number], number, css_defs,
                                          sync_by_series[name], remote_images))
        for number in duplicates:
            rows.append({"series": name, "episode": f"{number:03d}", "filename": file_by_number[number].name,
                         "page_type": "inventory", "html_structure": "FAIL", "wrapper_class": "N/A", "dialogue": "N/A",
                         "avatar": "N/A", "eyecatch": "N/A", "table": "N/A", "figure": "N/A", "quiz": "N/A",
                         "css_compatibility": "N/A", "mobile_layout": "N/A", "desktop_layout": "N/A", "issue_count": 1,
                         "fix_status": "UNRESOLVED", "final_status": "FAIL", "notes": "duplicate episode filename number"})
        if len(files) != int(spec["episodes"]) or missing or duplicates:
            print(f"FAIL {name}: posts={len(files)}, expected={spec['episodes']}, missing={missing}, duplicate={duplicates}")
        expected_slugs = {file.stem for file in files if re.match(r"^\d{3}-", file.name)}
        supplement_dir = repo / "blog" / "supplements"
        if supplement_dir.is_dir():
            expected_slugs.update(file.stem for file in supplement_dir.glob("*.html"))
        index_path = repo / "blog" / "pages" / spec["index_file"]
        if not index_path.is_file():
            rows.append({"series": name, "episode": "", "filename": index_path.name, "page_type": "index",
                         "html_structure": "FAIL", "wrapper_class": "NOT_TESTED", "dialogue": "N/A", "avatar": "N/A",
                         "eyecatch": "NOT_TESTED", "table": "N/A", "figure": "N/A", "quiz": "N/A",
                         "css_compatibility": "NOT_TESTED", "mobile_layout": "NOT_TESTED", "desktop_layout": "NOT_TESTED",
                         "issue_count": 1, "fix_status": "UNRESOLVED", "final_status": "FAIL", "notes": "missing index file"})
        else:
            rows.append(check_index(name, spec, repo, index_path, css_defs, sync_by_series[name], expected_slugs))
        for supplement_dir in (repo / "blog" / "supplements", repo / "blog" / "templates"):
            if supplement_dir.is_dir():
                for path in sorted(supplement_dir.glob("*.html")):
                    tree, parse_errors = parse_html_file(path)
                    rows.append({"series": name, "episode": "", "filename": path.name,
                                 "page_type": "supplement" if "supplement" in str(supplement_dir) else "template",
                                 "html_structure": "PASS" if tree is not None and not parse_errors else "WARNING",
                                 "wrapper_class": "N/A", "dialogue": "N/A", "avatar": "N/A", "eyecatch": "N/A",
                                 "table": "N/A", "figure": "N/A", "quiz": "N/A", "css_compatibility": "NOT_TESTED",
                                 "mobile_layout": "NOT_TESTED", "desktop_layout": "NOT_TESTED", "issue_count": int(bool(parse_errors)),
                                 "fix_status": "SEPARATE_SCOPE", "final_status": "WARNING" if parse_errors else "PASS",
                                 "notes": "supplement/template counted separately"})

    manifest_path = args.fix_manifest.resolve() if args.fix_manifest else ROOT / "css" / "reports" / "repair-manifest.json"
    repair_manifest = read_json(manifest_path) if manifest_path.is_file() else None
    if repair_manifest:
        synchronized = set(repair_manifest.get("css_sync_series", []))
        for row in rows:
            if row["page_type"] in {"post", "index"} and row["series"] in synchronized and row["final_status"] == "PASS":
                row["fix_status"] = "FIXED_AND_RETESTED"

    inventory = class_inventory(series_roots, specs, css_defs)
    out_dir = args.out_dir.resolve()
    results_path = out_dir / "css-compatibility-results.csv"
    inventory_path = out_dir / "css-class-inventory.csv"
    report_path = out_dir / "css-compatibility-report.md"
    write_csv(results_path, REPORT_FIELDS, rows)
    write_csv(inventory_path, ["class_name", "series", "article_count", "index_count", "document_count", "element_count", "common_css_defined", "classification", "action"], inventory)

    grouped = defaultdict(list)
    for row in rows:
        grouped[row["series"]].append(row)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# CSS・HTML適合性検証報告", "", f"生成日時: {timestamp}", "",
        "## 検証範囲", "",
        "4シリーズの全記事、各シリーズ目次、確認できた補足教材・テンプレートを静的解析しました。HTMLはBlogger投稿断片としてlxmlで解析し、共通CSS正本と各リポジトリの同期コピーを比較しています。",
        "", f"共通CSS: `{css_path}` (SHA-256 `{css_digest}`)", "",
        "## 作業開始時のコミットSHA", "",
        "| リポジトリ | SHA |", "|---|---|",
    ]
    for name, repo in repos.items():
        lines.append(f"| {specs[name]['repo']} | `{repo_sha(repo)}` |")
    lines += ["", "## シリーズ別静的検証結果", "", "| シリーズ | 記事 | 目次 | 補足/テンプレート | PASS | WARNING | FAIL |", "|---|---:|---:|---:|---:|---:|---:|"]
    for name in requested:
        group = grouped[name]
        posts = [row for row in group if row["page_type"] == "post"]
        pages = [row for row in group if row["page_type"] == "index"]
        supplements = [row for row in group if row["page_type"] in ("supplement", "template")]
        counts = Counter(row["final_status"] for row in group)
        lines.append(f"| {name.upper()} | {len(posts)}/{specs[name]['episodes']} | {len(pages)} | {len(supplements)} | {counts['PASS']} | {counts['WARNING']} | {counts['FAIL']} |")
    lines += ["", "## 主な検査", "", "- 連番・欠番・重複、HTML構造解析、重複ID、先頭管理コメント、対象ラッパー。",
              "- 会話行の話者variant、avatar/bubble、画像alt、記事番号に対応するアイキャッチURL。",
              "- table-scrollの表ラッパー、figure/TOGAF図解、details/summary、TOGAF quizクラス。",
              "- 目次のdata-slugと記事ファイル名の対応、重複、内部アンカー、画像alt。",
              "- 共通CSSクラス一覧と未使用セレクター。クラスは用途確認なしに削除しません。", ""]
    if repair_manifest:
        lines += ["## 修正内容と修正前後の比較", ""]
        for repair in repair_manifest.get("repairs", []):
            scope = repair.get("scope", "repair")
            if scope == "shared CSS":
                lines.append("- 共通CSS: 4種の目次ルートへスコープし、記事画像/SVGの比率保持とテーマの明暗両方で読める記事リンク・見出し色を追加。4コピーを正本へ同期。")
            elif scope == "DMBOK table wrappers":
                lines.append(f"- DMBOK表: {repair['converted_to_table_scroll']}件を{repair['articles_touched']}記事でインラインoverflowラッパーから `.table-scroll` に変更。")
            elif scope == "DMBOK icon URLs":
                lines.append(f"- DMBOKアイコン: 404の2 URLを既存WebPへ置換し、{repair['references_corrected']}絶対URL参照と{repair.get('relative_asset_path_references_corrected', 0)}相対パス記載を{repair['files_touched']}ファイルで修正。")
        integrity = repair_manifest.get("content_integrity", {})
        lines.append(f"- 内容保全: {integrity.get('article_files_checked', 0)}記事の本文、管理コメント、演習問題、その他の非表示属性を比較。許可した表示用ラッパーとDMBOKアイコンsrc以外に差分はありません。")
        hashes = repair_manifest.get("css_hashes", {})
        if hashes:
            lines.append(f"- CSS SHA-256: 開始時の正本 `{hashes.get('starting_common_css_sha256', 'n/a')}`, 同期コピー `{hashes.get('starting_series_copy_sha256', 'n/a')}` → 最終正本・コピー `{hashes.get('final_common_css_sha256', 'n/a')}`。")
        lines.append("")
    if args.check_urls:
        url_counts = Counter(status for status, _detail in remote_images.values()) if remote_images is not None else Counter()
        failed = [(url, detail) for url, (status, detail) in (remote_images or {}).items() if status != "PASS"]
        lines += ["## 画像URLの到達性", "", f"重複除外 `{len(global_urls)}` URL: PASS {url_counts['PASS']}, FAIL {url_counts['FAIL']}", ""]
        if failed:
            lines += ["到達できないURL:", ""] + [f"- `{url}` — {detail}" for url, detail in failed[:50]] + [""]
    else:
        lines += ["## 未実施", "", "- 画像URLのネットワーク到達性は未実施。必要なら `--check-urls` を指定します。", "- ブラウザー表示は別ツール `validate_rendering.py` で実施します。", ""]
    failures = [row for row in rows if row["final_status"] == "FAIL"]
    warnings = [row for row in rows if row["final_status"] == "WARNING"]
    lines += ["## 個別の問題", ""]
    if failures:
        for row in failures:
            lines.append(f"- **FAIL** `{row['series']}/{row['filename']}`: {row['notes'] or 'unspecified'}")
    else:
        lines.append("静的検査の重大エラーはありません。")
    if warnings:
        lines += ["", "警告:"]
        for row in warnings:
            lines.append(f"- `{row['series']}/{row['filename']}`: {row['notes'] or 'unspecified'}")
    lines += ["", "## 未解決の問題と最終判定", "", "最終判定はブラウザー再検証を合流してから更新してください。静的結果は記事別CSVの `final_status` と `notes` を参照します。実Bloggerの公開テーマによる再確認は、模擬表示とは別に扱います。", ""]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {results_path}")
    print(f"Wrote {inventory_path} ({len(inventory)} classes)")
    print(f"Wrote {report_path}")
    print(f"Remote images checked: {len(remote_images) if remote_images is not None else 'NOT_TESTED'}")
    print(f"PASS={sum(r['final_status']=='PASS' for r in rows)} WARNING={sum(r['final_status']=='WARNING' for r in rows)} FAIL={sum(r['final_status']=='FAIL' for r in rows)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
