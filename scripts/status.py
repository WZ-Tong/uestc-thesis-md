"""Read local Git metadata and a matching public checkpoint receipt, never update the project."""
import argparse
import json
import re
import stat
import sys
from pathlib import Path

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from private_export import Refusal, decode, explicit, ordinary, read, relative, require
from project import git, last_markers, notes_notice, notes_state, repository


RELATIONS = {"unborn": "尚无提交", "detached": "分离 HEAD", "no_upstream": "未配置上游",
             "upstream_missing": "本机缺少上游引用", "equal": "与缓存上游一致",
             "ahead": "领先缓存上游", "behind": "落后缓存上游", "diverged": "与缓存上游分叉"}
LIMIT = 20


def receipt(root, head):
    empty = {"mode": None, "counts": None, "warnings": None, "review": None}
    if not head:
        return dict(empty, state="no_commit")
    base = root / "build" / head[:12]
    try:
        for item in (base.parent, base):
            if ordinary(item, missing=True) is None:
                return dict(empty, state="missing")
            require(item.is_dir())
        file = base / "checkpoint.json"
        require(ordinary(file).st_size <= 16 * 1024 * 1024)
        data = decode(read(file, private=True))
        require(data["schema"] == "thesis-checkpoint/1" and data["commit"] == head)
        mode = data["mode"]
        require(mode in ("markdown", "word"))
        outputs = data["outputs"]
        stats = "chapters.html" if "chapters.html" in outputs else "index.html"
        auxiliary = {stats, "chapters.json", "review.html", "review.json"}
        if {"notes.md", "notes.json"} & outputs.keys():
            auxiliary.update(("notes.md", "notes.json"))
        derived = {"outline.md", "figure-notes.json"}
        if derived & outputs.keys():
            auxiliary.update(derived)
        review = {k: data["review"][k] for k in ("errors", "warnings", "suggestions")}
        require(all(type(v) is int and v >= 0 for v in review.values()))
        require(auxiliary <= outputs.keys() and len(outputs) - len(auxiliary) in (1, 2))
        docs = []
        for name, digest in outputs.items():
            path = relative(name)
            require(path.name == name and re.fullmatch("[a-f0-9]{64}", digest))
            if name not in auxiliary:
                docs.append(path.suffix.lower())
            info = ordinary(base / path)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size)
        require(docs == [".md"] if mode == "markdown" else
                docs == [".docx"] or sorted(docs) == [".docx", ".md"])
        counts = {k: data["counts"][k]["prose_han"] for k in ("chapter", "appendix")
                  if k in data["counts"]}
        require("chapter" in counts and all(type(n) is int and n >= 0 for n in counts.values()))
        warning = data.get("warnings")
        return dict(state="present", mode=mode, directory="build/" + head[:12], counts=counts,
                    warnings=warning if type(warning) is int and warning >= 0 else None,
                    review=review, outline="outline.md" in outputs, verification="receipt_and_presence_only")
    except (ValueError, TypeError, AttributeError, KeyError, OSError, Refusal):
        return dict(empty, state="invalid")


def requests(root, tip, exclude):
    if not tip or tip == exclude:
        return [], False
    revisions = [tip] + (["^" + exclude] if exclude else [])
    commits = git(root, "rev-list", "--max-count=" + str(LIMIT + 1), "--extended-regexp",
                  "--grep=^thesis-request:[[:blank:]]*[^[:space:]]", *revisions, "--").splitlines()
    return commits[:LIMIT], len(commits) > LIMIT


def changes(root):
    records = git(root, "status", "--porcelain=v2", "-z", "--no-renames", "--untracked-files=all",
                  "--ignore-submodules=none").split("\0")
    counts = dict(staged=0, unstaged=0, untracked=0, conflicts=0)
    for row in records:
        if row.startswith("1 "):
            counts["staged"] += row[2] != "."
            counts["unstaged"] += row[3] != "."
        elif row.startswith("u "):
            counts["conflicts"] += 1
        elif row.startswith("? "):
            counts["untracked"] += 1
    return counts


def resolve(root, ref):
    return git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}", allowed=(0, 1)).strip() or None


