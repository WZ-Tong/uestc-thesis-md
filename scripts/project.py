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

import word_config as wc
from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require


SKILL = Path(__file__).resolve().parents[1]
STARTER = SKILL / "assets/starter"
RESOURCES = SKILL / "assets/project"
ENTRY = "README.md"
HANDOFF = "HANDOFF.md"
MANIFEST = "manifest.json"
DEGREES = ("academic", "professional", "professional-field")
DEGREE_HELP = "请先确认模板并指定 --degree：academic 学术学位，professional 专业学位不设领域，professional-field 专业学位设领域。"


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


VERSION_TAG = re.compile(r"(?:0|[1-9][0-9]{0,3})(?:\.[0-9]{1,4}){0,2}[a-zA-Z]?")


def profile_protection(root):
    """Probe one fixed repository path via metadata only, without locating or opening profiles."""
    try:
        name = "profile.json"
        pathspec = ":(top,icase,literal)" + name
        tracked = bool(git(root, "ls-files", "--cached", "-z", "--", pathspec))
        staged = bool(git(root, "diff", "--cached", "--name-only", "--no-ext-diff",
                          "--no-textconv", "--no-renames", "-z", "--", pathspec))
        rule = git(root, "-c", "core.excludesFile=" + os.devnull, "check-ignore", "--verbose",
                   "--no-index", "--", name, allowed=(0, 1))
        # Verbose check-ignore also returns negations. A local info/exclude is not portable.
        ignored = bool(re.fullmatch(r"\.gitignore:[0-9]+:(?!\!)[^\n]+\tprofile\.json\r?\n?", rule))
    except (OSError, Refusal, ValueError):
        return dict(state="unverified", ignored=None, tracked=None, staged=None,
                    message="无法核对 profile.json 的项目忽略和跟踪状态，请在提交前手动核查。")
    if tracked:
        state = "tracked"
        action = "已暂存" if staged else "已跟踪"
        message = f"profile.json {action}。请暂停提交和推送，保留本机资料，核对索引与历史并解除跟踪。"
    elif staged:
        state = "removal"
        message = "已暂存移除 profile.json。请核对本机资料是否保留，并检查历史中是否含个人信息。"
    elif ignored:
        state = "protected"
        message = "根目录 .gitignore 已忽略 profile.json，当前未跟踪。"
    else:
        state = "not_ignored"
        message = "项目缺少有效的档案忽略规则。"
    if not ignored:
        message += "请在仓库根 .gitignore 中加入 /profile.json，核对生效后再存放项目级资料。"
    return dict(state=state, ignored=ignored, tracked=tracked, staged=staged, message=message)


def version_tags(root):
    """Group short local version labels by target without reading their annotations."""
    by_commit = {}
    rows = git(root, "for-each-ref", "--sort=refname", "--format=%(refname) %(objectname) %(*objectname)",
               "refs/tags/[0-9]*")
    for row in rows.splitlines():
        ref, direct, peeled = row.split(" ", 2)
        tag = ref.removeprefix("refs/tags/")
        if VERSION_TAG.fullmatch(tag):
            by_commit.setdefault(peeled or direct, []).append(tag)
    return by_commit


def last_version(root):
    """Return the nearest labelled first-parent commit. Tags never determine the writing round."""
    tags = version_tags(root)
    if tags and git(root, "rev-parse", "--verify", "--quiet", "HEAD", allowed=(0, 1)).strip():
        for commit in git(root, "rev-list", "--first-parent", "HEAD", "--").splitlines():
            if names := tags.get(commit):
                item = dict(version=names[0], tag=names[0], commit=commit)
                if len(names) > 1:
                    item["aliases"] = names[1:]
                return item
    return None


def version_notice(snapshot):
    if not snapshot:
        return "最近可见版本　暂无版本号标签"
    names = [snapshot["tag"], *snapshot.get("aliases", [])]
    return f"最近可见版本　{'、'.join(names)}　{snapshot['commit']}"


def layout(root, reason, manifest=None, version=None):
    return dict(mode="git", reason=reason, entry=ENTRY if (root / ENTRY).is_file() else None,
                handoff=HANDOFF if (root / HANDOFF).is_file() else None, manifest=manifest,
                last_version=version)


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
    return layout(root, "根清单与独立 Git 工作树同级。", MANIFEST, last_version(root))


def starter(degree):
    """Collect just the named public inputs. Never walk or clone an example tree."""
    data = read(STARTER / MANIFEST, private=True)
    manifest = decode(data)
    config = relative(manifest["config"])
    require(config == Path("word_config.json"), "起步配置路径异常。")
    require(degree in DEGREES, DEGREE_HELP)
    if degree == "academic":
        options = wc.load(STARTER / config)
    else:
        options = wc.expand({"preset": wc.PROFESSIONAL,
                             "include_professional_field": degree == "professional-field"}, None)
    options["paths"]["docx"] = "build/{title}.docx"
    from private_export import EXAMPLE, example_profile
    files = {relative(name): encode(value) for name, value in wc.split(options).items()}
    files[EXAMPLE] = example_profile(options)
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

    from build_index import viewer_template
    files[Path("build/index.html")] = viewer_template()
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


def initialize(root, *, degree, auto_build=False):
    files = starter(degree)
    dirs = {Path("figures"), Path("build")}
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
        from build_index import publish
        publish(root)
        for generated in ("build/index.json", "build/data.js"):
            cleanup.callback(undo, root / generated, ordinary(root / generated))
        if auto_build:
            from auto_build import enable
            enable(root)
        cleanup.pop_all()
    return layout(root, "已在 Git 仓库根创建公开示例和接手说明。build/profile.example.json 仅含虚构值。填写个人档案时请替换所有【示例】值，可选项可留空。", MANIFEST)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for name in ("inspect", "init"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--root", required=True, help="论文根目录")
        sub.add_argument("--json", action="store_true")
        if name == "init":
            sub.add_argument("--degree", choices=DEGREES, required=True, help=DEGREE_HELP)
            sub.add_argument("--auto-build", action="store_true", help="仅为获准、可信、脱敏的本地仓库启用提交后自动构建")
    args = cli.parse_args(argv)
    creating = args.action == "init"
    report = dict(ok=False, action=args.action, mode="unknown", entry=None, handoff=None,
                  manifest=None, last_version=None)
    try:
        root = explicit(args.root)
        require(root.parent != root and ".git" not in [s.lower() for s in root.parts])
        ordinary(root.parent)
        state = ordinary(root, missing=True)
        require(state is None or stat.S_ISDIR(state.st_mode), "论文根须为目录。")
        root = root.resolve()
        require(not root.is_relative_to(SKILL), "请在技能安装目录之外使用论文根。")
        from auto_build import state as hook_state
        report.update(initialize(root, auto_build=args.auto_build, degree=args.degree) if creating else detect(root))
        if creating:
            report["degree"] = args.degree
        from build_index import viewer_status
        report["viewer"] = viewer_status(root)
        report["profile_protection"] = profile_protection(root)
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
        if creating and report["ok"]:
            print("版本首页 build/index.html　数据 build/index.json")
        if "profile_protection" in report:
            print(report["profile_protection"]["message"])
        if "viewer" in report:
            print(report["viewer"]["message"])
        if "auto_build" in report:
            print("自动构建", report["auto_build"]["reason"])
        if report["entry"]:
            print("接手入口", report["entry"])
        if report["handoff"]:
            print("写作交接", report["handoff"])
        if report["manifest"]:
            print("工作清单", report["manifest"])
        if report["ok"]:
            print(version_notice(report["last_version"]))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
