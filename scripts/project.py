"""Inspect the manuscript root, or populate a new one using public starter inputs."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from contextlib import ExitStack

from private_export import Refusal, decode, encode, explicit, ordinary, read, relative, require


SKILL = Path(__file__).resolve().parents[1]
STARTER = SKILL / "assets/starter"
RESOURCES = SKILL / "assets/project"
ENTRY = "README.md"
MANIFEST = "manifest.json"
TURN = Path("turn01")


def git(root, *args, allowed=(0,)):
    """Invoke only built-in read operations, with no parent discovery or lazy fetch."""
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
        require(run.returncode in allowed and not run.stderr,
                "Git 状态无法核实，请检查仓库后重试。")
        return run.stdout.decode("utf-8")
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise Refusal("无法读取 Git 状态。") from None


def repository(root, *, empty):
    """A .git marker alone proves neither ownership of the worktree nor emptiness."""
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


def last_turn(root):
    """Match local lightweight and annotated tags in the order of HEAD's first-parent chain."""
    try:
        refs = git(root, "for-each-ref", "--format=%(refname) %(objectname) %(*objectname)",
                   "refs/tags/thesis-turn-*")
        by_commit = {}
        for row in refs.splitlines():
            ref, direct, peeled = row.split(" ", 2)
            match = re.fullmatch(r"refs/tags/(thesis-turn-([1-9][0-9]*))", ref)
            if match:
                by_commit.setdefault(peeled or direct, []).append(match)
        if not by_commit:
            return None
        chain = git(root, "rev-list", "--first-parent", "HEAD", "--")
    except Refusal:
        return None
    for commit in chain.splitlines():
        if tags := by_commit.get(commit):
            require(len(tags) == 1, "同一提交有多个收轮标签，无法确认最近轮次。请人工核对。")
            tag, number = tags[0].groups()
            return {"number": int(number), "tag": tag, "commit": commit}
    return None


def layout(root, mode, reason, manifest=None, closing=None):
    return dict(mode=mode, reason=reason, entry=ENTRY if (root / ENTRY).is_file() else None,
                manifest=manifest, last_turn=closing)


def detect(root, initializing=False, mode="auto"):
    """Look only at immediate names and types. No document tells us which round is active."""
    names = {p.name for p in root.iterdir()} if root.exists() else set()
    if initializing:
        require(not names - {".git"}, "目录非空。请新建工作目录，不会覆盖或合并已有文件。")
    if ENTRY in names:
        require(stat.S_ISREG(ordinary(root / ENTRY).st_mode), "根入口必须是普通文件。")
    turns = [n for n in names if re.fullmatch(r"turn[0-9]+", n)]
    if turns:
        require(MANIFEST not in names and all(stat.S_ISDIR(ordinary(root / n).st_mode) for n in turns),
                "轮目录与根清单混用或目录类型无效，请人工确认。")
        return layout(root, "folders", "已有轮目录，当前工作稿请按根入口确认，不按编号推断。")
    repo = ".git" in names
    if repo:
        marker = ordinary(root / ".git")
        require(stat.S_ISDIR(marker.st_mode) or stat.S_ISREG(marker.st_mode), "Git 标记无效。")
        repository(root, empty=names == {".git"})
    if MANIFEST in names:
        require(stat.S_ISREG(ordinary(root / MANIFEST).st_mode), "根清单必须是普通文件。")
        if repo:
            closing = last_turn(root)
            reason = "根清单与独立 Git 工作树同级。"
            if not closing:
                reason += "未核实本地第一父链上的收轮标签，请查看根入口。"
            return layout(root, "git", reason, MANIFEST, closing)
        return layout(root, "single", "已有单目录清单，沿用现有工作源。", MANIFEST)
    require(not names - {".git"}, "未发现明确的轮目录或根清单，请人工确认。")
    require(mode != "git" or repo, "Git 模式要求已有独立空仓库，不自动创建仓库。")
    if repo and mode != "folders":
        return layout(root, "git", "已确认是独立空 Git 工作树，可在根目录建稿。")
    return layout(root, "folders", "新建或空目录，使用分轮文件夹。")