def status(value):
    root = explicit(str(value))
    ordinary(root)
    root = root.resolve(strict=True)
    repository(root, empty=False)
    head = resolve(root, "HEAD")
    ref = git(root, "symbolic-ref", "-q", "HEAD", allowed=(0, 1)).strip()
    branch = ref.removeprefix("refs/heads/") or None
    upstream = None
    upstream_head = None
    ahead = behind = None
    relation = "unborn" if not head else "detached" if not ref else "no_upstream"
    if head and ref:
        upstream = git(root, "for-each-ref", "--format=%(upstream)", ref).strip() or None
        if upstream:
            upstream_head = resolve(root, upstream)
            relation = "upstream_missing"
            if upstream_head:
                ahead, behind = map(int, git(root, "rev-list", "--left-right", "--count",
                                             head + "..." + upstream_head, "--").split())
                relation = ("diverged" if ahead and behind else "ahead" if ahead else
                            "behind" if behind else "equal")
    counts = changes(root)
    markers = last_markers(root) if head else dict(last_turn=None, last_baseline=None, last_version=None)
    turn = markers["last_turn"]
    local, more_local = requests(root, head, turn["commit"] if turn else None)
    incoming, more_incoming = requests(root, upstream_head, head)
    from auto_build import state as hook_state
    auto_build = hook_state(root)
    working_notes = notes_state(root)
    checkpoint = receipt(root, head)
    advice = []
    if counts["conflicts"]:
        advice.append("先核对冲突，保留双方改动。")
    if any(counts.values()):
        advice.append("先保全未提交内容。现有交付统计不含工作区改动。")
    if relation == "diverged":
        advice.append("先比较两侧独有提交，人工确定整合方式。")
    elif behind:
        advice.append("先审阅本机已知的上游新增提交。")
    if local or incoming:
        advice.append("标记提交只供审阅，需核对来源、上下文和授权。")
    if head and checkpoint["state"] != "present":
        advice.append("本提交缺少可核实的交付记录。")
    require(head == resolve(root, "HEAD"), "检查期间 HEAD 有变化，请重新查询。")
    return dict(ok=True, working_notes=working_notes, branch=branch, head=head, upstream=upstream, upstream_head=upstream_head,
                relation=relation, ahead=ahead, behind=behind, changes=counts, **markers,
                checkpoint=checkpoint, auto_build=auto_build, local_only=True, requests=dict(local=local, incoming=incoming,
                more_local=more_local, more_incoming=more_incoming), advice=advice)


def describe(row):
    if not row["ok"]:
        return row["error"]
    lines = [f"当前分支 {row['branch'] or '分离 HEAD'}  {(row['head'] or '')[:12]}",
             f"上游 {row['upstream'] or '无'}  {RELATIONS[row['relation']]}"]
    if row["ahead"] is not None:
        lines[-1] += f"（领先 {row['ahead']}，落后 {row['behind']}）"
    lines.insert(0, notes_notice(row["working_notes"]))
    lines.append("暂存 {staged}，未暂存 {unstaged}，未跟踪 {untracked}，冲突 {conflicts}".format(**row["changes"]))
    lines.append("最近收轮 " + (row["last_turn"] or {}).get("tag", "未核实"))
    for key, label in (("last_baseline", "最近迁入基线"), ("last_version", "最近轮内版本")):
        if snapshot := row.get(key):
            lines.append(f"{label} {snapshot['tag']}  {snapshot['commit']}")
    lines.append("自动构建 " + row["auto_build"]["reason"])
    info = row["checkpoint"]
    if info["mode"]:
        lines.append(f"本提交交付 {info['mode']}  {info['directory']}（只核回执与文件存在性）")
        lines.append(f"正文 {info['counts']['chapter']} 个汉字，附录 {info['counts'].get('appendix', '未知')} 个汉字")
    else:
        lines.append("交付记录 " + ("无法核实" if info["state"] == "invalid" else "暂无"))
    lines.append("预检警告 " + ("无统计" if info["warnings"] is None else str(info["warnings"])))
    if info.get("outline"):
        lines.append(f"提纲 {info['directory']}/outline.md　图件说明 {info['directory']}/figure-notes.json")
    if review := info.get("review"):
        lines.append(f"整稿审阅 错误 {review['errors']}，警告 {review['warnings']}，建议 {review['suggestions']}"
                     f"  {info['directory']}/review.html")
    for key, label in (("local", "本地收轮后"), ("incoming", "缓存上游独有")):
        commits = row["requests"][key]
        if commits:
            lines.append(label + "的提示提交 " + "、".join(c[:12] for c in commits)
                         + (" 等" if row["requests"]["more_" + key] else ""))
    lines.extend(row["advice"])
    lines.append("只读本机状态和批注标记，未联网、未执行提交提示、未审阅正文。")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        row = status(args.root)
    except (Refusal, OSError, ValueError):
        row = dict(ok=False, error="本机仓库状态无法核实，请检查工作根、引用与收轮标签。")
    print(json.dumps(row, ensure_ascii=False) if args.json else describe(row))
    return 0 if row["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
