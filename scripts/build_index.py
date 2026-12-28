"""Publish an offline, first-parent index of local thesis deliveries. Never edit a delivery."""
import argparse
from hashlib import sha256
from html import escape
import json
import os
import re
import stat
from urllib.parse import quote
from uuid import uuid4

from private_export import Refusal, decode, explicit, ordinary, read, relative, require, write
from project import git, MARKER, repository


SIGNATURE = b"<!-- thesis-build-index/1 "
MISSING = "无本格式交付"
LABELS = {"turn": "收轮", "baseline": "基线", "version": "轮内版"}
AUXILIARY = {"outline.md": "提纲", "figure-notes.json": "图件说明",
             "index.html": "统计", "chapters.json": "字数数据",
             "review.html": "诊断", "review.json": "诊断数据"}
BAD = (Refusal, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError)


def number(n):
    return n if type(n) is int and n >= 0 else None


def present(path):
    try:
        info = ordinary(path)
        return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size > 0
    except (OSError, Refusal):
        return False


def metadata(path):
    require(present(path) and ordinary(path).st_size < 16 * 1024 * 1024)
    return read(path, private=True)


def receipt(folder, oid):
    """Use only numeric fields and allowlisted output names. Do not open the manuscript."""
    modern = folder / "checkpoint.json"
    record = decode(metadata(modern))
    require(record["schema"] == "thesis-checkpoint/1" and record["commit"] == oid)
    require(record["mode"] in ("word", "markdown") and isinstance(record["outputs"], dict))
    names = record["outputs"]
    links = {"checkpoint.json": "回执"}
    han = number(record.get("counts", {}).get("chapter", {}).get("prose_han"))
    warnings = number(record.get("warnings"))
    review = record.get("review") or {}
    review_counts = [number(review.get(k)) for k in ("errors", "warnings", "suggestions")]
    mode = "Word" if record["mode"] == "word" else "合稿"
    for name in names:
        path = relative(name)
        require(name == path.name)
        label = AUXILIARY.get(name) or {".docx": "Word", ".md": "合稿"}.get(path.suffix.lower())
        require(label)
        if present(folder / path):
            links[name] = label
    diagnostic = all(k in links for k in ("review.html", "review.json"))
    stats = all(k in links for k in ("index.html", "chapters.json"))
    valid = mode in links.values()
    return dict(directory=folder.name, links=links, han=han, warnings=warnings,
                state=mode if valid else "缺少成品",
                review=review_counts if diagnostic else [None]*3, diagnostic=diagnostic, stats=stats)


def collect(root):
    commits = git(root, "rev-list", "--first-parent", "HEAD", "--").splitlines()
    require(commits)
    tags = git(root, "for-each-ref", "--format=%(refname) %(objectname) %(*objectname)",
               "refs/tags/thesis-*")
    labels = {}
    for row in tags.splitlines():
        ref, direct, peeled = row.split(" ", 2)
        tag = ref.removeprefix("refs/tags/")
        match = MARKER.fullmatch(tag)
        if match:
            kind = match[1] or match[3]
            labels.setdefault(peeled or direct, []).append((LABELS[kind], tag))
    build = root / "build"
    if ordinary(build, missing=True) is not None:
        require(build.is_dir())
    entries = []
    for oid in commits:
        versions = []
        folder = build / oid[:12]
        try:
            if build.exists() and ordinary(folder, missing=True) is not None:
                require(folder.is_dir())
                if ordinary(folder / "checkpoint.json", missing=True) is not None:
                    versions.append(receipt(folder, oid))
        except BAD:
            versions.append(dict(state="版本记录异常", directory=folder.name))
        entries.append(dict(commit=oid, labels=labels.get(oid, []),
                            versions=versions or [dict(state=MISSING)]))
    return entries


def text(value):
    return "" if value is None else escape(str(value), quote=True)


