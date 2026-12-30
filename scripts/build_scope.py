"""Select public daily inputs before any chapter, appendix or image is opened."""
from copy import deepcopy
from pathlib import Path
import re
import unicodedata

FRONT = ("figure_list", "table_list", "symbols", "abbreviations")
HIDDEN = ("图目录", "表目录", "主要符号表", "缩略词表", "附录")


def notice(hidden):
    """Plain-language delivery scope for both fresh and reused checkpoints."""
    if not isinstance(hidden, list) or any(item not in HIDDEN for item in hidden):
        return "本次构建范围未核实，请查阅该版回执。"
    if not hidden:
        return "本次完整稿未按默认规则隐藏章节。"
    return "本次保留正文目录，未包含" + "、".join(hidden) + "。完整稿请用 --complete。"


def _label(value):
    return "".join(unicodedata.normalize("NFKC", value).split()).casefold()


def select(data, edition=None, cfg=None):
    """Return a new daily manifest. Minimal body/outline manifests are valid for queries."""
    out = deepcopy(data)
    if "body" in out:
        out["body"] = [row for row in out["body"] if row["kind"] != "appendix"]
    for key in FRONT:
        out.get("front", {}).pop(key, None)
    sections = (cfg or {}).get("sections", {})
    hidden = {_label(value) for value in (*HIDDEN[:-1], "符号表", "缩略语表")}
    hidden.update(_label(sections[key]) for key in FRONT if key in sections)
    hidden.discard(_label(sections.get("toc", "目录")))
    outline = out.get("outline", {})
    if "front" in outline:
        rows, skip = [], None
        for item in outline["front"]:
            match = re.fullmatch(r"(#{1,6})[ \t]+(.+)", item["heading"])
            if match:
                level = len(match[1])
                if skip and level > skip:
                    continue
                skip = level if _label(match[2]) in hidden else None
                if skip:
                    continue
            rows.append(item)
        outline["front"] = rows
    if "editions" in out:
        versions = out["editions"]
        if edition is None:
            if len(versions) == 1:
                edition = next(iter(versions))
            else:
                from editions import select_editions
                edition, = select_editions(versions)
        spec = versions[edition]
        spec["include_appendices"] = False
        out["editions"] = {edition: spec}
    return out


def filter_text(text, name="", *, preserve_columns=False):
    """Remove marked spans before dependency discovery, preserving physical line numbers."""
    from editions import MARK
    keep, start, result = 0, None, []
    for match in MARK.finditer(text):
        if not match[1]:
            if start is not None:
                raise ValueError(f"{name} 附录条件不能嵌套")
            start = match.start()
            result.append(text[keep:start])
        else:
            if start is None:
                raise ValueError(f"{name} 附录条件缺少开始标记")
            keep = match.end()
            fill = (lambda m: " "*len(m[0])) if preserve_columns else ""
            result.append(re.sub(r"[^\r\n]+", fill, text[start:keep]))
            start = None
    if start is not None:
        raise ValueError(f"{name} 附录条件未闭合")
    result.append(text[keep:])
    return "".join(result)


def filter_config(cfg, chapters=None):
    """Use actual visible table definitions, never inferred appendix key prefixes."""
    options = deepcopy(cfg)
    labels = options["sections"]
    labels["front_order"] = [key for key in labels["front_order"] if key not in FRONT]
    if chapters is not None and options.get("column_widths"):
        from labels import definitions
        keys = {"表" + key for _, text in chapters
                for _, kind, key, _, _ in definitions(text) if kind == "表"}
        options["column_widths"] = {k: v for k, v in options["column_widths"].items() if k in keys}
    # Structural checks always target main chapters. Keep invalid targets for the audit.
    return options


def project(stage, edition, cfg, manifest_name="manifest.json"):
    """Write just the two metadata files in an isolated stage, before fetching sources."""
    from private_export import decode, encode, ordinary, read, relative, require
    stage = Path(stage)
    ordinary(stage)
    require(stage.is_dir() and not (stage / ".git").exists(),
            "只能调整隔离的构建副本。")
    name = relative(str(manifest_name))
    require(len(name.parts) == 1 and name.suffix.lower() == ".json"
            and name.name.casefold() not in ("profile.json", "profile.example.json"))
    manifest = stage / name
    data = decode(read(manifest, private=True))
    conf = relative(data["config"])
    require(len(conf.parts) == 1 and conf.suffix.lower() == ".json"
            and conf.name.casefold() not in (name.name.casefold(), "profile.json", "profile.example.json"))
    settings = stage / conf
    read(settings, private=True)
    order = cfg["sections"]["front_order"]
    retained = [key for key in order if key not in FRONT]
    require("toc" in retained and len(retained) == len(set(retained))
            and set(retained) == set(data["front"]).difference(FRONT),
            "前置部分与清单不一致，必须保留正文目录。")
    options = filter_config(cfg)
    projected = select(data, edition, cfg)
    settings.write_bytes(encode(options))
    manifest.write_bytes(encode(projected))
    return list(HIDDEN)
