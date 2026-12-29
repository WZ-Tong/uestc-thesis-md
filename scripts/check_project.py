"""Read-only, source-oriented diagnostics. No assembly, rendering or profile lookup."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

if __name__ == '__main__':
    sys.dont_write_bytecode = True

import word_config as wc
import editions
import labels
import panel_schema
import formula_check
import figure_notes as figures
from assemble_md import bibliography_records, inspect_abstract, split_source_notes
from markdown_paths import TOKENS, PROTECTED, source_base
from overview import parse_overview
from private_export import Refusal, explicit, ordinary, read, relative, template_dir
from word_media import image_path
from word_numbering import Numbering
from word_notes import CITATIONS, IDENTIFIER, KEY
from reference_library import library_path, load_records, stub_warning


BAD = (OSError, UnicodeError, ValueError, Refusal)
MARKUP = re.compile(PROTECTED, re.M)
INLINE = re.compile(r'(?<!\\)\[\^ref-('+IDENTIFIER+r')\]')
SUSPECT = re.compile(r'(?<!\\)\[(?:\^\s*(?!\d+\])|ref[-_: ]?\d|@[a-z])', re.I)
CAPTION = re.compile(r'^(?:!\[|\*\*)([图表])(' + figures.NUMBER + r')\s')
EQUATION = re.compile(r'\\tag\{(' + figures.NUMBER + r')\}')
MENTION = re.compile(r'(?:([图表])\s*|式\s*[(（])(' + figures.NUMBER + r')(?!\d)')
OMIT = re.compile(editions.MARK.pattern + '.*?' + editions.MARK.pattern)
BLANK = re.compile(r'!\[[^\]]*\]\(\s*\)')
EMPTY_LINK = re.compile(r'(?<![!\\])\[(?!\^)([^\[\]\n]+)\]\([ \t]*\)')


def line_at(text, needle):
    i = text.find(json.dumps(needle, ensure_ascii=False))
    return 1 if i < 0 else text.count('\n', 0, i) + 1


def error_line(error):
    match = re.search(r'第(\d+)行', str(error))
    return int(match[1]) if match else 1


class Check:
    def __init__(self, manifest):
        self.root = manifest.parent
        self.manifest = manifest
        self.issues = []
        self.inputs = {manifest}
        self.sources = []
        self.refs = {}
        self.stubs = set()
        self.art = {}
        self.counts = Counter()
        self.outputs = {}
        self.protection = None

    def report(self, path, line, code, message, warning=False):
        self.issues.append(dict(file=path.relative_to(self.root).as_posix(), line=line,
                                level='warning' if warning else 'error',
                                code=code, message=message))

    def load(self, path):
        if path.name.casefold() == "profile.json":
            self.report(path, 1, "private-path", "公开清单和配置不能指向个人档案。")
            return None, ""
        try:
            text = read(path).decode('utf-8-sig')
            data = json.loads(text, object_pairs_hook=figures.unique)
            if not isinstance(data, dict):
                raise ValueError()
            return data, text
        except json.JSONDecodeError as e:
            self.report(path, e.lineno, 'json', 'JSON 格式错误，请检查逗号和引号')
        except BAD:
            self.report(path, 1, 'json', '请检查文件、路径、UTF-8 编码和重复键')
        return None, ''

    def run(self):
        m, self.raw = self.load(self.manifest)
        if m is None:
            return
        self.config = self.root / relative(m['config'])
        cfg, cfgtext = self.load(self.config)
        if cfg is None:
            return
        self.inputs.add(self.config)
        if self.protection and isinstance(cfg.get("cover"), dict) and any(cfg["cover"].values()):
            self.report(self.config, line_at(cfgtext, "cover"), "public-cover",
                        "Git 稿封面字段未留空。请先核对脱敏范围，将个人信息留在作者本机档案中。", True)
        if self.protection and "preset" not in cfg:
            self.report(self.config, 1, "word-config-legacy",
                        "此稿沿用旧版完整 Word 配置。可迁移为引用技能预设的精简配置。", True)
        try:
            dependencies = wc.dependencies(cfg)
            self.inputs.update(self.root / relative(name) for name in dependencies)
            width_file = cfg.get("column_widths_file")
            cfg = wc.expand(cfg, self.root)
        except BAD + (TypeError, KeyError):
            self.report(self.config, 1, "word-config",
                        "请核对 Word 预设及分离的列宽、分节检查文件路径和内容。")
            return
        if cfg['paths'].get('project_root', '.') not in ('.','./'):
            self.report(self.config,line_at(cfgtext,'project_root'),'project-root',
                        '工程根须为配置所在目录，请检查 paths.project_root')
        self.labels = cfg['sections']
        self.numbering = Numbering(cfg)
        self.man = m
        if "references_library" in m:
            try:
                library = self.root / library_path(m)
                self.inputs.add(library)
                records, self.stubs = load_records(self.root, m)
                self.refs.update(dict.fromkeys(records, 1))
            except BAD + (TypeError, KeyError):
                self.report(self.manifest, line_at(self.raw, 'references_library'), 'reference-library',
                            '检查文献库路径、JSON、著录和键是否有效或重复')
        self.draft = self.root / relative(cfg['paths']['draft'])
        source_base(m, self.manifest)
        self.variants = set()
        try:
            specs = editions.profiles(m, cfg, root=self.root)
        except editions.TitleError as exc:
            self.report(self.config, line_at(cfgtext, 'docx'), 'docx-title', str(exc))
            specs = {}
        except (ValueError, TypeError, KeyError):
            self.report(self.manifest, line_at(self.raw, 'editions'), 'editions',
                        '检查各版开关、合稿目录、输出路径及重复名称')
            specs = {}
        for spec in specs.values():
            self.variants.add(spec['include_appendices'])
            for key, value in {**spec['outputs'], **spec}.items():
                if key in ('outputs', 'include_appendices'):
                    continue
                path = self.root / relative(value)
                try:
                    ordinary(path)
                    if path.is_dir() != (key == 'audit_dir'):
                        raise ValueError()
                except FileNotFoundError:
                    pass
                except BAD:
                    self.report(self.manifest, line_at(self.raw, value), 'output-path',
                                '输出类型不符或路径经过链接')
                self.outputs[path] = key
        self.templates(cfg, cfgtext)
        order = self.labels['front_order']
        body = m['body']
        kinds = [i['kind'] for i in body]
        if (set(order) != set(m['front']) or len(order) != len(set(order))
                or kinds.count('references') != 1 or 'chapter' not in kinds
                or kinds.index('references') < max(i for i,k in enumerate(kinds) if k == 'chapter')):
            self.report(self.manifest, line_at(self.raw, 'body'), 'structure',
                        '核对前置部分、正文章节和唯一的参考文献表次序')
        entries = [('title', {'file': m['title']})]
        entries += [(k, row) for k,row in m['front'].items()
                    if k not in ('toc', 'figure_list', 'table_list')]
        entries += [(row['kind'], row) for row in body]
        loaded = []
        for kind, item in entries:
            name = item['file']
            try:
                path = self.root / relative(name)
            except Refusal:
                self.report(self.manifest, line_at(self.raw, name), 'source-path',
                            '分章须用稿内相对路径，不得越界')
                continue
            if path in self.inputs or path.suffix.lower() != '.md':
                self.report(self.manifest, line_at(self.raw, name), 'source-repeat',
                            '源文件重复或扩展名不是 .md')
                continue
            self.inputs.add(path)
            try:
                text = read(path).decode('utf-8-sig').replace('\r\n', '\n')
            except BAD:
                self.report(path, 1, 'source', '无法读取本地 UTF-8 源文件，请检查是否缺失或经过链接')
                continue
            loaded.append((kind, path, item, text))
        self.index = labels.Index(labels.sections((k,p,t) for k,p,_,t in loaded))
        try:
            labels.widths(cfg.get("column_widths", {}), self.index.numbers, True)
        except ValueError:
            location = self.root / relative(width_file) if width_file else self.config
            self.report(location, 1 if width_file else line_at(cfgtext, 'column_widths'),
                        'width-label', '核对表格列宽的标识和对应题注')
        chart_sources = []
        for kind, path, item, text in loaded:
            if kind in labels.KINDS:
                text = self.index.render(text, path)
            self.source(path, kind, item, text)
            if kind in labels.KINDS:
                chart_sources.append((path, split_source_notes(text)[0]))
        if any(re.search(r'<!--\s*图表|!\[[^\]\n]*\]\([^()\n]*\.(?:csv|xlsx)\)', t, re.I) for _,t in chart_sources):
            self.charts(chart_sources, chart_style=cfg.get('chart_style','auto'))
        if len(self.counts) > 1:
            self.report(self.manifest, line_at(self.raw, 'keywords'), 'keywords', '双语关键词数量不一致')
        for include in sorted(self.variants):
            self.references(include)
        self.inventory()
        for output, key in self.outputs.items():
            if (output in self.inputs or any(output in p.parents for p in self.inputs)
                    or any(p in output.parents for p in self.inputs)
                    or any((key != 'audit_dir' or other != 'audit_dir') and p in output.parents
                           for p,other in self.outputs.items())):
                self.report(self.manifest, line_at(self.raw, output.relative_to(self.root).as_posix()),
                            'collision', f'输出 {key} 与输入或其他输出重叠')

    def charts(self, sources, *, chart_style='auto'):
        """Inspect only requested datasets and visible source tables, without exporting."""
        from markdown_paths import rebase
        import word_chart as wc_chart
        tables, requests = [], []
        for path, text in sources:
            lines = text.splitlines()
            for i, line in wc_chart._visible_lines(lines):
                if wc_chart._TABLE.fullmatch(line):
                    end = i+1
                    while end < len(lines) and not lines[end].strip():
                        end += 1
                    while end < len(lines) and lines[end].strip().startswith('|'):
                        end += 1
                    tables.append('\n'.join(lines[i:end]))
                if re.match(r'<!--\s*图表', line):
                    requests.append((path, i+1, line, lines[i+1].strip() if i+1<len(lines) else ''))
                elif re.fullmatch(r'!\[[^\]]*\]\([^()]*\.(?:csv|xlsx)\)', line, re.I):
                    if not i or not wc_chart._MARKER.fullmatch(lines[i-1].strip()):
                        self.report(path, i+1, 'chart', '数据单图须在上一行声明图表列、轴标题、模式和样式')
        context = '\n\n'.join(tables)
        folder = self.draft.parent
        for path, line, marker, image in requests:
            try:
                target = rebase(image, source_base(self.man, path), folder, folder)
                spec, = wc_chart.chart_specs(marker+'\n'+target+'\n\n'+context, folder,
                                               chart_style=chart_style).values()
                warnings = wc_chart.zero_warnings(spec)
                gray = wc_chart.color_warnings(spec)
            except BAD + (TypeError, KeyError, IndexError, ArithmeticError):
                self.report(path, line, 'chart', '请核对图表类型、配色、文件、工作表、列名、数值及变化率基准')
                continue
            if gray:
                label = "扇区" if spec.get('kind') in ('pie', 'doughnut') else "系列"
                def position(i):
                    return f"{label}{i}" if i else "白底"
                pair = min(gray, key=lambda x: x["gap"])
                self.report(path, line, 'chart-gray',
                            f"图表{position(pair['first'])}与{position(pair['second'])}的灰阶差为{pair['gap']}，"
                            "请检查纹理、线型或标记能否区分，必要时调整配色。", True)
            for kind, label in [('category', '分类'), ('series', '系列')]:
                ids = [str(w['index']) for w in warnings if w['kind']==kind]
                if ids:
                    positions = '、'.join(ids[:8]) + (f'等共{len(ids)}' if len(ids)>8 else '')
                    self.report(path, line, 'chart-zero-'+kind,
                                f'图表可见{label}第{positions}项在绘图精度下全为零，请核对是否有比较意义。有效零值会保留。', True)

    def templates(self, cfg, text):
        tpl = cfg['template']
        names = [tpl[k] for k in ('cover_file', 'declaration_file')]
        if len(set(names)) != 2 or set(names) != set(tpl['sha256']):
            self.report(self.config, line_at(text, 'template'), 'template-config',
                        '请分别指定两份模板，并为每个文件登记指纹')
        for key in ('cover_file', 'declaration_file'):
            name = tpl[key]
            line = line_at(text, key)
            try:
                path = relative(name)
                sig = tpl['sha256'].get(name, '')
                if path.name != name or path.suffix.lower() != '.docx' or not re.fullmatch('[a-fA-F0-9]{64}', sig):
                    raise ValueError()
                folder = template_dir(self.root, cfg['paths']['template_dir'])
                self.inputs.add(folder / path)
                if sha256(read(folder / path, private=True)).hexdigest() != sig.lower():
                    self.report(self.config, line, 'template-hash', f'{key} 与登记的 SHA-256 不同')
            except FileNotFoundError:
                self.report(self.config, line, 'template-missing', f'未放置 {key}，导出 Word 前需补齐', True)
            except BAD:
                self.report(self.config, line, 'template-path', f'检查 {key} 本地路径和指纹设置')

    def source(self, path, kind, item, text):
        try:
            raw, _ = split_source_notes(text)
            clean, sections = parse_overview(raw, '')
        except ValueError as e:
            self.report(path, error_line(e), 'annotation', '检查 overview、plan 或分章预览文献的格式、位置与闭合')
            return
        clean = clean.strip()
        tops = [s for s in sections if s['level'] == 1]
        if not clean.startswith('# ') or len(tops) != 1:
            self.report(path, tops[1]['start'] if len(tops)>1 else 1, 'heading', '分章须以唯一的一级标题开头')
            return
        first = tops[0]
        title = first['title']
        if kind == 'title':
            if not re.fullmatch(r'# [^\n]+\n\n## [^\n]+', clean):
                self.report(path, 1, 'title', '题名须为一级中文、二级英文，中间空一行')
        elif kind in ('chapter', 'appendix'):
            try:
                self.numbering.begin(title)
                if self.numbering.scope != kind:
                    raise ValueError()
            except ValueError:
                self.report(path, first['start'], 'chapter', '核对章、附录标题格式和排列顺序')
            digits = []
            for s in sections[1:]:
                depth = s['level'] - 1
                if depth > len(digits) + 1 or depth > 3:
                    self.report(path, s['start'], 'heading-depth', '小节标题跳级或超过四级')
                    continue
                digits = digits[:depth-1] + [digits[depth-1]+1 if len(digits)>=depth else 1]
                wanted = '.'.join([first['number'], *map(str,digits)])
                if not re.match(re.escape(wanted) + r'\s+\S', s['title']):
                    self.report(path, s['start'], 'heading-number', f'小节标题应以 {wanted} 和空格起始')
        elif title != self.labels.get(kind):
            self.report(path, first['start'], 'heading-name', '一级标题与配置中的栏目名称不符')
        if 'keywords' in item:
            try:
                stats = inspect_abstract(clean, item, self.labels, self.man['keywords'])
                self.counts[stats['keyword_count']] += 1
            except ValueError:
                self.report(path, len(raw.rstrip().splitlines()), 'abstract', '核对摘要长度与末段关键词格式、数量')
        def mask(match):
            token = match[0]
            if token.startswith('<!--'):
                if re.fullmatch(r'<!--\s*图表[：:]\s*\{[^\r\n]+\}\s*-->', token):
                    return '\n' * token.count('\n')
                if any(rx.fullmatch(token) for rx in (editions.MARK, figures.NOTES, figures.HINT,
                                                        panel_schema.START)):
                    return token
                if not re.match(r'<!--[ \t]*(overview|plan)[ \t]*:', token):
                    self.report(path, raw.count('\n', 0, match.start())+1, 'marker', '未识别的 HTML 注释或标记')
            return '\n' * token.count('\n')
        masked = MARKUP.sub(mask, raw)
        for i,line in enumerate(masked.splitlines(), 1):
            if re.search(r'<!--|-->', MARKUP.sub('',line)):
                self.report(path, i, 'marker', '注释标记未闭合或多余')
        if kind not in ('title', 'references'):
            for n, code, message in formula_check.issues(raw, self.labels):
                self.report(path, n, code, message)
        self.links(path, masked)
        if kind == 'references' and "references_library" in self.man:
            if clean != "# "+self.labels["references"]:
                self.report(path, 1, 'duplicate-ref', '使用文献库时只保留一级标题，不重复维护题录')
        elif kind == 'references':
            for i, line in enumerate(masked.splitlines(), 1):
                if not line.strip() or line.startswith('# '):
                    continue
                try:
                    key, = bibliography_records('#\n'+line).keys()
                    if key in self.refs:
                        self.report(path, i, 'duplicate-ref', f'{key} 与第 {self.refs[key]} 行重复')
                    self.refs[key] = i
                except ValueError:
                    self.report(path, i, 'reference', '题录应使用正整数编号，如 [1] 著录文字')
        try:
            edits = []
            editions.project(masked, True, '', edits)
        except ValueError as e:
            self.report(path, error_line(e), 'appendix-only', '核对 appendix-only 标记的成对、嵌套及允许范围')
            return
        blocks = {i for d in edits if d['kind']=='block' for i in range(d['line'], d['end']+1)}
        self.sources.append((kind, path, masked.splitlines(), blocks, sections))

    def links(self, path, text):
        base = source_base(self.man, path)
        lines = text.splitlines()
        group = False
        for i,line in enumerate(lines, 1):
            stripped = line.strip()
            single = figures.IMAGE.fullmatch(stripped)
            panel = panel_schema.PANEL.fullmatch(stripped)
            # The full group syntax is validated by figures.scan below. Also
            # catch panel rows that are not preceded by any group declaration.
            if panel and not group:
                self.report(path, i, 'panels', '分图不在图组内，请核对相邻的布局标记、分图和父题')
            if not panel:
                group = bool(panel_schema.START.fullmatch(stripped))
            if BLANK.fullmatch(stripped):
                self.report(path, i, 'placeholder', '图件仍为占位，嵌图前请补齐', True)
                if single:
                    hint = figures.HINT.fullmatch(lines[i].strip()) if i < len(lines) else None
                    if not hint or not hint[1].strip():
                        self.report(path, i, 'placeholder-note', '空地址单图请在下一行写明待绘内容', True)
            elif stripped.startswith('![') and not (single or panel):
                self.report(path, i, 'figure', '检查图片语法、编号和图题')
            if (line.lstrip().startswith(('> 【待补】','【待填】'))
                    or line.strip() in ('（待作者撰写）','（待作者核定）')):
                self.report(path, i, 'pending', '存在待补或待填内容', True)
            if any(match[1].strip() for match in EMPTY_LINK.finditer(line)):
                self.report(path, i, 'link-placeholder', '链接地址为空，请补齐目标或改为普通文字', True)
            for token in TOKENS.finditer(line):
                addr = token['target'] or token['ref']
                if not addr:
                    continue
                addr = addr.strip('<>')
                image = bool(token['image'])
                if not image and re.match(r'^(?:https?://|mailto:|#|\?)',addr,re.I):
                    continue
                try:
                    if image:
                        image_path(None, re.sub(r'^(?:\.\./|\./)+', '', addr))
                    else:
                        addr = unquote(re.split('[?#]',addr,maxsplit=1)[0])
                    directory = not image and addr.endswith('/')
                    if directory:
                        addr = addr[:-1]
                    # Walk lexical parents before any filesystem access. No network paths.
                    dest = base
                    for part in addr.split('/'):
                        if part == '..':
                            if dest == self.root:
                                raise ValueError()
                            dest = dest.parent
                        elif part != '.':
                            dest = dest / relative(part)
                    if image:
                        loc = dest.relative_to(self.draft.parent).as_posix()
                        ordinary(dest)
                        if image_path(self.draft.parent,loc) is None:
                            raise FileNotFoundError()
                        self.inputs.add(dest)
                    else:
                        ordinary(dest)
                        if directory and not dest.is_dir():
                            raise ValueError()
                except FileNotFoundError:
                    self.report(path,i,'image-missing' if image else 'link-missing',
                                '找不到图片文件' if image else '找不到本地链接目标')
                except BAD:
                    self.report(path,i,'image-path' if image else 'link-path',
                                '路径格式错误、越界或经过链接，请用稿内相对路径')
        try:
            _, pending, notes = figures.scan(text)
            for pos, key in pending.items():
                self.art[key] = (path, max(1,pos), notes.get(key))
        except ValueError as e:
            start = next((i for i,line in enumerate(lines,1) if '分图 F' in line), 1)
            self.report(path, error_line(e) if '行' in str(e) else start,
                        'panels', '检查分图、父题、图号与相邻素材注释')

    def inventory(self):
        index = self.root / 'figures/index.json'
        try:
            ordinary(index)
        except FileNotFoundError:
            return
        except BAD:
            self.report(index, 1, 'materials', '素材清单路径异常')
            return
        self.inputs.add(index)
        records, text = self.load(index)
        if records is None:
            return
        try:
            records = self.index.records(records)
        except (ValueError, TypeError, AttributeError):
            self.report(index, 1, 'materials', '核对素材清单的标识及引用')
            return
        for key,(p,line,data) in self.art.items():
            if not data or records.get(key) != data:
                self.report(p,line,'materials',f'图{key} 的相邻素材注释与清单缺失或不符')
        for key in records.keys() - self.art.keys():
            self.report(index,line_at(text,key),'unused-art','素材清单有未用图号',True)

    def references(self, include):
        label = '含附录' if include else '无附录'
        seen = set()
        objects = set()
        targets = set()
        mentions = []
        after = False
        for kind,path,lines,blocks,sections in self.sources:
            if kind == 'references':
                after = True
                continue
            if kind == 'appendix':
                if not include:
                    continue
                targets.update(s['number'] for s in sections)
            for n,line in enumerate(lines,1):
                if not include and n in blocks:
                    continue
                line = editions.MARK.sub('',line) if include else OMIT.sub('',line)
                if not line.strip() or line.lstrip().startswith('<!--'):
                    continue
                if not include:
                    try:
                        editions.no_appendix(line,'')
                    except ValueError:
                        self.report(path,n,'appendix-leak','无附录版仍含附录标记或指向')
                if kind != 'appendix' or not line.startswith('#'):
                    for target in editions.APP_REFERENCE.findall(line):
                        mentions.append((path,n,target,targets))
                if obj := CAPTION.match(line.strip()):
                    key = obj[1]+obj[2]
                elif line.strip().startswith('$$'):
                    tag = EQUATION.search(line)
                    if not tag:
                        continue
                    key = '式'+tag[1]
                else:
                    key = None
                if key:
                    if key in objects:
                        self.report(path,n,'duplicate-object',f'编号重复 {key}')
                    objects.add(key)
                prose = re.sub(r'\$[^$\n]*\$|!\[[^\]]*\]\([^)]*\)', '', line)
                if not key:
                    for objtype,num in MENTION.findall(prose):
                        mentions.append((path,n,(objtype or '式')+num,objects))
                if SUSPECT.search(INLINE.sub('',prose)) or re.search(KEY+':', prose):
                    self.report(path,n,'citation-syntax','正文请用 [^ref-author2020]，题录集中在文献库')
                for group in re.findall(CITATIONS, prose):
                    keys = INLINE.findall(group)
                    if len(keys) != len(set(keys)):
                        self.report(path,n,'citation-repeat','同一处的连续引文有重复键')
                if INLINE.search(prose) and (line.startswith('#') or kind not in
                        ('chapter','acknowledgements','appendix','achievements')):
                    self.report(path,n,'citation-position','标题或前置材料中不应放置文献引文')
                for ident in INLINE.findall(prose):
                    key = 'ref-'+ident
                    if key not in self.refs:
                        self.report(path,n,'missing-ref',f'{label}版未定义 {key}')
                    elif after and key not in seen:
                        self.report(path,n,'first-citation',f'{label}版须在文献表之前首引 {key}')
                    elif kind in ('chapter','acknowledgements'):
                        if key in self.stubs and key not in seen:
                            self.report(path,n,'reference-stub',stub_warning(key),True)
                        seen.add(key)
        if not seen:
            self.report(self.manifest,line_at(self.raw,'body'),'no-citation',f'{label}版缺正文有效首引')
        for path,n,key,pool in mentions:
            if key not in pool:
                self.report(path,n,'target',f'{label}版未找到编号 {key}')

    def result(self, strict):
        if (self.root / ".git").exists():
            from project import profile_protection, repository
            try:
                repository(self.root, empty=False)
            except BAD:
                pass
            else:
                self.protection = profile_protection(self.root)
                if self.protection["state"] != "protected":
                    self.report(self.root / ".gitignore", 1, "profile-protection",
                                self.protection["message"], True)
        try:
            self.run()
        except labels.LabelError as exc:
            self.report(exc.source, exc.line, 'target', getattr(exc,'reason',
                        '核对图、表、式标识是否重复、未定义、格式错误或混用数字编号'))
        except BAD + (KeyError, TypeError, AttributeError, IndexError, re.error):
            self.report(self.manifest,1,'config','检查清单及配置的必填项、路径和字段类型')
        issues = list({tuple(d.values()): d for d in self.issues}.values())
        errors = sum(i['level']=='error' for i in issues)
        result = dict(ok=not errors and not (strict and issues), strict=strict, errors=errors,
                      warnings=len(issues)-errors, issues=issues)
        if (self.root / ".git").exists():
            from build_index import viewer_status
            result["viewer"] = viewer_status(self.root)
        if self.protection:
            result["profile_protection"] = self.protection
        return result


def main():
    parser = argparse.ArgumentParser(description='只读检查分章源、版本、引用与本地路径')
    parser.add_argument('--manifest',required=True)
    parser.add_argument('--strict',action='store_true',help='警告也返回非零退出码')
    parser.add_argument('--json',action='store_true',help='仅向标准输出写 JSON')
    args = parser.parse_args()
    try:
        result = Check(explicit(args.manifest)).result(args.strict)
    except BAD:
        result = dict(ok=False,strict=args.strict,errors=1,warnings=0,issues=[
            dict(file='manifest.json',line=1,level='error',code='manifest',message='请指定本地清单路径')])
    if args.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        if 'viewer' in result:
            print(result['viewer']['message'])
        for item in result['issues']:
            level = '错误' if item['level']=='error' else '警告'
            print(level, '{file}:{line} [{code}] {message}'.format(**item))
        print('通过' if result['ok'] else '未通过', '错误', result['errors'], '警告', result['warnings'])
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
