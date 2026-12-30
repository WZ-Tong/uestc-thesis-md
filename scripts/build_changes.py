"""Verify saved local deliveries. Only explicit --diff or --preserve goes beyond checking."""
import argparse
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require, write


BAD = (OSError, Refusal, AttributeError, ValueError, TypeError, KeyError, IndexError, RecursionError)
# Older immutable receipts can include pages. Continue to protect their edits without regenerating them.
LEGACY_PAGES = {"chapters.html","index.html","review.html"}
REPORTS = {"chapters.json", "review.json",
           "notes.json", "figure-notes.json", "outline.md", "notes.md"}
DIFFABLE = {"notes.md", "outline.md"}


def fingerprint(path, copy=None):
    info = ordinary(path)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    digest = sha256()
    with path.open("rb") as source:
        require(os.path.samestat(info, os.fstat(source.fileno())))
        for block in iter(lambda: source.read(1024*1024), b""):
            digest.update(block)
            if copy is not None:
                copy.write(block)
    final = ordinary(path)
    require(os.path.samestat(info,final) and final.st_nlink==1 and
            (info.st_size,info.st_mtime_ns)==(final.st_size,final.st_mtime_ns))
    return digest.hexdigest()


def receipt(path):
    require(ordinary(path).st_size <= 16*1024*1024)
    return decode(read(path, private=True))


def checkpoint(folder):
    record = receipt(folder / "checkpoint.json")
    commit = record["commit"]
    require(record["schema"]=="thesis-checkpoint/1"
            and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit)
            and commit[:12]==folder.name)
    outputs = record["outputs"]
    require(isinstance(outputs,dict) and outputs and
            len({k.casefold() for k in outputs}) == len(outputs))
    for name, expected in outputs.items():
        path = relative(name)
        require(path.name==name and not name.startswith((".","~$")) and
                (name in REPORTS or name in LEGACY_PAGES or path.suffix.lower() in (".docx",".md"))
                and re.fullmatch("[0-9a-f]{64}",expected))
    return commit,outputs


def reading(folder, commit, outputs):
    from build_index import reading_record
    reading_record(folder,commit,outputs)
    record = receipt(folder / "reading.json")
    require(record.pop("receipt_sha256")==sha256(encode(record)).hexdigest())
    src = record["source"]
    name = record["file"]
    require(src in outputs and record["source_sha256"] == outputs[src] and
            record["commit"]==commit and record["name"]==folder.name and
            relative(name).name==name and name==Path(src).stem+"-"+folder.name+".docx"
            and re.fullmatch("[0-9a-f]{64}",record["sha256"]))
    return {name:record["sha256"]}


