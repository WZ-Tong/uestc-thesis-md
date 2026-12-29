"""Verify image fingerprints, or export adjacent notes from chapters and appendices."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import re
import stat

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require, write


def collect_notes(manifest, load):
    """Validate rendered captions, recover the raw keyed comments and retain embedded stable labels."""
    from figure_notes import KEYS, NOTES, scan
    from labels import Index, KINDS, sections
    rows = []
    seen = set()
    private = {relative(row["file"]) for row in manifest["body"] if row["kind"] not in KINDS}
    for item in manifest["body"]:
        if item["kind"] not in KINDS:
            continue
        path = relative(item["file"])
        require(path.suffix.lower() == ".md" and path not in private and path not in seen
                and not {part.casefold() for part in path.parts} &
                {"backmatter", "profile.json", ".git", ".uestc", ".agents", "templates"})
        seen.add(path)
        rows.append((item["kind"], path.as_posix(), load(path).decode("utf-8-sig")))
    require(rows, "清单中没有可核对的正文或附录。")
    index = Index(sections(rows))
    stable = {n: key for key, n in index.numbers.items() if key.startswith("图{")}
    result = {}
    for _, origin, text in rows:
        raw = text.splitlines()
        _, pending, notes = scan(index.render(text, origin))
        for pos, number in pending.items():
            require(number in notes, "请为每幅图补上相邻的素材注释。")
            key = stable.get(number, number)
            require(key not in result, "分章中存在重复的图件标识。")
            marker = key.removeprefix("图")
            record = NOTES.fullmatch(raw[pos].replace("素材 F"+marker+"｜", "素材 F"+number+"｜", 1))
            require(record and record[1] == number)
            result[key] = dict(zip(KEYS, record.groups()[1:]))
    return result


def from_chapters(root):
    manifest = decode(read(root / "manifest.json", private=True))
    return collect_notes(manifest, lambda rel: read(root / rel, private=True))


def export_notes(value):
    """Publish an optional JSON copy without touching the inputs or overwriting user edits."""
    root = explicit(str(value))
    ordinary(root)
    notes = from_chapters(root)
    folder = root / "build"
    folder.mkdir(exist_ok=True)
    ordinary(folder)
    path = folder / "figure-notes.json"
    data = encode(notes)
    if ordinary(path, missing=True) is None:
        write(path, data)
    else:
        require(read(path, private=True) == data,
                "已有不同的 build/figure-notes.json，请移开旧文件后再导出。")
    return dict(ok=True, groups=len(notes), output="build/figure-notes.json")


def audit(value):
    root = explicit(str(value))
    ordinary(root)
    folder = root / "figures"
    data = decode(read(folder / "sources.json", private=True))
    index = folder / "index.json"
    notes = (decode(read(index, private=True)) if ordinary(index, missing=True) is not None
             else from_chapters(root))
    records = data["records"]
    require(isinstance(notes, dict) and isinstance(records, list) and records)
    paths, local, groups, issues = {}, {}, set(), []

    def register(target, name, digest, private=False):
        path = relative(name)
        require(len(path.parts) >= 2 and path.parts[0] == "figures"
                and path.suffix.lower() in ((".drawio",) if private else (".png", ".svg", ".jpg", ".jpeg", ".csv", ".xlsx")))
        require(re.fullmatch("[0-9a-f]{64}", digest))
        if name in target:
            require(private and target[name] == digest)
        target[name] = digest

    for item in records:
        name, digest = item["file"], item["sha256"]
        register(paths, name, digest)
        groups.add(item["figure"])
        if item["figure"] not in notes:
            issues.append(dict(file=name, code="missing_caption"))
        if "editable" in item:
            master = item["editable"]
            require(relative(name).suffix.lower() == ".svg" and
                    relative(master["file"]) == relative(name).with_suffix(".drawio"))
            register(local, master["file"], master["sha256"], True)
    for key in sorted(notes.keys() - groups):
        issues.append(dict(code="unmapped_caption"))
    crops = {}
    if ordinary(folder / "crops.json", missing=True) is not None:
        crops = decode(read(folder / "crops.json", private=True))
        for name, crop in crops.items():
            if name not in paths or paths[name] != crop["sha256"]:
                issues.append(dict(file=name if name in paths else None, code="crop_mismatch"))
    matched = Counter()
    for label, files in (("used", paths), ("local", local)):
        for name, digest in files.items():
            try:
                path = root / name
                info = ordinary(path)
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                h = sha256()
                with path.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024*1024), b""):
                        h.update(block)
                if h.hexdigest() == digest:
                    matched[label] += 1
                else:
                    issues.append(dict(file=name, code="mismatch"))
            except (OSError, Refusal):
                issues.append(dict(file=name, code="missing_or_unsafe"))
    return dict(ok=not issues, groups=len(groups), files=len(paths), matched=matched["used"],
                crops=len(crops), masters=len(local),
                masters_matched=matched["local"], issues=issues)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--export-notes", action="store_true",
                        help="仅从正文和附录导出 build/figure-notes.json，不核验图片")
    args = parser.parse_args(argv)
    try:
        result = export_notes(args.root) if args.export_notes else audit(args.root)
    except Refusal as exc:
        result = dict(ok=False, error=str(exc))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        result = dict(ok=False, error="请检查图件说明、指纹清单与路径。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif "error" in result:
        print(result["error"])
    elif args.export_notes:
        print("图组 {groups}，导出至 {output}".format(**result))
    else:
        print("图组 {groups}，入稿图指纹相符 {matched}/{files}，裁边条目 {crops}".format(**result))
        print("可编辑母版指纹相符 {masters_matched}/{masters}".format(**result))
        for issue in result["issues"]:
            print(issue["code"], issue.get("file") or "")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
