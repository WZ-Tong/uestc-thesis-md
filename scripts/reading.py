"""Explicitly create a reading copy from one verified, local HEAD Word delivery."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
from uuid import uuid4
from zipfile import BadZipFile

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require, write
from project import git, repository
from reading_copy import LABELS, ReadingError, transform


RECEIPT = "reading.json"
BAD = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, BadZipFile, Refusal)


def digest(data):
    return sha256(data).hexdigest()


def validate_name(name):
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,48}", name),
            "名称以英文字母开头，限 49 个英文字母、数字、短横线或下划线。")
    relative(name)  # Also refuse Windows device names.
    return name


def exclusions(keys):
    require(isinstance(keys, list) and keys and all(isinstance(k, str) for k in keys),
            "请提供非空的排除键列表。")
    values = ["chapters" if key == "body" else key for key in keys]
    require(all(k in LABELS for k in values) and len(set(values)) == len(values),
            "排除键重复或不受支持，请用 --list 查看。")
    return sorted(values)


def presets(root):
    data = decode(read(root / "manifest.json", private=True))
    rows = data.get("reading_copies", {})
    require(isinstance(rows, dict), "reading_copies 须为对象。")
    result = {}
    used = set()
    for name, row in rows.items():
        validate_name(name)
        require(name.casefold() not in used and isinstance(row, dict) and set(row) == {"exclude"},
                "节选方案名称不能重名，每项只含 exclude。")
        result[name] = {"exclude": exclusions(row["exclude"])}
        used.add(name.casefold())
    return result


def selection(rows, name, exclude):
    if name is not None:
        validate_name(name)
    if exclude is None:
        require(name in rows, "请指定清单已有的 --name，或用 --exclude 临时选择。")
        return name, rows[name]["exclude"]
    keys = exclusions(exclude)
    if name is None:
        name = "custom-" + digest(encode(keys))[:12]
    for key, row in rows.items():
        if key.casefold() == name.casefold():
            require(key == name and keys == row["exclude"], "该名称已用于清单方案，请换名。")
    return name, keys


def worktree(value):
    root = explicit(str(value))
    require(stat.S_ISDIR(ordinary(root).st_mode))
    return root.resolve(strict=True)


def head(root):
    value = git(root, "rev-parse", "--quiet", "--verify", "HEAD^{commit}", allowed=(0, 1)).strip()
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value), "当前仓库尚无提交。")
    return value


def source(root, commit):
    build = root / "build"
    hint = "节选需要完整 Word。请先运行 checkpoint.py --complete --root <论文根目录>。"
    for folder in (build / "complete" / commit[:12], build / commit[:12]):
        try:
            raw = read(folder / "checkpoint.json", private=True)
        except FileNotFoundError:
            continue
        data = decode(raw)
        require(data["schema"] == "thesis-checkpoint/1" and data["commit"] == commit
                and data["mode"] in ("markdown", "word") and isinstance(data["outputs"], dict),
                "构建回执与当前提交不符。")
        if data["mode"] == "word":
            # Older full deliveries omitted both fields. Never select a projected Word.
            require(data.get("hidden_sections", []) == [] and data.get("complete", True) is True, hint)
            break
    else:
        raise Refusal(hint)
    docs = []
    for name in data["outputs"]:
        path = relative(name)
        require(path.name == name)
        if path.suffix.lower() == ".docx":
            docs.append(name)
    require(len(docs) == 1, "回执必须指向唯一的完整 Word。")
    name = docs[0]
    try:
        docx = read(folder / name, private=True)
    except FileNotFoundError:
        raise Refusal("未找到当前提交的完整 Word。") from None
    require(docx and digest(docx) == data["outputs"][name], "完整 Word 与回执指纹不符，未生成副本。")
    return folder, raw, name, docx


def prior(folder, expected):
    """Only the independently computed safe file name can be opened."""
    info = ordinary(folder, missing=True)
    if info is None:
        return None
    require(stat.S_ISDIR(info.st_mode) and
            {p.name for p in folder.iterdir()} == {expected["file"], RECEIPT},
            "节选目录已占用，未覆盖。")
    raw = read(folder / RECEIPT, private=True)
    report = decode(raw)
    bound = report.pop("receipt_sha256")
    require(bound == digest(encode(report)) and all(report[k] == value for k, value in expected.items())
            and report["audit"]["ok"] is True and report["audit"]["excluded"] == expected["exclude"]
            and report["sha256"] == digest(read(folder / expected["file"], private=True)),
            "节选回执或副本有变化，请保留已有文件并换名。")
    return report


def publish(folder, output, report, verify):
    payload = encode(dict(report, receipt_sha256=digest(encode(report))))
    temporary = folder.parent / (".reading-" + uuid4().hex)
    temporary.mkdir()
    created = {}
    try:
        for leaf, data in ((report["file"], output), (RECEIPT, payload)):
            path = temporary / leaf
            write(path, data)
            created[path] = data
        verify()
        require(ordinary(folder, missing=True) is None, "目标已出现，未覆盖。")
        require(all(read(path, private=True) == data for path, data in created.items()))
        temporary.rename(folder)
    finally:
        if ordinary(temporary, missing=True) is not None:
            for path, data in created.items():
                if read(path, private=True) == data:
                    path.unlink()
            temporary.rmdir()


def generate(value, *, name=None, exclude=None):
    root = worktree(value)
    repository(root, empty=False)
    selected, keys = selection(presets(root), name, exclude)
    commit = head(root)
    folder, raw, src, data = source(root, commit)
    leaf = f"{Path(src).stem}-{selected}.docx"
    require(relative(leaf).name == leaf and len(leaf.encode("utf8")) <= 255, "请改用更短的副本名称。")
    base = folder / "reading"
    dest = base / selected
    meta = dict(schema="thesis-reading/1", commit=commit, name=selected, exclude=keys,
                source=src, source_sha256=digest(data), file=leaf)

    def verify():
        require(head(root) == commit and read(folder / "checkpoint.json", private=True) == raw
                and digest(read(folder / src, private=True)) == meta["source_sha256"],
                "生成期间提交或源文件发生变化，请重新核对。")
        require(selection(presets(root), name, exclude) == (selected, keys),
                "生成期间节选方案发生变化。")

    status = "reused"
    existing = None
    if ordinary(base, missing=True) is not None:
        require(base.is_dir())
        existing = prior(dest, meta)
    if existing is None:
        output, details = transform(data, list(keys))
        require(isinstance(output, bytes) and output and isinstance(details, dict)
                and set(details["excluded"]) == set(keys) and isinstance(details["warnings"], list)
                and details.get("ok", True) is True and isinstance(details["automatic"], list),
                "节选结构校验未通过。")
        audit = dict(details, excluded=keys, ok=True, warning_count=len(details["warnings"]))
        record = dict(meta, sha256=digest(output), audit=audit)
        verify()
        base.mkdir(exist_ok=True)
        ordinary(base)
        publish(dest, output, record, verify)
        existing = prior(dest, meta)
        require(existing == record)
        status = "created"
    verify()
    result = dict(ok=True, status=status, commit=commit, name=selected, exclude=keys,
                  file=(dest / leaf).relative_to(root).as_posix(),
                  receipt=(dest / RECEIPT).relative_to(root).as_posix(),
                  automatic=existing["audit"]["automatic"], warnings=existing["audit"]["warnings"])
    try:
        from build_index import publish as update_index
        update_index(root)
        result["index_updated"] = True
    except BAD:
        result["index_updated"] = False
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", help="论文 Git 根目录")
    cli.add_argument("--name", help="已定义的方案名，或临时排除方案的新名称")
    cli.add_argument("--exclude", action="extend", nargs="+", help="排除的节键，空格或逗号分隔，可重复")
    cli.add_argument("--list", action="store_true", help="列出可用键，指定 --root 时也列出清单方案")
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args(argv)
    try:
        if args.list:
            require(args.name is None and args.exclude is None, "--list 不与导出参数并用。")
            result = dict(ok=True, supported=LABELS, aliases={"body": "chapters"},
                          reading_copies=presets(worktree(args.root)) if args.root else {})
        else:
            require(args.root and (args.name or args.exclude), "请指定 --root，并提供 --name 或 --exclude。")
            exclude = ([key.strip() for value in args.exclude for key in value.split(",")]
                       if args.exclude else None)
            result = generate(args.root, name=args.name, exclude=exclude)
    except (Refusal, ReadingError) as error:
        result = dict(ok=False, error=str(error))
    except BAD:
        result = dict(ok=False, error="无法核对清单、完整 Word、目录或副本。请保留已有文件，核实后重试。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif not result["ok"]:
        print(result["error"])
    elif args.list:
        print("支持排除以下部分（body 同 chapters）")
        for key, label in LABELS.items():
            print(key, label)
        if args.root:
            print("当前清单中的节选方案" if result["reading_copies"] else "当前清单未定义节选方案。")
            for key, row in result["reading_copies"].items():
                print(key, " ".join(row["exclude"]))
    else:
        print("已生成阅读副本" if result["status"] == "created" else "已复用阅读副本", result["file"])
        print("节选回执", result["receipt"])
        if result["automatic"]:
            print("联动排除", "、".join(result["automatic"]))
        for message in result["warnings"]:
            print("注意", message)
        if not result["index_updated"]:
            print("版本索引未更新，请核对已有索引文件。")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
