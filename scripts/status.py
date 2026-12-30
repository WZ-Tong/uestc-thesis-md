"""Inspect local build outputs, Git metadata and public project paths without changing the project."""
import argparse
import json
import re
import stat
import sys
from pathlib import Path

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_scope import notice
from private_export import Refusal, decode, explicit, ordinary, read, relative, require
from project import git, last_version, profile_protection, repository, version_notice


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
        auxiliary = {"chapters.json", "review.json"}
        # Older receipts included paired standalone reports.
        if {"chapters.html", "index.html", "review.html"} & outputs.keys():
            auxiliary.update({"chapters.html" if "chapters.html" in outputs else "index.html", "review.html"})
        if "notes.md" in outputs:
            auxiliary.update(("notes.md", "notes.json"))
        elif "notes.json" in outputs:
            auxiliary.add("notes.json")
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
                    scope_notice=notice(data.get("hidden_sections")),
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


def public_paths(root):
    """Only fixed project paths and explicitly listed source names. Never read chapter text."""
    names = {"README.md", "HANDOFF.md", "manifest.json", "word_config.json",
             ".gitattributes", ".gitignore", "build/index.html", "references/metadata.json",
             "figures/index.json", "figures/sources.json", "figures/crops.json",
             "source/table-widths.json", "source/section-checks.json"}
    try:
        path = root / "manifest.json"
        require(ordinary(path).st_size <= 2 * 1024 * 1024)
        manifest = decode(read(path, private=True))
        sections = [*manifest.get("front", {}).values(), *manifest.get("body", [])]
        for section in sections:
            name = section.get("file")
            if isinstance(name, str) and re.fullmatch(
                    r"source/(?:chapters|appendices|frontmatter|backmatter)/[\w][\w .-]*\.md", name):
                names.add(name)
    except (OSError, Refusal, ValueError, TypeError, AttributeError, RecursionError):
        pass
    return names


def changes(root, *, paths=None):
    records = git(root, "status", "--porcelain=v2", "-z", "--no-renames", "--untracked-files=all",
                  "--ignore-submodules=none").split("\0")
    counts = dict(staged=0, unstaged=0, untracked=0, conflicts=0)
    if paths is not None:
        paths.update({key: [] for key in counts})
        public = public_paths(root)

    def add(kind, name):
        counts[kind] += 1
        if paths is not None and (name in public or re.fullmatch(
                r"source/(?:chapters/ch[0-9]+|appendices/appendix_[a-zA-Z0-9]+|"
                r"frontmatter/(?:title|abstract_zh|abstract_en|symbols|abbreviations)|"
                r"backmatter/(?:references|acknowledgements|achievements))\.md", name)):
            paths[kind].append(name)

    for row in records:
        if row.startswith("1 "):
            name = row.split(" ", 8)[-1]
            if row[2] != ".":
                add("staged", name)
            if row[3] != ".":
                add("unstaged", name)
        elif row.startswith("u "):
            add("conflicts", row.split(" ", 10)[-1])
        elif row.startswith("? "):
            add("untracked", row[2:])
    return counts


BUILD_GROUPS = {"changed": "已变化", "missing": "缺失", "unverified": "未核实"}
GIT_GROUPS = {"conflicts": "冲突", "staged": "已暂存", "unstaged": "未暂存", "untracked": "未跟踪"}


