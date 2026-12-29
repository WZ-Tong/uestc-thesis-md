"""Publish an offline, first-parent index of local thesis deliveries. Never edit a delivery."""
import argparse
from hashlib import sha256
import json
import os
import re
import stat
from uuid import uuid4

from build_scope import HIDDEN
from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require, write
from project import RESOURCES, git, repository, version_tags


SCHEMA = "thesis-build-index/2"
SCRIPT = b"window.THESIS_DATA = "
DETAILS = ("chapters.json", "review.json", "notes.json", "figure-notes.json")
VIEWER = "build/index.html"
INDEX = "build/index.json"
DATA = "build/data.js"
MISSING = "本机未构建"
AUXILIARY = {"outline.md": "提纲", "figure-notes.json": "图件说明",
             "notes.md": "分章笔记", "notes.json": "笔记数据",
             "chapters.html": "字数树", "index.html": "字数树", "chapters.json": "字数数据",
             "review.html": "诊断", "review.json": "诊断数据"}
BAD = (Refusal, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError)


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


def receipt(folder, oid, *, complete=False):
    """Use only numeric fields and allowlisted output names. Do not open the manuscript."""
    modern = folder / "checkpoint.json"
    record = decode(metadata(modern))
    require(record["schema"] == "thesis-checkpoint/1" and record["commit"] == oid)
    require(record["mode"] in ("word", "markdown") and isinstance(record["outputs"], dict))
    hidden = record.get("hidden_sections", [])
    require(hidden in ([], list(HIDDEN)) and (not complete or not hidden))
    require(record.get("complete", not hidden) is (not hidden))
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
    diagnostic = "review.json" in links
    stats = "chapters.json" in links
    valid = mode in links.values()
    copies = readings(folder, oid, names) if record["mode"] == "word" and not hidden else []
    directory = ("complete/" if complete else "") + folder.name
    return dict(directory=directory, hidden_sections=hidden, links=links, han=han, warnings=warnings, readings=copies,
                editorial_scope="selected" if record.get("editorial_scope") == "selected" else "legacy",
                state=mode if valid else "缺少成品",
                review=review_counts if diagnostic else [None]*3, diagnostic=diagnostic, stats=stats)


def delivery(build, oid, *, complete=False):
    folder = (build / "complete" if complete else build) / oid[:12]
    try:
        if ordinary(folder / "checkpoint.json", missing=True) is not None:
            return receipt(folder, oid, complete=complete)
    except FileNotFoundError:
        return None
    except BAD:
        directory = ("complete/" if complete else "") + oid[:12]
        return dict(state="版本记录异常", directory=directory)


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
        primary = delivery(build, oid)
        full = delivery(build, oid, complete=True)
        # Show one delivery per commit, retaining access to copies derived from the full Word.
        if primary and full and "links" in primary and full["state"] == "Word":
            docs = [name for name, label in full["links"].items() if label == "Word"]
            if len(docs) == 1:
                primary["complete_word"] = docs[0]
        if primary and full and full.get("readings") and "links" in primary:
            primary["readings"].extend(dict(item, source_directory=full["directory"]) for item in full["readings"])
        entries.append(dict(commit=oid, labels=labels.get(oid, []),
                            versions=[primary or full or dict(state=MISSING)]))
    return entries


def available(version):
    return version["state"] in ("Word", "合稿")


def viewer_template():
    raw = metadata(RESOURCES / "index.html")
    require(b"<!-- thesis-viewer/1 -->" in raw and b"data.js" in raw)
    return raw


def template_status(root):
    """Compare actual bytes. Never open a viewer in a browser or execute project code."""
    try:
        template = viewer_template()
        folder = root / "build"
        path = root / VIEWER
        if ordinary(folder, missing=True) is None or ordinary(path, missing=True) is None:
            return dict(state="missing", message="缺少 build/index.html。请用 build_index.py --install-viewer 安装。")
        if read(path, private=True) != template:
            return dict(state="different", message="build/index.html 与技能模板不一致。请先核对修改，确认后用 build_index.py --replace-viewer 备份并更新。")
        return dict(state="current", message="build/index.html 与技能模板一致。")
    except BAD:
        return dict(state="invalid", message="无法安全核对 build/index.html，请检查路径和技能模板。")


