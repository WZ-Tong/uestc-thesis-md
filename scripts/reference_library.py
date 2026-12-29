"""管理分章稿的文献库。migrate、rename 和 items 默认只预览，check 不打开附件，除非指定 --verify-files。"""
import argparse
from contextlib import ExitStack
from hashlib import sha256
from html import escape
import json
import word_config as wc
import os
from pathlib import Path
import re
import shutil
import stat
from urllib.parse import quote, urlsplit
from uuid import uuid4

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative
from word_notes import SLUG


DEFAULT = "references/metadata.json"


def public(name):
    path = relative(name)
    if any(s.casefold() in ("profile.json", ".git", ".uestc") for s in path.parts):
        raise ValueError("文献库路径不得涉及用户档案或 Git 内部目录")
    return path


def library_path(manifest):
    path = public(manifest["references_library"])
    if path.suffix.lower() != ".json" or path == relative(manifest["config"]):
        raise ValueError("文献库须为独立 JSON 文件")
    return path


def url(record, key):
    if "url" in record:
        value = record["url"]
        if not isinstance(value, str) or re.search(r"\s", value):
            raise ValueError("文献链接格式错误 " + key)
        parts = urlsplit(value)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None:
            raise ValueError("文献链接须为不含账号的 HTTP(S) 地址 " + key)


def attachment_path(name):
    path = public(name)
    if (len(path.parts) != 1 or path.name.startswith(".")
            or path.name.casefold() in ("readme.md", "catalog.md", "metadata.json")
            or not re.fullmatch(r"\.[A-Za-z0-9]+", path.suffix)):
        raise ValueError("附件须直接放在 references/ 下，须有扩展名并避开库文件名")
    return path


