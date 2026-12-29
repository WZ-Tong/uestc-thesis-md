"""将分章 Markdown 中的单幅图表依次排成横版图册，无需启动 Office。"""
import argparse
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
CHART_MM = (150, 78)
PAGE_MM = (174, 108)
KINDS = ("column", "bar", "line", "stacked_column", "stacked_bar", "area",
         "pie", "doughnut", "scatter")


def check_library(rows):
    """检查青溪图书馆的月报与分馆汇总。其他分章不依赖这些约定。"""
    if tuple(row["kind"] for row in rows) != KINDS:
        raise ValueError("请核对九幅示例的顺序和图表类型。")

    def totals(index):
        return {item["name"]: sum(item["values"]) for item in rows[index]["series"]}

    if totals(0) != totals(1) or totals(0) != {"成人书": 18600, "少儿书": 8040}:
        raise ValueError("借阅量月报与分馆汇总不符。")
    if totals(3) != totals(4) or totals(3) != {"读书会": 21, "讲座": 16, "手工课": 14}:
        raise ValueError("活动场次月报与分馆汇总不符。")
    if sum(totals(6).values()) != 48000 or sum(totals(7).values()) != 2400:
        raise ValueError("馆藏或新增图书合计不符。")
    slots = list(map(int, rows[8]["categories"]))
    guests = rows[8]["series"][0]["values"]
    if (len(slots) != sum(s["values"][-1] for s in rows[3]["series"])
            or [sum(slots), sum(guests)] != [s["values"][-1] for s in rows[5]["series"]]
            or any(n > cap for n, cap in zip(guests, slots))):
        raise ValueError("六月活动明细与月报不符。")


def twips(mm):
    return round(mm * 1440 / 25.4)


def make_album(source, destination, style=None):
    from build_word import IMAGE, Package
    from figure_notes import scan
    from labels import Index, sections
    from media_audit import inspect_media
    from word_chart import chart_specs
    from word_media import image_path, insert_image
    from word_parts import WQ as w, child, paragraph, text

    raw = source.read_text(encoding="utf-8-sig")
    index = Index(sections([("chapter", source.name, raw)]))
    md = index.render(raw, source.name)
    specs = chart_specs(md, source.parent)
    if style is not None:
        # 整册换色时也重置单图的自定义颜色和纹理，以所选样式的默认值为准。
        for spec in specs.values():
            spec["style"] = style
            spec.pop("colors", None)
            spec.pop("patterns", None)
    figures = [m.groups() for line in md.splitlines() if (m := IMAGE.fullmatch(line.strip()))]
    if not specs or [key for key, _, _ in figures] != list(specs):
        raise ValueError("请在分章中只使用带图表标记的单图。")
    if source == HERE / "chapter.md":
        if list(scan(md)[2]) != list(specs):
            raise ValueError("每幅示例均须附有对应的素材说明。")
        check_library(list(specs.values()))

    title = re.search(r"^# (.+)", raw, re.M)
    pkg = Package(title[1] if title else source.stem)
    doc = ET.Element(w + "document")
    body = child(doc, "body")
    styles = ET.Element(w + "styles")
    for name in ("FigurePlaceholder", "FigureCaption"):
        style = child(styles, "style", type="paragraph", styleId=name)
        child(style, "name", val=name)
        properties = child(style, "rPr")
        child(properties, "rFonts", ascii="Times New Roman", hAnsi="Times New Roman", eastAsia="宋体")
        child(properties, "sz", val=22 if name == "FigureCaption" else 4)
    pkg.add("styles.xml", "styles", styles)

    for ident, (key, caption, path) in enumerate(figures, 1):
        p = paragraph(body, "FigurePlaceholder")
        props = p.find(w + "pPr")
        child(props, "keepNext")
        if ident > 1:
            child(props, "pageBreakBefore")
        child(props, "spacing", before=0, after=0, line=240, lineRule="auto")
        child(props, "jc", val="center")
        insert_image(p, pkg, image_path(source.parent, path), ident, caption, CHART_MM, spec=specs[key])
        cap = paragraph(body, "FigureCaption")
        props = cap.find(w + "pPr")
        child(props, "spacing", before=100, after=0, line=340, lineRule="exact")
        child(props, "jc", val="center")
        text(cap, f"图{key}　{caption}")

    section = child(body, "sectPr")
    width, height = map(twips, PAGE_MM)
    child(section, "pgSz", w=width, h=height, orient="landscape")
    child(section, "pgMar", top=twips(9), bottom=twips(6), left=twips(10), right=twips(10),
          header=0, footer=0, gutter=0)

    if destination.suffix.lower() != ".docx":
        raise ValueError("输出文件须以 .docx 结尾。")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        pending = Path(tmp) / "album.docx"
        pkg.save(pending, doc)
        with ZipFile(pending) as archive:
            body = ET.fromstring(archive.read("word/document.xml")).find(w + "body")
            rels = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
            targets = {r.get("Id"): "word/" + r.get("Target") for r in rels}
        audit = inspect_media(pending, source, body, md, targets, {"image_max_mm": CHART_MM}, specs=specs)
        if audit["errors"] or audit["native_charts"] != len(figures):
            raise ValueError(f"图表核对失败 {audit['errors']}")
        # 即使核对期间有人创建同名文件，也不要覆盖。
        with pending.open("rb") as data, destination.open("xb") as output:
            shutil.copyfileobj(data, output)
    print(f"已生成 {len(figures)} 幅可编辑图表，文件为 {destination.name}。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scripts", type=Path, default=HERE.parents[2] / "scripts",
                        help="图表工具所在的 scripts 目录")
    parser.add_argument("--chapter", type=Path, default=HERE / "chapter.md", help="含图表的分章文件")
    parser.add_argument("--out", type=Path, required=True, help="新建的 .docx 文件，不覆盖已有文件")
    parser.add_argument("--style", choices=("mono", "print"), help="整册统一样式，省略时沿用各图的标记")
    args = parser.parse_args()
    if args.out.exists() or args.out.is_symlink():
        parser.error("输出位置已存在，请另选一个新文件。")
    scripts = args.scripts.resolve()
    if not (scripts / "word_chart.py").is_file():
        parser.error("请通过 --scripts 指定含 word_chart.py 的目录。")
    sys.path.insert(0, str(scripts))
    try:
        make_album(args.chapter.resolve(), args.out.absolute(), args.style)
    except FileExistsError:
        parser.error("输出位置已被占用，未覆盖已有文件。")


if __name__ == "__main__":
    main()