def starter(folders):
    """Collect just the named public inputs. Never walk or clone an example tree."""
    work = TURN / "work" if folders else Path(".")
    templates = Path("shared/templates" if folders else "templates")
    data = read(STARTER / MANIFEST, private=True)
    manifest = decode(data)
    config = relative(manifest["config"])
    config_bytes = read(STARTER / config, private=True)
    if folders:
        cfg = decode(config_bytes)
        cfg["paths"]["template_dir"] = os.path.relpath(templates, work).replace("\\", "/")
        config_bytes = encode(cfg)
    inputs = [manifest["title"], "materials/figures.json"]
    inputs.extend(item["file"] for item in manifest["front"].values() if "file" in item)
    inputs.extend(item["file"] for item in manifest["body"])
    files = {work / MANIFEST: data, work / config: config_bytes}
    for item in inputs:
        path = relative(item)
        require(path == Path("materials/figures.json") or
                (path.parts[0] == "thesis" and path.suffix == ".md"), "起步文件类型异常。")
        files[work / path] = read(STARTER / path, private=True)

    def page(name, **values):
        return read(RESOURCES / name, private=True).decode("utf-8").format(**values)

    root_page = page("root.md.in", manifest=(work / MANIFEST).as_posix(),
                     config=(work / config).as_posix(), templates=templates.as_posix(),
                     next_step=(TURN / ENTRY).as_posix() if folders else "")
    base = work.relative_to(TURN) if folders else work
    first = next(row["file"] for row in manifest["body"] if row["kind"] == "chapter")
    cycle = page("turn.md.in", chapter=(base / relative(first)).as_posix())
    if folders:
        files[TURN / ENTRY] = ("# 第 1 轮\n\n" + cycle).encode()
    else:
        root_page += "\n" + cycle + "\n" + page("git.md.in")
    files[Path(ENTRY)] = root_page.encode()
    files[Path(".gitignore")] = read(RESOURCES / "gitignore.in", private=True)
    return files, templates, (work / MANIFEST).as_posix()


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


def initialize(root, info):
    files, templates, manifest = starter(info["mode"] == "folders")
    dirs = {templates, *templates.parents}
    for path in files:
        dirs.update(path.parents)
    with ExitStack() as cleanup:
        for rel in sorted(dirs, key=lambda p: len(p.parts)):
            target = root / rel
            if target == root and target.exists():
                ordinary(target)
                continue
            ordinary(target.parent)
            target.mkdir()
            cleanup.callback(undo, target, ordinary(target))
        for name, data in files.items():
            target = root / name
            ordinary(target.parent)
            with target.open("xb") as handle:
                cleanup.callback(undo, target, os.fstat(handle.fileno()))
                handle.write(data)
        cleanup.pop_all()
    return layout(root, info["mode"], "已创建公开示例和接手说明。首次写作前请替换示例内容。", manifest)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = cli.add_subparsers(dest="action", required=True)
    for name in ("inspect", "init"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--root", required=True, help="论文根目录")
        sub.add_argument("--json", action="store_true")
        if name == "init":
            sub.add_argument("--mode", choices=("auto", "folders", "git"), default="auto")
    args = cli.parse_args(argv)
    creating = args.action == "init"
    report = dict(ok=False, action=args.action, mode="unknown", entry=None, manifest=None, last_turn=None)
    try:
        root = explicit(args.root)
        require(root.parent != root and ".git" not in [s.lower() for s in root.parts])
        ordinary(root.parent)
        state = ordinary(root, missing=True)
        require(state is None or stat.S_ISDIR(state.st_mode), "论文根须为目录。")
        root = root.resolve()
        require(not root.is_relative_to(SKILL), "请在技能安装目录之外使用论文根。")
        info = detect(root, creating, getattr(args, "mode", "auto"))
        report.update(initialize(root, info) if creating else info)
        report["ok"] = True
    except Refusal as exc:
        report["reason"] = str(exc)
    except (OSError, ValueError, KeyError, TypeError):
        report["reason"] = "无法核对目录或起步文件，请检查路径、权限及是否有并发改动。"
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        label = {"folders": "按轮分目录", "git": "Git 工作树", "single": "已有单目录", "unknown": "无法确认"}
        print(f'{label[report["mode"]]}（{report["mode"]}）', report["reason"])
        if report["entry"]:
            print("接手入口", report["entry"])
        if report["manifest"]:
            print("工作清单", report["manifest"])
        if record := report["last_turn"]:
            print("最近收轮", record["number"], record["tag"], record["commit"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
