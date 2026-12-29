"""Apply the daily Word selection to an isolated build, never to a working tree."""
from copy import deepcopy
from pathlib import Path
from private_export import decode, encode, ordinary, read, relative, require

FRONT = ("figure_list", "table_list", "symbols", "abbreviations")
HIDDEN = ("图目录", "表目录", "主要符号表", "缩略词表", "附录")


def project(stage, edition, cfg, manifest_name="manifest.json"):
    """Select the ordinary manuscript in a disposable source snapshot.

    The existing assembly step owns appendix conditions, numbering, citation
    ordering and rejection of dangling appendix references. Keep the original
    section labels for validation and the native chapter TOC.
    """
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
    options = deepcopy(cfg)
    order = options["sections"]["front_order"]
    require("toc" in order and len(order) == len(set(order)) and set(order) == set(data["front"]),
            "前置部分与清单不一致，必须保留正文目录。")
    options["sections"]["front_order"] = [key for key in order if key not in FRONT]
    for key in FRONT:
        data["front"].pop(key, None)
    data["editions"][edition]["include_appendices"] = False
    # Input paths and links were checked before either write. This is only
    # called within a fresh private staging directory that is discarded on error.
    settings.write_bytes(encode(options))
    manifest.write_bytes(encode(data))
    return list(HIDDEN)
