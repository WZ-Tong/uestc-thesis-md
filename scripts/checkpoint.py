"""Build the committed, anonymized full edition in isolation. Never run Office."""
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
from private_export import (Refusal, TEMPLATE_KEYS, decode, encode, explicit, ordinary,
                            read, relative, require, selected_profiles, write)
from project import SKILL, git, repository
from word_media import image_path

SUMMARY = "checkpoint.json"
STATS = ("chapters.json", "chapters.html")
DERIVED = ("outline.md", "notes.md", "notes.json", "figure-notes.json")
REVIEW = ("review.json", "review.html")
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


def snapshot(root, stage, commit):
    entries = tree(root, commit)
    hashes = {}

    def fetch(files):
        checkout(root, stage, entries, files, hashes)

    fetch(["manifest.json"])
    source = decode(read(stage / "manifest.json"))
    cfg_path = public_path(source["config"])
    require(cfg_path.suffix == ".json" and len(cfg_path.parts) == 1)
    fetch([source["config"]])
    cfg = decode(read(stage / cfg_path))
    require(not any(cfg["cover"].values()), "请先提交封面字段留空的脱敏稿。")
    for key, value in cfg["paths"].items():
        if key == "project_root":
            require(value == ".")
        else:
            public_path(value)
    # Names must come from the same committed bytes as the assembled manuscript.
    require(public_path(source["title"]).suffix.lower() == ".md")
    fetch([source["title"]])
    specs = selected_profiles(source, cfg, None, False, root=stage)
    (edition, spec), = specs.items()
    for name in (spec["draft"], spec["docx"], spec["audit_dir"], *spec["outputs"].values()):
        public_path(name)
    texts = [source["title"], *(v["file"] for v in source["front"].values() if "file" in v),
             *(row["file"] for row in source["body"])]
    require(all(public_path(name).suffix.lower() == ".md" for name in texts))
    fetch(texts)
    if "references_library" in source:
        name = source["references_library"]
        require(public_path(name).suffix == ".json" and name not in hashes)
        fetch([name])
    assets = set()
    folder = (stage / spec["draft"]).parent
    for name in texts:
        file = stage / name
        origin = source_base(source, file)
        text = strip_overview(read(file).decode("utf-8-sig"), name)
        for token in TOKENS.finditer(text):
            if token["image"]:
                target = token["target"].removeprefix("<").removesuffix(">")
                require(not target.startswith("/") and ":" not in target and "\\" not in target)
                asset = Path(os.path.abspath(origin / target))
                require(asset.is_relative_to(folder))
                image_path(None, asset.relative_to(folder).as_posix())
                assets.add(asset.relative_to(stage).as_posix())
    crops = cfg.get("figure_crops")
    if isinstance(crops, str):
        require(public_path(crops).suffix == ".json" and crops not in hashes)
        assets.add(crops)
    fetch(assets)
    return cfg, edition, spec, hashes


def stage_templates(root, stage, cfg):
    folder = public_path(cfg["paths"]["template_dir"])
    tpl = cfg["template"]
    names = [tpl[k] for k in TEMPLATE_KEYS]
    require(len({n.casefold() for n in names}) == 2 and set(names) == set(tpl["sha256"]))
    inputs = {}
    for name in names:
        path = public_path(name)
        require(path.name == name and path.suffix.lower() == ".docx")
        try:
            data = read(root / folder / path, private=True)
        except OSError:
            raise Refusal("缺少本地模板。只需合稿时请显式使用 --assemble-only。") from None
        inputs[name] = digest(data)
        require(inputs[name] == tpl["sha256"][name].lower(), "本地模板与提交的指纹不符。")
        (stage / folder).mkdir(parents=True, exist_ok=True)
        write(stage / folder / path, data)
    return inputs


def export(stage, edition, assemble_only):
    options = ["--assemble-only"] if assemble_only else ["--embed-images", "--strict-cover"]
    cmd = [sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts/export_editions.py"),
           "--manifest", str(stage / "manifest.json"), "--stats-dir", STATS_DIR, *options]
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("THESIS_", "PYTHON", "GIT_"))}
    cp = subprocess.run(cmd, cwd=stage, env=env, stdin=subprocess.DEVNULL, capture_output=True)
    require(not cp.returncode, "隔离导出失败。请核对提交中的清单、源稿、图件与导出设置。")
    return decode(cp.stdout)[edition]


def tool_version():
    """Record the local installation actually used for this delivery."""
    scripts = [p for p in sorted((SKILL / "scripts").glob("*.py")) if not p.name.startswith("test_")]
    code = {p.name: digest(read(p)) for p in scripts}
    version = {"version": read(SKILL / "VERSION").decode().strip(), "scripts_sha256": digest(encode(code))}
    if (SKILL / ".git").exists():
        repository(SKILL, empty=False)
        version["commit"] = git(SKILL, "rev-parse", "--verify", "HEAD^{commit}").strip()
    return version


