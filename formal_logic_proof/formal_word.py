# SPDX-License-Identifier: Zlib
"""Render a plain Word audit trail and compare the actual OOXML body to the locked text."""

import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement as Elem
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from lxml import etree as X

from .formal_logic import require

LABEL = {
    "tested": "已运行 Z3 · 等待核验",
    "preview": "待 Lean 核验 · 未发布",
    "draft": "研究草案",
    "active": "研究进行中",
    "checked": "正文已锁定，等待交付",
    "returned": "退回修订",
    "final": "研究记录",
    "closed": "研究记录（含未决项）",
}
STATE = {
    "entailed": "在所列前提下成立",
    "refuted": "在所列前提下被否定",
    "open": "现有条件允许两种结果",
    "unknown": "求解器未判定",
    "inconsistent": "前提互相矛盾",
    "gap": "材料不足，未获证明",
    "observed": "原文直接记录，不是演绎证明",
}
ROLE = {
    "supports": "支持",
    "against": "反驳",
    "limits": "限制",
    "alternative": "其他解释",
    "exclude": "排除",
    "duplicate": "重复",
    "gap": "未取得",
}


def clean(x):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(x))


def blank():
    d = Document()
    d.core_properties.author = ""
    d.core_properties.last_modified_by = ""
    d.core_properties.comments = ""
    d.core_properties.title = "逻辑形式化证明"
    for p in d.paragraphs:
        p._p.getparent().remove(p._p)
    require(not d.tables, "unexpected template content")
    bg = d._element.find(qn("w:background"))
    if bg is None:
        bg = Elem("w:background")
        d._element.insert(0, bg)
    bg.set(qn("w:color"), "666666")
    if d.settings.element.find(qn("w:displayBackgroundShape")) is None:
        d.settings.element.insert(0, Elem("w:displayBackgroundShape"))
    sec = d.sections[0]
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(0.5)
    st = d.styles["Normal"]
    st.font.name = "Trebuchet MS"
    st.font.size = Pt(12)
    font = st.element.get_or_add_rPr().get_or_add_rFonts()
    for key in list(font.attrib):
        del font.attrib[key]
    for key, name in [
        ("ascii", "Trebuchet MS"),
        ("hAnsi", "Trebuchet MS"),
        ("eastAsia", "Source Han Serif SC"),
        ("cs", "Source Han Serif SC"),
    ]:
        font.set(qn("w:" + key), name)
    st.paragraph_format.line_spacing = Pt(20)
    st.paragraph_format.space_before = st.paragraph_format.space_after = Pt(0)
    return d


