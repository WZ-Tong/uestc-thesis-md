"""Generate a fictional author example. Only the author may initialize, check or export personal data."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import warnings

from editions import profiles, select_editions
from figure_notes import unique
from markdown_paths import TOKENS, source_base
from overview import strip_overview
from word_media import image_path
from word_parts import cover_parts


SCRIPTS = Path(__file__).resolve().parent
PROFILE = "profile.json"
EXAMPLE = Path("build/profile.example.json")
EXAMPLE_SOURCE = SCRIPTS.parent / "assets" / EXAMPLE.name
MARK = "【示例】"
# Common values (dates, college names, disciplines, titles and classifications) can be real.
DISTINCTIVE = {"title_zh", "title_en", "author", "author_en", "student_id",
               "supervisor_name", "supervisor_en", "chair", "reviewers"}
USER_DIR = ".uestc"
SCOPES = {"project": "项目级", "user": "用户级"}
TEMPLATE_KEYS = ("cover_file", "declaration_file")
BUNDLED_TEMPLATES = SCRIPTS.parent / "assets/templates"


class Refusal(Exception):
    """Only fixed guidance or validated public field names may reach the terminal."""


def require(ok, reason="路径或文件不符合隔离要求。"):
    if not ok:
        raise Refusal(reason)


def ordinary(path, missing=False):
    """Reject reparse points before following them, including parent components."""
    for current in (*reversed(path.parents), path):
        try:
            info = current.lstat()
        except FileNotFoundError:
            if missing and current == path:
                return
            raise
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400)
    return info


def explicit(value):
    require(value and not value.startswith(("//", "\\\\")))
    path = Path(value)
    require(".." not in path.parts and not (path.drive and not path.is_absolute()))
    path = path.absolute()
    require(not path.drive.startswith("\\\\"))
    for part in path.parts[1:]:
        require(":" not in part and part.rstrip(". ") == part)
    return path


def relative(value):
    require(isinstance(value, str) and value and not re.search(r'[\\:<>|?*"\x00-\x1f]', value))
    for name in value.split("/"):
        require(name not in ("", ".", "..") and name.rstrip(" .") == name
                and not re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])",
                                     name.split(".", 1)[0].rstrip(), re.I))
    return Path(value)


def read(path, *, private=False):
    info = ordinary(path)
    require(stat.S_ISREG(info.st_mode) and (not private or info.st_nlink == 1))
    return path.read_bytes()


def decode(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write(path, data):
    with path.open("xb") as f:
        f.write(data)


def roots(manifest_arg, root_arg):
    manifest = explicit(manifest_arg)
    require(stat.S_ISREG(ordinary(manifest).st_mode) and manifest.suffix.lower() == ".json"
            and manifest.name.casefold() != PROFILE)
    manifest = manifest.resolve(strict=True)
    folder = manifest.parent
    root = explicit(root_arg) if root_arg is not None else folder
    ordinary(root)
    root = root.resolve(strict=True)
    require(folder.is_relative_to(root) and not root.is_relative_to(SCRIPTS.parent),
            "项目根须为清单目录或其上级，且不能位于技能目录内。")
    return manifest, root, (root, SCRIPTS.parent)


def in_repository(path):
    return any(os.path.lexists(item / ".git") for item in (path, *path.parents))


def external(path, protected, create=False):
    """Require an isolated local folder, rejecting aliases before resolving."""
    path = explicit(str(path))
    info = ordinary(path, missing=True)
    require(not info or stat.S_ISDIR(info.st_mode))
    path = path.resolve(strict=bool(info))
    for public in protected:
        require(not path.is_relative_to(public) and not public.is_relative_to(path),
                "用户级资料和导出目录须与技能、工程分开。")
    require(not in_repository(path), "用户级资料和导出目录不能在版本库中。")
    if create and info is None:
        path.mkdir(mode=0o700)
    return path


def identity(root, protected, scope=None):
    """Init selects a destination. Otherwise the first existing profile is final."""
    for level in ([scope] if scope else SCOPES):
        folder = root if level == "project" else external(Path.home() / USER_DIR, protected)
        path = folder / PROFILE
        if scope or (folder.is_dir() and ordinary(path, missing=True) is not None):
            if level == "project" and in_repository(folder):
                print("项目位于版本库中，请忽略 profile.json 并确认该文件未被跟踪。")
            print(f"已选择{SCOPES[level]}资料。")
            return path
    print("警告：项目级和用户级均未找到个人档案。未填写个人资料，使用公开题名和占位封面。"
          "如需实名稿，请由作者本人用 init --scope project 或 init --scope user 配合相同的 --manifest"
          " 和项目根设置初始化，填妥后重新检查。", file=sys.stderr)
    return None


def output_directory(value, protected):
    if value is not None:
        return external(value, protected, create=True)
    folder = external(Path.home() / USER_DIR, protected, create=True)
    return external(folder / "exports", protected, create=True)


def cover_keys(cfg):
    fields = cfg["cover"]
    require(isinstance(fields, dict) and fields
            and all(re.fullmatch(r"[a-z][a-z0-9_]*", k) for k in fields))
    return fields.keys()


def public_example(root, cfg, out):
    """Write a marked fictional example, never a selectable profile or a user-level file."""
    folder = root / "build"
    path = explicit(out) if out is not None else root / EXAMPLE
    require(path.name == EXAMPLE.name and path.parent in (root, folder),
            "公开示例只允许放在清单目录或其 build 子目录，文件名为 profile.example.json。")
    if ordinary(path.parent, missing=True) is None:
        path.parent.mkdir()
    require(stat.S_ISDIR(ordinary(path.parent).st_mode))
    require(ordinary(path, missing=True) is None, "同名文件已存在，未覆盖。")
    init_profile(path, cfg)


def validate_example(sample, expected=None):
    """Reject incomplete or unmarked distribution examples without reporting their values."""
    require(isinstance(sample, dict) and set(sample) == {"title_zh", "title_en", "cover"})
    fields = cover_keys(sample)
    require(expected is None or tuple(fields) == tuple(expected), "虚构档案字段及顺序须与封面模板一致。")
    for value in (sample["title_zh"], sample["title_en"], *sample["cover"].values()):
        require(isinstance(value, str) and value.startswith(MARK)
                and value.removeprefix(MARK).strip() and not re.search(r"[\x00-\x1f\x7f]", value),
                "请检查技能附带的虚构档案示例。")
    return sample


def samples(cfg=None):
    import word_config as wc
    schema = wc.expand({"preset": wc.PRESET}, None)["cover"]
    sample = validate_example(decode(read(EXAMPLE_SOURCE, private=True)), schema)
    if cfg is not None and "degree_category_zh" in cfg["cover"]:
        spec = decode(read(wc.PRESET_DIR / "professional.json", private=True))["professional"]
        fields = dict(sample["cover"], **spec["examples"])
        expected = wc.expand({"preset": wc.PROFESSIONAL,
                              "include_professional_field": "professional_field" in cfg["cover"]}, None)["cover"]
        sample["cover"] = {key: fields[key] for key in expected}
        validate_example(sample, expected)
    return sample


def example_profile(cfg):
    """Only the schema comes from the manuscript. All values come from the public example."""
    example = samples(cfg)
    # Use the template order even when a project rewrites its JSON in sorted order.
    fields = cover_keys(cfg)
    ordered = [key for key in example["cover"] if key in fields]
    ordered.extend(key for key in fields if key not in example["cover"])
    cover = {key: example["cover"].get(key, MARK + "自定义字段示范值") for key in ordered}
    return encode(dict(title_zh=example["title_zh"], title_en=example["title_en"], cover=cover))


def init_profile(path, cfg):
    data = example_profile(cfg)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    try:
        write(path, data)
    except FileExistsError:
        raise Refusal("已有同名资料，未覆盖。") from None


def personal(profile, cfg):
    try:
        p = decode(read(profile, private=True))
    except (ValueError, OSError):
        raise Refusal("选定资料无法读取或 JSON 格式无效，请修复后重试。") from None
    fields = cover_keys(cfg)
    titles = ("title_zh", "title_en")
    require(isinstance(p, dict) and set(p) == {"cover", *titles}
            and isinstance(p["cover"], dict), "资料必须包含 cover、title_zh 和 title_en。")
    require(p["cover"].keys() == fields, "cover 字段与公开配置不符，请保留全部原始键。")
    tpl = cfg["template"]
    required = set(tpl["required_fields"])
    require(required and required <= fields)
    example = samples(cfg)
    # Derive labels only from the public schema, never from a supplied key.
    for key in (*titles, *fields):
        label, val = (key, p[key]) if key in titles else ("cover." + key, p["cover"][key])
        require(isinstance(val, str) and not re.search(r"[\x00-\x1f\x7f]", val),
                f"{label} 请填写单行字符串。")
        require(val.strip() or (key not in titles and key not in required), f"{label} 是必填项。")
        sample = example[key] if key in titles else example["cover"].get(key)
        specific = key in DISTINCTIVE and sample and val.strip().casefold() == sample.removeprefix(MARK).casefold()
        require(MARK not in val and not specific, f"{label} 请替换完整示例值。")
        require(not any(token in val for token in tpl["unfilled_tokens"]), f"{label} 请替换占位符。")
    cfg["cover"] = p["cover"]
    cfg["title_break_before"] = {"zh": "auto", "en": "auto"}
    return p["title_zh"].strip(), p["title_en"].strip()


def template_dir(root, setting):
    """Only an absent default directory opts into the installed pair. Never mix sources."""
    target = root / relative(setting)
    if setting == "templates" and ordinary(target, missing=True) is None:
        target = BUNDLED_TEMPLATES
    info = ordinary(target, missing=True)
    require(info is None or stat.S_ISDIR(info.st_mode), "模板位置须为普通目录。")
    return target


def templates(root, cfg):
    tpl = cfg["template"]
    location = template_dir(root, cfg["paths"]["template_dir"])
    names = [tpl[k] for k in TEMPLATE_KEYS]
    require(len(set(names)) == 2 and set(names) == tpl["sha256"].keys())
    for name in names:
        path = relative(name)
        require(path.name == name and path.suffix.lower() == ".docx")
        require(sha256(read(location / path, private=True)).hexdigest() == tpl["sha256"][name].lower(),
                "模板指纹不匹配。")
    return location


def collect(root, manifest, cfg, titles, *, daily=False):
    """No tree copies. Include only declared chapters and referenced local assets."""
    draft = root / relative(cfg["paths"]["draft"])
    folder = draft.parent
    files = {}
    images = set()
    sources = [("title", manifest["title"])]
    sources.extend((k, v["file"]) for k, v in manifest["front"].items() if "file" in v)
    sources.extend((row["kind"], row["file"]) for row in manifest["body"])
    for kind, filename in sources:
        rel = relative(filename)
        require(rel.suffix.lower() == ".md" and rel not in files)
        source = root / rel
        data = read(source)
        if kind == "title" and titles is not None:
            data = ("# %s\n\n## %s\n" % titles).encode("utf-8")
        if daily:
            from build_scope import filter_text
            data = filter_text(data.decode("utf-8-sig"), filename).encode("utf8")
        files[rel] = data
        origin = source_base(manifest, source)
        content = strip_overview(data.decode("utf-8-sig"), filename)
        for token in TOKENS.finditer(content):
            if not token["image"]:
                continue
            addr = token["target"].removeprefix("<").removesuffix(">")
            require(not addr.startswith(("/", "\\")) and ":" not in addr and "\\" not in addr)
            # Source-relative ../figures is valid only within the merged draft's directory.
            target = Path(os.path.abspath(origin / addr))
            require(target.is_relative_to(folder))
            image_path(None, target.relative_to(folder).as_posix())
            if target.suffix.lower() == ".png":
                images.add(target.relative_to(folder).as_posix())
            if target.relative_to(root) not in files:
                files[target.relative_to(root)] = read(target)
    if "references_library" in manifest:
        from reference_library import library_path
        rel = library_path(manifest)
        require(rel not in files)
        files[rel] = read(root / rel, private=True)
    crops = cfg.get("figure_crops")
    if daily and crops is not None and not images:
        cfg["figure_crops"] = {}
    elif isinstance(crops, str):
        rel = relative(crops)
        require(rel.suffix.lower() == ".json" and rel not in files)
        raw = read(root / rel, private=True)
        if daily:
            entries = decode(raw)
            require(isinstance(entries, dict))
            raw = encode({key: row for key, row in entries.items() if key in images})
        files[rel] = raw
    elif daily and isinstance(crops, dict):
        cfg["figure_crops"] = {key: row for key, row in crops.items() if key in images}
    return files


def selected_profiles(source, cfg, requested, all_editions, *, root=None, title=None):
    from docx_name import TitleError
    try:
        profiles_by_name = profiles(source, cfg, root=root, title=title)
        selected = select_editions(profiles_by_name, requested, all_editions)
    except TitleError as exc:
        raise Refusal(str(exc)) from None
    except ValueError:
        raise Refusal("请检查版本定义、路径和名称。默认须有唯一含附录版，可用 --edition 或 --all-editions 指定。") from None
    # A file cannot also be a directory, even on a case-insensitive destination.
    output_paths = set()
    for spec in profiles_by_name.values():
        for value in (spec["draft"], spec["audit_dir"], *spec["outputs"].values()):
            relative(value)
        docx = relative(spec["docx"].casefold())
        require(not any(docx == p or docx in p.parents or p in docx.parents for p in output_paths),
                "版本文档输出路径冲突。")
        output_paths.add(docx)
    return {name: profiles_by_name[name] for name in selected}


def export(directory, source, cfg, specs, files, location, manifest_name, stub=False, *, daily=False):
    with tempfile.TemporaryDirectory(prefix=".work-", dir=directory) as temp:
        stage = Path(temp)
        # Only this temporary configuration uses an absolute path. The exporter
        # checks both template fingerprints again before reading their parts.
        cfg["paths"]["template_dir"] = str(location)
        cfg_path = relative(source["config"])
        files[cfg_path] = encode(cfg)
        files[manifest_name] = encode(source)
        for rel, data in files.items():
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            write(dst, data)
        from build_scope import HIDDEN
        hidden = HIDDEN if daily else ()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("THESIS_", "PYTHON"))}
        env.update(TEMP=temp, TMPDIR=temp, TMP=temp, PYTHONNOUSERSITE="1")
        cmd = [sys.executable, "-B", "-s", "-X", "utf8", str(SCRIPTS / "export_editions.py"),
               "--manifest", str(stage / manifest_name), "--embed-images",
               "--strict-cover" if stub else "--require-cover"]
        for name in specs:
            cmd.extend(("--edition", name))
        result = subprocess.run(cmd, cwd=stage, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        require(result.returncode == 0, "私有导出未通过，请检查公开稿、模板和私有内容。")
        paths = [relative(spec["docx"]) for spec in specs.values()]
        documents = {path: read(stage / path, private=True) for path in paths}
    # A unique directory is created only after all edition checks and staging cleanup.
    output = Path(tempfile.mkdtemp(prefix="export-", dir=directory))
    for rel, data in documents.items():
        target = output / rel
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        ordinary(target.parent)
        require(target.parent.resolve().is_relative_to(output.resolve()))
        write(target, data)
    if hidden:
        print("日常稿已隐藏" + "、".join(hidden) + "。如需完整稿，请在 export 时加 --complete。")


def perform(args):
    manifest, project, protected = roots(args.manifest, args.root)
    root = manifest.parent
    example = args.operation == "template"
    if example:
        require(manifest.name == "manifest.json", "生成公开示例只读取 manifest.json 和 word_config.json。")
    source = decode(read(manifest, private=example))
    config = relative(source["config"])
    require(config.parent == Path(".") and config.suffix.lower() == ".json"
            and config.name.casefold() not in (manifest.name.casefold(), PROFILE))
    import word_config as wc
    if example:
        require(config.name == "word_config.json", "生成公开示例须使用清单同目录的 word_config.json。")
    raw = decode(read(root / config, private=True))
    if example or args.operation == "init":
        # The sample form depends on the public cover schema alone.
        fields = {key: raw[key] for key in ("preset", "include_professional_field", "cover") if key in raw}
        cfg = wc.expand(fields, root) if "preset" in fields else fields
        if example:
            public_example(root, cfg, args.out)
            return
    else:
        cfg = wc.expand(raw, root)
    profile = identity(project, protected, args.scope)
    if args.operation == "init":
        init_profile(profile, cfg)
        return
    paths = cfg["paths"]
    require(paths["project_root"] == ".")
    for key, value in paths.items():
        if key not in {"project_root", "template_dir"}:
            relative(value)
    if profile is None:
        cfg["cover"] = dict.fromkeys(cover_keys(cfg), "")
        titles = None
    else:
        titles = personal(profile, cfg)
    specs = selected_profiles(source, cfg, args.edition, args.all_editions,
                              root=root, title=titles[0] if titles is not None else None)
    daily = not (args.complete or args.edition or args.all_editions)
    if daily:
        from build_scope import select, filter_config
        edition, = specs
        source = select(source, edition, cfg)
    elif not any(spec["include_appendices"] for spec in specs.values()):
        source["body"] = [row for row in source["body"] if row["kind"] != "appendix"]
    location = templates(root, cfg)
    files = collect(root, source, cfg, titles, daily=daily)
    if daily:
        chapters = [(row["file"], files[relative(row["file"])].decode("utf-8-sig"))
                    for row in source["body"] if row["kind"] == "chapter"]
        cfg = filter_config(cfg, chapters)
    if args.operation == "check":
        if titles is None:
            from assemble_md import split_source_notes
            data = files[relative(source["title"])].decode("utf-8-sig").replace("\r\n", "\n")
            visible = strip_overview(split_source_notes(data)[0], source["title"]).strip()
            match = re.fullmatch(r"# ([^\n]+)\n\n## ([^\n]+)", visible)
            require(match, "请核对公开稿的中英文题名。")
            titles = match.groups()
        info = cover_parts(location, cfg, *titles)[-1]
        if info["overflow"]:
            position = re.match(r"(\d+)\.(\d+) ", info["overflow"][0])
            if position:
                raise Refusal(f"封面第 {position[1]} 页第 {position[2]} 行超出估算容量。")
            raise Refusal("封面超出估算容量。")
    else:
        directory = output_directory(args.out_dir, protected)
        export(directory, source, cfg, specs, files, location, relative(manifest.name),
               stub=profile is None, daily=daily)


class QuietParser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("请核对操作、--manifest 和选项，--complete、--edition 与 --all-editions 互斥。")


def main(argv=None):
    try:
        parser = QuietParser(description=__doc__, allow_abbrev=False)
        parser.add_argument("operation", choices=("template", "init", "check", "export"))
        parser.add_argument("--manifest", required=True)
        parser.add_argument("--root", help="项目根目录，默认为清单所在目录")
        parser.add_argument("--out", help="仅 template 可用，默认在清单目录生成 build/profile.example.json")
        parser.add_argument("--scope", choices=SCOPES, help="仅初始化时必选资料层级")
        parser.add_argument("--out-dir", help="仅导出时可选的外部保存目录")
        versions = parser.add_mutually_exclusive_group()
        versions.add_argument("--complete", action="store_true",
                              help="仅 export 可用。导出清单中唯一含附录的完整版本，默认日常稿隐藏图目录、表目录、主要符号表、缩略词表和附录")
        versions.add_argument("--edition", action="append", help="按清单原样选择版本，可重复指定不同名称")
        versions.add_argument("--all-editions", action="store_true", help="选择清单中全部版本")
        args = parser.parse_args(argv)
        require((args.operation == "init") == bool(args.scope),
                "仅 init 须指定 --scope project 或 --scope user。")
        require(args.operation == "export" or not args.complete, "仅 export 可使用 --complete。")
        require(args.operation == "export" or args.out_dir is None, "仅 export 可使用 --out-dir。")
        require(args.operation == "template" or args.out is None, "仅 template 可使用 --out。")
        require(args.operation not in ("init", "template") or not (args.edition or args.all_editions),
                "初始化和生成示例不选择版本。")
        if os.name != "nt":
            os.umask(0o077)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            perform(args)
        print({"template": "已生成虚构的 profile.example.json。另存为个人档案后请替换所有【示例】值。英文专业和导师英文全称各填一项。",
               "init": "已用虚构值创建 profile.json。请将所有【示例】标记及示例内容一起替换。英文专业和导师英文全称各填一项。", "check": "私有输入检查通过。",
               "export": "私有导出完成。"}[args.operation])
        return 0
    except Refusal as err:
        print(str(err), file=sys.stderr)
    except (Exception, KeyboardInterrupt):
        print("操作未完成。请核对路径、资料格式和模板。", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
