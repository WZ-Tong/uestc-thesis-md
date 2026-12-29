"""Explicit, repository-local management of the trusted thesis post-commit hook."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys

# The hook starts Python in isolated mode. Never import from the caller's checkout.
SCRIPT = Path(__file__).resolve(strict=True)
if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(SCRIPT.parent))

import word_config as wc
from private_export import Refusal, decode, explicit, ordinary, read, require
from project import SKILL, repository

RETRY = ("提交已完成，自动构建未完成。请核对模板、提交稿和本机技能版本，"
         "再手动运行 checkpoint.py 和 build_index.py。")
BLOCKED = "无法安全核实钩子，请检查仓库、链接、权限和运行环境。"
MODES = ("word", "markdown")


def check_root(root):
    require(ordinary(root) and not root.is_relative_to(SKILL) and not SKILL.is_relative_to(root),
            "请从论文仓库外已安装的可信技能管理钩子。")
    git = Path(shutil.which("git")).resolve(strict=True)
    require(not git.is_relative_to(root), "请使用仓库外的 Git。")
    marker = root / ".git"
    require(stat.S_ISDIR(ordinary(marker).st_mode), "不接管链接工作树或子模块仓库。")
    for item in ("commondir", "worktrees"):
        require(ordinary(marker / item, missing=True) is None, "不接管共享钩子的多工作树仓库。")
    for item in ("config", "config.worktree"):
        info = ordinary(marker / item, missing=True)
        require(info is None or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1))
    repository(root, empty=False)
    # project.git deliberately masks hooks and user config. Query the real effective setting separately.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")
           or k.upper().startswith("GIT_CONFIG_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")
    run = subprocess.run([shutil.which("git"), "--no-pager", "-c", "core.fsmonitor=false",
                          "config", "--includes", "--get-all", "core.hooksPath"],
                         cwd=root, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=12)
    require(run.returncode == 1 and not run.stderr and not run.stdout,
            "发现自定义 core.hooksPath 或无法核实有效配置，不接管钩子。")
    folder = marker / "hooks"
    info = ordinary(folder, missing=True)
    if info is not None:
        require(stat.S_ISDIR(info.st_mode))
        for item in folder.iterdir():
            info = ordinary(item)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
            require(item.name == "post-commit" or item.name.endswith(".sample"),
                    "发现其他钩子，请先由仓库维护者核对。")
    return folder / "post-commit"


def hook_bytes(root, mode):
    python = Path(sys.executable).resolve(strict=True)
    git = Path(shutil.which("git")).resolve(strict=True)
    for path in (python, git, SCRIPT):
        require(not path.is_relative_to(root) and stat.S_ISREG(ordinary(path).st_mode)
                and not any(c in str(path) for c in "\r\n"), "钩子必须使用仓库外的可信程序。")
    require(not any(c in str(root) for c in "\r\n") and mode in MODES)
    command = shlex.join([python.as_posix(), "-I", "-S", "-B", "-X", "utf8", SCRIPT.as_posix(),
                          "_post", "--root", root.as_posix(), "--git-bin", git.parent.as_posix(), "--mode", mode])
    return ("#!/bin/sh\n# uestc-thesis-md local post-commit v1\n" + command +
            " </dev/null || printf '%s\\n' " + shlex.quote(RETRY) + " >&2\nexit 0\n").encode("utf8")


def probe(root):
    path = check_root(root)
    if ordinary(path.parent, missing=True) is None:
        return path, None
    info = ordinary(path, missing=True)
    if info is None:
        return path, None
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 32768,
            "已有 post-commit，无法确认归属。")
    data = read(path, private=True)
    for mode in MODES:
        if data == hook_bytes(root, mode) and os.access(path, os.X_OK):
            return path, mode
    raise Refusal("已有 post-commit 或运行环境已变化。仅管理内容完整、路径匹配的自管钩子。")


def state(root):
    try:
        _, mode = probe(root)
        if mode:
            return dict(state="enabled", mode=mode, reason="已启用，生成 Word。" if mode == "word"
                        else "已启用，仅装配合稿。")
        return dict(state="disabled", mode=None, reason="未启用。")
    except Refusal as exc:
        reason = str(exc)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        reason = BLOCKED
    return dict(state="blocked", mode=None, reason=reason)


def enable(root, mode="word"):
    path, current = probe(root)
    if current:
        require(current == mode, "请先停用，再以新模式启用。")
        return
    manifest = decode(read(root / "manifest.json", private=True))
    require(manifest["config"] == "word_config.json", "请核对本机论文仓库及公开配置。")
    cfg = wc.load(root / "word_config.json")
    require(not any(cfg["cover"].values()), "仅为已脱敏且封面字段留空的可信稿件开启自动构建。")
    data = hook_bytes(root, mode)
    path.parent.mkdir(exist_ok=True)
    ordinary(path.parent)
    with path.open("xb") as f:
        f.write(data)
    require(read(path, private=True) == data)
    path.chmod(0o755)


def disable(root):
    path, current = probe(root)
    if current:
        require(read(path, private=True) == hook_bytes(root, current))
        path.unlink()


def post(root, git_bin, mode):
    """A failure here is advisory. The commit already exists."""
    try:
        require(sys.flags.isolated and sys.flags.no_site and Path.cwd().resolve() == root)
        for key in list(os.environ):
            if key.upper().startswith(("PYTHON", "THESIS_")):
                os.environ.pop(key)
        os.environ.update(PATH=git_bin, NoDefaultCurrentDirectoryInExePath="1",
                          PYTHONNOUSERSITE="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
        os.chdir(SKILL)
        require(probe(root)[1] == mode)
        from checkpoint import checkpoint
        from build_index import publish
        try:
            result = checkpoint(root, assemble_only=mode == "markdown")
        finally:
            index = publish(root)
            print(index["viewer"]["message"], file=sys.stderr)
        print("提交已完成，自动构建", result["mode"], result["directory"], "build/index.html", file=sys.stderr)
        if result.get("cover_notice"):
            print(result["cover_notice"], file=sys.stderr)
        if result["hidden_sections"]:
            print("默认稿已隐藏" + "、".join(result["hidden_sections"])
                  + "。如需完整稿，请用 checkpoint.py --complete 另存。", file=sys.stderr)
    except Exception:
        print(RETRY, file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True, metavar="{enable,disable,status}")
    for action in ("enable", "disable", "status", "_post"):
        cmd = sub.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--root", required=True)
        cmd.add_argument("--json", action="store_true")
        if action == "enable":
            cmd.add_argument("--assemble-only", action="store_true")
        if action == "_post":
            cmd.add_argument("--git-bin", required=True)
            cmd.add_argument("--mode", choices=MODES, required=True)
    args = parser.parse_args(argv)
    try:
        root = explicit(args.root)
        if args.action == "_post":
            post(root, args.git_bin, args.mode)
            return 0
        if args.action == "enable":
            enable(root, "markdown" if args.assemble_only else "word")
        elif args.action == "disable":
            disable(root)
        result = state(root)
        result["ok"] = args.action == "status" or result["state"] != "blocked"
    except Refusal as exc:
        result = dict(ok=False, state="blocked", mode=None, reason=str(exc))
    except (OSError, KeyError, AttributeError, ValueError, TypeError, subprocess.SubprocessError):
        result = dict(ok=False, state="blocked", mode=None, reason=BLOCKED)
    print(json.dumps(result, ensure_ascii=False) if args.json else result["reason"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