def build(s):
    d = blank()
    fonts = d.styles["Normal"].element.rPr.rFonts

    def line(content, style="body", label="", link=""):
        p = d.add_paragraph(style="Normal")
        f = p.paragraph_format
        f.space_before = f.space_after = Pt(0)
        f.line_spacing = Pt({"head": 28, "title": 36, "code": 15, "raw": 19}.get(style, 20))
        f.keep_with_next = style in ("head", "title", "sub")
        if style == "title":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if style == "body":
            f.first_line_indent = Pt(24)
        if style == "code":
            f.left_indent = Pt(14)

        def put(t, b=False, url=None):
            r = p.add_run(clean(t))
            r.bold = b
            r.font.size = Pt(12)
            r.font.color.rgb = RGBColor(0, 0, 0)
            rp = r._r.get_or_add_rPr()
            if fonts is not None:
                rp.get_or_add_rFonts().attrib.update(fonts.attrib)
            size = Elem("w:szCs")
            size.set(qn("w:val"), "24")
            rp.append(size)
            if url:
                r.underline = True
                el = Elem("w:hyperlink")
                el.set(qn("r:id"), d.part.relate_to(url, RT.HYPERLINK, is_external=True))
                el.append(r._r)
                p._p.append(el)

        def prose(t):
            for fragment in re.split(r"(?<=[。？！；，：])(?=[^”’])", t):
                if fragment:
                    put(fragment)

        if label:
            put(label + "　", True)
        if style == "answer":
            f.first_line_indent = Pt(24)
            if len(content) < 650:
                f.keep_together = True
            last = 0
            for m in re.finditer(
                r"\[([^\]\n]+)\]\(((?:https?://[^()\s]+|file:///[^()\s]+\.audit\.txt))\)", content
            ):
                if m.start() > last:
                    prose(content[last : m.start()])
                put(m[1], False, m[2])
                last = m.end()
            if last < len(content):
                prose(content[last:])
        elif link and (
            re.match(r"https?://", link)
            or (link.startswith("file:///") and link.endswith(".audit.txt"))
        ):
            put(content, False, link)
        elif style in ("body", "raw"):
            prose(clean(content))
        else:
            put(content, style in ("title", "head", "sub"))
        return p

    def heading(txt):
        line(txt, "head")

    def code(src):
        for ln in src.strip().splitlines():
            if ln.strip():
                line(ln, "code")

    def smtblock(src):
        rows = []
        last = ""
        for command in src.splitlines():
            if not command.strip():
                continue
            if last and len(last) + len(command) > 65:
                rows.append(last)
                last = ""
            last = (last + " " + command).strip()
        if last:
            rows.append(last)
        code("\n".join(rows))

    line("逻辑形式化证明　" + LABEL[s["phase"]] + ("（演示）" if s.get("example_only") else ""), "title")
    line(s["question"], label="原始问题")
    if s["phase"] == "preview":
        line("仅供复核：尚未完成 Lean 终检，不是经过证明的正式答复。", label="状态")
    if extra := s.get("semantics"):
        for item in extra:
            line(
                "、".join(item["names"])
                + "；"
                + " / ".join([item["metric"], *item.get("metric_aliases", [])])
                + " "
                + item["op"]
                + " "
                + str(item["threshold"])
                + item.get("unit", "")
                + "；"
                + item["period"],
                label=item["point"] + "　" + item["predicate"],
            )
    if s.get("flags"):
        if s["phase"] == "returned":
            line("尚未形成可交付的结论。下方记录的是候选推导，不是对全部材料的判定。", label="当前判断")
        for item in s["flags"]:
            line(item.replace(" · conflict:", " · 与候选结论冲突："), label="待核查")
    if s.get("answer"):
        hp = line("对原问题的回答", "head")
        mark = Elem("w:bookmarkStart")
        mark.set(qn("w:id"), "941")
        mark.set(qn("w:name"), "FormalDelivery")
        hp._p.append(mark)
        for para in s["answer"].splitlines():
            if para.strip():
                last = line(para, "answer")
        end = Elem("w:bookmarkEnd")
        end.set(qn("w:id"), "941")
        last._p.append(end)
    if s.get("proof") and s["phase"] in ("final", "closed"):
        check = s["proof"]
        if check["covered"]:
            which = "、".join(check.get("points", [])) or str(check["covered"]) + " 项"
            line(
                "Lean 检查了 " + which + " 的推导或反例。原文释义与现实前提另行核实。", label="检查范围"
            )
        else:
            line("本次只交付原始观察或未决问题，不标为已证明。", label="检查范围")
        line(check["body"], "code", label="正文校验值")
    # Revisions preserve the original plan, then record only changed fields.
    # Do not break between the plan title and its content, or count link targets as visible text.
    visible = re.sub(r"\[([^\]]+)\]\([^\s)]+\)", r"\1", s.get("answer", ""))
    fresh_page = len(visible) > 550 or (len(s["plans"]) > 1 and len(visible) > 330)
    for i, plan in enumerate(s["plans"]):
        prior = s["plans"][i - 1] if i else {}
        if len(s["plans"]) > 1:
            first = line("最初的研究计划" if not i else "研究计划的调整　" + str(i), "sub")
            if not i and fresh_page:
                first.paragraph_format.page_break_before = True
        if plan.get("direction"):
            line(plan["direction"], label="本次调整")
        for key, title in [
            ("scope", "一、研究问题"),
            ("points", "二、待验证命题"),
            ("route", "三、论证路径"),
            ("criteria", "四、验证依据"),
        ]:
            if (
                i
                and plan[key] == prior.get(key)
                and (
                    key != "points"
                    or all(plan.get(k) == prior.get(k) for k in ("targets", "comparisons"))
                )
            ):
                continue
            section = line(title if not i else title.split("、", 1)[-1] + "的调整", "head")
            if not i and len(s["plans"]) == 1 and key == "scope" and fresh_page:
                section.paragraph_format.page_break_before = True
            if key == "points":
                for tag in prior.get("points", {}):
                    if tag not in plan[key]:
                        line("本次调整中不再保留这项判断。", label=tag)
                for tag, txt in plan[key].items():
                    if (
                        i
                        and prior["points"].get(tag) == txt
                        and all(
                            plan.get(k, {}).get(tag) == prior.get(k, {}).get(tag)
                            for k in ("targets", "comparisons")
                        )
                    ):
                        continue
                    line(txt, label=tag)
                    group = plan.get("comparisons", {}).get(tag)
                    if group:
                        line(
                            "、".join(group["members"])
                            + "；"
                            + group["metric"]
                            + "；"
                            + ("每个对象" if group["quantifier"] == "all" else "至少一个对象")
                            + ("复测高于初测" if group["direction"] == "up" else "复测低于初测"),
                            label="比较范围",
                        )
                    pinned = plan.get("targets", {}).get(tag)
                    if pinned:
                        line(pinned["goal"], label="预先写明的目标")
                        for name, (typ, meaning) in pinned["vars"].items():
                            line(meaning, label=name + "　" + typ)
            else:
                before = prior.get(key, "")
                after = plan[key]
                if (
                    i
                    and before.endswith(("。", ".", "！", "？"))
                    and after.startswith(before)
                    and after[len(before) :].strip()
                ):
                    line(after[len(before) :].strip(), label="补充")
                else:
                    line(after)
    if s.get("approval") and not s.get("example_only"):
        line(s["approval"], label="对草案的回复")
    if s["evidence"]:
        refhead = line("原始材料及其与命题的关系", "head")
        refhead.paragraph_format.keep_with_next = True
    local_seen = set()
    excluded_index = []
    for eid, e in s["evidence"].items():
        # Display only. A title/snippet is not a source quotation. Keep identifiers,
        # public links, all decisions and checks; never compact any evidence or open item.
        reviews = e.get("reviews") or []
        if (
            e.get("kind") == "candidate"
            and not e.get("usable")
            and not e.get("withdrawn")
            and reviews
            and all(r.get("role") == "exclude" and not r.get("quote") for r in reviews)
        ):
            excluded_index.append((eid, e, reviews))
            continue
        block_start = len(d._element.body) - 1
        line(eid + "　" + e["title"], "sub")
        if e["kind"] != "local":
            line(e["level"] + "　" + e["label"])
        if e["url"]:
            line(e["url"], link=e["url"])
        if e.get("raw_hash"):
            line(e["raw_hash"], "code", label="原始文件 SHA-256")
        if e.get("withdrawn"):
            line(e["withdrawn"], label="已撤回")
        if e.get("metadata") and e["metadata"] != e["text"]:
            line(e["metadata"], label="版本与来源")
        if e.get("file"):
            if e["kind"] == "local":
                if e["sha256"] not in local_seen:
                    line(e["level"], label="运行记录", link=Path(e["file"]).as_uri())
                    line(e["sha256"], "code", label="原件指纹")
                    local_seen.add(e["sha256"])
            else:
                line(e["file"], label="原件")
        for para in e["text"].splitlines():
            if para.strip():
                line(para, "raw")
        if e.get("arms"):
            line("、".join(e["arms"]), label="原表条件")
        if not e.get("reviews"):
            for sig, fragment in e.get("signals", {}).items():
                line(fragment, label="待核片段 " + sig)
        if not e.get("reviews"):
            line("尚未处理")
        for r in e.get("reviews", []):
            location = r["where"]
            if a := r.get("anchor"):
                location += (
                    "（摘录第" + str(a["offset"]) + "至" + str(a["offset"] + a["length"] - 1) + "字）"
                )
            line(
                location,
                label=r["point"] + "　" + ROLE[r["role"]],
                link=Path(e["file"]).as_uri() if e["kind"] == "local" else "",
            )
            if r.get("quote") and len(e["text"]) > 400 and r["quote"] != e["text"]:
                line("“" + r["quote"] + "”")
            line(r["why"], label="依据")
            if r.get("effect") and r["effect"] not in s.get("answer", ""):
                line(r["effect"], label="对论证的影响")
            if r.get("of"):
                line(r["of"], label="对应原件")
            if difference := r.get("distinction"):
                line(difference["source"] + "；原问题限定为" + difference["target"], label="范围差异")
            for block in r.get("context", []):
                line(
                    "第" + str(block["start"]) + "至" + str(block["end"]) + "字：" + block["why"],
                    label="其余原文",
                )
            for cid, item in r.get("checks", {}).items():
                label = {
                    "material": "影响论证",
                    "different": "对象或条件不同",
                    "not_objection": "不构成反例",
                    "duplicate": "重复",
                }[item["kind"]]
                frag = e.get("signals", {}).get(cid, "")
                if item["why"] != r["why"] or frag not in r.get("quote", ""):
                    line(frag + "　" + item["why"], label=cid + "　" + label)
            for a, v in r.get("arms", {}).items():
                line(v, label=a)
        if len(e["text"]) < 400 and len(e["reviews"]) <= 2:
            from docx.text.paragraph import Paragraph

            ps = [Paragraph(q, d) for q in list(d._element.body)[block_start:-1] if q.tag == qn("w:p")]
            if len(ps) <= 10 and sum(len(q.text) for q in ps) < 530:
                for par in ps[:-1]:
                    par.paragraph_format.keep_with_next = True
    for j, entry in enumerate(s["rounds"], 1):
        # Preserve earlier outcomes and their correspondence even on old records
        # where theorem names were assigned by solver position, not by claim.
        old_proof = entry.get("lean", {})
        order = [k for k, c in entry["claims"].items() if c["goal"] not in ("gap", "observation")]
        legacy = bool(old_proof and not old_proof.get("points"))
        old_map = "；".join("p" + str(n) + " 对应 " + k for n, k in enumerate(order, 1))
        if j < len(s["rounds"]) and legacy and entry.get("problem"):
            current = s["rounds"][j]
            next_proof = current.get("lean", {})

            def relabel(txt):
                return re.sub(
                    r"(?<!\w)p([1-9][0-9]*)(?=_|\b)",
                    lambda m: order[int(m[1]) - 1] if int(m[1]) <= len(order) else m[0],
                    txt,
                )

            if (
                old_proof.get("ok")
                and next_proof.get("points") == order
                and all(
                    entry.get(v) == current.get(v)
                    for v in (
                        "claims",
                        "vars",
                        "model",
                        "basis",
                        "contract",
                        "rendered",
                        "alignment",
                        "reply_annotations",
                    )
                )
                and all(
                    relabel(old_proof.get(v, "")) == next_proof.get(v) for v in ("source", "output")
                )
            ):
                line("第 " + str(j) + " 轮已退回", "head")
                line(entry["problem"], label="复查原因")
                line(
                    old_map + "。本次只更正编号，公式、原始输入与逐字答复均未变化，完整证明见下一轮。",
                    label="旧编号",
                )
                continue
        h = line("第 " + str(j) + " 轮论证与验证", "head")
        if j == 1 and len(s["evidence"]) < 6:
            h.paragraph_format.page_break_before = True
        superseded = j < len(s["rounds"]) or s["phase"] in ("active", "returned", "preview")
        if superseded:
            line("以下只说明所选前提能推出什么，不是当前的最终判断。", label="本轮范围")
        line(entry["change"], label="本轮问题与调整")
        for eid, spans in entry.get("contract", {}).get("out_of_scope", {}).items():
            for lo, hi, times, targets in spans:
                line(
                    eid
                    + " 第"
                    + str(lo)
                    + "至"
                    + str(hi)
                    + "字：时点 "
                    + ", ".join(times)
                    + " 与 "
                    + ", ".join(targets)
                    + " 不重合。",
                    label="范围核对",
                )
        for key, bindings in entry.get("contract", {}).get("facts", {}).items():
            for fact in bindings:
                if fact["source"] != "goal" or not fact["clock"]:
                    continue
                line(fact["term"] + "（" + fact["clock"] + "）", label=key + "　时点")
        if any("script" in c["z"] for c in entry["claims"].values()):
            line("Z3 依次检查前提、前提与目标、前提与目标的反面。sat 表示有解，unsat 表示无解。")
        for item in entry.get("interpretation", []):
            line(item)
        if len(entry["vars"]) > 5:
            for typ in dict.fromkeys(x[0] for x in entry["vars"].values()):
                line(
                    "；".join(k + "：" + v for k, (sort, v) in entry["vars"].items() if sort == typ),
                    label=typ,
                )
        else:
            for key, (typ, meaning) in entry["vars"].items():
                line(meaning, label=key + "　" + typ)
        printed_symbols = set()
        for key, x in entry["claims"].items():
            z = x["z"]
            sources = "（" + "、".join(z["sources"]) + "）" if z.get("sources") else ""
            line(
                key
                + ("（对应 " + x["parent"] + "）" if x.get("parent", key) != key else "")
                + "　"
                + (
                    "局部推导，未通过整体验证"
                    if superseded and z["status"] in ("entailed", "refuted") and entry.get("problem")
                    else ("历史判断：" if superseded else "") + STATE[z["status"]]
                )
                + sources,
                "sub",
            )
            line(x["back"], label="待验证的命题")
            for h in x["premises"]:
                sources = []
                for key in h["refs"]:
                    loc = h.get("locations", {}).get(key)
                    sources.append(key + ("（" + loc["where"] + "）" if loc else ""))
                line(h["expr"] + "　" + h["reason"], label="、".join(sources) or "附加假设")
                if h.get("source_phrase"):
                    line(h["source_phrase"], label="跨语言原词")
            if x["goal"] not in ("gap", "observation"):
                line(x["goal"], label="目标")
            if x.get("reading"):
                line(x["reading"], label="从公式还原")
            fresh = [(k, v) for k, v in z.get("legend", {}).items() if k not in printed_symbols]
            if fresh:
                line("；".join(k + " = " + v for k, v in fresh), label="符号对应")
            printed_symbols.update(z.get("legend", {}))
            for tag, txt in [("example", "可行示例"), ("counterexample", "反例")]:
                if tag in z and (tag == "counterexample" or z["status"] == "open"):
                    line(
                        "，".join(k + " = " + str(v) for k, v in z[tag].items()) or "由给定模型确定",
                        label=txt,
                    )
            if "script" in z:
                line("Z3　" + ", ".join(z.get("checks", [z["status"]])), "sub")
                smtblock(z["script"])
        if entry.get("lean"):
            v = entry["lean"]
            top = line("Lean　" + ("检查通过" if v["ok"] else "退回修订"), "head")
            if (
                len(v["source"].splitlines()) >= 14
                and len(entry["claims"]) <= 2
                and sum(len(c["z"].get("script", "")) for c in entry["claims"].values()) < 1220
            ):
                top.paragraph_format.page_break_before = True
            if legacy:
                line(old_map, label="本轮代码与命题的对应")
            else:
                line("、".join(v["points"]) + "。以下定理沿用原命题的编号。", label="已检查")
            code(v["source"])
            code(v["output"])
        if entry.get("problem"):
            line(entry["problem"].replace(" · conflict:", " · 与候选结论冲突："), label="复查原因")
        if entry.get("alignment"):
            line(entry["alignment"], label="原意核对")
    if s.get("history"):
        heading("材料判断的修订")
        for e in s["history"]:
            line(e[:-1] if e.endswith("。。") else e)
    if excluded_index:
        h = line("排除的线索", "head")
        if len(excluded_index) > 10:
            h.paragraph_format.page_break_before = True
        line(
            "以下只列候选的出处、排除理由和异议核对，不复述未核实的内容。正式采用的证言、限制、反例和缺口均在前文。"
        )
        grouped = {}
        for eid, e, reviews in excluded_index:
            for r in reviews:
                desc = (
                    r["point"],
                    r["where"],
                    r["why"],
                    tuple((cid, c["kind"], c["why"]) for cid, c in r.get("checks", {}).items()),
                )
                grouped.setdefault(desc, []).append((eid, e))
        for (tag, loc, reason, checks), links in grouped.items():
            line(reason, style="sub", label=tag + "　" + loc)
            for eid, e in links:
                title = " ".join(e["title"].split()) or "候选入口"
                line(title, label=eid, link=e.get("url", ""))
            for cid, kind, why in checks:
                line(
                    why,
                    label=cid
                    + "　"
                    + {
                        "material": "影响论证",
                        "different": "对象或条件不同",
                        "not_objection": "不构成反例",
                        "duplicate": "重复",
                    }[kind],
                )
    if s["evidence"]:
        line(
            "材料范围：本次提供的内容。机器验证针对写出的公式，原文含义和表述另行核对。"
        )
    return d


