"""Read-only thesis review. No discovery, assembly or access to author profiles."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    sys.dont_write_bytecode = True

from assemble_md import split_source_notes
from chapter_stats import count_prose
import check_project
from formula_check import issues as formula_issues
from overview import parse_overview
from private_export import decode, explicit, read, relative


SUMMARY = re.compile(r'(?:本章|本节|章节)?(?:小结|总结)(?:与展望)?$')
PLACEHOLDER = re.compile(r'【待(?:填|补|绘|写)[^】]*】|待作者撰写|\b(?:TODO|FIXME|TBD)\b', re.I)
EVIDENCE = re.compile(r'待(?:作者)?(?:核实|核对|核定|确认|核查|查证|验证|核)|待补(?:充)?(?:证据|来源|文献|数据)|来源待查')
EDITOR = re.compile(r'(?:内部批注|写作提示|编辑备注|修改指令|修订记录)[：:]|'
                    r'(?:上一版|上轮|本轮)(?:修改|改稿|修订)|请(?:助手|ChatGPT|Codex|Agent)(?:补|改|写|续)|'
                    r'(?<!\w)(?:[A-Z]:[\\/]|/(?:Users|home)/|turn\d+[\\/])', re.I)
CLAIM = re.compile(r'显著(?:优于|提高|降低|提升|改善)|首次提出|充分证明|普遍适用|全面优于|彻底解决')
SUPPORT = re.compile(r'\d|[图表式]\s*[A-Z]|引用|文献|\[\^')
MATH = re.compile(r'(?<!\\)\$\$.*?\$\$|(?<!\\)\$(?:\\.|[^$\\])+\$')
LEVEL = {'error': '错误', 'warning': '警告', 'suggestion': '建议'}
MANUAL = ['论证与学术贡献', '题录真实性及数据原始依据', 'Word 排版与分页']
LOCAL = ['标题层次与概述标记', '公式语法', '叶子节与小结', '重复段和编务痕迹', '占位与证据提示']


def files_for(data, chapters, project):
    """Select by ordinal without probing other paths, including excluded chapters."""
    wanted = set(chapters or [])
    selected, used = {}, set()
    counts = Counter()
    for row in data['body']:
        kind = row['kind']
        if kind not in ('chapter', 'appendix'):
            continue
        counts[kind] += 1
        key = str(counts[kind]) if kind == 'chapter' else chr(64 + counts[kind])
        include = key in wanted if wanted else project or kind == 'chapter'
        if include:
            path = relative(row['file'])
            if path.suffix.lower() != '.md' or path in used:
                raise ValueError()
            selected[key] = path
            used.add(path)
    if not selected or wanted - selected.keys():
        raise ValueError()
    # A file declared as private back matter cannot double as a selected source.
    for row in data['body']:
        if row['kind'] not in ('chapter', 'appendix') and Path(row['file']) in used:
            raise ValueError()
    return selected


class Review:
    def __init__(self, min_han):
        self.threshold = min_han
        self.seen = {}
        self.files = []
        self.issues = []
        self.project = False

    def add(self, line, code, message, level='suggestion', **details):
        self.issues.append(dict(file=self.file, line=line, level=level, code=code,
                                message=message, **details))

    def prose(self, text, number):
        if EDITOR.search(text):
            self.add(number, 'editorial', '核对内部指令、修订记录或本机路径是否误入正文')
        if EVIDENCE.search(text):
            self.add(number, 'evidence', '核对待查依据，未确认前保留待核标记')
        if CLAIM.search(text) and not SUPPORT.search(text):
            self.add(number, 'claim', '本段有较强结论，请核对相邻数据、比较条件及引文')
        key = re.sub(r'\s+', '', text)
        if len(key) >= 30 and '\ufffc' not in key:
            if key in self.seen:
                path, line = self.seen[key]
                self.add(number, 'duplicate', f'与 {path}:{line} 的段落相同，请核对重复用途',
                         related=dict(file=path, line=line))
            else:
                self.seen[key] = self.file, number

    def chapter(self, rows, lines, captions):
        root = rows[0]
        chapter = root['number'].isdecimal()
        subheads = [r for r in rows if r['level'] == 2]
        if (chapter and len(subheads) >= 2 and not any(SUMMARY.search(r['title']) for r in subheads)
                and not re.search('绪论|引言|总结|结论|结语|展望', root['title'])):
            self.add(root['start'], 'summary', '未识别到小结标题，请核对末节是否收束本章结论')
        indices = []
        for i, row in enumerate(rows):
            start, end = row['start'], row['end']
            children = i+1 < len(rows) and rows[i+1]['level'] > row['level']
            if i and (row['level'] > rows[i-1]['level']+1 or row['level'] > 4):
                self.add(start, 'heading-depth', '标题跳级或超出四级', 'error')
            elif i and root['number']:
                depth = row['level']-1
                indices = indices[:depth-1] + [indices[depth-1]+1 if len(indices)>=depth else 1]
                if row['number'] != '.'.join([root['number'], *map(str, indices)]):
                    self.add(start, 'heading-number', '小节编号与标题层次不符', 'error')
            stop = rows[i+1]['start']-1 if i+1 < len(rows) else end
            body = lines[start:stop]
            han = 0
            for n, line in enumerate(body, start+1):
                line = line.strip()
                if not line or re.match(r'^\[\^[^\]]+\]:', line):
                    continue
                if check_project.BLANK.fullmatch(line):
                    self.add(n, 'placeholder', '图件仍为占位，嵌图前请补齐', 'warning')
                elif PLACEHOLDER.search(line):
                    self.add(n, 'pending', '存在待补或待填内容', 'warning')
                if line.startswith('>') and EVIDENCE.search(line):
                    self.add(n, 'evidence', '核对待查依据，未确认前保留待核标记')
                counts = count_prose([line], captions=captions)
                if counts['paragraphs']:
                    han += counts['prose_han']
                    self.prose(line, n)
            if children:
                continue
            if not any(s.strip() for s in body):
                self.add(start, 'empty', '标题下没有可见内容，请确认是否待写', 'warning')
            elif i and 0 < han < self.threshold and not SUMMARY.search(row['title']):
                self.add(start, 'short', f'本节普通段落仅 {han} 个汉字，请结合图表核对论述是否充分',
                         han=han, end=end)

    def scan(self, path, expected, captions):
        raw = read(path, private=True).decode('utf-8-sig').replace('\r\n', '\n')
        try:
            raw = split_source_notes(raw)[0]
            from labels import local
            from section_refs import tokens, JOIN
            for pos, token, _ in tokens(raw):
                if token['literal']:
                    msg = ('并列或范围引用请人工改句，逐个引用完整章节'
                           if re.search(JOIN, token[0]) else '核对手写章节号，外部条款保留原文，稿内引用请用标题键')
                    self.add(raw.count('\n',0,pos)+1,'section-literal',msg,'warning')
            _, headings = parse_overview(raw)
            if sum(row["level"] == 1 for row in headings) == 1:
                raw = local(raw, self.file, expected)
        except ValueError as exc:
            self.add(check_project.error_line(exc), 'annotation', '检查概述、计划和文献预览区', 'error')
            return
        roots = [i for i, row in enumerate(headings) if row['level'] == 1]
        if expected and (roots != [0] or headings[0]['number'] != expected
                         or not headings[0]['title'].startswith('第' if expected.isdecimal() else '附录')):
            self.add(headings[0]['start'] if headings else 1, 'heading',
                     '一级标题数量或章号与清单次序不符', 'error')
        if not roots:
            if not expected:
                self.add(1, 'heading', '未找到一级标题', 'error')
            return
        # Retain physical source lines and distinguish protected text from literal prose.
        def mask(m):
            return ('' if m[0].startswith('<!--') else '\ufffc') + '\n'*m[0].count('\n')
        visible = check_project.MARKUP.sub(mask, raw)
        lines = [MATH.sub('\ufffc', s) for s in visible.splitlines()]
        groups = [headings[i:j] for i,j in zip(roots,roots[1:]+[len(headings)])]
        if not expected and len(groups) > 1:
            groups = [g for g in groups if re.match(r'^(?:第.+?章|附录\s*[A-Z])', g[0]['title'])]
        if not groups:
            self.add(1, 'heading', '单篇稿未找到可识别的章或附录', 'error')
            return
        original = raw.splitlines()
        for group in groups:
            top = group[0]
            offset = top['start']-1
            for n, code, message in formula_issues('\n'.join(original[offset:top['end']])):
                self.add(offset+n, code, message, 'error')
            self.chapter(group, lines, captions)
        self.files.append(dict(file=self.file, chapters=len(groups),
                               headings=sum(map(len,groups))))

    def run(self, args):
        self.file = 'manifest.json' if args.manifest else 'source.md'
        try:
            path = explicit(args.manifest or args.source)
            if args.source:
                if path.suffix.lower() != '.md':
                    raise ValueError()
                self.file = path.name
                self.scan(path, None, {})
                return
            if path.name.casefold() == 'profile.json' or path.suffix.lower() != '.json':
                raise ValueError()
            self.file = path.name
            data = decode(read(path, private=True))
            selected = files_for(data, args.chapter, args.project)
            if args.project:
                entries = [data['config'], data['title'], *(r['file'] for r in data['body']),
                           *(r['file'] for r in data['front'].values() if 'file' in r)]
                if any(relative(s).name.casefold() == 'profile.json' for s in entries):
                    raise ValueError()
                self.issues.extend(check_project.Check(path).result(False)['issues'])
                self.project = True
            for key, rel in selected.items():
                self.file = rel.as_posix()
                try:
                    self.scan(path.parent/rel, key, data.get('captions', {}))
                except check_project.BAD:
                    self.add(1, 'source', '分章不可读，核对文件、标记和路径', 'error')
        except check_project.BAD + (KeyError, TypeError, AttributeError, IndexError):
            self.add(1, 'input', '请检查输入路径、清单、章节选择和文件格式', 'error')

    def result(self, args):
        self.run(args)
        issues = list({(i['file'], i['line'], i['code'], i['message']): i
                       for i in self.issues}.values())
        issues.sort(key=lambda i:(i['file'],i['line'],i['code']))
        counts = Counter(i['level'] for i in issues)
        ran = (['check_project 整稿预检'] if self.project else []) + (LOCAL if self.files else [])
        skipped = [] if self.project else ['整稿预检（含跨章引用、图片和模板）']
        if not self.files:
            skipped.extend(LOCAL)
        return dict(strict=args.strict, min_han=self.threshold, scope='source' if args.source else 'project' if args.project else
                    'selected' if args.chapter else 'chapters',
                    files=self.files, performed=ran, skipped=skipped, manual=MANUAL,
                    errors=counts['error'], warnings=counts['warning'], suggestions=counts['suggestion'],
                    ok=not (counts['error'] or (args.strict and counts['warning'])), issues=issues)


def main(argv=None):
    cli = argparse.ArgumentParser(description='只读审查脱敏论文 Markdown，提示不代表学术审阅结论')
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument('--manifest', help='显式指定分章清单，默认仅巡检正文章节')
    source.add_argument('--source', help='显式指定单个脱敏 Markdown，读取整个文件')
    scope = cli.add_mutually_exclusive_group()
    scope.add_argument('--chapter', action='append', type=str.upper, help='清单章序或附录字母，可重复')
    scope.add_argument('--project', action='store_true', help='仅限整稿已脱敏，运行 check_project 并巡检正文和附录')
    cli.add_argument('--min-han', type=int, default=120, help='短节提示阈值，0 禁用')
    cli.add_argument('--json', action='store_true')
    cli.add_argument('--strict', action='store_true', help='警告也返回 1，建议不影响退出码')
    args = cli.parse_args(argv)
    if args.source and (args.chapter or args.project):
        cli.error('单文件不能与分章范围同时使用')
    if args.min_han < 0:
        cli.error('短节阈值不能为负')
    report = Review(args.min_han).result(args)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print('范围', {'source':'指定单文件', 'project':'脱敏整稿', 'selected':'指定章节',
                     'chapters':'仅正文章节'}[report['scope']])
        print('已执行', '、'.join(report['performed']) or '无')
        print('未执行', '、'.join(report['skipped']+report['manual']))
        for file in report['files']:
            print('{file}  {chapters} 章或附录  {headings} 个标题'.format(**file))
        for issue in report['issues']:
            print(LEVEL[issue['level']], '{file}:{line} [{code}] {message}'.format(**issue))
        print('错误', report['errors'], '警告', report['warnings'], '建议', report['suggestions'])
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
