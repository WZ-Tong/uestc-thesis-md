"""Build an isolated anonymized commit or explicit on-disk preview. Never run Office."""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4
import subprocess
import sys
from tempfile import TemporaryDirectory

from markdown_paths import TOKENS, source_base
from overview import strip_overview
import word_config as wc
import build_scope
from private_export import (Refusal, TEMPLATE_KEYS, decode, encode, explicit, ordinary,
                            read, relative, require, selected_profiles, write)
from project import SKILL, git, repository
from word_media import image_path

SUMMARY = "checkpoint.json"
STATS = ("chapters.json",)
DERIVED = ("outline.md", "notes.md", "notes.json", "figure-notes.json")
REVIEW = ("review.json",)
STATS_DIR = ".checkpoint-stats"


def digest(data):
    return sha256(data).hexdigest()


def public_path(name):
    path = relative(name)
    require(not {s.casefold() for s in path.parts} & {".git", "profile.json", ".uestc"})
    return path


def tree(root, commit):
    entries = {}
    for entry in git(root, "ls-tree", "-rz", commit).split("\0"):
        if not entry:
            continue
        meta, name = entry.split("\t", 1)
        mode, kind, oid = meta.split()
        if mode in ("100644", "100755") and kind == "blob":
            entries[name] = oid
    return entries


def checkout(root, stage, entries, files, hashes):
    """Use raw objects without checkout filters, worktree attributes or submodule access."""
    names = sorted(set(files) - hashes.keys())
    if not names:
        return
    for name in names:
        public_path(name)
        require(name in entries, "HEAD 缺少清单所需普通文件，或引用了链接。")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1")
    payload = "".join(entries[n] + "\n" for n in names).encode("ascii")
    cp = subprocess.run([shutil.which("git"), "--no-pager", "cat-file", "--batch"],
                        cwd=root, env=env, input=payload, capture_output=True, timeout=120)
    require(not cp.returncode and not cp.stderr, "无法读取 HEAD 文件。")
    stream = io.BytesIO(cp.stdout)
    for name in names:
        oid, kind, size = stream.readline().decode("ascii").split()
        require(oid == entries[name] and kind == "blob" and size.isdecimal())
        data = stream.read(int(size))
        require(len(data) == int(size) and stream.read(1) == b"\n")
        path = stage / public_path(name)
        path.parent.mkdir(exist_ok=True, parents=True)
        write(path, data)
        hashes[name] = digest(data)
    require(not stream.read(1))


def preview_path(name):
    path = public_path(name)
    require(not {"build", "profile.example.json"} & {s.casefold() for s in path.parts},
            "预览输入不得引用构建目录或个人档案。")
    return path


def disk_input(root, name):
    file = root / preview_path(name)
    ordinary(file)
    # Reject Windows short-name aliases in addition to links, junctions and hardlinks.
    require(file.resolve(strict=True) == file)
    return read(file, private=True)


