"""Inspect a Git manuscript or initialize a repository with public starter files."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from contextlib import ExitStack
import sys

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require


SKILL = Path(__file__).resolve().parents[1]
STARTER = SKILL / "assets/starter"
RESOURCES = SKILL / "assets/project"
ENTRY = "README.md"
HANDOFF = "HANDOFF.md"
MANIFEST = "manifest.json"


def git(root, *args, allowed=(0,)):
    """Run Git locally, without parent discovery, hooks, ambient overrides or lazy fetch."""
    executable = shutil.which("git")
    require(executable, "未找到 Git，无法确认仓库。")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CEILING_DIRECTORIES=str(root.parent), GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_REPLACE_OBJECTS="1")
    command = [executable, "--no-pager", "-c", "core.fsmonitor=false",
               "-c", "core.hooksPath=" + os.devnull, "-c", "log.showSignature=false", *args]
    try:
        run = subprocess.run(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=15)
        # Git can still read its default XDG ignore file with global config disabled.
        # Retry only a successful status whose sole warning is this file's denied ACL.
        if (args[:1] == ("status",) and run.returncode == 0 and run.stderr and all(
                re.fullmatch(rb"warning: unable to access '[^\r\n]*[/\\]git[/\\]ignore': Permission denied", line)
                for line in run.stderr.splitlines())):
            return git(root, "-c", "core.excludesFile="+os.devnull, *args, allowed=allowed)
        require(run.returncode in allowed and not run.stderr,
                "Git 状态无法核实，请检查仓库后重试。")
        return run.stdout.decode("utf-8")
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise Refusal("无法读取 Git 状态。") from None


def repository(root, *, empty):
    """A .git marker alone proves neither ownership of the worktree nor emptiness."""
    marker = ordinary(root / ".git")
    require(stat.S_ISDIR(marker.st_mode) or (not empty and stat.S_ISREG(marker.st_mode)),
            "请使用独立的 Git 工作树根目录。")
    lines = git(root, "rev-parse", "--is-inside-work-tree", "--is-bare-repository",
                "--show-toplevel").splitlines()
    require(len(lines) == 3 and lines[:2] == ["true", "false"]
            and Path(lines[2]).resolve(strict=True) == root, "所选目录并非独立 Git 工作树根。")
    if empty:
        git(root, "symbolic-ref", "--quiet", "HEAD")
        git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed=(1,))
        require(not git(root, "for-each-ref", "--count=1", "--format=%(objectname)")
                and not git(root, "ls-files", "--cached", "--stage", "-z")
                and git(root, "config", "--bool", "--get", "core.sparseCheckout",
                        allowed=(0, 1)).strip() in {"", "false"},
                "仓库已有引用、暂存内容或稀疏检出，不能初始化。")


VERSION = r"[vV]?[0-9][A-Za-z0-9]*(?:[._-][A-Za-z0-9]+)*"
MARKER = re.compile(r"thesis-(?:(turn)-([1-9][0-9]*)|(baseline|version)-("+VERSION+r"))")


def last_markers(root):
    """Nearest local tags by kind on HEAD's first-parent chain. Never read tag messages."""
    result = dict(last_turn=None, last_baseline=None, last_version=None)
    try:
        refs = git(root, "for-each-ref", "--format=%(refname) %(objectname) %(*objectname)",
                   "refs/tags/thesis-turn-*", "refs/tags/thesis-baseline-*", "refs/tags/thesis-version-*")
        by_commit = {}
        for row in refs.splitlines():
            ref, direct, peeled = row.split(" ", 2)
            tag = ref.removeprefix("refs/tags/")
            match = MARKER.fullmatch(tag)
            if not match:
                continue
            kind = "last_" + (match[1] or match[3])
            info = dict(number=int(match[2])) if match[1] else dict(version=match[4])
            commit = peeled or direct
            by_commit.setdefault(commit, {}).setdefault(kind, []).append(dict(info, tag=tag, commit=commit))
        if not by_commit:
            return result
        chain = git(root, "rev-list", "--first-parent", "HEAD", "--")
    except Refusal:
        return result
    for commit in chain.splitlines():
        for kind, entries in by_commit.get(commit, {}).items():
            if result[kind] is not None:
                continue
            if kind == "last_turn":
                require(len(entries) == 1, "同一提交有多个收轮标签，无法确认最近轮次。请人工核对。")
            # Multiple names on one snapshot are aliases, never additional closed turns.
            result[kind] = entries[0]
            if len(entries) > 1:
                result[kind]["aliases"] = [item["tag"] for item in entries[1:]]
        if all(result.values()):
            break
    return result


