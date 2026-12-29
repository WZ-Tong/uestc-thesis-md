"""将按章连续的图、表、式编号迁至稳定标识。默认只读，显式 --write 后才写入。"""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
import word_config as wc
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4

from labels import Index, sections, definitions, TOKEN, NUMBER, FOLLOW, KINDS, widths
from private_export import Refusal, decode, read, relative, explicit


def make_names(rows):
    names, used = {}, set()
    for prefix, source, text in sections(rows):
        counts = Counter()
        for line, kind, number, title, _ in definitions(text):
            counts[kind] += 1
            if number != f"{prefix}-{counts[kind]}":
                raise ValueError(f"{source} 第{line}行 已迁移或原稿编号不连续，须先核对")
            if kind == "式":
                title = re.sub(r"\\(?:mathrm|text|mathbf)", "", title.partition("=")[0])
            else:
                title = title.split("（", 1)[0]
            stem = re.sub(r"[^A-Za-z0-9_\u3400-\u9fff]", "", title)[:24] or "对象"
            name = stem
            i = 1
            while (kind, name) in used:
                i += 1
                name = f"{stem}_{i}"
            used.add((kind, name))
            names[kind+number] = kind+"{"+name+"}"
    return names


def convert(text, names, source):
    parts = []
    pos = 0
    for m in TOKEN.finditer(text):
        if m["keep"]:
            continue
        if m["num"]:
            key = m["old"][0] + m["num"]
        elif m["marker"]:
            key = "图" + m["fig"]
        elif m["tag"]:
            key = "式" + m["tagname"]
        else:
            raise ValueError(f"{source} 含有现成或不完整标识，请先核对")
        if key not in names:
            raise ValueError(f"{source} 未找到 {key} 的题注")
        value = names[key]
        parts.append(text[pos:m.start()])
        pos = m.end()
        if m["marker"]:
            value = m["marker"] + value[1:]
        elif m["tag"]:
            value = m["tag"] + value[1:]
        elif m["old"] == "式（":
            if text[pos:pos+1] != "）":
                raise ValueError(f"{source} 公式引用括号不完整")
            pos += 1
        else:
            if len(m["old"]) > 1:
                # Keep spaces or half-width parentheses verbatim in the projected text.
                value = m["old"]+"{"+key[0]+":"+value[2:]
            # Preserve elided prefixes (e.g. in an existing plan comment).
            while following := FOLLOW.match(text, pos):
                other = key[0]+following[2]
                if other not in names:
                    raise ValueError(f"{source} 未找到 {other} 的题注")
                value += following[1]+"{"+key[0]+":"+names[other][2:]
                pos = following.end()
        parts.append(value)
    return "".join(parts) + text[pos:]


def replace_file(stage, path):
    """Replace one file while retaining the original Windows DACL or Unix mode."""
    if os.name == "nt":
        from ctypes import WinDLL, WinError, get_last_error
        from ctypes.wintypes import BOOL, DWORD, LPCWSTR, LPVOID
        replace = WinDLL("kernel32", use_last_error=True).ReplaceFileW
        replace.argtypes = [LPCWSTR, LPCWSTR, LPCWSTR, DWORD, LPVOID, LPVOID]
        replace.restype = BOOL
        if not replace(str(path), str(stage), None, 0, None, None):
            raise WinError(get_last_error())
    else:
        shutil.copymode(path, stage)
        os.replace(stage, path)


def migrate(manifest, notes=None, write=False):
    root = manifest.parent
    data = decode(read(manifest, private=True))
    originals, edits = {}, {}
    excluded = {manifest, root/relative(data["title"])}
    excluded.update(root/relative(i["file"]) for i in data["front"].values() if "file" in i)
    excluded.update(root/relative(i["file"]) for i in data["body"] if i["kind"] not in KINDS)

    def load(path, suffix):
        if (path in excluded or path in originals or path.name.casefold() == "profile.json"
                or not path.is_relative_to(root) or path.suffix.lower() != suffix):
            raise ValueError("输入须为稿内独立文件 " + path.name)
        originals[path] = read(path, private=True)
        return originals[path].decode("utf-8-sig")

    def store(path, text):
        original = originals[path]
        encoded = text.encode("utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8")
        if encoded != original:
            edits[path] = encoded

    sources = [(row["kind"], root/relative(row["file"])) for row in data["body"] if row["kind"] in KINDS]
    rows = [(kind, path, load(path, ".md")) for kind, path in sources]
    names = make_names(rows)
    converted = [(kind, path, convert(raw, names, path.name)) for kind, path, raw in rows]
    index = Index(sections(converted))
    for (_, path, before), (_, _, after) in zip(rows, converted):
        if index.render(after, path) != before:
            raise ValueError("反向还原不一致 " + path.name)
        store(path, after)

    config = root/relative(data["config"])
    raw = load(config, ".json")
    source = decode(originals[config])
    def dependency(name):
        path = config.parent / relative(name)
        load(path, ".json")
        return originals[path]

    cfg = wc.expand(source, config.parent, read_bytes=dependency)
    widths_file = source.get("column_widths_file")
    target = config.parent / relative(widths_file) if widths_file else config
    if widths_file:
        raw = originals[target].decode("utf-8-sig")
    old = cfg.get("column_widths", {})

    def rename(match):
        key = json.loads(match[0])
        if key in old and re.fullmatch("表"+NUMBER, key):
            return json.dumps(names[key], ensure_ascii=False)
        return match[0]

    # Replace only object keys. Preserve whitespace, encoding and other project overrides.
    raw = re.sub(r'"(?:[^"\\]|\\.)*"(?=\s*:)', rename, raw)
    updated = json.loads(raw)
    restored = widths(updated if widths_file else updated.get("column_widths", {}), index.numbers, True)
    if restored != old or (not widths_file and dict(updated, column_widths=restored) != dict(source, column_widths=old)):
        raise ValueError("列宽配置反向还原不一致")
    store(target, raw)
    if notes:
        raw = load(notes, ".json")
        records = decode(originals[notes])
        converted_records = {names["图"+key]: {k: convert(v, names, key) for k,v in row.items()}
                             for key,row in records.items()}
        if index.records(converted_records) != records:
            raise ValueError("素材索引反向还原不一致")
        text = json.dumps(converted_records, ensure_ascii=False, indent=2)
        if raw.endswith("\n"):
            text += "\n"
        store(notes, text.replace("\n", "\r\n") if "\r\n" in raw else text)
    elif (root/"figures/index.json").exists():
        raise ValueError("存在素材清单，请同时指定 --notes")

    if write and edits:
        with ExitStack() as scratch:
            staged = {}
            for path, content in edits.items():
                stage = path.with_name(".labels-" + uuid4().hex + ".tmp")
                with stage.open("xb") as out:
                    scratch.callback(stage.unlink, missing_ok=True)
                    out.write(content)
                staged[path] = stage
            if any(read(p, private=True) != saved for p, saved in originals.items()):
                raise ValueError("迁移前文件发生变化，请重试")
            changed = []
            try:
                for path, stage in staged.items():
                    replace_file(stage, path)
                    changed.append(path)
            except OSError:
                for path in reversed(changed):
                    staged[path].write_bytes(originals[path])
                    replace_file(staged[path], path)
                raise
    return dict(mode="write" if write else "preview", files=[p.relative_to(root).as_posix() for p in edits],
                counts=dict(Counter(k[0] for k in names)), labels=names)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--notes", help="拟同步迁移的稿内素材清单")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(migrate(explicit(args.manifest), explicit(args.notes) if args.notes else None,
                                 args.write), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError, Refusal) as error:
        parser.error(str(error))