def snapshot(root, stage, commit, *, complete=False, source_manifest=None):
    """Enumerate exactly the same declared dependencies for Git and disk snapshots."""
    entries = tree(root, commit) if commit is not None else None
    hashes = {}

    def fetch(files):
        if entries is not None:
            checkout(root, stage, entries, files, hashes)
            return
        for name in sorted(set(files) - hashes.keys()):
            data = disk_input(root, name)
            target = stage / preview_path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            write(target, data)
            hashes[name] = digest(data)

    fetch(["manifest.json"])
    manifest = read(stage / "manifest.json", private=True)
    if source_manifest is not None:
        source_manifest.extend(manifest)
    source = decode(manifest)
    cfg_path = public_path(source["config"])
    require(cfg_path.suffix == ".json" and len(cfg_path.parts) == 1)
    fetch([source["config"]])
    raw = decode(read(stage / cfg_path))
    dependencies = wc.dependencies(raw)
    if dependencies:
        fetch(dependencies)
    cfg = wc.expand(raw, stage, read_bytes=lambda name: read(stage / public_path(name), private=True))
    require(not any(cfg["cover"].values()), "请使用封面字段留空的脱敏稿。")
    if commit is None:
        preview_path(cfg["paths"]["template_dir"])
    for key, value in cfg["paths"].items():
        if key == "project_root":
            require(value == ".")
        else:
            public_path(value)
    # Names must come from the same snapshot as the assembled manuscript.
    require(public_path(source["title"]).suffix.lower() == ".md")
    fetch([source["title"]])
    specs = selected_profiles(source, cfg, None, False, root=stage)
    (edition, spec), = specs.items()
    for name in (spec["draft"], spec["docx"], spec["audit_dir"], *spec["outputs"].values()):
        public_path(name)
    if not complete:
        # Project the manifest before resolving any hidden file, including linked assets.
        build_scope.project(stage, edition, cfg)
        source = decode(read(stage / "manifest.json", private=True))
    texts = [source["title"], *(v["file"] for v in source["front"].values() if "file" in v),
             *(row["file"] for row in source["body"])]
    require(all(public_path(name).suffix.lower() == ".md" for name in texts))
    fetch(texts)
    if "references_library" in source:
        name = source["references_library"]
        require(public_path(name).suffix == ".json" and name not in hashes)
        fetch([name])
    assets = set()
    chapters = []
    chapter_files = {r["file"] for r in source["body"] if r["kind"] == "chapter"}
    folder = (stage / spec["draft"]).parent
    for name in texts:
        file = stage / name
        origin = source_base(source, file)
        text = read(file, private=True).decode("utf-8-sig")
        if not complete:
            projected = build_scope.filter_text(text, name)
            if projected != text:
                file.write_bytes(projected.encode("utf-8"))
            text = projected
            if name in chapter_files:
                chapters.append((name, text))
        text = strip_overview(text, name)
        for token in TOKENS.finditer(text):
            if token["image"]:
                target = token["target"].removeprefix("<").removesuffix(">")
                require(not target.startswith("/") and ":" not in target and "\\" not in target)
                asset = Path(os.path.abspath(origin / target))
                require(asset.is_relative_to(folder))
                image_path(None, asset.relative_to(folder).as_posix())
                assets.add(asset.relative_to(stage).as_posix())
    fetch(assets)
    crops = cfg.get("figure_crops")
    png = {(stage / path).relative_to(folder).as_posix() for path in assets if path.lower().endswith(".png")}
    if isinstance(crops, str) and (complete or png):
        require(public_path(crops).suffix == ".json" and crops not in hashes)
        fetch([crops])
    if not complete:
        cfg = build_scope.filter_config(cfg, chapters)
        if crops is not None:
            if isinstance(crops, str):
                path = stage / public_path(crops) if png else None
                require(path is None or ordinary(path).st_size <= 2**22, "裁边清单过大。")
                crops = decode(read(path, private=True)) if path else {}
            cfg["figure_crops"] = {key: row for key, row in crops.items() if key in png}
        (stage / cfg_path).write_bytes(encode(cfg))
    return cfg, edition, spec, hashes


def stage_templates(root, stage, cfg):
    from private_export import template_dir
    folder = public_path(cfg["paths"]["template_dir"])
    tpl = cfg["template"]
    names = [tpl[k] for k in TEMPLATE_KEYS]
    require(len({n.casefold() for n in names}) == 2 and set(names) == set(tpl["sha256"]))
    inputs = {}
    try:
        source = template_dir(root, cfg["paths"]["template_dir"])
    except OSError:
        raise Refusal("缺少本地模板目录。只需合稿时请显式使用 --assemble-only。") from None
    for name in names:
        path = public_path(name)
        require(path.name == name and path.suffix.lower() == ".docx")
        try:
            data = read(source / path, private=True)
        except OSError:
            raise Refusal("缺少本地模板。只需合稿时请显式使用 --assemble-only。") from None
        inputs[name] = digest(data)
        require(inputs[name] == tpl["sha256"][name].lower(), "本地模板与配置的指纹不符。")
        (stage / folder).mkdir(parents=True, exist_ok=True)
        write(stage / folder / path, data)
    return inputs