def last_turn(root):
    return last_markers(root)["last_turn"]


def layout(root, reason, manifest=None, markers=None):
    return dict(mode="git", reason=reason, entry=ENTRY if (root / ENTRY).is_file() else None,
                handoff=HANDOFF if (root / HANDOFF).is_file() else None, manifest=manifest,
                **(markers or dict(last_turn=None, last_baseline=None, last_version=None)))


def detect(root):
    """Inspect Git metadata and immediate names only. Never open manuscript files."""
    require(root.is_dir(), "工作目录不存在。请核对路径，新建工程请用 init。")
    names = {p.name for p in root.iterdir()}
    require(".git" in names, "未发现独立 Git 仓库。请核对工作根，新建工程请用 init。")
    empty = names == {".git"}
    repository(root, empty=empty)
    if empty:
        return layout(root, "已确认是独立空 Git 工作树，可在根目录建稿。")
    for note in (ENTRY, HANDOFF):
        if note in names:
            require(stat.S_ISREG(ordinary(root / note).st_mode), "入口和交接页必须是普通文件。")
    require(MANIFEST in names and stat.S_ISREG(ordinary(root / MANIFEST).st_mode),
            "请确认仓库根目录中有普通文件 manifest.json。")
    markers = last_markers(root)
    reason = "根清单与独立 Git 工作树同级。"
    if not markers["last_turn"]:
        reason += "未核实本地第一父链上的收轮标签，请查看根入口。"
    return layout(root, reason, MANIFEST, markers)


def starter():
    """Collect just the named public inputs. Never walk or clone an example tree."""
    data = read(STARTER / MANIFEST, private=True)
    manifest = decode(data)
    config = relative(manifest["config"])
    require(config == Path("word_config.json"), "起步配置路径异常。")
    options = decode(read(STARTER / config, private=True))
    options["paths"]["docx"] = "build/{title}.docx"
    options["paths"]["template_dir"] = "source/templates"
    files = {config: encode(options)}
    inputs = [manifest["title"]]
    inputs.extend(item["file"] for item in manifest["front"].values() if "file" in item)
    inputs.extend(item["file"] for item in manifest["body"])
    for item in inputs:
        path = relative(item)
        require(path.parts[0] in {"frontmatter", "chapters", "appendices", "backmatter"}
                and path.suffix == ".md", "起步文件类型异常。")
        files[Path("source") / path] = read(STARTER / path, private=True)
    manifest["title"] = "source/" + manifest["title"]
    for row in [*manifest["front"].values(), *manifest["body"]]:
        if "file" in row:
            row["file"] = "source/" + row["file"]
    files[Path(MANIFEST)] = encode(manifest)
    library = relative(manifest["references_library"])
    require(library == Path("references/metadata.json"))
    files[library] = read(STARTER / library, private=True)

    first = next(row["file"] for row in manifest["body"] if row["kind"] == "chapter")
    def page(*names):
        parts = [read(RESOURCES / name, private=True).decode("utf-8").rstrip() for name in names]
        return ("\n\n".join(parts).replace("{chapter}", first)+"\n").encode("utf8")

    files[Path(ENTRY)] = page("root.md.in")
    files[Path(HANDOFF)] = page("turn.md.in", "git.md.in")
    for name in ("gitignore", "gitattributes"):
        files[Path("." + name)] = read(RESOURCES / (name + ".in"), private=True)
    return files


def undo(path, created):
    """Rollback only objects we created, never delete a directory recursively."""
    try:
        if os.path.samestat(ordinary(path), created):
            if stat.S_ISDIR(created.st_mode):
                path.rmdir()
            else:
                path.unlink()
    except (OSError, Refusal):
        pass


def notes_state(root):
    """Expose only the fixed, read-only working-note status. Never include note text."""
    from working_notes import state
    try:
        data = state(root)
        return {key: data.get(key) for key in ("state", "edited", "feedback", "overview",
                                                "source_changed", "message")}
    except (Refusal, OSError, ValueError, TypeError, KeyError, AttributeError):
        return dict(state="invalid", edited=None, feedback=None, overview="source/overview.md",
                    source_changed=None, message="无法核实批注状态，请先检查工作源。")