def existing(dest, commit, spec):
    """The saved file list is descriptive, never used to construct paths."""
    if ordinary(dest, missing=True) is None:
        return None
    require(dest.is_dir(), "交付位置已占用。")
    raw = read(dest / SUMMARY, private=True)
    old = decode(raw)
    require(old["schema"] == "thesis-checkpoint/1" and old["commit"] == commit,
            "已有目录属于其他交付。")
    names = {Path(spec["draft"]).name, Path(spec["docx"]).name}
    found = set(old["outputs"])
    required = set(STATS + DERIVED + REVIEW)
    require(found.issubset(names | required) and required <= found and found & names)
    require(old["mode"] in ("markdown", "word") and
            (Path(spec["docx"]).name in found) == (old["mode"] == "word"))
    expected = found | {SUMMARY}
    # Explicit reading copies are separate, never opened or modified during a normal build.
    if old["mode"] == "word" and ordinary(dest / "reading", missing=True) is not None:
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
        if picture.get("crop"):
            row["crop"] = {side: picture["crop"][side] for side in "ltrb"}
        images.append(row)
    require(len(images) == art["embedded"])
    return {"chapters": audit["title_counts"]["chapters"], "embedded": len(images), "images": images}


def editorial_outputs(stage):
    """Use only the isolated sources. Never refresh a working copy or capture local feedback."""
    from overview import outline
    from figure_audit import from_chapters
    from working_notes import documents
    notes = documents(stage)
    require(set(notes) == {"notes.md", "notes.json"} and
            all(isinstance(raw, bytes) and raw for raw in notes.values()), "全文概览输出不完整。")
    return {"outline.md": outline(stage / "manifest.json").encode("utf-8"),
            **notes, "figure-notes.json": encode(from_chapters(stage))}


def review_outputs(stage, manifest, spec):
    """Inspect only the captured commit. No profile discovery, source excerpts or absolute links."""
    from review import Review
    args = argparse.Namespace(manifest=str(stage / "manifest.json"), chapter=None, source=None,
                              project=True, strict=False)
    report = Review(120).result(args)
    report.update(schema="thesis-review/1", commit=manifest["commit"],
                  mode=manifest["mode"], edition=manifest["edition"])
    manifest["review"] = {k: report[k] for k in ("errors", "warnings", "suggestions")}
    links = [(Path(spec[key]).name, label) for key, label in (("docx", "Word 稿"), ("draft", "合稿"))
             if Path(spec[key]).name in manifest["outputs"]]
    return {"review.json": encode(report), "review.html": review_html(report, links)}