def diagnose_appendix(stage, edition):
    # Chapter statistics deliberately omit source excerpts. Locate the invalid
    # conditional with the same parser without echoing source text or stderr.
    data = decode(read(stage / "manifest.json"))
    if not data["editions"][edition]["include_appendices"]:
        from assemble_md import split_source_notes
        from editions import project
        for i, row in enumerate(data["body"]):
            if row["kind"] != "chapter":
                continue
            name = row["file"]
            raw = read(stage / public_path(name), private=True).decode("utf-8-sig")
            visible = strip_overview(split_source_notes(raw)[0], name)
            try:
                project(visible, False, name)
            except ValueError as error:
                hint = re.search(r"第[0-9]+行", str(error))
                line = "（去除概述与版本条件后" + hint[0] + "）" if hint else ""
                raise Refusal(f"默认稿隐藏附录。请检查 manifest.json 的 body[{i}].file{line}"
                              " 是否仍有附录指向，核对 appendix-only 条件，或用 --complete 另存完整稿。") from None


def export(stage, edition, assemble_only):
    options = ["--assemble-only"] if assemble_only else ["--embed-images", "--strict-cover"]
    cmd = [sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/export_editions.py"),
           "--manifest", str(stage / "manifest.json"), "--edition", edition,
           "--stats-dir", STATS_DIR, *options]
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("THESIS_", "PYTHON", "GIT_"))}
    cp = subprocess.run(cmd, cwd=stage, env=env, stdin=subprocess.DEVNULL, capture_output=True)
    if cp.returncode:
        diagnose_appendix(stage, edition)
    require(not cp.returncode, "隔离导出失败。请核对清单、源稿、图件与导出设置。")
    return decode(cp.stdout)[edition]


def tool_version():
    """Record the local installation actually used for this delivery."""
    scripts = [p for p in sorted((SKILL / "scripts").glob("*.py")) if not p.name.startswith("test_")]
    code = {p.name: digest(read(p)) for p in scripts}
    version = {"version": read(SKILL / "VERSION").decode().strip(), "scripts_sha256": digest(encode(code))}
    version["preset_sha256"] = wc.preset_hash()
    if (SKILL / ".git").exists():
        repository(SKILL, empty=False)
        version["commit"] = git(SKILL, "rev-parse", "--verify", "HEAD^{commit}").strip()
    return version


def existing(dest, identity, spec, *, preview=False):
    """The saved file list is descriptive, never used to construct paths."""
    if ordinary(dest, missing=True) is None:
        return None
    require(dest.is_dir(), "交付位置已占用。")
    raw = read(dest / SUMMARY, private=True)
    old = decode(raw)
    if preview:
        require(old["schema"] == "thesis-preview/1" and old["snapshot"] == identity and "commit" not in old,
                "已有目录属于其他预览。")
        bound = old.pop("receipt_sha256", None)
        require(bound == digest(encode(old)) and raw == encode(dict(old, receipt_sha256=bound)),
                "已有预览回执发生变化，未覆盖。")
    else:
        require(old["schema"] == "thesis-checkpoint/1" and old["commit"] == identity,
                "已有目录属于其他交付。")
    names = {Path(spec["draft"]).name, Path(spec["docx"]).name}
    found = set(old["outputs"])
    required = set(STATS + DERIVED + REVIEW)
    require(found.issubset(names | required) and required <= found and found & names)
    require(old["mode"] in ("markdown", "word") and
            (Path(spec["docx"]).name in found) == (old["mode"] == "word"))
    expected = found | {SUMMARY}
    # Explicit reading copies are separate, never opened or modified during a normal build.
    if not preview and old["mode"] == "word" and ordinary(dest / "reading", missing=True) is not None:
        require((dest / "reading").is_dir(), "节选阅读副本目录异常。")
        expected.add("reading")
    require({p.name for p in dest.iterdir()} == expected, "已有交付目录包含其他文件。")
    for name in found:
        require(digest(read(dest / name, private=True)) == old["outputs"][name],
                "已有成品发生变化，未覆盖。")
    return raw