def scan(value):
    changed, missing, unverified = {}, [], set()
    unknown = 0

    def verify(folder, commit, outputs, known):
        nonlocal unknown
        for name,expected in outputs.items():
            path = folder/name
            key = path.relative_to(root).as_posix()
            try:
                found = fingerprint(path)
            except FileNotFoundError:
                missing.append(key)
            except BAD:
                unverified.add(key)
            else:
                if found!=expected:
                    changed[key]=(commit,expected,found)
        for path in folder.iterdir():
            if path.name not in known and path.name not in outputs and not path.name.startswith("~$"):
                # Unknown names may carry personal details. Report only the enclosing directory.
                unverified.add(folder.relative_to(root).as_posix()+"/")
                unknown += 1

    def supplements(folder,commit,outputs):
        nonlocal unknown
        if ordinary(folder,missing=True) is None:
            return
        require(stat.S_ISDIR(ordinary(folder).st_mode))
        for child in folder.iterdir():
            if child.name.startswith("~$"):
                continue
            try:
                target = reading(child,commit,outputs)
            except BAD:
                unverified.add(folder.relative_to(root).as_posix()+"/")
                unknown += 1
                continue
            verify(child,commit,target,{"reading.json"})

    try:
        root = explicit(str(value))
        require(stat.S_ISDIR(ordinary(root).st_mode))
        build = root/"build"
        if ordinary(build,missing=True) is not None:
            require(stat.S_ISDIR(ordinary(build).st_mode))
            for base in (build, build/"complete"):
                try:
                    if ordinary(base, missing=True) is None:
                        continue
                    require(stat.S_ISDIR(ordinary(base).st_mode))
                except BAD:
                    unverified.add(base.relative_to(root).as_posix()+"/")
                    continue
                for folder in sorted(base.iterdir()):
                    if not re.fullmatch(r"[0-9a-f]{12}",folder.name):
                        continue
                    try:
                        require(stat.S_ISDIR(ordinary(folder).st_mode))
                        commit,outputs=checkpoint(folder)
                        verify(folder,commit,outputs,{"checkpoint.json","reading"})
                        supplements(folder/"reading",commit,outputs)
                    except BAD:
                        unverified.add(folder.relative_to(root).as_posix()+"/")
    except BAD:
        unverified.add("build/")
    state = "changed" if changed or missing else ("unverified" if unverified else "clean")
    message = ("已核对的本机交付未发现差异。" if state=="clean" else
               f"本机交付有 {len(changed)} 个文件变化、{len(missing)} 个缺失、"
               f"{len(unverified)} 处无法核实。请先保留修改。")
    return dict(state=state,changed=sorted(changed),missing=sorted(missing),
                unverified=sorted(unverified),unknown_count=unknown,message=message),changed


def inspect_changes(root):
    """Read only receipts and their allowlisted regular outputs under the default and complete build trees."""
    return scan(root)[0]


def regenerate(root, commit, *, complete=True):
    """Read raw immutable blobs, without checkout, working inputs, filters or credential access."""
    from checkpoint import checkout, tree
    from overview import daily_manifest, outline
    from project import git, repository
    from section_notes import collect, legacy_markdown, source_path
    repository(root,empty=False)
    require(git(root,"rev-parse","--verify",commit+"^{commit}").strip()==commit)
    entries = tree(root,commit)
    with TemporaryDirectory(prefix="thesis-diff-") as tmp:
        stage = Path(tmp).resolve()
        hashes = {}
        checkout(root,stage,entries,["manifest.json"],hashes)
        config = receipt(stage/"manifest.json")
        if not complete:
            # Only the standard public config can supply custom front headings.
            if (config.get("outline", {}).get("front") and config.get("config") == "word_config.json"
                    and "word_config.json" in entries):
                checkout(root,stage,entries,["word_config.json"],hashes)
            config = daily_manifest(stage,config)
        private = {relative(item["file"]) for item in config["body"]
                   if item["kind"] not in ("chapter","appendix")}
        private.update(relative(item["file"]) for item in config.get("front",{}).values() if "file" in item)
        if config.get("title"):
            private.add(relative(config["title"]))
        files = []
        for item in config["body"]:
            if item["kind"] in ("chapter","appendix"):
                path = source_path(item["file"],item["kind"])
                require(path not in private)
                files.append(path.as_posix())
        checkout(root,stage,entries,files,hashes)
        # The originals retain manifest line numbers. Both readers apply the same text scope.
        return {"notes.md":legacy_markdown(collect(stage,complete=complete)),
                "outline.md":outline(stage/"manifest.json",complete=complete).encode("utf8")}