def verify_rendered(raw, expected):
    """Verify the WordprocessingML actually given to the reader, independently of the case payload."""
    with ZipFile(raw) as src:
        root = X.fromstring(src.read("word/document.xml"))
        links = {
            node.get("Id"): node.get("Target")
            for node in X.fromstring(src.read("word/_rels/document.xml.rels"))
            if node.get("Type") == RT.HYPERLINK and node.get("TargetMode") == "External"
        }
    rows = list(root.iter(qn("w:p")))
    starts = [
        i
        for i, p in enumerate(rows)
        if any(a.get(qn("w:name")) == "FormalDelivery" for a in p.iter(qn("w:bookmarkStart")))
    ]
    ends = [
        i
        for i, p in enumerate(rows)
        if any(a.get(qn("w:id")) == "941" for a in p.iter(qn("w:bookmarkEnd")))
    ]
    require(len(starts) == len(ends) == 1 and ends[0] > starts[0], "Word answer boundary changed")

    def visible(run):
        require(
            run.tag == qn("w:r") and run.find(".//" + qn("w:vanish")) is None,
            "unexpected or hidden response",
        )
        require(
            all(c.tag in (qn("w:rPr"), qn("w:t"), qn("w:tab")) for c in run),
            "unknown content in Word answer",
        )
        return "".join(
            ("\t" if c.tag == qn("w:tab") else c.text or "") for c in run if c.tag != qn("w:rPr")
        )

    actual = []
    for p in rows[starts[0] + 1 : ends[0] + 1]:
        s = []
        for element in p:
            if element.tag in (qn("w:pPr"), qn("w:bookmarkEnd")):
                continue
            if element.tag == qn("w:hyperlink"):
                url = links.get(element.get(qn("r:id")))
                require(
                    url
                    and (
                        url.startswith(("https://", "http://"))
                        or (url.startswith("file:///") and url.endswith(".audit.txt"))
                    ),
                    "unexpected hyperlink",
                )
                s.append("[" + "".join(visible(r) for r in element) + "](" + url + ")")
            else:
                s.append(visible(element))
        actual.append("".join(s))
    require(
        actual == [a for a in expected.splitlines() if a.strip()],
        "rendered Word answer or links differ from checked text",
    )


def document_bytes(s):
    stream = BytesIO()
    build(s).save(stream)
    if s.get("answer"):
        verify_rendered(stream, s["answer"])
    return stream.getvalue()