def viewer_status(root):
    result = template_status(root)
    try:
        have_build = ordinary(root / 'build', missing=True) is not None
        machine_data = previous(root / INDEX) if have_build else None
        local = previous(root / DATA) if have_build else None
        if machine_data is None or local is None:
            missing = [name for name, raw in ((INDEX, machine_data), (DATA, local)) if raw is None]
            result["data_state"] = "missing"
            result["message"] += "缺少 " + "、".join(missing) + "。请运行 build_index.py --root <仓库路径> 重建本机数据。"
        else:
            bundled = decode(local[len(SCRIPT):-2])
            bundled.pop("sha256")
            for entry in bundled["entries"]:
                for version in entry["versions"]:
                    version.pop("data", None)
                    version.pop("unavailable", None)
            require(machine(bundled) == machine_data)
            result["data_state"] = "current"
    except BAD:
        result["data_state"] = "invalid"
        result["message"] += ("build/index.json 或 build/data.js 已改动、不匹配或无法核实。请先保留并移出异常文件，"
                              "再运行 build_index.py --root <仓库路径> 重建本机数据。")
    return result


def local_details(root, entries):
    """Bundle only receipt-bound JSON, never raw chapters, free files or Word packages."""
    for entry in entries:
        for v in entry["versions"]:
            if not v.get("links"):
                continue
            folder = root / "build" / v["directory"]
            v["data"] = {}
            unavailable = []
            record = decode(metadata(folder / "checkpoint.json"))
            require(record["commit"] == entry["commit"])
            for name in DETAILS:
                if name not in record["outputs"]:
                    continue
                try:
                    raw = metadata(folder / name)
                    require(sha256(raw).hexdigest() == record["outputs"][name])
                    obj = decode(raw)
                    require(isinstance(obj, (dict, list)))
                    json.dumps(obj, allow_nan=False)
                    v["data"][name] = obj
                except BAD:
                    unavailable.append(name)
            if unavailable:
                v["unavailable"] = unavailable


def script(payload):
    """Emit a single JSON literal. Escape markup and script line separators."""
    data = dict(payload, sha256=sha256(encode(payload)).hexdigest())
    js = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    for char in "<>&\u2028\u2029":
        js = js.replace(char, "\\u%04x" % ord(char))
    return SCRIPT + js.encode("utf8") + b";\n"


def machine(payload):
    """Keep the public data directly readable. Detect edits to the entire serialized file."""
    data = encode(payload)
    return encode(dict(payload, sha256=sha256(data).hexdigest()))


def existing(path):
    if ordinary(path, missing=True) is None:
        return None
    return read(path, private=True)


def previous(path):
    data = existing(path)
    if data is None:
        return None
    if path.suffix == ".json":
        payload = decode(data)
        require(isinstance(payload, dict) and payload.get("schema") in ("thesis-build-index/1", SCHEMA))
        payload.pop("sha256", None)
        require(machine(payload) == data)
    else:
        require(data.startswith(SCRIPT) and data.endswith(b";\n"))
        payload = decode(data[len(SCRIPT):-2])
        require(payload.pop("sha256", None) and payload["schema"] == SCHEMA and script(payload) == data)
    return data


def publish_pair(files, *, check=previous, expected=None, verify=None):
    """Validate both files before publication. Never replace a manually changed index."""
    old = {path: check(path) for path in files}
    require(expected is None or expected == old, "目标文件已变化，未覆盖。")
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
            require(check(path) == old[path])
            if old[path] is None:
                os.link(tmp, path)
                tmp.unlink()
            else:
                os.replace(tmp, path)
            written.append(path)
        if verify:
            verify()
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


def ignored(root, *names):
    return set(git(root, "-c", "core.excludesFile=" + os.devnull, "check-ignore",
                   "--no-index", "--", *names, allowed=(0, 1)).splitlines())


