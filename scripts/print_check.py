"""Screen audited Word artwork for print risks. No rendering or source changes."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import re
import stat

from private_export import Refusal, decode, explicit, ordinary, read, relative, require
import word_svg

NOTES = (
    "只检查回执记录的插图，尺寸来自本次 Word 导出，未渲染页面或验证打印效果。",
    "PNG 透明像素按白纸合成。抽样行列只查连续窄反差，可能漏过斜线和短线，也可能受文字或抗锯齿影响，边缘同色带不一定可裁。",
    "密集版图中的栅格、细间距和小图元抗锯齿都可能触发细线或邻色提示。仅细线项可抽样查看，不能据此认定印刷缺陷。",
    "灰阶示例坐标从左上角起算。百分比相对成品可见区域，像素坐标对应未裁原图，从 0 起算。示例色可能是过渡色。",
    "SVG 仅按静态图元几何及文字锚点估算边距。邻色检查只覆盖共边填色矩形，矢量图没有像素 DPI。",
    "灰度按 RGB 加权近似，未模拟纸张、墨水或色彩配置。近单色、细线和低反差均须人工判断。")
LABELS = {"low_dpi": "有效 DPI 偏低", "margin": "边缘有较宽同色带", "uniform": "近乎整幅同色",
          "low_gray_contrast": "邻色转灰后接近", "fine_lines": "疑似细线"}


def visible(crop):
    values = {k: crop.get(k, 0) for k in "ltrb"}
    require(all(type(v) is int and 0 <= v < 100000 for v in values.values()))
    l, t, r, b = (values[k] / 100000 for k in "ltrb")
    require(l + r < 1 and t + b < 1)
    return l, t, 1 - r, 1 - b


def scan_lines(np, rgb, gray, color, dpi, args, bounds, vertical=False):
    """Inspect adjacent pixels and short high-contrast runs on sampled scanlines."""
    step = max(1, len(gray) // 256)
    lum = gray[::step].astype(np.int16)
    chromatic = color[::step]
    changes = np.abs(np.diff(lum, axis=1))
    y, x = np.nonzero((changes < args.min_gray_gap) & chromatic[:, :-1] & chromatic[:, 1:])
    a = rgb[::step]
    diff = a[y, x].astype(np.int16) - a[y, x + 1]
    valid = np.flatnonzero(np.max(np.abs(diff), axis=1) >= 48)
    edges = len(valid)
    example = None
    if edges:
        # Prefer recurring neighbor colors. Bound memory on noisy or very dense images.
        ids = valid[::max(1, math.ceil(edges/4096))]
        pairs = np.hstack((a[y[ids], x[ids]], a[y[ids], x[ids]+1]))
        common = Counter(map(bytes, pairs)).most_common(1)[0][0]
        candidates = [int(i) for i, pair in zip(ids, pairs) if bytes(pair) == common]
        pick = candidates[len(candidates)//2]
        col, row = int(x[pick]), int(y[pick]) * step
        u, v = (row, col) if vertical else (col, row)
        l, t, r, b = bounds
        x0, y0 = l + u, t + v
        example = dict(colors=["#" + c.hex().upper() for c in (common[:3], common[3:])],
                       gray_gap=int(changes[y[pick], x[pick]]),
                       pixels=[[x0, y0], [x0 + int(not vertical), y0 + int(vertical)]],
                       position_pct=[round(100*(u+.5)/(r-l), 2), round(100*(v+.5)/(b-t), 2)])
    width = None
    for span in range(1, min(9, math.ceil(args.min_line_pt * dpi / 72))):
        if span + 1 >= lum.shape[1]:
            break
        similar = np.abs(lum[:, span+1:] - lum[:, :-span-1]) <= 18
        runs = similar & (changes[:, :-span] >= 60) & (changes[:, span:] >= 60)
        # A repeated straight segment is more informative than scattered glyph edges.
        length = max(3, math.ceil(dpi * 1.5 / 25.4 / step))
        if len(runs) < length or np.count_nonzero(runs) < length:
            continue
        continuous = runs[:len(runs)-length+1].copy()
        for offset in range(1, length):
            continuous &= runs[offset:offset+len(continuous)]
            if not continuous.any():
                break
        if continuous.any():
            width = span * 72 / dpi
            break
    return edges, width, example


def raster(data, mm, crop, args):
    import numpy as np
    from PIL import Image

    l, t, r, b = visible(crop)
    with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as source:
        w, h = source.size
        require(w * h <= 25000000 and getattr(source, "n_frames", 1) == 1)
        dpi = (w * (r-l) * 25.4 / mm[0], h * (b-t) * 25.4 / mm[1])
        bounds = tuple(round(v) for v in (l*w, t*h, r*w, b*h))
        require(bounds[2] - bounds[0] >= 3 and bounds[3] - bounds[1] >= 3)
        part = source.crop(bounds)
        if "A" in part.getbands() or "transparency" in part.info:
            rgba = part.convert("RGBA")
            part = Image.alpha_composite(Image.new("RGBA", part.size, "white"), rgba)
        rgb = np.asarray(part.convert("RGB"))
        gray = np.asarray(part.convert("L"))
    red, green, blue = (rgb[:, :, c] for c in range(3))
    chroma = np.maximum(np.maximum(red, green), blue) - np.minimum(np.minimum(red, green), blue)
    color = chroma >= 16
    color_share = float(color.mean())
    # Restrict adjacency to visibly distinct colors; tiny isolated changes need no flag.
    x, wx, ex = scan_lines(np, rgb, gray, color, dpi[0], args, bounds)
    y, wy, ey = scan_lines(np, rgb.transpose(1, 0, 2), gray.T, color.T, dpi[1], args, bounds, True)
    margin = {}
    for side, axis in (("l", 0), ("t", 1)):
        channels = (red, green, blue)
        hi = np.stack([c.max(axis=axis) for c in channels], axis=1).astype(np.int16)
        lo = np.stack([c.min(axis=axis) for c in channels], axis=1).astype(np.int16)
        for label, order in ((side, 1), ("r" if side == "l" else "b", -1)):
            upper, lower = hi[::order], lo[::order]
            ref = (upper[0] + lower[0]) // 2
            hits = np.flatnonzero(((upper - ref > 10) | (ref - lower > 10)).any(axis=1))
            margin[label] = float(hits[0] / len(lo)) if hits.size else 1.0
    return dict(color="color" if color_share >= .005 else "near_mono",
                color_pixel_share=round(color_share, 5), dpi=round(min(dpi), 2),
                margins=margin, gray_risk_samples=x+y, gray_risk=x+y >= 3,
                gray_examples=[e for e in (ex, ey) if e] if x+y >= 3 else [],
                thin_pt=min((a for a in (wx, wy) if a is not None), default=None))


def channels(color):
    return color.to_bytes(3, "little")


def colored(color):
    values = channels(color)
    return max(values) - min(values) >= 16


def gray_gap(a, b):
    delta = [x-y for x, y in zip(channels(a), channels(b))]
    return abs(sum(n*k for n, k in zip(delta, (.299, .587, .114)))) if max(map(abs, delta)) >= 48 else 256


def vector(data, mm, crop, args):
    require(not any(crop.values()))
    _, (ox, oy, w, h), shapes = word_svg.parse(data)
    widths, palette = [], set()
    boxes = []
    edges = defaultdict(list)
    pairs = 0
    examples = []
    for kind, node, points, fill, stroke, width in shapes:
        if fill is not None and kind not in ("polyline", "line"):
            palette.add(fill)
        if stroke is not None:
            palette.add(stroke)
            widths.append(width * min(mm[0]/w, mm[1]/h) * 72/25.4)
        xs, ys = zip(*points)
        l, t, r, b = min(xs), min(ys), max(xs), max(ys)
        if kind == "rect" and (l, t, r, b) == (ox, oy, ox+w, oy+h) and stroke is None:
            continue
        boxes.append((l, t, r, b))
        if kind != "rect" or fill is None or not colored(fill):
            continue
        for axis, first, last, start, stop in (("x", l, r, t, b), ("y", t, b, l, r)):
            for sign, pos in ((1, first), (-1, last)):
                key = (axis, round(pos, 4))
                for a, z, neighbor in edges.get((key, -sign), ()):
                    if min(stop, z) > max(start, a) and gray_gap(fill, neighbor) < args.min_gray_gap:
                        pairs += 1
                        if len(examples) < 2:
                            mid = (min(stop, z) + max(start, a))/2
                            x, y = (pos, mid) if axis == "x" else (mid, pos)
                            sides = (neighbor, fill) if sign == 1 else (fill, neighbor)
                            examples.append(dict(
                                colors=["#" + channels(c).hex().upper() for c in sides],
                                gray_gap=round(gray_gap(fill, neighbor), 2),
                                position_pct=[round(100*(x-ox)/w, 2), round(100*(y-oy)/h, 2)]))
                edges[(key, sign)].append((start, stop, fill))
    if boxes:
        left, top, right, bottom = zip(*boxes)
        margin = dict(l=(min(left)-ox)/w, t=(min(top)-oy)/h,
                      r=(ox+w-max(right))/w, b=(oy+h-max(bottom))/h)
    else:
        margin = dict.fromkeys("ltrb", 1.)
    return dict(color="color" if any(map(colored, palette)) else "near_mono", dpi=None,
                margins=margin, gray_risk_pairs=pairs, gray_risk=bool(pairs), gray_examples=examples,
                thin_pt=min(widths, default=None))


def analyze(folder, row, args):
    name = relative(row["file"])
    if name.parts[0] == folder.name or name.parts[0] == "figures":
        name = Path(*name.parts[1:])
    require(name.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"))
    file = folder / name
    info = ordinary(file)
    require(stat.S_ISREG(info.st_mode) and info.st_size <= 50*1024*1024)
    data = read(file, private=True)
    if sha256(data).hexdigest() != row["sha256"]:
        return dict(error="fingerprint_mismatch")
    mm = row["width_mm"], row["height_mm"]
    require(all(type(n) in (int, float) and .01 <= n <= 2000 for n in mm))
    if row.get("native_chart") is True:
        pairs = row.get("color_warnings", [])
        require(isinstance(pairs, list) and all(isinstance(pair, dict)
                and set(pair) == {"first", "second", "gap"}
                and all(type(v) is int and 0 <= v <= 100000 for v in pair.values())
                and pair["gap"] < 25 for pair in pairs))
        return dict(native_chart=True, format=name.suffix.lower()[1:],
                    issues=["low_gray_contrast"] if pairs else [],
                    color_warnings=pairs, palette_checked="color_warnings" in row,
                    width_mm=mm[0], height_mm=mm[1], dpi=None)
    require(name.suffix.lower() not in (".csv", ".xlsx"))
    crop = row.get("crop") or {}
    check = vector if name.suffix.lower() == ".svg" else raster
    metrics = check(data, mm, crop, args)
    issues = []
    if metrics["dpi"] is not None and metrics["dpi"] < args.min_dpi:
        issues.append("low_dpi")
    if metrics["thin_pt"] is not None and metrics["thin_pt"] < args.min_line_pt:
        issues.append("fine_lines")
    if metrics["gray_risk"]:
        issues.append("low_gray_contrast")
    maximum = max(metrics["margins"].values())
    if maximum >= args.max_blank:
        issues.append("uniform" if maximum == 1 else "margin")
    metrics["margins"] = {k: round(v, 4) for k, v in metrics["margins"].items()}
    if metrics["thin_pt"] is not None:
        metrics["thin_pt"] = round(metrics["thin_pt"], 4)
    return dict(metrics, issues=issues, width_mm=mm[0], height_mm=mm[1],
                crop={k: crop.get(k, 0) for k in "ltrb"}, format=name.suffix.lower()[1:])


def check(args):
    folder = explicit(str(args.figures))
    audit = explicit(str(args.audit))
    require(stat.S_ISDIR(ordinary(folder).st_mode) and audit.suffix.lower() == ".json")
    require(ordinary(audit).st_size <= 100*1024*1024)
    report = decode(read(audit, private=True))
    art = report["artwork"]
    if report.get("schema") in ("thesis-checkpoint/1", "thesis-preview/1"):
        require(report["mode"] == "word")
        chapters = art["chapters"]
    else:
        require(report["ok"] is True)
        chapters = report["title_counts"]["chapters"]
    images = art["images"]
    require(isinstance(images, list) and 0 < len(images) == art["embedded"]
            and type(chapters) is int and chapters > 0)
    items = []
    for index, row in enumerate(images, 1):
        label = row.get("item", "") if isinstance(row, dict) else ""
        if not isinstance(label, str) or not re.fullmatch(r"[A-Z0-9]+-\d+[a-z]?", label):
            label = "#" + str(index)
        source = None
        try:
            path = relative(row["file"])
            require(path.suffix.lower() in (".svg", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"))
            source = path.as_posix()
            metrics = analyze(folder, row, args)
        except ImportError:
            metrics = dict(error="install_pillow_and_numpy")
        except (OSError, Refusal, ValueError, TypeError, AttributeError, KeyError, OverflowError):
            metrics = dict(error="missing_invalid_or_unsupported")
        issues = metrics.get("issues", [])
        group = ("unavailable" if "error" in metrics else "chart" if metrics.get("native_chart") and not issues
                 else "unflagged" if not issues else
                 "fine_only" if issues == ["fine_lines"] else "priority")
        items.append(dict(item=label, file=source, group=group, **metrics))
    totals = Counter(flag for m in items for flag in m.get("issues", ()))
    failed = sum("error" in m for m in items)
    colors = Counter(m["color"] for m in items if "color" in m)
    return dict(ok=not failed, scope="offline_screening_only", chapters=chapters, total=len(items),
                checked=len(items)-failed, unavailable=failed, colors=dict(colors),
                priority=sum(m["group"] == "priority" for m in items),
                fine_only=sum(m["group"] == "fine_only" for m in items),
                multiple=sum(len(m.get("issues", ())) > 1 for m in items),
                flagged=sum(bool(m.get("issues")) for m in items), flags=dict(totals),
                limits={k: v for k, v in vars(args).items() if k not in {"figures", "audit", "json", "format"}},
                items=items, notes=list(NOTES))


ORDER = ("low_gray_contrast", "low_dpi", "uniform", "margin", "fine_lines")
GROUPS = (("priority", "优先复核"), ("unavailable", "无法检查"),
          ("chart", "内嵌图表（来源指纹、尺寸与构建时的配色提示）"),
          ("fine_only", "仅细线提示，建议抽查"), ("unflagged", "未触发阈值"))


def evidence(item, limits):
    if item.get("native_chart"):
        note = "图例、填充纹理和线型仍需在Word中复核"
        if item.get("color_warnings"):
            def label(n):
                return str(n) if n else "白底"
            pairs = "、".join(f"{label(p['first'])}与{label(p['second'])}差{p['gap']}"
                            for p in item['color_warnings'][:6])
            return "图例序号间的灰阶差小于25（构建时检查） " + pairs + "。" + note
        return ("构建时未发现灰阶差小于25的配色。" if item.get("palette_checked")
                else "旧回执未记录配色检查。") + note
    if "error" in item:
        return {"fingerprint_mismatch": "原图指纹与回执不符",
                "install_pillow_and_numpy": "缺少 Pillow 或 NumPy"}.get(item["error"], "原图缺失、路径异常或格式不支持")
    notes = []
    if len(item["issues"]) > 1:
        notes.append(f"{len(item['issues'])} 项重叠")
    for issue in ORDER:
        if issue not in item["issues"]:
            continue
        text = LABELS[issue]
        if issue == "low_gray_contrast":
            for sample in item["gray_examples"]:
                x, y = sample["position_pct"]
                text += f"  ({x:g}%, {y:g}%) " + " / ".join(sample["colors"]) + f" Δ灰阶 {sample['gray_gap']:g}"
                if "pixels" in sample:
                    text += " 原图 " + " → ".join(f"({i},{j})" for i, j in sample["pixels"])
        if issue == "fine_lines":
            text += f" {item['thin_pt']:g} pt"
        if issue == "margin":
            text += " " + "、".join(name + f"{item['margins'][side]:.1%}"
                                  for side, name in zip("ltrb", "左上右下")
                                  if item["margins"][side] >= limits["max_blank"])
        notes.append(text)
    return "。".join(notes) or "—"


def describe(report, markdown=False):
    if "error" in report:
        return report["error"]
    limits = report["limits"]
    lines = ["# 图件印前筛查", ""] if markdown else []
    lines.extend([f"已检查 {report['checked']}/{report['total']} 幅，彩色 {report['colors'].get('color', 0)} 幅，"
                  f"近单色 {report['colors'].get('near_mono', 0)} 幅，无法检查 {report['unavailable']} 幅。",
                  "", f"建议优先复核 {report['priority']} 幅，其中 {report['multiple']} 幅有多项提示。"
                  f"另有 {report['fine_only']} 幅仅提示细线，可抽样核对。以下各项计数有重叠。", ""])
    for key in ORDER[:-1]:
        refs = [(n, m["item"]) for n, m in enumerate(report["items"], 1) if key in m.get("issues", [])]
        links = "、".join(f"[{label}](#fig-{n})" if markdown else label for n, label in refs)
        lines.append(f"- {LABELS[key]}  {len(refs)} 幅  {links}".rstrip())
    lines.extend(["", f"筛查阈值为灰阶差小于 {limits['min_gray_gap']:g}、有效 DPI 低于 {limits['min_dpi']:g}、"
                  f"单边同色带至少 {limits['max_blank']:.1%}、线宽小于 {limits['min_line_pt']:g} pt。",
                  "", *["- " + message for message in report["notes"]]])
    if markdown:
        lines.extend(["", "## 图位索引", ""])
        chapters = defaultdict(list)
        for n, item in enumerate(report["items"], 1):
            label = item["item"]
            chapters[label.split("-")[0]].append(f"[{label}](#fig-{n})")
        for chapter, links in chapters.items():
            lines.append("- " + chapter + "  " + "、".join(links))
    for group, title in GROUPS:
        rows = [(n, m) for n, m in enumerate(report["items"], 1) if m["group"] == group]
        if not rows:
            continue
        if group == "priority":
            rows.sort(key=lambda pair: (min(ORDER.index(k) for k in pair[1]["issues"]), -len(pair[1]["issues"])))
        lines.extend(["", ("## " if markdown else "") + title + f"（{len(rows)} 幅）", ""])
        if markdown:
            lines.extend(["| 图位 | 原图相对路径 | 色彩及成品尺寸 | 复核依据 |", "|---|---|---|---|"])
        for n, item in rows:
            label, path = item["item"], item["file"] or "路径无效"
            detail = evidence(item, limits)
            dimensions = "—"
            if "error" not in item:
                color = "原生图表" if item.get("native_chart") else "彩色" if item["color"] == "color" else "近单色"
                dimensions = f"{color} {item['width_mm']:g} × {item['height_mm']:g} mm"
                if item["dpi"] is not None:
                    dimensions += f"  {item['dpi']:g} DPI"
            if markdown:
                code = chr(96)
                path = path.replace(code, "%60")
                lines.append(f'| <a id="fig-{n}"></a>{label} | {code}{path}{code} | {dimensions} | {detail} |')
            else:
                lines.append(f"{label}  {path}  {dimensions}  {detail}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--figures", required=True)
    parser.add_argument("--audit", required=True, help="word_audit.json 或含图件清单的 Word checkpoint.json")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--format", choices=("text", "json", "md"), default="text")
    output.add_argument("--json", dest="format", action="store_const", const="json")
    parser.add_argument("--min-dpi", type=float, default=300)
    parser.add_argument("--min-line-pt", type=float, default=.3)
    parser.add_argument("--max-blank", type=float, default=.12, help="每边同色带占比，取值 (0,1]")
    parser.add_argument("--min-gray-gap", type=float, default=25, help="0 至 255 灰阶差")
    args = parser.parse_args(argv)
    try:
        require(0 < args.min_dpi < 100000 and 0 < args.min_line_pt < 100
                and 0 < args.max_blank <= 1 and 0 <= args.min_gray_gap <= 255)
        result = check(args)
    except (OSError, Refusal, TypeError, KeyError, AttributeError, ValueError, OverflowError):
        result = dict(ok=False, error="无法核实 Word 图件清单。请核对参数、章节、插图和回执版本。")
    print(json.dumps(result, ensure_ascii=False) if args.format == "json" else describe(result, args.format == "md"))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