def page(entries):
    rows = []
    built = 0
    for ix, entry in enumerate(entries):
        oid = entry["commit"]
        markers = "".join(f"<small>{text(kind)} · {text(tag)}</small>" for kind, tag in entry["labels"])
        for v in entry["versions"]:
            links = []
            if v.get("links"):
                built += 1
                for name, label in sorted(v["links"].items(), key=lambda pair: pair[1]):
                    href = quote(v["directory"] + "/" + name, safe="/")
                    links.append(f'<a href="{text(href)}">{text(label)}</a>')
                if not v["diagnostic"]:
                    links.append("<small>缺少诊断页或诊断数据</small>")
                if not v["stats"]:
                    links.append("<small>缺少统计页或字数数据</small>")
            review = v.get("review", [])
            counts = " / ".join(map(str, review)) if review and None not in review else ""
            identity = f'<code title="{text(oid)}">{text(oid[:12])}</code>'
            if not ix:
                identity = "<strong>HEAD</strong> " + identity
            rows.append(f'<tr><th scope="row">{identity}{markers}</th><td>{text(v["state"])}</td>'
                        f'<td>{text(v.get("han"))}</td><td>{text(v.get("warnings"))}</td>'
                        f'<td>{text(counts)}</td><td>{" ".join(links)}</td></tr>')
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>论文版本索引</title><style>
body{margin:3em auto;max-width:76rem;padding:0 1em;color:#172b37;font:16px/1.6 system-ui,sans-serif}
h1{font-size:1.75rem;margin-bottom:0}p,small{color:#4b6470}div{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:.92rem}
th,td{text-align:left;vertical-align:top;padding:1em .65em;border-bottom:1px solid #cddadc}
thead{background:#e6f1ef;white-space:nowrap}td:nth-child(n+3):nth-child(-n+5){white-space:nowrap}
code{font-size:.94rem}small{display:block;font-weight:400}a{display:inline-block;color:#075d72;margin-right:.6em}
a:focus,a:hover{color:#9e3215}strong{color:#087255}tr:hover{background:#f6f9f9}
</style></head><body><h1>论文版本索引</h1>"""
    html += f"<p>按当前分支的第一父链从新到旧排列，共 {len(entries)} 个提交，找到 {built} 份本地交付记录。</p>"
    html += """<div><table><thead><tr><th>提交及标签</th><th>交付</th><th>正文汉字</th><th>预检警告</th>
<th>诊断错误 / 警告 / 建议</th><th>打开文件</th></tr></thead><tbody>"""
    html += "\n".join(rows)
    html += """</tbody></table></div><p>空白表示未记录。数字来自同版回执，预检警告与行文诊断可能重复。
索引只确认文件存在，未核对成品指纹、分页或域刷新。</p></body></html>\n"""
    data = html.encode("utf8")
    return SIGNATURE + sha256(data).hexdigest().encode("ascii") + b" -->\n" + data


def previous(path):
    if ordinary(path, missing=True) is None:
        return None
    data = metadata(path)
    marker, _, body = data.partition(b"\n")
    require(marker == SIGNATURE + sha256(body).hexdigest().encode("ascii") + b" -->")
    return data


def publish(value):
    root = explicit(str(value))
    ordinary(root)
    root = root.resolve(strict=True)
    repository(root, empty=False)
    entries = collect(root)
    build = root / "build"
    build.mkdir(exist_ok=True)
    ordinary(build)
    path = build / "index.html"
    old = previous(path)
    data = page(entries)
    if old != data:
        tmp = build / (".index-" + uuid4().hex + ".tmp")
        write(tmp, data)
        try:
            require(previous(path) == old)
            if old is None:
                # Exclusive publication even if an independent index appears concurrently.
                os.link(tmp, path)
            else:
                os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    return dict(ok=True, index="build/index.html", changed=old != data, commits=len(entries),
                deliveries=sum(bool(v.get("links")) for e in entries for v in e["versions"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = publish(args.root)
    except BAD:
        result = dict(ok=False, error="检查仓库、构建路径和既有索引。不会替换手工创建或修改的索引。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif result["ok"]:
        print("build/index.html  共 {commits} 个提交，{deliveries} 份交付记录。".format(**result))
    else:
        print(result["error"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