def review_html(report, links):
    from html import escape
    from urllib.parse import quote

    def h(value):
        return escape(str(value), quote=True)

    links = [*links, ("outline.md", "提纲"), ("notes.md", "概述与计划"),
             ("notes.json", "概览明细"), ("figure-notes.json", "图件说明"),
             ("chapters.html", "字数树"), ("chapters.json", "字数明细"),
             ("review.json", "诊断数据"), (SUMMARY, "核验回执")]
    nav = "".join(f'<a href="./{quote(name, safe="")}">{h(label)}</a>' for name, label in links)
    rows = []
    for level, title in (("error", "错误"), ("warning", "警告"), ("suggestion", "建议")):
        issues = [item for item in report["issues"] if item["level"] == level]
        rows.append(f'<section><h2>{title} <small>{len(issues)}</small></h2>')
        if issues:
            rows.append('<table><thead><tr><th>源文件与行号</th><th>检查项</th><th>提示</th></tr></thead><tbody>')
            for item in issues:
                rows.append(f'<tr><td><code>{h(item["file"])}:{h(item["line"])}</code></td>'
                            f'<td>{h(item["code"])}</td><td>{h(item["message"])}</td></tr>')
            rows.append('</tbody></table>')
        else:
            rows.append('<p>本次未检出。</p>')
        rows.append('</section>')
    mode = "已生成 Word 稿" if report["mode"] == "word" else "仅装配，尚未生成 Word 稿"
    scope = "、".join(h(name) for name in report["performed"]) or "无"
    limits = "、".join(h(name) for name in report["skipped"] + report["manual"])
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>分章审阅 · {h(report['commit'][:12])}</title>
<style>
body{{max-width:68rem;margin:auto;padding:2rem 5%;background:#fafaf7;color:#1d313d;
font:16px/1.65 system-ui,sans-serif;overflow-wrap:anywhere}}
h1,h2{{line-height:1.25}}small,code{{color:#425f70}}nav{{display:flex;flex-wrap:wrap;gap:1em}}
a{{color:#035e60;text-underline-offset:.2em}}section{{margin-top:2em}}
table{{border-collapse:collapse;width:100%;background:white}}th,td{{padding:.6em;text-align:left;
vertical-align:top;border-bottom:1px solid #cbd7d7}}th{{background:#e4eeed}}th:first-child{{width:34%}}
</style></head><body><main>
<h1>分章审阅</h1>
<p>提交 <code>{h(report['commit'])}</code> · {h(report['edition'])} · {mode}</p>
<nav>{nav}</nav>
<h2>检查范围</h2>
<p>{scope}。正文与附录共 {len(report['files'])} 份，短节提示阈值为 {h(report['min_han'])} 个汉字。</p>
<p>仍需人工复核的内容包括{limits}。未渲染或刷新域。行号对应此提交中的源文件。</p>
{''.join(rows)}
</main></body></html>
""".encode("utf-8")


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


def checkpoint(value, assemble_only=False):
    root = explicit(str(value))
    ordinary(root)
    root = root.resolve(strict=True)
    repository(root, empty=False)
    commit = git(root, "rev-parse", "--verify", "HEAD^{commit}").strip()
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit), "HEAD 尚无提交。")
    build = root / "build"
    dest = build / commit[:12]
    if ordinary(build, missing=True) is not None:
        require(build.is_dir())
    result = {"ok": True, "commit": commit, "directory": "build/" + commit[:12]}
    with TemporaryDirectory(prefix="thesis-") as tmp:
        stage = Path(tmp).resolve()
        cfg, edition, spec, hashes = snapshot(root, stage, commit)
        manifest = {"schema": "thesis-checkpoint/1", "commit": commit, "edition": edition,
                    "inputs": hashes, "tool": tool_version()}
        key = "draft" if assemble_only else "docx"
        name = Path(spec[key]).name
        require(not {Path(spec[k]).name.casefold() for k in ("draft", "docx")}
                & {SUMMARY, *STATS, *DERIVED, *REVIEW}, "成品名与构建报告冲突。")
        old = existing(dest, commit, spec) if build.exists() else None
        files = {}
        if old is not None:
            previous = decode(old)
            require(all(previous[k] == v for k, v in manifest.items()),
                    "本次输入或技能版本与已有交付不一致，未覆盖。")
            files = previous["outputs"]
            if name in files or assemble_only:
                if previous.get("reference_warnings"):
                    result["reference_warnings"] = previous["reference_warnings"]
                return dict(result, status="reused", mode=previous["mode"])
            require(Path(spec["draft"]).name in files)
        templates = {} if assemble_only else stage_templates(root, stage, cfg)
        # Run the same source preflight on the captured inputs. Do not retain its raw text.
        from check_project import Check
        preflight = Check(stage / "manifest.json").result(False)
        require(preflight["ok"], "提交稿预检未通过，请检查该提交的清单、引用和图件。")
        manifest["warnings"] = preflight["warnings"]
        documents = editorial_outputs(stage)
        report = export(stage, edition, assemble_only)
        if report.get("reference_warnings"):
            manifest["reference_warnings"] = result["reference_warnings"] = report["reference_warnings"]
        stats = {f: read(stage / STATS_DIR / f, private=True) for f in STATS}
        stats.update(documents)
        content = read(stage / spec[key], private=True)
        require(digest(content) == report["sha256" if assemble_only else "docx_sha256"])
        mode = "markdown" if assemble_only else "word"
        if old:
            require(files[Path(spec["draft"]).name] == report["draft_sha256"]
                    and all(files[f] == digest(data) for f, data in stats.items()),
                    "新旧统计、提纲、概览、图件说明或合稿不一致，未追加。")
        files.update({f: digest(data) for f, data in stats.items()})
        files[name] = digest(content)
        manifest.update(mode=mode, templates=templates, outputs=files, abstracts=report["abstracts"],
                        counts=decode(stats["chapters.json"])["summary"][edition],
                        draft_sha256=report["sha256" if assemble_only else "draft_sha256"],
                        scope="仅离线装配与统计，未生成 Word。" if assemble_only else
                              "离线 Word 结构、图件和字数核对，未渲染、分页或刷新域。")
        diagnostics = review_outputs(stage, manifest, spec)
        files.update({filename: digest(data) for filename, data in diagnostics.items()})
        if not assemble_only:
            manifest["artwork"] = print_inventory(stage, spec, report["docx_sha256"])
        require(git(root, "rev-parse", "--verify", "HEAD").strip() == commit,
                "生成期间 HEAD 有变化，未发布。")
        build.mkdir(exist_ok=True)
        ordinary(build)
        require(existing(dest, commit, spec) == old, "交付目录有变化，未发布。")
        # Inherit the build ACL. Windows temp directories can be owner-only.
        pending = build / (".checkpoint-" + uuid4().hex)
        pending.mkdir()
        try:
            write(pending / SUMMARY, encode(manifest))
            for filename, data in diagnostics.items():
                write(pending / filename, data)
            if old:
                upgrade(dest, pending, old, name, content, diagnostics)
            else:
                for filename, data in {**stats, name: content}.items():
                    write(pending / filename, data)
                require(ordinary(dest, missing=True) is None)
                pending.rename(dest)
        finally:
            if ordinary(pending, missing=True) is not None:
                for leaf in (SUMMARY, *STATS, *DERIVED, *REVIEW, name):
                    if ordinary(pending / leaf, missing=True) is not None:
                        (pending / leaf).unlink()
                pending.rmdir()
        require(existing(dest, commit, spec) == encode(manifest))
        return dict(result, status="upgraded" if old else "created", mode=mode)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--assemble-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = checkpoint(args.root, args.assemble_only)
    except Refusal as err:
        result = {"ok": False, "error": str(err)}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        result = {"ok": False, "error": "无法核对提交、模板或已有成品。请检查版本和文件状态。"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