def check_local_data(root):
    require(not git(root, "ls-files", "-z", "--", INDEX, DATA),
            "本机索引已受 Git 跟踪。请先核对 index.json 和 data.js，未发布本机数据。")
    require(ignored(root, INDEX, DATA) == {INDEX, DATA},
            "请先用 --install-viewer 或检查 .gitignore，确保本机索引与 data.js 已忽略。")


def ignore_rules(raw):
    raw = raw or b""
    require(b"\0" not in raw)
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    lines = raw.splitlines(keepends=True)
    rules = b"/build/*" + newline + b"!/build/index.html" + newline
    if rules in raw:
        return raw
    for line in raw.splitlines():
        rule = line.strip().lower()
        if rule.startswith((b"/build/", b"build/", b"!/build/", b"!build/")):
            require(rule in (b"/build/", b"build/"), "请核对已有自定义 build 忽略规则，未修改。")
    hits = [i for i, line in enumerate(lines) if line.rstrip(b"\r\n") in (b"/build/", b"build/")]
    require(len(hits) <= 1, "请先核对 .gitignore 中重复的 build 规则。")
    if hits:
        lines[hits[0]] = rules
        return b"".join(lines)
    return raw + (newline if raw and not raw.endswith(b"\n") else b"") + rules


def install_viewer(root, *, replace=False):
    """Explicit migration only. Back up changed viewers locally, never stage files."""
    require(stat.S_ISREG(ordinary(root / "manifest.json").st_mode), "请在论文工程根目录安装首页。")
    page, ignore = root / VIEWER, root / ".gitignore"
    template = viewer_template()
    prior, raw = existing(page), existing(ignore)
    changed = prior is not None and prior != template
    require(not changed or replace, "已有不同的 build/index.html，未覆盖。请先核对，再用 --replace-viewer 备份并更新。")
    backup = "build/index-" + uuid4().hex + ".html.bak" if changed else None
    files = {ignore: ignore_rules(raw)}
    old = {ignore: raw}
    if backup:
        files[root / backup] = prior
        old[root / backup] = None
    files[page], old[page] = template, prior

    def verify():
        check_local_data(root)
        names = [VIEWER, "build/000000000000/checkpoint.json"]
        if backup:
            names.append(backup)
        require(ignored(root, *names) == set(names[1:]),
                "请核对 Git 忽略规则，仅允许跟踪 build/index.html。")

    updated = publish_pair(files, check=existing, expected=old, verify=verify)
    return dict(updated=updated, backup=backup)


def publish(value, *, install=False, replace=False):
    root = explicit(str(value))
    ordinary(root)
    root = root.resolve(strict=True)
    repository(root, empty=False)
    entries = collect(root)
    build = root / "build"
    build.mkdir(exist_ok=True)
    ordinary(build)
    payload = dict(schema=SCHEMA, entries=entries)
    index = machine(payload)
    local_details(root, entries)
    files = {root / INDEX: index, root / DATA: script(payload)}
    installation = None
    if install or replace:
        for path in files:
            previous(path)
        installation = install_viewer(root, replace=replace)
    check_local_data(root)
    changed = publish_pair(files)
    return dict(ok=True, index=VIEWER, data=INDEX, script=DATA, viewer=viewer_status(root),
                installation=installation, changed=changed or bool(installation and installation["updated"]),
                commits=len(entries), deliveries=sum(available(v) for e in entries for v in e["versions"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--json", action="store_true")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--install-viewer", action="store_true", help="为已有工程补装静态首页并更新忽略规则")
    options.add_argument("--replace-viewer", action="store_true", help="备份现有不同的静态首页并安装技能模板")
    args = parser.parse_args(argv)
    try:
        result = publish(args.root, install=args.install_viewer, replace=args.replace_viewer)
    except Refusal as exc:
        result = dict(ok=False, error=str(exc))
    except BAD:
        result = dict(ok=False, error="检查仓库、构建路径和既有索引。不会替换手工创建或修改的索引。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif result["ok"]:
        print(result["viewer"]["message"])
        if (result["installation"] or {}).get("backup"):
            print("原首页已备份", result["installation"]["backup"])
        print("build/index.html  build/index.json  build/data.js  共 {commits} 个提交，{deliveries} 份可查阅的交付。".format(**result))
    else:
        print(result["error"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