def print_inventory(stage, spec, docx_sha256):
    """Record only image dimensions, crop and source identity for an offline print check."""
    audit = decode(read(stage / spec["audit_dir"] / "word_audit.json", private=True))
    require(audit["ok"] and audit["sha256"] == docx_sha256)
    art = audit["artwork"]
    images = []
    for picture in art["images"]:
        public_path(picture["file"])
        row = {k: picture[k] for k in ("item", "file", "format", "sha256", "width_mm", "height_mm")}
        if picture.get("native_chart"):
            row["native_chart"] = True
        if picture.get("crop"):
            row["crop"] = {side: picture["crop"][side] for side in "ltrb"}
        images.append(row)
    require(len(images) == art["embedded"])
    return {"chapters": audit["title_counts"]["chapters"], "embedded": len(images), "images": images}


def editorial_outputs(stage, *, source_manifest=None):
    """Derive all reading aids from the same isolated snapshot as the main document."""
    from overview import outline
    from figure_audit import from_chapters
    from section_notes import documents
    # Already selected. Preserve heading locations from the original source manifest.
    notes = documents(stage, complete=True, source_manifest=source_manifest)
    require(set(notes) == {"notes.md", "notes.json"} and
            all(isinstance(raw, bytes) and raw for raw in notes.values()), "分章笔记输出不完整。")
    return {"outline.md": outline(stage / "manifest.json", complete=True).encode("utf-8"),
            **notes, "figure-notes.json": encode(from_chapters(stage))}


def review_outputs(stage, manifest):
    """Inspect only the captured snapshot. No profile discovery, source excerpts or absolute links."""
    from review import Review
    args = argparse.Namespace(manifest=str(stage / "manifest.json"), chapter=None, source=None,
                              project=True, strict=False)
    report = Review(120).result(args)
    identity = "snapshot" if "snapshot" in manifest else "commit"
    report.update(schema="thesis-review/1", **{identity: manifest[identity]},
                  mode=manifest["mode"], edition=manifest["edition"])
    manifest["review"] = {k: report[k] for k in ("errors", "warnings", "suggestions")}
    return {"review.json":encode(report)}


def upgrade(dest, pending, old, name, content, diagnostics):
    """Preserve the original draft and stats. Restore verified Markdown reports on failure."""
    prior = decode(old)["outputs"]
    saved = {key: read(dest / key, private=True) for key in REVIEW}
    require(all(digest(data) == prior[key] for key, data in saved.items()))
    replaced = []
    write(dest / name, content)
    try:
        for key in REVIEW:
            require(read(dest / key, private=True) == saved[key])
            os.replace(pending / key, dest / key)
            replaced.append(key)
        require(read(dest / SUMMARY, private=True) == old)
        os.replace(pending / SUMMARY, dest / SUMMARY)
    except Exception:
        for key in reversed(replaced):
            if read(dest / key, private=True) == diagnostics[key]:
                write(pending / key, saved[key])
                os.replace(pending / key, dest / key)
        if read(dest / name, private=True) == content:
            (dest / name).unlink()
        raise


def preview_target(root):
    """Preview products must remain local, even before the first commit."""
    require(not git(root, "ls-files", "-z", "--", "build/preview") and
            git(root, "-c", "core.excludesFile=" + os.devnull, "check-ignore", "--no-index", "--",
                "build/preview/", allowed=(0, 1)).strip() == "build/preview/",
            "请确保 build/preview/ 已被 Git 忽略且未跟踪。")


