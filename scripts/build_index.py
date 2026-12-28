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

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require, write
from project import git, notes_notice, notes_state, repository, version_tags


SIGNATURE = b"<!-- thesis-build-index/1 "
MISSING = "无本格式交付"
AUXILIARY = {"outline.md": "提纲", "figure-notes.json": "图件说明",
             "notes.md": "分章笔记", "notes.json": "笔记数据",
             "chapters.html": "字数树", "index.html": "字数树", "chapters.json": "字数数据",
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


def reading_record(folder, oid, outputs):
    """Inspect only the local receipt. Omit arbitrary text, warnings and author data."""
    from reading_copy import LABELS as parts

    name = folder.name
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", name) and relative(name).name == name)
    require(stat.S_ISDIR(ordinary(folder).st_mode))
    raw = decode(metadata(folder / "reading.json"))
    require(raw.pop("receipt_sha256") == sha256(encode(raw)).hexdigest())
    require(raw["schema"] == "thesis-reading/1" and raw["commit"] == oid and raw["name"] == name)
    source = relative(raw["source"])
    require(source.name == raw["source"] and source.suffix.lower() == ".docx"
            and outputs[source.name] == raw["source_sha256"]
            and re.fullmatch(r"[0-9a-f]{64}", raw["source_sha256"]))
    filename = f"{source.stem}-{name}.docx"
    require(raw["file"] == filename and re.fullmatch(r"[0-9a-f]{64}", raw["sha256"]))
    excluded = raw["exclude"]
    require(isinstance(excluded, list) and excluded and len(set(excluded)) == len(excluded)
            and all(k in parts for k in excluded))
    audit = raw["audit"]
    warnings = number(audit["warning_count"])
    require(audit["ok"] is True and audit["excluded"] == excluded and warnings is not None
            and isinstance(audit["warnings"], list) and len(audit["warnings"]) == warnings
            and isinstance(audit["automatic"], list) and all(k in parts for k in audit["automatic"]))
    links = {"reading.json": "节选回执"}
    available = present(folder / filename)
    if available:
        links[filename] = "阅读稿 Word"
    return dict(name=name, title="节选阅读稿 · " + name, exclude=excluded,
                omitted=[parts[k] for k in excluded], automatic=[parts[k] for k in audit["automatic"]],
                warnings=warnings, state="已生成" if available else "成品缺失或路径异常",
                directory="reading/" + name, links=links)


def readings(folder, oid, outputs):
    """An unsafe or malformed optional copy must not hide a valid original delivery."""
    base = folder / "reading"
    try:
        info = ordinary(base, missing=True)
        if info is None:
            return []
        require(stat.S_ISDIR(info.st_mode))
        items = sorted(base.iterdir(), key=lambda p: p.name.casefold())
    except BAD:
        return [dict(state="节选目录异常")]
    rows = []
    for item in items:
        try:
            rows.append(reading_record(item, oid, outputs))
        except BAD + (ImportError, RecursionError):
            rows.append(dict(state="节选回执异常，请核对来源、版本和路径。"))
    return rows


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
    stats = "chapters.json" in links and bool({"chapters.html", "index.html"} & links.keys())
    valid = mode in links.values()
    copies = readings(folder, oid, names) if record["mode"] == "word" else []
    return dict(directory=folder.name, links=links, han=han, warnings=warnings, readings=copies,
                state=mode if valid else "缺少成品",
                review=review_counts if diagnostic else [None]*3, diagnostic=diagnostic, stats=stats)


def collect(root):
    if not git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1)).strip():
        git(root, "symbolic-ref", "--quiet", "HEAD")
        return []
    commits = git(root, "rev-list", "--first-parent", "HEAD", "--").splitlines()
    require(commits)
    labels = version_tags(root)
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