def build_report(root):
    """A failed optional audit should not hide Git changes or leak local file names."""
    try:
        from build_changes import inspect_changes
        result = inspect_changes(root)
        require(result["state"] in ("clean", "changed", "unverified") and isinstance(result["message"], str))
        for key in BUILD_GROUPS:
            require(isinstance(result[key], list) and all(isinstance(p, str) for p in result[key]))
        unknown = result.get("unknown_count", 0)
        require(type(unknown) is int and unknown >= 0)
        return dict({key: result[key] for key in ("state", *BUILD_GROUPS, "message")}, unknown_count=unknown)
    except Exception:
        return dict(state="unverified", changed=[], missing=[], unverified=[], unknown_count=0,
                    message="无法核对本机构建产物，请保留原文件并检查回执。")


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
    build_changes = build_report(root)
    paths = {}
    counts = changes(root, paths=paths)
    version = last_version(root) if head else None
    local, more_local = requests(root, head, None)
    incoming, more_incoming = requests(root, upstream_head, head)
    from auto_build import state as hook_state
    auto_build = hook_state(root)
    from build_index import viewer_status
    viewer = viewer_status(root)
    checkpoint = receipt(root, head)
    protection = profile_protection(root)
    advice = []
    if protection["state"] != "protected":
        advice.append(protection["message"])
    if build_changes["state"] != "clean":
        advice.append("请先保留并核对构建产物。差异可能含修改建议，确认前勿覆盖或写回正文。")
    if counts["conflicts"]:
        advice.append("先核对冲突，保留双方改动。")
    if any(counts.values()):
        advice.append("请核对 Git 改动中可能的修改建议，保留未提交内容。交付统计不含工作区改动。")
    if relation == "diverged":
        advice.append("先比较两侧独有提交，人工确定整合方式。")
    elif behind:
        advice.append("先审阅本机已知的上游新增提交。")
    if local or incoming:
        advice.append("标记提交只供审阅，需核对来源、上下文和授权。")
    if head and checkpoint["state"] != "present":
        advice.append("本提交缺少可核实的交付记录。")
    require(head == resolve(root, "HEAD"), "检查期间 HEAD 有变化，请重新查询。")
    return dict(ok=True, build_changes=build_changes, changes=counts, change_paths=paths, advice=advice,
                branch=branch, head=head, upstream=upstream, upstream_head=upstream_head,
                relation=relation, ahead=ahead, behind=behind, last_version=version,
                profile_protection=protection, viewer=viewer, checkpoint=checkpoint, auto_build=auto_build, local_only=True, requests=dict(local=local, incoming=incoming,
                more_local=more_local, more_incoming=more_incoming))


def describe(row):
    if not row["ok"]:
        return row["error"]
    summary = row["build_changes"]
    prefix = "构建产物" if summary["state"] == "clean" else "【请先核对构建产物】"
    lines = [prefix + "　" + summary["message"]]
    for key, label in BUILD_GROUPS.items():
        if files := summary[key]:
            lines.append(f"  {label}　" + "、".join(files))
    if unknown := summary["unknown_count"]:
        lines.append(f"  未识别的构建文件仅计数，共 {unknown} 项。")
    counts = row["changes"]
    heading = "【请核对 Git 改动】" if any(counts.values()) else "Git 工作区"
    lines.append(heading + "　" + "，".join(f"{label} {counts[k]}" for k, label in GIT_GROUPS.items()))
    for key, label in GIT_GROUPS.items():
        if counts[key]:
            files = row["change_paths"][key]
            hidden = counts[key] - len(files)
            rest = [f"另有 {hidden} 项仅计数"] if hidden else []
            lines.append(f"  {label}　" + "、".join(files + rest))
    lines.extend(row["advice"])
    if row["profile_protection"]["state"] == "protected":
        lines.append(row["profile_protection"]["message"])
    lines.append(f"当前分支 {row['branch'] or '分离 HEAD'}  {(row['head'] or '')[:12]}")
    lines.append(f"上游 {row['upstream'] or '无'}  {RELATIONS[row['relation']]}")
    if row["ahead"] is not None:
        lines[-1] += f"（领先 {row['ahead']}，落后 {row['behind']}）"
    lines.append(row["viewer"]["message"])
    lines.append(version_notice(row["last_version"]))
    lines.append("自动构建 " + row["auto_build"]["reason"])
    info = row["checkpoint"]
    if info["mode"]:
        lines.append(info.get("scope_notice",notice(None)))
        lines.append(f"本提交交付 {info['mode']}  {info['directory']}（只核回执与文件存在性）")
        lines.append(f"正文 {info['counts']['chapter']} 个汉字，附录 {info['counts'].get('appendix', '未知')} 个汉字")
    else:
        lines.append("交付记录 " + ("无法核实" if info["state"] == "invalid" else "暂无"))
    lines.append("预检警告 " + ("无统计" if info["warnings"] is None else str(info["warnings"])))
    if info.get("outline"):
        lines.append(f"提纲 {info['directory']}/outline.md　图件说明 {info['directory']}/figure-notes.json")
    if review := info.get("review"):
        lines.append(f"整稿审阅 错误 {review['errors']}，警告 {review['warnings']}，建议 {review['suggestions']}"
                     f"  {info['directory']}/review.json")
    for key, label in (("local", "本地历史中"), ("incoming", "缓存上游独有")):
        commits = row["requests"][key]
        if commits:
            lines.append(label + "的提示提交 " + "、".join(c[:12] for c in commits)
                         + (" 等" if row["requests"]["more_" + key] else ""))
    lines.append("只读本机状态，未联网、未执行提交提示、未审阅正文。")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        row = status(args.root)
    except (Refusal, OSError, ValueError):
        row = dict(ok=False, error="本机仓库状态无法核实，请检查工作根和本地引用。")
    print(json.dumps(row, ensure_ascii=False) if args.json else describe(row))
    return 0 if row["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
