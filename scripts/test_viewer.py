"""Exercise the offline viewer in a small simulated DOM without a browser or renderer."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest


PAGE = Path(__file__).resolve().parents[1] / "assets/project/index.html"
SCRIPT = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const code = require("node:fs").readFileSync(0,"utf8");
class Node {
  constructor(tag) {
    this.tag=tag; this.children=[]; this.attrs={}; this.txt=""; this.value="";
    this.style={setProperty(){}};
  }
  append(child){this.children.push(child)}
  replaceChildren(){this.children=[];this.txt=""}
  set textContent(s){this.replaceChildren(); this.txt=s}
  get textContent(){return this.txt + this.children.map(x=>x.textContent).join(" ")}
  setAttribute(key,value){this.attrs[key]=value}
  focus(){}
}
const walk=x=>[x,...x.children.flatMap(walk)];
const E="1".repeat(40), A="a".repeat(40), B="b".repeat(40);
const hash=A.slice(0,12);
const summary={prose_han:313,paragraphs:5};
const frame=(id,title,parent,kind="chapter")=>({kind,id,title,parent,start:4,end:11,source:"source/"+id+".md",
  editions:{full:{direct:{prose_han:29,paragraphs:1},total:summary}}});
const rows=[frame("one","第一章 起点",null),frame("sec","1.1 对照","one"),
            frame("leaf","1.1.1 末端","sec"),frame("add","附录 A 边界",null,"appendix")];
const hostile="<img src=x onerror=alert(1)>";
const data={
  "chapters.json":{editions:{full:true},nodes:rows,summary:{full:{chapter:summary,appendix:summary}}},
  "notes.json":{change:hostile,sections:[{title:"标题",source:"ch.md",level:1,overview:["本文内容"],plan:["复核分母"]},
                                        {title:"未填",level:3,plan:[],overview:[]}]},
  "review.json":{commit:A,errors:0,warnings:1,suggestions:1,performed:["语法"],manual:["分页"],
    issues:[{level:"warning",message:"核对数据",file:"ch.md",line:15,code:"note"},
            {level:"suggestion",message:"重复文字",file:"ch.md",line:27,code:"dup"}]},
  "figure-notes.json":{"图{局部}":{focus:"方向说明",purpose:"对照",source:"样品记录",limit:hostile}}
};
const entries=[
  {commit:E,labels:[],versions:[{state:"本机未构建"}]},
  {commit:A,labels:["19a"],versions:[{state:"Word",directory:hash,han:313,warnings:3,data,
   links:{"论文 #1.docx":"Word","notes.json":"笔记","../unsafe.docx":"Word","javascript:evil.md":"合稿"},
   readings:[{name:"preview",directory:"reading/preview",title:"节选",links:{"副本.docx":"阅读稿"}},
             {name:"fake",directory:"../other",links:{"leak.docx":"Word"}}]}]},
  {commit:B,labels:[],versions:[{state:"合稿",links:{"draft.md":"合稿"},directory:B.slice(0,12),unavailable:["notes.json"]}]}
];
const payload={schema:"thesis-build-index/2",entries};
function run(model,search="",denyHistory=false){
  const roots={};
  for (const id of ["commit","view","caption","main"]) roots[id]=new Node(id);
  const {main,commit,view}=roots;
  const document={createElement:tag=>new Node(tag),getElementById:id=>roots[id]||walk(main).find(x=>x.id===id)};
  const listeners={};
  const window={THESIS_DATA:model,addEventListener:(k,fn)=>listeners[k]=fn};
  const stack=[search];
  const location={search,assign:s=>location.assigned=s};
  const history={pushState:(_,title,url)=>{if(denyHistory)throw Error("file");location.search=url;stack.push(url)}};
  vm.runInNewContext(code,{window,document,location,history,URLSearchParams},{timeout:2000});
  const pick=(node,key)=>{node.value=key;node.onchange()};
  const click=label=>walk(main).find(x=>x.tag==="button"&&x.textContent===label).onclick();
  const find=value=>{const q=walk(main).find(x=>x.tag==="input");q.value=value;q.oninput()};
  return {main,commit,view,stack,location,pick,click,find,
          pop(i){location.search=stack[i];listeners.popstate()}};
}
assert.match(run(null).main.textContent,/数据缺失/);
assert.match(run({...payload,entries:[]}).main.textContent,/尚无提交/);
assert.match(run({...payload,entries:[entries[0]]}).main.textContent,/尚未构建/);
const x=run(payload);
assert.equal(x.commit.value,A);
assert.equal(x.view.value,"overview");
assert.match(x.main.textContent,/较早版本/);
assert.ok(x.main.textContent.includes(hostile));
assert.ok(!walk(x.main).some(x=>x.tag==="img"));
const links=walk(x.main).filter(x=>x.tag==="a").map(x=>x.href);
assert.ok(links.some(h=>h.includes("reading/preview/")));
assert.ok(links.some(h=>h.includes("%20%231.docx")));
assert.ok(!links.some(h=>/unsafe|javascript|leak|^\.\.\//.test(h)));
assert.doesNotMatch(x.main.textContent,/本版已隐藏|简版/);
const projected=JSON.parse(JSON.stringify(payload));
const row=projected.entries[1].versions[0];
row.hidden_sections=["图目录","表目录","主要符号表","缩略词表","附录"];
row.readings[0].source_directory="complete/"+hash;
row.complete_word="完整 #1.docx";
const simple=run(projected);
assert.match(simple.main.textContent,/本版已隐藏图目录、表目录、主要符号表、缩略词表、附录/);
assert.match(simple.commit.textContent,/Word 简版/);
assert.match(simple.main.textContent,/历史稿/);
row.editorial_scope="selected";
assert.match(run(projected).main.textContent,/只包含本版启用的内容/);
assert.doesNotMatch(run(projected).main.textContent,/历史稿|仍覆盖全稿/);
assert.ok(walk(simple.main).some(n=>n.tag==="a" && n.textContent==="打开简版 Word" && n.href.startsWith("./"+hash+"/")));
assert.ok(walk(simple.main).some(n=>n.tag==="a" && n.textContent==="打开 Word" && n.href.startsWith("./complete/"+hash+"/reading/")));
assert.ok(walk(simple.main).some(n=>n.tag==="a" && n.textContent==="打开完整版 Word" &&
           n.href==="./complete/"+hash+"/"+encodeURIComponent(row.complete_word)));
row.complete_word="../unsafe.docx";
assert.doesNotMatch(run(projected).main.textContent,/打开完整版 Word/);
row.readings[0].source_directory="../"+hash;
assert.ok(!walk(run(projected).main).some(n=>n.tag==="a" && n.href.includes("reading/")));
row.hidden_sections=[];
row.directory="complete/"+hash;
const full=run(projected);
assert.doesNotMatch(full.main.textContent,/本版已隐藏|简版/);
assert.ok(walk(full.main).some(n=>n.tag==="a" && n.textContent==="打开 Word" && n.href.startsWith("./complete/"+hash+"/")));
row.directory="complete/../"+hash;
assert.ok(!walk(run(projected,"?commit="+hash).main).some(n=>n.tag==="a" && n.href.includes(".docx")));
x.pick(x.view,"chapters");
assert.equal(x.location.search,"?commit="+hash+"&view=chapters");
assert.match(x.main.textContent,/附录 · 单独统计/);
assert.match(x.main.textContent,/图 — 其中待绘 — 表 — 编号公式 — 引用次数 — 去重文献 — 待补行 —/);
assert.match(x.main.textContent,/概述 —/);
const rich=JSON.parse(JSON.stringify(payload));
const report=rich.entries[1].versions[0].data["chapters.json"];
const metrics={figures:9,figures_pending:1,tables:5,equations:4,citations:36,unique_citations:22,stubs:3};
Object.assign(report.summary.full.chapter,metrics);
report.summary.full.combined={...metrics,unique_citations:33};
const [chapter,section,leaf,appendix]=report.nodes;
[chapter,section,leaf,appendix].forEach((item,i)=>item.overview_status=["ok","missing","placeholder","repeated_title"][i]);
Object.assign(chapter.editions.full.total,metrics);
Object.assign(chapter.editions.full.direct,{...metrics,figures:6,figures_pending:0,citations:18,unique_citations:14});
const stats=run(rich,"?view=chapters");
assert.match(stats.main.textContent,/正文与附录合计.*去重文献 33/);
const firstRow=()=>walk(stats.main).find(n=>n.className==="tree top");
assert.match(firstRow().textContent,/概述已填.*图 9 其中待绘 1 表 5 编号公式 4 引用次数 36 去重文献 22 待补行 3/);
assert.match(stats.main.textContent,/缺少概述.*概述重复标题/);
stats.click("全部展开");assert.match(stats.main.textContent,/概述待补/);
stats.click("直属");
assert.match(firstRow().textContent,/图 6 其中待绘 0 表 5 编号公式 4 引用次数 18 去重文献 14 待补行 3/);
assert.match(stats.main.textContent,/去重文献 22/);
stats.click("累计");assert.match(firstRow().textContent,/去重文献 22/);
assert.ok(!x.main.textContent.includes("末端"));
x.click("全部展开"); assert.match(x.main.textContent,/末端/);
x.click("直属");assert.match(x.main.textContent,/29/);
x.click("显示出处");assert.match(x.main.textContent,/leaf.md · 第 4–11 行/);
x.click("仅看章");assert.ok(!x.main.textContent.includes("末端"));
x.find("末端");assert.match(x.main.textContent,/第一章.*1\.1 对照.*末端/);
x.find("不存在");assert.match(x.main.textContent,/未找到匹配/);
x.pick(x.commit,B); assert.match(x.main.textContent,/缺失.*notes.json/);
assert.match(x.main.textContent,/该版没有/);
x.pop(1);assert.equal(x.commit.value,A);assert.equal(x.view.value,"chapters");
x.pop(2);assert.equal(x.commit.value,B);
x.pick(x.commit,A);x.pick(x.view,"notes"); assert.match(x.main.textContent,/复核分母/);
x.click("缺概述");assert.match(x.main.textContent,/未填/);assert.ok(!x.main.textContent.includes("复核分母"));
x.pick(x.view,"review"); x.click("警告");
assert.match(x.main.textContent,/ch.md · 第 15 行/);assert.ok(!x.main.textContent.includes("重复文字"));
x.pick(x.view,"figures");assert.match(x.main.textContent,/样品记录/);
assert.equal(run(payload,"?commit="+A+"&view=review").view.value,"review");
assert.equal(run(payload,"?commit="+hash+"&view=notes").view.value,"notes");
assert.match(run(payload,"?commit=unknown&view=bad").main.textContent,/未识别此页面/);
const file=run(payload,"",true);
file.pick(file.view,"chapters");assert.equal(file.location.assigned,"?commit="+hash+"&view=chapters");
rows[0].parent="leaf";
assert.match(run(payload,"?view=chapters").main.textContent,/章节层级异常/);
"""


class ViewerTests(unittest.TestCase):
    def test_static_contract(self):
        page = PAGE.read_text("utf-8")
        self.assertIn("<!-- thesis-viewer/1 -->", page)
        self.assertEqual(page.count("<select "), 2)
        self.assertEqual(re.findall(r'<script src="([^"]+)"', page), ["./data.js"])
        self.assertNotRegex(page, r"innerHTML|insertAdjacentHTML|\bfetch\s*\(|\beval\s*\(|https?://")
        self.assertIn("default-src 'none'",page)
        self.assertIn("@media",page)

    @unittest.skipUnless(shutil.which("node"), "optional Node.js for simulated DOM")
    def test_history_navigation_filters_and_untrusted_data(self):
        script, = re.findall(r"<script>([\s\S]+?)</script>", PAGE.read_text("utf-8"))
        proc = subprocess.run([shutil.which("node"), "-e", SCRIPT], input=script.encode("utf8"),
                              capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf8", errors="replace"))


if __name__ == "__main__":
    unittest.main()