def checkpoint(value, assemble_only=False, *, complete=False, preview=False):
    root = explicit(str(value))
    ordinary(root)
    root = root.resolve(strict=True)
    repository(root, empty=False)
    commit = None
    if not preview:
        commit = git(root, "rev-parse", "--verify", "HEAD^{commit}").strip()
        require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit), "HEAD 尚无提交。")
    base = root / "build"
    build = base / "preview" if preview else base / "complete" if complete else base
    if ordinary(base, missing=True) is not None:
        require(base.is_dir())
        if build != base and ordinary(build, missing=True) is not None:
            require(build.is_dir())
    if preview:
        preview_target(root)
    with TemporaryDirectory(prefix="thesis-") as tmp:
        stage = Path(tmp).resolve()
        source_manifest = bytearray()
        cfg, edition, spec, hashes = snapshot(root, stage, commit, complete=complete,
                                              source_manifest=source_manifest)
        tool = tool_version()
        if preview:
            sealed = dict(inputs=dict(sorted(hashes.items())), tool=tool, complete=complete)
            identity = digest(encode(sealed))
            binding = dict(snapshot=identity)
            schema = "thesis-preview/1"
        else:
            identity = commit
            binding = dict(commit=commit)
            schema = "thesis-checkpoint/1"
        dest = build / identity[:12]
        result = dict(ok=True, **binding, directory=dest.relative_to(root).as_posix(), complete=complete)
        manifest = dict(schema=schema, **binding, edition=edition, inputs=hashes, tool=tool,
                        complete=complete, editorial_scope="selected")

        def verify_disk():
            preview_target(root)
            require(tool_version() == tool and all(digest(disk_input(root, k)) == sha for k, sha in hashes.items()),
                    "预览期间磁盘稿件或技能已变化，请重新预览。")
            if not assemble_only:
                from private_export import templates
                templates(root, cfg)

        def saved():
            return existing(dest, identity, spec, preview=preview)
        key = "draft" if assemble_only else "docx"
        name = Path(spec[key]).name
        require(not {Path(spec[k]).name.casefold() for k in ("draft", "docx")}
                & {SUMMARY, *STATS, *DERIVED, *REVIEW}, "成品名与构建报告冲突。")
        old = saved() if build.exists() else None
        files = {}
        if old is not None:
            previous = decode(old)
            require(all(previous.get(k) == v for k, v in manifest.items()),
                    "本次输入或技能版本与已有交付不一致，未覆盖。")
            files = previous["outputs"]
            hidden = previous["hidden_sections"]
            require(hidden == ([] if complete else list(build_scope.HIDDEN)), "请核对已有交付的隐藏项。")
            result["hidden_sections"] = hidden
            if name in files or assemble_only:
                if previous.get("reference_warnings"):
                    result["reference_warnings"] = previous["reference_warnings"]
                if preview:
                    verify_disk()
                    require(saved() == old, "已有预览发生变化，请保留修改。")
                return dict(result, status="reused", mode=previous["mode"])
            require(Path(spec["draft"]).name in files)
        templates = {} if assemble_only else stage_templates(root, stage, cfg)
        # Run the same source preflight on the captured inputs. Do not retain its raw text.
        from check_project import Check
        preflight = Check(stage / "manifest.json").result(False)
        if not preflight["ok"] and not complete:
            diagnose_appendix(stage, edition)
        require(preflight["ok"], "稿件预检未通过，请检查清单、引用和图件。")
        manifest["warnings"] = preflight["warnings"]
        documents = editorial_outputs(stage, source_manifest=bytes(source_manifest))
        manifest["mode"] = "markdown" if assemble_only else "word"
        diagnostics = review_outputs(stage, manifest)
        if complete or preview:
            documents["notes.md"] = documents["notes.md"].replace(b"](../../", b"](../../../")
        hidden = [] if complete else list(build_scope.HIDDEN)
        require(not old or hidden == result["hidden_sections"], "两次构建的隐藏项不同，未追加。")
        result["hidden_sections"] = manifest["hidden_sections"] = hidden
        report = export(stage, edition, assemble_only)
        if report.get("reference_warnings"):
            manifest["reference_warnings"] = result["reference_warnings"] = report["reference_warnings"]
        stats = {f: read(stage / STATS_DIR / f, private=True) for f in STATS}
        stats.update(documents)
        content = read(stage / spec[key], private=True)
        require(digest(content) == report["sha256" if assemble_only else "docx_sha256"])
        mode = manifest["mode"]
        if old:
            require(files[Path(spec["draft"]).name] == report["draft_sha256"]
                    and all(files[f] == digest(data) for f, data in stats.items()),
                    "新旧统计、提纲、概览、图件说明或合稿不一致，未追加。")
        files.update({f: digest(data) for f, data in stats.items()})
        files[name] = digest(content)
        manifest.update(templates=templates, outputs=files, abstracts=report["abstracts"],
                        counts=decode(stats["chapters.json"])["summary"][edition],
                        draft_sha256=report["sha256" if assemble_only else "draft_sha256"],
                        scope="仅离线装配与统计，未生成 Word。" if assemble_only else
                              "离线 Word 结构、图件和字数核对，未渲染、分页或刷新域。")
        if hidden:
            manifest["scope"] += "已隐藏" + "、".join(hidden) + "。检查、统计、提纲、笔记和图件说明仅覆盖本版内容。"
        else:
            manifest["scope"] += "本次未隐藏章节。"
        files.update({filename: digest(data) for filename, data in diagnostics.items()})
        if not assemble_only:
            manifest["artwork"] = print_inventory(stage, spec, report["docx_sha256"])
        if preview:
            manifest["scope"] = "磁盘预览，非提交交付。" + manifest["scope"]
            manifest["receipt_sha256"] = digest(encode(manifest))
        else:
            require(git(root, "rev-parse", "--verify", "HEAD").strip() == commit,
                    "生成期间 HEAD 有变化，未发布。")
        base.mkdir(exist_ok=True)
        ordinary(base)
        if build != base:
            build.mkdir(exist_ok=True)
            ordinary(build)
        require(saved() == old, "交付目录有变化，未发布。")
        # Inherit the build ACL. Windows temp directories can be owner-only.
        pending = build / (".checkpoint-" + uuid4().hex)
        pending.mkdir()
        try:
            write(pending / SUMMARY, encode(manifest))
            for filename, data in diagnostics.items():
                write(pending / filename, data)
            if not old:
                for filename, data in {**stats, name: content}.items():
                    write(pending / filename, data)
            if preview:
                verify_disk()
                require(saved() == old, "预览目录有变化，未发布。")
            if old:
                upgrade(dest, pending, old, name, content, diagnostics)
            else:
                require(ordinary(dest, missing=True) is None)
                pending.rename(dest)
        finally:
            if ordinary(pending, missing=True) is not None:
                for leaf in (SUMMARY, *STATS, *DERIVED, *REVIEW, name):
                    if ordinary(pending / leaf, missing=True) is not None:
                        (pending / leaf).unlink()
                pending.rmdir()
        require(saved() == encode(manifest))
        return dict(result, status="upgraded" if old else "created", mode=mode)


def publish_index(value):
    """A failed viewer update must not invalidate a completed immutable delivery."""
    try:
        from build_index import publish
        root = explicit(str(value))
        return publish(root)
    except Exception:
        return dict(ok=False, message="本次交付已保留，版本索引未能刷新，请核对入口和索引文件。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--assemble-only", action="store_true")
    parser.add_argument("--complete", action="store_true", help="不隐藏图表目录、符号表、缩略词表和附录")
    parser.add_argument("--preview", action="store_true", help="预览磁盘稿至 build/preview/<快照前12位>，不更新版本索引")
    args = parser.parse_args(argv)
    try:
        result = checkpoint(args.root, args.assemble_only, complete=args.complete, preview=args.preview)
        if not args.preview:
            result["index"] = publish_index(args.root)
    except Refusal as err:
        result = {"ok": False, "error": str(err)}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        result = {"ok": False, "error": "无法核对稿件、模板或已有成品。请检查版本和文件状态。"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
