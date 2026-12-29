"""Expand a project Word configuration using only the installed, versioned school preset."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import stat
import sys


PRESET = "uestc-master-v1"
PROFESSIONAL = "uestc-professional-master-v1"
PRESET_DIR = Path(__file__).resolve().parents[1] / "assets/word"
PRESET_FILES = ("layout.json", "typography.json", "sections.json", "template.json", "paths.json", "tests.json", "professional.json")
EXTERNAL = {"column_widths": "source/table-widths.json",
            "structural_sections": "source/section-checks.json"}
ORDER = ("cover", "title_break_before", "toc_depth", "image_max_mm", "even_header", "column_widths",
         "paths", "sections", "template", "layout", "typography", "tests", "structural_sections", "numbering")
# Keep absent optional settings out of the canonical preset and its fingerprint.
OPTIONAL = {"figure_crops", "chart_style"}
LIMIT = 4 * 1024 * 1024


def _require(ok):
    if not ok:
        raise ValueError("Word 配置的预设、字段、路径或数据格式有误。")


def _unique(pairs):
    out = dict(pairs)
    _require(len(out) == len(pairs))
    return out


def _parse(raw):
    _require(isinstance(raw, bytes) and len(raw) <= LIMIT)
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_constant=lambda token: _require(False))
    except (ValueError, RecursionError):
        raise ValueError("Word 配置必须为无重复键的 UTF-8 JSON。") from None


def _file(path):
    path = Path(path)
    parts = tuple(part.casefold() for part in path.absolute().parts)
    _require(not set(parts) & {".git", "profile.json", "profile.example.json"})
    # The author exporter stages its isolated copy below the local exports directory.
    for i, part in enumerate(parts):
        if part == ".uestc":
            _require(i + 2 < len(parts) and parts[i+1] == "exports" and parts[i+2].startswith(".work-"))
    _require(".." not in path.parts and not str(path).startswith(("//", "\\\\")))
    _require(not path.drive or path.is_absolute())
    path = path.absolute()
    _require(all(":" not in part and part.rstrip(" .") == part for part in path.parts[1:]))
    try:
        for part in (*reversed(path.parents), path):
            info = part.lstat()
            _require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT)
        return path
    except OSError:
        raise ValueError("Word 配置或其依赖文件不可用。") from None


def _read(path):
    try:
        return _file(path).read_bytes()
    except OSError:
        raise ValueError("无法读取 Word 配置文件。") from None


def _relative(value):
    _require(isinstance(value, str) and not re.search(r'[\\:<>|?*"\x00-\x1f]', value))
    for part in value.split("/"):
        _require(part and part.rstrip(" .") == part and part.casefold() not in
                 {".git", ".uestc", "profile.json", "profile.example.json"}
                 and not re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])",
                                      part.split(".", 1)[0].rstrip(), re.I))


def _settings(cfg):
    for key, value in cfg["paths"].items():
        if key == "project_root":
            _require(value == ".")
        else:
            _relative(value)
    template = cfg["template"]
    _relative(template["logo_part"])
    names = [template[key] for key in ("cover_file", "declaration_file")]
    for name in names:
        _relative(name)
        _require("/" not in name and name.lower().endswith(".docx"))
    hashes = template["sha256"]
    _require(names[0].casefold() != names[1].casefold() and isinstance(hashes, dict)
             and hashes.keys() == set(names)
             and all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in hashes.values()))
    crops = cfg.get("figure_crops", {})
    if isinstance(crops, str):
        _relative(crops)
        _require(crops.endswith(".json") and crops not in (*EXTERNAL.values(), "word_config.json"))
    else:
        _require(isinstance(crops, dict))
    size = cfg["image_max_mm"]
    _require(isinstance(size, list) and len(size) == 2 and all(_positive(v) for v in size))


def _positive(value):
    return type(value) in (float, int) and value > 0 and value < math.inf


def _professional(template, spec, include_field):
    """The official title page inserts an optional row before the dates."""
    old = template["cover_file"]
    template["cover_file"] = spec["cover_file"]
    del template["sha256"][old]
    template["sha256"][spec["cover_file"]] = spec["sha256"]
    field = spec["field_slot"]
    page, row = field["page"], field["row"]
    skipped = template["skip_rows"][str(page)]
    skipped[:] = [i + (i >= row) for i in skipped]
    if not include_field:
        skipped.append(row)
    else:
        for slot in template["slots"]:
            if slot["page"] == page and slot["row"] >= row:
                slot["row"] += 1
        template["slots"].append(field)
    # Do not silently reuse an academic student's discipline as a degree category.
    names = {"discipline": "degree_category_zh", "discipline_en": "degree_category_en"}
    fields = {}
    for key, required in template["cover_fields"].items():
        fields[names.get(key, key)] = required
        if key == "discipline_en" and include_field:
            fields[field["key"]] = True
    template["cover_fields"] = fields
    template["computed"].update({k: "{" + v + "}" for k, v in names.items()})


def _preset(preset=PRESET, include_field=False):
    data = {"column_widths": {}, "structural_sections": []}
    for name in PRESET_FILES:
        group = _parse(_read(PRESET_DIR / name))
        _require(isinstance(group, dict) and not data.keys() & group.keys())
        data.update(group)
    template = data.get("template")
    _require(isinstance(template, dict) and isinstance(template.get("cover_fields"), dict))
    spec = data.pop("professional")
    if preset == PROFESSIONAL:
        _professional(template, spec, include_field)
    fields = template["cover_fields"]
    _require(fields and all(type(v) is bool for v in fields.values()))
    data["cover"] = dict.fromkeys(fields, "")
    data["template"] = {"required_fields" if k == "cover_fields" else k:
                        [name for name in fields if fields[name]] if k == "cover_fields" else v
                        for k, v in template.items()}
    _require(data.keys() == set(ORDER))
    return {key: data[key] for key in ORDER}


def preset_hash():
    """Bind file names, order and exact bytes of the installed preset."""
    digest = sha256(PRESET.encode())
    for name in PRESET_FILES:
        digest.update(name.encode())
        digest.update(sha256(_read(PRESET_DIR / name)).digest())
    return digest.hexdigest()


def fingerprint(expanded):
    raw = json.dumps(expanded, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf8")).hexdigest()


def dependencies(raw):
    """Additional configuration inputs, excluding the independent image crop manifest."""
    _require(isinstance(raw, dict) and raw and all(isinstance(k, str) for k in raw))
    _require(raw.get("chart_style", "auto") in ("auto", "print", "mono"))
    if "preset" not in raw:
        _require(not any(key.endswith("_file") for key in raw))
        return []
    allowed = (set(ORDER) - EXTERNAL.keys()) | {"preset"} | OPTIONAL | {k+"_file" for k in EXTERNAL}
    if raw["preset"] == PROFESSIONAL:
        allowed.add("include_professional_field")
        if type(raw.get("include_professional_field")) is not bool:
            raise ValueError("专业学位请用 include_professional_field 明确是否设有专业学位领域。")
    _require(raw["preset"] in (PRESET, PROFESSIONAL) and raw.keys() <= allowed)
    files = []
    for key, name in EXTERNAL.items():
        if key + "_file" in raw:
            _require(raw[key + "_file"] == name)
            files.append(name)
    return files


def _external(key, data):
    if key == "column_widths":
        _require(isinstance(data, dict))
        for label, widths in data.items():
            _require(isinstance(label, str) and label and isinstance(widths, list) and widths
                     and all(_positive(w) for w in widths))
    else:
        _require(isinstance(data, list))
        for rule in data:
            _require(isinstance(rule, dict) and rule.keys() <= {"chapter", "titles", "last"}
                     and type(rule.get("chapter")) is int and rule["chapter"] > 0
                     and isinstance(rule.get("titles"), list) and rule["titles"]
                     and all(isinstance(v, str) and v for v in rule["titles"])
                     and type(rule.get("last", False)) is bool)
    return data


def _merge(target, delta, defaults, path=()):
    _require(isinstance(delta, dict))
    for key, value in delta.items():
        if path == ("cover",):
            _require(isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9_]*", key) and value == "")
        elif not path and key in OPTIONAL:
            pass
        elif path == ("template",) and key == "sha256":
            _require(isinstance(value, dict))
            if value.keys() <= target[key].keys():
                target[key].update(value)
                continue
        else:
            if key not in target:
                _require(len(path) == 3 and path[:2] == ("typography", "paragraph_styles") and key in defaults)
            base = target.get(key, defaults.get(key))
            if isinstance(base, dict):
                _merge(base, value, defaults, (*path, key))
                continue
            _require(base is None or type(value) is type(base)
                     or (type(base) in (float, int) and type(value) in (float, int)))
        target[key] = deepcopy(value)


def expand(raw, root, *, read_bytes=None):
    files = dependencies(raw)
    if "preset" not in raw:
        # Internal Word staging may contain an absolute template directory or author-only values.
        _require(raw.keys() <= set(ORDER) | OPTIONAL)
        return deepcopy(raw)
    cfg = _preset(raw["preset"], raw.get("include_professional_field", False))
    delta = {k: v for k, v in raw.items()
             if k not in ("preset", "include_professional_field") and not k.endswith("_file")}
    _merge(cfg, delta, cfg["typography"]["paragraph_defaults"])
    _settings(cfg)
    # A project may override layout settings, never silently substitute a degree type.
    if "degree_category_zh" in cfg["cover"] or "degree_category_en" in cfg["cover"]:
        _require(raw["preset"] == PROFESSIONAL)
    if raw["preset"] == PROFESSIONAL:
        _require(not {"discipline", "discipline_en"} & cfg["cover"].keys())
        _require(("professional_field" in cfg["cover"]) == raw["include_professional_field"])
    for key, name in EXTERNAL.items():
        if name in files:
            try:
                data = read_bytes(name) if read_bytes is not None else _read(Path(root) / name)
            except (OSError, KeyError):
                raise ValueError("缺少 Word 配置的外置文件。") from None
            cfg[key] = _external(key, _parse(data))
    return cfg


def _delta(base, cfg):
    result = {}
    for key, value in cfg.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            diff = _delta(base[key], value)
            if diff:
                result[key] = diff
        elif key not in base or base[key] != value or type(base[key]) is not type(value):
            result[key] = deepcopy(value)
    return result


def degree_of(cfg):
    """Read the degree from the expanded public cover schema, including older full configurations."""
    if "degree_category_zh" not in cfg["cover"]:
        return "academic"
    return "professional-field" if "professional_field" in cfg["cover"] else "professional"


def split(cfg):
    """Return the files to publish, never write to disk or serialize personal cover data."""
    _require(isinstance(cfg, dict) and set(ORDER) <= cfg.keys() <= set(ORDER) | OPTIONAL)
    _require(isinstance(cfg["cover"], dict) and all(v == "" for v in cfg["cover"].values()))
    _require(isinstance(cfg["template"], dict) and isinstance(cfg["template"].get("sha256"), dict))
    degree = degree_of(cfg)
    raw = {"preset": PRESET if degree == "academic" else PROFESSIONAL}
    if degree != "academic":
        raw["include_professional_field"] = degree == "professional-field"
    base = _preset(raw["preset"], raw.get("include_professional_field", False))
    raw.update(_delta(base, {k: v for k, v in cfg.items() if k not in EXTERNAL}))
    if cfg["template"]["sha256"].keys() != base["template"]["sha256"].keys():
        # A renamed input needs a new complete key set, not an extra obsolete mapping.
        raw["template"]["sha256"] = deepcopy(cfg["template"]["sha256"])
    files = {"word_config.json": raw}
    for key, name in EXTERNAL.items():
        if _external(key, cfg[key]):
            raw[key + "_file"] = name
            files[name] = deepcopy(cfg[key])
    expanded = expand(raw, None, read_bytes=lambda p: json.dumps(files[p], ensure_ascii=False).encode())
    _require(expanded == cfg)
    return files


def load(path):
    path = Path(path)
    return expand(_parse(_read(path)), path.parent)


def input_paths(path):
    path = _file(path)
    raw = _parse(_read(path))
    paths = {path, *(_file(path.parent / name) for name in dependencies(raw))}
    crops = raw.get("figure_crops")
    if isinstance(crops, str):
        _relative(crops)
        _require(crops.endswith(".json"))
        paths.add(_file(path.parent / crops))
    return paths


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--config", type=Path, required=True)
    cli.add_argument("--paths", action="store_true", required=True)
    args = cli.parse_args(argv)
    try:
        cfg = load(args.config)
        _settings(cfg)
        _require(cfg["paths"].keys() == _preset()["paths"].keys())
        print(json.dumps(cfg["paths"], ensure_ascii=False))
    except (ValueError, KeyError, TypeError, AttributeError):
        print("无法核对 Word 配置及路径。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