def notes_notice(notes):
    feedback = {True: "已存在", False: "未发现", None: "状态未核实"}[notes["feedback"]]
    alert = "请先核对批注　" if notes["state"] != "current" or notes["feedback"] else ""
    return f"{alert}source/overview.md　{notes['message']}　source/feedback.md　{feedback}"


def initialize(root, *, auto_build=False):
    files = starter()
    dirs = {Path("source/templates"), Path("figures"), Path("build")}
    for path in files:
        dirs.update(path.parents)
    dirs.discard(Path("."))
    with ExitStack() as cleanup:
        if not root.exists():
            ordinary(root.parent)
            root.mkdir()
            cleanup.callback(undo, root, ordinary(root))
        ordinary(root)
        names = {p.name for p in root.iterdir()}
        require(not names - {".git"}, "目录非空。请新建工作目录，不会覆盖或合并已有文件。")
        if not names:
            # Reserve the marker exclusively. Never reinitialize a concurrent repository.
            marker = root / ".git"
            marker.mkdir()
            cleanup.callback(undo, marker, ordinary(marker))
            git(root, "init", "--quiet", "--template=", ".")
        repository(root, empty=True)
        for rel in sorted(dirs, key=lambda p: len(p.parts)):
            target = root / rel
            ordinary(target.parent)
            target.mkdir()
            cleanup.callback(undo, target, ordinary(target))
        for name, data in files.items():
            target = root / name
            ordinary(target.parent)
            with target.open("xb") as handle:
                cleanup.callback(undo, target, os.fstat(handle.fileno()))
                handle.write(data)
        from working_notes import refresh
        from build_index import publish
        require(refresh(root)["refreshed"], "未能在新工程生成可编辑概览，请检查现有批注。")
        for generated in ("source/overview.md", "build/notes-base.md", "build/notes-base.json"):
            cleanup.callback(undo, root / generated, ordinary(root / generated))
        publish(root)
        for generated in ("build/index.html", "build/index.json"):
            cleanup.callback(undo, root / generated, ordinary(root / generated))
        if auto_build:
            from auto_build import enable
            enable(root)
        cleanup.pop_all()
    return layout(root, "已在 Git 仓库根创建公开示例和接手说明。首次写作前请替换示例内容。", MANIFEST)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for name in ("inspect", "init"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--root", required=True, help="论文根目录")
        sub.add_argument("--json", action="store_true")
        if name == "init":
            sub.add_argument("--auto-build", action="store_true", help="仅为获准、可信、脱敏的本地仓库启用提交后自动构建")
    args = cli.parse_args(argv)
    creating = args.action == "init"
    report = dict(ok=False, action=args.action, mode="unknown", entry=None, handoff=None,
                  manifest=None, last_turn=None, last_baseline=None, last_version=None)
    try:
        root = explicit(args.root)
        require(root.parent != root and ".git" not in [s.lower() for s in root.parts])
        ordinary(root.parent)
        state = ordinary(root, missing=True)
        require(state is None or stat.S_ISDIR(state.st_mode), "论文根须为目录。")
        root = root.resolve()
        require(not root.is_relative_to(SKILL), "请在技能安装目录之外使用论文根。")
        from auto_build import state as hook_state
        report.update(initialize(root, auto_build=args.auto_build) if creating else detect(root))
        report["working_notes"] = notes_state(root)
        report["auto_build"] = hook_state(root)
        report["ok"] = True
    except Refusal as exc:
        report["reason"] = str(exc)
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.SubprocessError):
        report["reason"] = "无法核对目录或起步文件，请检查路径、权限及是否有并发改动。"
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        label = {"git": "Git 工作树", "unknown": "无法确认"}
        print(f'{label[report["mode"]]}（{report["mode"]}）', report["reason"])
        if "working_notes" in report:
            print(notes_notice(report["working_notes"]))
            if creating:
                print("版本首页 build/index.html　数据 build/index.json")
        if "auto_build" in report:
            print("自动构建", report["auto_build"]["reason"])
        if report["entry"]:
            print("接手入口", report["entry"])
        if report["handoff"]:
            print("写作交接", report["handoff"])
        if report["manifest"]:
            print("工作清单", report["manifest"])
        for key, label in (("last_baseline", "最近迁入基线"), ("last_version", "最近轮内版本")):
            if snapshot := report[key]:
                print(label, snapshot["tag"], snapshot["commit"])
        if record := report["last_turn"]:
            print("最近收轮", record["number"], record["tag"], record["commit"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