def page(entries, notes):
    rows = []
    built = 0
    for ix, entry in enumerate(entries):
        oid = entry["commit"]
        markers = "".join(f"<small>版本 {text(tag)}</small>" for tag in entry["labels"])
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
            for item in v.get("readings", []):
                if not item.get("links"):
                    rows.append(f'<tr class="reading"><td colspan="6">{text(item["state"])}</td></tr>')
                    continue
                href = quote(v["directory"] + "/" + item["directory"] + "/", safe="/")
                files = " ".join(f'<a href="{href}{quote(name, safe="")}">{text(label)}</a>'
                                 for name, label in item["links"].items())
                hint = f'生成时检查通过，{item["warnings"]} 条提示。'
                if item["automatic"]:
                    hint += f'另自动移除{"、".join(item["automatic"])}。'
                rows.append(f'<tr class="reading"><th scope="row" colspan="2">{text(item["title"])}'
                            f'<small>{text(item["state"])}</small></th>'
                            f'<td colspan="3">省略{text("、".join(item["omitted"]))}。{text(hint)}</td>'
                            f'<td>{files}</td></tr>')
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
.overview{border-left:5px solid #087255;background:#e5f3ed;padding:.8rem 1rem;margin:1em 0}
.overview.alert{background:#fff1de;border-color:#a44612;color:#773111}
.overview a{font-weight:650;text-underline-offset:.2em}
.reading{background:#f4f7fa;font-size:.95em}.reading th{border-left:3px solid #557c94;padding-left:1.4em}
.reading td:nth-child(2){white-space:normal}
</style></head><body><h1>论文版本索引</h1>"""
    alert = " alert" if notes["state"] != "current" or notes["feedback"] else ""
    html += f'<section class="overview{alert}">'
    if notes["state"] == "missing":
        html += ('<strong>尚无本机概览。</strong>在安装的技能根目录运行 '
                 '<code>python -B -X utf8 scripts/build_index.py --root "&lt;仓库路径&gt;" --refresh-overview</code>。<br>')
    elif notes["state"] != "invalid":
        html += '<a href="../source/overview.md">打开可编辑概览</a>'
    html += '<a href="index.json">版本数据</a>'
    if notes["feedback"]:
        html += '<a href="../source/feedback.md">查看反馈</a>'
    html += f'<br>索引生成时　{text(notes_notice(notes))}</section>'
    if not entries:
        html += "<p>尚无提交，暂无可查阅的版本。可先在上方概览中批注，首次提交后再构建。</p>"
    html += f"<p>按当前分支的第一父链从新到旧排列，共 {len(entries)} 个提交，找到 {built} 份本地交付记录。</p>"
    html += """<div><table><thead><tr><th>提交及版本号</th><th>交付</th><th>正文汉字</th><th>预检警告</th>
<th>诊断错误 / 警告 / 建议</th><th>打开文件</th></tr></thead><tbody>"""
    html += "\n".join(rows)
    html += """</tbody></table></div><p>空白表示未记录。数字来自同版回执，预检警告与行文诊断可能重复。
索引只确认文件存在，未核对成品指纹、分页或域刷新。</p></body></html>\n"""
    data = html.encode("utf8")
    return SIGNATURE + sha256(data).hexdigest().encode("ascii") + b" -->\n" + data


def machine(payload):
    """Keep the public data directly readable. Detect edits to the entire serialized file."""
    data = encode(payload)
    return encode(dict(payload, sha256=sha256(data).hexdigest()))


def previous(path):
    if ordinary(path, missing=True) is None:
        return None
    data = metadata(path)
    if path.suffix == ".json":
        payload = decode(data)
        require(isinstance(payload, dict) and payload.get("schema") == "thesis-build-index/1")
        payload.pop("sha256", None)
        require(machine(payload) == data)
    else:
        marker, _, body = data.partition(b"\n")
        require(marker == SIGNATURE + sha256(body).hexdigest().encode("ascii") + b" -->")
    return data


def publish_pair(files):
    """Validate both files before publication. Never replace a manually changed index."""
    old = {path: previous(path) for path in files}
    pending = {}
    written = []
    try:
        for path, data in files.items():
            if old[path] == data:
                continue
            tmp = path.with_name(".index-" + uuid4().hex + ".tmp")
            write(tmp, data)
            pending[path] = tmp
        for path, tmp in pending.items():
            require(previous(path) == old[path])
            if old[path] is None:
                os.link(tmp, path)
            else:
                os.replace(tmp, path)
            written.append(path)
    except Exception:
        for path in reversed(written):
            if read(path, private=True) != files[path]:
                continue
            if old[path] is None:
                path.unlink()
            else:
                write(pending[path], old[path])
                os.replace(pending[path], path)
        raise
    finally:
        for tmp in pending.values():
            tmp.unlink(missing_ok=True)
    return bool(written)


def publish(value):
    root = explicit(str(value))
    ordinary(root)
    root = root.resolve(strict=True)
    repository(root, empty=False)
    entries = collect(root)
    build = root / "build"
    build.mkdir(exist_ok=True)
    ordinary(build)
    notes = notes_state(root)
    payload = dict(schema="thesis-build-index/1", working_notes=notes, entries=entries)
    changed = publish_pair({build / "index.json": machine(payload),
                            build / "index.html": page(entries, notes)})
    return dict(ok=True, index="build/index.html", data="build/index.json", working_notes=notes,
                changed=changed, commits=len(entries),
                deliveries=sum(bool(v.get("links")) for e in entries for v in e["versions"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--refresh-overview", action="store_true",
                        help="同时读取当前分章，刷新未批注的本机概览")
    args = parser.parse_args(argv)
    try:
        if args.refresh_overview:
            from working_notes import refresh
            root = explicit(args.root)
            ordinary(root)
            repository(root, empty=False)
            refresh(root)
        result = publish(args.root)
    except BAD:
        result = dict(ok=False, error="检查仓库、构建路径和既有索引。不会替换手工创建或修改的索引。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif result["ok"]:
        print(notes_notice(result["working_notes"]))
        print("build/index.html  build/index.json  共 {commits} 个提交，{deliveries} 份交付记录。".format(**result))
    else:
        print(result["error"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