def differences(root, changes, warnings):
    result = {}
    cache = {}
    for name,(commit,expected,current) in sorted(changes.items()):
        path = root/relative(name)
        if path.name not in DIFFABLE:
            warnings.append(name+" 无可用的文本基线，仅报告指纹变化。")
            continue
        try:
            meta = receipt(path.parent/"checkpoint.json")
            require(meta["commit"]==commit and meta["outputs"][path.name]==expected)
            # Older default Word files omitted appendices but their notes still covered them.
            scope = meta.get("editorial_scope")
            require(scope in (None, "selected"))
            complete = scope is None or not meta["hidden_sections"]
            key = (commit, complete)
            if key not in cache:
                cache[key]=regenerate(root,commit,complete=complete)
            original = cache[key][path.name]
            if name.startswith("build/complete/") and path.name == "notes.md":
                original = original.replace(b"](../../", b"](../../../")
            require(sha256(original).hexdigest()==expected)
            require(ordinary(path).st_size<=16*1024*1024)
            modified = read(path,private=True)
            require(sha256(modified).hexdigest()==current)
            before = original.decode("utf8").splitlines(keepends=True)
            after = modified.decode("utf8").splitlines(keepends=True)
            delta = unified_diff(before,after,fromfile="a/"+name,tofile="b/"+name)
            result[name]="".join(row if row.endswith("\n") else row+"\n\\ No newline at end of file\n"
                                 for row in delta)
        except BAD + (subprocess.SubprocessError,):
            warnings.append(name+" 原提交无法复原、基线指纹不符或文件已变化，未显示差异。")
    return result


def preserve(root, changes, warnings):
    """Copy verified modifications exclusively. Existing builds and archives are never changed."""
    if not changes:
        return None,[]
    folder = root/"build/feedback"
    if ordinary(folder,missing=True) is None:
        folder.mkdir()
    require(stat.S_ISDIR(ordinary(folder).st_mode))
    dest = folder/uuid4().hex
    dest.mkdir()
    saved = {}
    for name,(commit,expected,current) in sorted(changes.items()):
        try:
            rel = relative(name)
            target = dest/rel.relative_to("build")
            target.parent.mkdir(parents=True,exist_ok=True)
            ordinary(target.parent)
            with target.open("xb") as stream:
                actual = fingerprint(root/rel,copy=stream)
            require(actual==current and fingerprint(target)==current)
            saved[name]=dict(commit=commit,expected=expected,sha256=current,
                             file=target.relative_to(dest).as_posix())
        except BAD:
            warnings.append(name+" 备份中途文件变化或无法写入，请保留原件并重新核对。")
    write(dest/"manifest.json",encode(dict(schema="thesis-feedback/1",files=saved)))
    return dest.relative_to(root).as_posix(),list(saved)


def report(value, *, diff=False, backup=False):
    root = explicit(str(value))
    result, changes = scan(root)
    warnings = []
    if diff:
        result["diffs"] = differences(root,changes,warnings)
    if backup:
        result["backup"],result["preserved"] = preserve(root,changes,warnings)
        if result["unverified"] or result["missing"]:
            warnings.append("缺失、未登记或无法验证的文件未自动备份，请人工核对。")
    result["warnings"] = warnings
    result["ok"] = not backup or len(result["preserved"])==len(changes)
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    cli.add_argument("--root",required=True)
    cli.add_argument("--json",action="store_true")
    cli.add_argument("--diff",action="store_true",help="仅在原提交重建的笔记或提纲指纹匹配后显示差异")
    cli.add_argument("--preserve",action="store_true",help="将有受信回执的改动副本另存至 build/feedback/")
    args = cli.parse_args(argv)
    try:
        result=report(args.root,diff=args.diff,backup=args.preserve)
    except BAD:
        result=dict(ok=False, message="请检查工作目录、备份位置、文件权限及链接，保留原件。")
    if args.json:
        print(json.dumps(result,ensure_ascii=False))
    else:
        print(result["message"])
        for key,label in (("changed","已改动"),("missing","缺失"),("unverified","待核对")):
            for name in result.get(key,[]):
                print(label,name)
        for patch in result.get("diffs",{}).values():
            print(patch,end="")
        if result.get("backup"):
            print("备份位置",result["backup"])
        for warning in result.get("warnings",[]):
            print(warning)
    return 0 if result["ok"] else 1


if __name__=="__main__":
    raise SystemExit(main())