def attachment_hash(path):
    info = ordinary(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("附件须为普通本地文件")
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def citation_text(row):
    if row.get("status") == "stub":
        return "【待核文献】" + row["title"] + "（题录待补）"
    return row["citation"]


def stub_labels(data):
    return {"ref-" + k for k, row in data["records"].items() if row.get("status") == "stub"}


def stub_warning(label):
    return f"文献 {label} 仍为待核占位，正式提交论文前须核实并补齐题录"


def validate(data, directory, *, verify=False):
    """Validate every record, even uncited ones. Attachments never enter Word or a snapshot."""
    if not isinstance(data, dict) or not isinstance(data.get("records"), dict):
        raise ValueError("文献库须包含按稳定键索引的 records 对象")
    used, texts, files = set(), set(), {}
    result = dict(records=len(data["records"]), attachments=0, verified=0, missing=[])
    for key, row in data["records"].items():
        if not re.fullmatch(SLUG, key) or key.casefold() in used:
            raise ValueError("文献键格式错误或重复 " + key)
        used.add(key.casefold())
        if not isinstance(row, dict):
            raise ValueError("文献记录须为对象 " + key)
        stub = row.get("status") == "stub"
        if stub and (set(row) - {"status", "title", "url", "scope", "attachments"}
                     or row.get("attachments")):
            raise ValueError("占位文献只记临时名与核对线索，核实后改用完整题录 " + key)
        field = "title" if stub else "citation"
        value = row.get(field)
        if (not isinstance(value, str) or not value.strip() or value != value.strip()
                or len(value.splitlines()) != 1 or "[^ref-" in value or "<!--" in value
                or (stub and re.search(r"[\x00-\x1f]|\[\^|\]\(", value))):
            raise ValueError(f"文献须提供非空单行 {field} {key}")
        normalized = " ".join(citation_text(row).casefold().split())
        if normalized in texts:
            raise ValueError("重复著录 " + key)
        texts.add(normalized)
        url(row, key)
        attachments = row.get("attachments", [])
        if not isinstance(attachments, list):
            raise ValueError("attachments 须为列表 " + key)
        for item in attachments:
            if not isinstance(item, dict) or not re.fullmatch("[a-f0-9]{64}", item.get("sha256", "")):
                raise ValueError("附件须提供小写 SHA-256 " + key)
            url(item, key)
            path = attachment_path(item["path"])
            canonical = path.as_posix().casefold()
            if canonical in files and files[canonical] != item["sha256"]:
                raise ValueError("同一附件的指纹不一致 " + key)
            files[canonical] = item["sha256"]
            result["attachments"] += 1
            if not verify:
                continue
            target = directory / path
            try:
                digest = attachment_hash(target)
            except FileNotFoundError:
                result["missing"].append(dict(key=key, path=path.as_posix()))
                continue
            if digest != item["sha256"]:
                raise ValueError("附件 SHA-256 不匹配 " + key)
            result["verified"] += 1
    return result


def citations(data):
    return {"ref-"+key: citation_text(row) for key, row in data["records"].items()}


def load_records(root, manifest):
    path = root / library_path(manifest)
    try:
        data = decode(read(path, private=True))
        validate(data, path.parent)
        return citations(data), stub_labels(data)
    except Refusal:
        raise ValueError("请核对文献库本地路径") from None


def suggested(old):
    """One-time names only. Editing a title later never changes its key."""
    names, used = {}, set()
    for key, item in old.items():
        start = re.match(r"[A-Za-z\u3400-\u9fff]+", item)
        author = start[0][:15] if start else "source"
        year = re.search(r"(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])", item)
        stem = author + (year[0] if year else "")
        suffix = 1
        name = stem
        while name.casefold() in used:
            suffix += 1
            name = f"{stem}-{suffix}"
        names[key] = name
        used.add(name.casefold())
    return names


def sources(manifest):
    reserved = {public(manifest["title"]), public(manifest["config"])}
    reserved.update(public(row["file"]) for row in manifest["front"].values() if "file" in row)
    paths = {}
    for entry in manifest["body"]:
        path = public(entry["file"])
        if path in reserved or path in paths or path.suffix.lower() != ".md":
            raise ValueError("分章源重复或格式错误")
        paths[path] = entry["kind"]
    refs, = [p for p,k in paths.items() if k == "references"]
    return refs, [p for p,k in paths.items() if k in ("chapter", "appendix")]


def read_json(path):
    if path.suffix.lower() != ".json" or path.name.casefold() == "profile.json":
        raise ValueError("请指定独立的公开 JSON 文件")
    return decode(read(path, private=True))


def inspect(manifest, verify=False, *, markdown=False):
    from assemble_md import citation_labels, split_source_notes
    from labels import Index, sections
    from overview import strip_overview
    source = read_json(manifest)
    root = manifest.parent
    table, chapters = sources(source)
    path = root / library_path(source)
    data = read_json(path)
    result = validate(data, path.parent, verify=verify)
    records = citations(data)
    refs = read(root/table, private=True).decode("utf-8-sig").strip()
    if not re.fullmatch(r"# [^\n]+", refs):
        raise ValueError("使用文献库时，参考文献源只保留一级标题")
    kinds = {public(item["file"]): item["kind"] for item in source["body"]}
    rows = [(kinds[p], p, split_source_notes(read(root/p, private=True).decode("utf-8-sig")
                                            .replace("\r\n","\n"))[0]) for p in chapters]
    index = Index(sections(rows))
    seen = {}
    for kind, p, raw in rows:
        text = strip_overview(index.render(raw, p), str(p))
        for key in citation_labels(text):
            if key not in records:
                raise ValueError(f"{p} 未定义文献键 {key}")
            if kind == "appendix" and key not in seen:
                raise ValueError(f"{p} 附录不得首引 {key}")
            seen.setdefault(key, len(seen)+1)
    stubs = stub_labels(data)
    result.update(reference_warnings=[stub_warning(k) for k in seen if k in stubs],
                  citation_number_by_label=seen, unused=sorted(records.keys()-seen.keys()),
                  scope="仅检查文献库、题录标题、正文与附录。分版首引顺序以各版装配报告为准。")
    return as_markdown(result, data["records"], verify) if markdown else result


def as_markdown(report, records, verified):
    """Markdown on stdout. Links are relative to the metadata file's directory."""
    def text(value):
        return re.sub(r"([\\\x60*_\[\]])", r"\\\1", escape(" ".join(str(value).split()), quote=False))

    def link(title, href, local=False):
        safe = "/" if local else "/:?#%&=+,;~@$!-._"
        return "["+text(title)+"]("+quote(href, safe=safe)+")"

    names = {"stub":"待核占位", "metadata_only":"仅题录", "public_document":"公开文档",
             "author_or_institutional_copy":"作者或机构提供的副本",
             "arxiv_revision":"arXiv 修订版", "related_preprint":"相关预印本"}
    def status(value):
        return text(names.get(str(value), value))

    seen = report["citation_number_by_label"]
    missing = {(m["key"],m["path"]) for m in report["missing"]}
    coverage = (f'附件指纹相符 {report["verified"]} 份，本机缺失 {len(missing)} 份。'
                if verified else "未打开附件。")
    lines = ["# 文献索引", "",
             f'共 {len(records)} 条题录，正文引用 {len(seen)} 条，未引用 {len(report["unused"])} 条。'
             f'登记附件 {report["attachments"]} 份。{coverage}', "",
             "按完整正文首引顺序排列，分版序号以装配结果为准。状态与核对范围来自文献库。"
             "本次检查不核实引文论断。附件链接从元数据所在目录起算。", ""]
    for title, keys in [("已引用", seen), ("尚未引用", report["unused"])]:
        lines.extend([f"## {title}", ""])
        if not keys:
            lines.extend(["无。",""])
        for label in keys:
            key = label[4:]
            row = records[key]
            number = f"[{seen[label]}] " if label in seen else ""
            lines.extend([f"### {number}\x60[^{label}]\x60", "", text(citation_text(row)), ""])
            if row.get("url"):
                lines.append("- "+link("原始链接",row["url"]))
            value = row.get("verification") or row.get("status")
            if value:
                lines.append("- 登记状态　"+status(value))
            if row.get("scope"):
                lines.append("- 核对范围　"+text(row["scope"]))
            if not row.get("attachments"):
                lines.append("- 未登记本地附件")
            for item in row.get("attachments", []):
                path = item["path"]
                parts = [link(Path(path).name, path, local=True)]
                if item.get("version"):
                    parts.append(status(item["version"]))
                if item.get("url"):
                    parts.append(link("附件来源",item["url"]))
                parts.append("未验指纹" if not verified else
                             "本机缺失" if (key,path) in missing else "SHA-256 相符")
                lines.append("- "+" · ".join(parts))
            lines.append("")
    return "\n".join(lines).rstrip()


def publish(changes, originals, new_path=None):
    """Stage beside the destination, preserve ACLs, restore prior sources after a failed replace."""
    from migrate_labels import replace_file
    with ExitStack() as cleanup:
        staged = {}
        if new_path and not new_path.parent.exists():
            new_path.parent.mkdir()
        for path, data in changes.items():
            stage = path.with_name(".references-"+uuid4().hex+".tmp")
            with stage.open("xb") as stream:
                cleanup.callback(stage.unlink, missing_ok=True)
                stream.write(data)
            staged[path] = stage
        if any(read(p, private=True) != data for p,data in originals.items()):
            raise ValueError("原稿已发生变化，请重试")
        changed = []
        try:
            for path, stage in staged.items():
                if path == new_path:
                    with path.open("xb") as stream:
                        changed.append(path)
                        stream.write(changes[path])
                else:
                    replace_file(stage, path)
                    changed.append(path)
        except OSError:
            for path in reversed(changed):
                if path == new_path:
                    path.unlink()
                else:
                    staged[path].write_bytes(originals[path])
                    replace_file(staged[path], path)
            raise


def migrate(manifest, *, keys=None, metadata=None, write=False):
    from assemble_md import bibliography_records, heading, split_source_notes, citation_labels
    from assemble_md import SOURCE_NOTES_START, SOURCE_NOTES_END
    from labels import Index, sections
    from markdown_paths import PROTECTED, rebase
    from overview import strip_overview
    src = read_json(manifest)
    root = manifest.parent
    if "references_library" in src:
        raise ValueError("清单已指定文献库，不重复迁移")
    refs, chapters = sources(src)
    path = root / DEFAULT
    ordinary(root, missing=False)
    ordinary(path.parent, missing=True)
    if path.parent.exists():
        ordinary(path, missing=True)
    originals, changes = {}, {}

    def source(p):
        value = originals[p] = read(p, private=True)
        return value.decode("utf-8-sig").replace("\r\n", "\n")

    def save(p, value):
        payload = originals[p]
        text = value.replace("\n","\r\n") if b"\r\n" in payload else value
        data = text.encode("utf-8-sig" if payload.startswith(b"\xef\xbb\xbf") else "utf-8")
        if payload != data:
            changes[p] = data

    initial = source(manifest)
    raw = source(root/refs)
    old = bibliography_records(raw)
    names = read_json(keys) if keys else suggested(old)
    if set(names) != set(old) or len(set(names.values())) != len(names):
        raise ValueError("键映射须与原题录逐项对应，目标键不得重复")
    data = read_json(metadata) if metadata else {
        "records": {names[key]: {"citation": item} for key,item in old.items()}}
    validate(data, path.parent)
    records = citations(data)
    for key, item in old.items():
        if records.get("ref-"+names[key]) != item:
            raise ValueError("迁移不改著录内容，需核对 "+key)
    if path.exists():
        if read_json(path) != data:
            raise ValueError("已有目标文献库内容不同，不覆盖")
        originals[path] = read(path, private=True)
        new_path = None
    else:
        changes[path] = encode(data)
        new_path = path
    config = root / public(src["config"])
    cfg = wc.expand(read_json(config), config.parent)
    if path in wc.input_paths(config):
        raise ValueError("参考文献库与排版配置文件重叠")
    draft = root/public(cfg["paths"]["draft"])
    kinds = {public(item["file"]): item["kind"] for item in src["body"]}
    rows = [(kinds[p], p, source(root/p)) for p in chapters]
    index = Index(sections(rows))
    token = re.compile(PROTECTED + r"|\$\$[^\n]*?\$\$|\$(?:\\.|[^$\n])+\$|(?<!\\)\[\^(?P<cite>ref-[0-9]+)\]",re.M)
    seen = {}
    for kind, p, text in rows:
        body, preview = split_source_notes(text)
        def rename(m):
            key = m["cite"]
            if not key:
                return m[0]
            if key not in names:
                raise ValueError(f"{p} 引用了未定义文献键 {key}")
            return "[^ref-"+names[key]+"]"
        updated = token.sub(rename,body)
        used = list(dict.fromkeys(citation_labels(strip_overview(index.render(updated, p), str(p)))))
        for key in used:
            if key not in records:
                raise ValueError(f"{p} 引用了未定义文献键 {key}")
            if kind == "appendix" and key not in seen:
                raise ValueError(f"{p} 附录不得首引 {key}")
            seen.setdefault(key,len(seen)+1)
        if preview or body != text:
            lines = [f"[^{key}]: "+rebase(records[key], draft.parent, (root/p).parent, draft.parent)
                     for key in used]
            updated = updated.rstrip()+"\n"
            if lines:
                updated += "\n"+SOURCE_NOTES_START+"\n"+"\n\n".join(lines)+"\n"+SOURCE_NOTES_END+"\n"
        save(root/p, updated)
    save(root/refs, "# "+heading(raw)+"\n")
    amended = initial.replace("{", '{\n  "references_library": "'+DEFAULT+'",', 1)
    if json.loads(amended) != dict(src, references_library=DEFAULT):
        raise ValueError("清单反向验证不一致")
    save(manifest, amended)
    if write:
        publish(changes, originals, new_path)
    return dict(mode="write" if write else "preview", keys=names, records=len(records),
                used=len(seen), unused=sorted(records.keys()-seen.keys()),
                files=[p.relative_to(root).as_posix() for p in changes])


def managed(manifest):
    source = read_json(manifest)
    if library_path(source).as_posix() != DEFAULT:
        raise ValueError("批处理仅支持稿件根目录的 " + DEFAULT)
    path = manifest.parent / DEFAULT
    original = read(path, private=True)
    data = decode(original)
    validate(data, path.parent)
    return path, original, data


def build_directory(root, *, create):
    """Never follow a symlink/junction when preparing ignored local outputs."""
    for directory in (root / "build", root / "build/references"):
        if not ordinary(directory, missing=True):
            if not create:
                return None
            directory.mkdir()
        if not stat.S_ISDIR(ordinary(directory).st_mode):
            raise ValueError("文献输出位置须为本机目录")
    return directory


def items(manifest, *, write=False):
    """Export derived records on demand, without opening or copying attachments."""
    path, original, data = managed(manifest)
    digest = sha256(original).hexdigest()
    available = build_directory(manifest.parent, create=write)
    parent = manifest.parent / "build/references/items"
    target = parent / digest[:16]
    payloads = {target / public(key + ".json"): encode(dict(
                    key=key, metadata_sha256=digest, record=row))
                for key, row in data["records"].items()}
    if available and ordinary(parent, missing=True) and ordinary(target, missing=True):
        for existing in target.iterdir():
            if existing not in payloads or read(existing, private=True) != payloads[existing]:
                raise ValueError("逐条快照已有不同内容，不覆盖")
    if write:
        target.mkdir(parents=True, exist_ok=True)
        ordinary(target)
        for file, payload in payloads.items():
            if ordinary(file, missing=True):
                if read(file, private=True) != payload:
                    raise ValueError("快照已发生变化，不覆盖")
            else:
                with file.open("xb") as stream:
                    stream.write(payload)
    return dict(mode="write" if write else "preview", records=len(payloads),
                directory=target.relative_to(manifest.parent).as_posix(), metadata_sha256=digest)


def rename(manifest, *, write=False):
    """Plan all canonical names first. Publish verified copies before archiving originals."""
    path, original, data = managed(manifest)
    base = path.parent
    occupied = {p.name.casefold() for p in base.iterdir()}
    inputs, outputs, changes = set(), set(), []
    for key, row in data["records"].items():
        for number, item in enumerate(row.get("attachments", []), 1):
            src = attachment_path(item["path"])
            stem = key if number == 1 else f"{key}-{number}"
            dst = attachment_path(stem + src.suffix)
            if src.name.casefold() in inputs or dst.name.casefold() in outputs:
                raise ValueError("附件来源重复或目标文件名冲突 " + key)
            inputs.add(src.name.casefold())
            outputs.add(dst.name.casefold())
            if src.name != dst.name:
                if dst.name.casefold() in occupied:
                    raise ValueError("目标已存在，不覆盖 " + dst.name)
                changes.append(dict(key=key, source=src.as_posix(), target=dst.as_posix(),
                                    sha256=item["sha256"]))
                item["path"] = dst.as_posix()
    # Only open attachments after all registered paths have passed the checks above.
    report = validate(decode(original), base, verify=True)
    report.update(mode="write" if write else "preview", changes=changes)
    if not write or not changes:
        return report
    if report["missing"]:
        raise ValueError("本机缺少登记附件，未执行更名")
    backup = build_directory(manifest.parent, create=True) / ("backup-" + uuid4().hex)
    backup.mkdir()
    with (backup / "metadata.json").open("xb") as stream:
        stream.write(original)
    report.update(backup=backup.relative_to(manifest.parent).as_posix(), warnings=[])
    with ExitStack() as rollback:
        for change in changes:
            src, dst = base / change["source"], base / change["target"]
            ordinary(src)
            with src.open("rb") as source, dst.open("xb") as target:
                ident = dst.lstat()
                rollback.callback(restore_copy, dst, ident, backup)
                shutil.copyfileobj(source, target)
            if attachment_hash(dst) != change["sha256"]:
                raise ValueError("新文件 SHA-256 不匹配，原件不变")
        publish({path: encode(data)}, {path: original})
        rollback.pop_all()
    # If an original changed after publication, keep it untouched alongside the new copy.
    for change in changes:
        src, dst = base / change["source"], base / change["target"]
        try:
            if attachment_hash(src) != change["sha256"] or attachment_hash(dst) != change["sha256"]:
                raise ValueError("指纹已变化")
            src.rename(backup / change["source"])
        except (OSError, ValueError, Refusal):
            report["warnings"].append("已更新题录，原件未归档，请检查 " + change["source"])
    return report


def restore_copy(path, ident, backup):
    """Retain a failed copy for diagnosis. Never remove an unrelated file on rollback."""
    if path.exists() and os.path.samestat(path.lstat(), ident):
        path.rename(backup / (".incomplete-" + path.name))


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = cli.add_subparsers(dest="action", required=True)
    check = actions.add_parser("check")
    check.add_argument("--verify-files", action="store_true")
    check.add_argument("--format", choices=("json","md"), default="json", help="md 输出按首引排列的文献索引")
    move = actions.add_parser("migrate")
    move.add_argument("--keys", help="旧 ref-01 到新稳定键的 JSON 对象")
    move.add_argument("--metadata", help="已有候选库，逐项比对原题录")
    move.add_argument("--write", action="store_true")
    for name in ("rename", "items"):
        action = actions.add_parser(name, allow_abbrev=False)
        action.add_argument("--manifest", required=True)
        action.add_argument("--write", action="store_true")
    for action in (check, move):
        action.add_argument("--manifest", required=True)
    args = cli.parse_args()
    try:
        path = explicit(args.manifest)
        if args.action == "check":
            report = inspect(path,args.verify_files, markdown=args.format=="md")
            if args.format=="md":
                print(report)
                return
        elif args.action in ("rename", "items"):
            report = (rename if args.action == "rename" else items)(path, write=args.write)
        else:
            report = migrate(path,keys=explicit(args.keys) if args.keys else None,
                             metadata=explicit(args.metadata) if args.metadata else None,
                             write=args.write)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError, Refusal) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
