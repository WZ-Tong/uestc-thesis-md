"""Verify current figures, editable masters and crop fingerprints without opening chapters."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import re
import stat

from private_export import Refusal, decode, explicit, ordinary, read, relative, require


def audit(value):
    root = explicit(str(value))
    ordinary(root)
    folder = root / "figures"
    data = decode(read(folder / "sources.json", private=True))
    notes = decode(read(folder / "index.json", private=True))
    records = data["records"]
    require(isinstance(notes, dict) and isinstance(records, list) and records)
    paths, local, groups, issues = {}, {}, set(), []

    def register(target, name, digest, private=False):
        path = relative(name)
        require(len(path.parts) >= 2 and path.parts[0] == "figures"
                and path.suffix.lower() in ((".drawio",) if private else (".png", ".svg", ".jpg", ".jpeg")))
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
    args = parser.parse_args(argv)
    try:
        result = audit(args.root)
    except (OSError, Refusal, ValueError, TypeError, KeyError, AttributeError, IndexError):
        result = dict(ok=False, error="请检查图件说明、指纹清单与路径。")
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif "error" in result:
        print(result["error"])
    else:
        print("图组 {groups}，入稿图指纹相符 {matched}/{files}，裁边条目 {crops}".format(**result))
        print("可编辑母版指纹相符 {masters_matched}/{masters}".format(**result))
        for issue in result["issues"]:
            print(issue["code"], issue.get("file") or "")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
