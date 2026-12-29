"""Prepare the public sample in a fresh directory. No user profiles or template copies."""
import argparse
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import word_config as wc


def write(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def prepare(destination, templates=None, *, with_no_appendix=False):
    demo = Path(__file__).resolve().parent
    starter = demo.parent / "starter"
    destination = destination.resolve()
    if destination.is_relative_to(demo.parents[1]):
        raise ValueError("请在技能目录外新建演示工作区")
    manifest = json.loads((starter / "manifest.json").read_bytes())
    if with_no_appendix:
        manifest["editions"].update(json.loads((demo / "no_appendix.json").read_bytes()))
    cfg = wc.load(starter / manifest["config"])
    fmt = json.loads((demo / "format.json").read_bytes())
    if fmt["cover"].keys() != cfg["cover"].keys():
        raise ValueError("演示封面与起步配置字段不符")
    cfg.update(fmt)
    if templates:
        cfg["paths"]["template_dir"] = str(templates.absolute())
    manifest["body"].insert(1, {"kind": "chapter", "file": "chapters/ch02.md", "toc": True})
    sources = [manifest["references_library"], manifest["title"], *(r["file"] for r in manifest["front"].values() if "file" in r),
               *(r["file"] for r in manifest["body"]), "figures/index.json"]
    sources.extend(p.relative_to(demo) for p in (demo / "figures").rglob("*.svg"))
    destination.mkdir(parents=True, exist_ok=False)
    for name in sources:
        src = demo / name
        if not src.is_file():
            src = starter / name
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
    write(destination / manifest["config"], cfg)
    write(destination / "manifest.json", manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="新的工作目录")
    parser.add_argument("--templates", type=Path, help="已有物理模板目录，只在演示工作区记录路径")
    parser.add_argument("--with-no-appendix", action="store_true", help="额外加入无附录版，便于对照演示")
    args = parser.parse_args()
    prepare(args.destination, args.templates, with_no_appendix=args.with_no_appendix)
