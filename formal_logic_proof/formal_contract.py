# SPDX-License-Identifier: Zlib
"""One record of scope, source spans, assertions and visible parts per proof.
Missing assignments are work to do, never evidence of a negative result.
The language projection is deliberately partial; the coverage and receipt checks
do not rely on it being able to understand a particular sentence.
"""

from __future__ import annotations

import ast
import re
from dataclasses import asdict, dataclass
from hashlib import sha256

from . import formal_alignment as align
from . import formal_scope as groups
from . import formal_tables as tables
from .formal_basis import norm
from .formal_logic import desc, require
from .formal_seal import digest


def fingerprint(t):
    return sha256(t.encode("utf8")).hexdigest()


def context(e, raw, row):
    """Context ranges account for exact, otherwise uncited parts of a source.
    They never make those parts citable, or suppress the independent conflict scan."""
    if "context" in raw:
        entries = raw["context"]
        require(
            isinstance(entries, list) and 0 < len(entries) <= 160,
            "context must list the unused ranges and their reasons",
        )
        blocks = []
        for part in entries:
            lo, hi = part["start"], part["end"]
            require(
                type(lo) is int and type(hi) is int and 1 <= lo <= hi <= len(e["text"]),
                "check inclusive 1-based context range",
            )
            why = desc(part.get("why"), "reason for this context range", 700)
            require(
                len(why) > 6
                and why.strip("。 .")
                not in ("与本问题无关", "不影响最终结论", "irrelevant", "nothing relevant"),
                "explain what is in this range and how it differs",
            )
            blocks.append(dict(start=lo, end=hi, why=why, sha256=fingerprint(e["text"][lo - 1 : hi])))
        row["context"] = blocks
    if "distinction" in raw:
        v = raw["distinction"]
        require(
            isinstance(v, dict) and set(v) == {"axis", "source", "target"},
            "distinction: axis, source, target",
        )
        require(
            v["axis"] in ("time", "subject", "condition", "measure"), "identify the scope difference"
        )
        source = desc(v["source"], "source scope", 140)
        target = desc(v["target"], "question scope", 140)
        require(
            source in e["text"]
            and norm(source) != norm(target)
            and row["role"] in ("exclude", "limits", "alternative"),
            "quote the actual difference in the source",
        )
        row["distinction"] = dict(v)


def spans(e):
    """Interval union, not a hit count. Return every uncovered text range."""
    source = e.get("text", "")
    if not e.get("usable") or e.get("withdrawn") or not source:
        return []
    if not e.get("reviews"):
        return [(1, len(source))]
    covered = []
    for row in e["reviews"]:
        if row["role"] == "duplicate":
            return []
        if row["role"] == "gap" and len(e["reviews"]) == 1:
            return []
        if (
            row["role"] == "exclude"
            and not row.get("anchor")
            and all(r["role"] == "exclude" for r in e["reviews"])
        ):
            return []  # Explicit whole-source disposition, still independently projected onto each claim.
        a = row.get("anchor")
        if a:
            covered.append((a["offset"] - 1, a["offset"] - 1 + a["length"]))
        for d in row.get("context", []):
            covered.append((d["start"] - 1, d["end"]))
        for key, check in row.get("checks", {}).items():
            t = e.get("signals", {}).get(key)
            if t and (i := source.find(t)) >= 0:
                covered.append((i, i + len(t)))
    # Page markers are layout, not observations. A duplicate whole sentence in
    # the same record is accounted for without changing the cited page/offset.
    quoted = {r["quote"].strip() for r in e["reviews"] if r.get("quote")}
    for m in re.finditer(r"(?mi)^[ \t]*(?:第\s*\d+\s*页|(?:page|p\.)\s*\d+)[ \t]*$", source):
        covered.append(m.span())
    boundaries = r"[^\n。！？；!?;]+(?:[。！？；!?;]|(?=\n)|$)"
    for q in tuple(quoted):
        for unit in re.finditer(boundaries, q):
            if unit[0].rstrip().endswith(("。", "；", ";", "!", "！")):
                quoted.add(unit[0].strip())
    for m in re.finditer(boundaries, source):
        if m[0].strip() in quoted:
            covered.append(m.span())
    # A table review binds the header and *only* selected rows with complete
    # literal cell coverage. Never mark the remainder of the table as reviewed.
    if e.get("arms"):
        table = {x["line"]: x for x in tables.grids(source)}
        taken = set()
        for row in e["reviews"]:
            for n in row.get("selected", []):
                cells = table[n]["values"]
                if all(
                    k in row["arms"]
                    and (
                        norm(row["arms"][k]) == norm(v)
                        or tables.exact_number(v) is not None
                        and tables.exact_number(row["arms"][k]) == tables.exact_number(v)
                    )
                    for k, v in cells.items()
                ):
                    taken.add(n)
        start = 0
        for n, line in enumerate(source.splitlines(True), 1):
            if n in taken or (
                taken
                and n not in table
                and ("|" in line or "\t" in line)
                and set(e["arms"]) <= set(x.strip(" *\t\r\n") for x in re.split(r"[\t|]", line))
            ):
                covered.append((start, start + len(line)))
            start += len(line)
    last = 0
    out = []
    for lo, hi in sorted(covered) + [(len(source), len(source))]:
        if lo > last:
            part = source[last:lo]
            if re.search(r"[\w%<>=≤≥≠↑↓]", part):
                # Only a remaining interrogative in a verbatim user question is not evidence.
                is_question = e.get("kind") == "given" and re.fullmatch(
                    r"[\s。；;!?！？，,:：]*[^。；;!?！？\n，,]+[？?]\s*", part
                )
                # Keep verbatim subject context on the same given clause. Never
                # absorb a second statement, a quantity or an omitted negation.
                connected = (
                    e.get("kind") == "given"
                    and last == 0
                    and lo < len(source)
                    and re.fullmatch(r"[\u3400-\u9fffA-Za-z ]{1,12}", part)
                    and not re.search(
                        r"没有|不|未|无|并|但|仅|若|除|错|也|禁止|不能|反对|没|否|非|never|no\b|not\b",
                        part,
                        re.I,
                    )
                )
                if not (is_question or connected):
                    out.append((last + 1, lo))
        last = max(last, hi)
    return out


def partition(s):
    """Account separately for exact coverage, disjoint intervals and remaining work."""
    holes = {}
    disjoint = {}
    times = {time_of(s, point) for point in s["plans"][-1]["points"]}
    for k, e in s["evidence"].items():
        if not e.get("reviews"):
            continue
        for lo, hi in spans(e):
            excerpt = e["text"][lo - 1 : hi]
            clocks = [when(part) for part in sentences(excerpt) if re.search(r"\w", part)]
            if clocks and times and all(different(t, ed) for ed in clocks for t in times):
                disjoint.setdefault(k, []).append([lo, hi, sorted(set(clocks)), sorted(times)])
            else:
                holes.setdefault(k, []).append((lo, hi))
    return holes, disjoint


def missing(s):
    return partition(s)[0]


def coverage(s):
    return {
        key: [
            {"start": a, "end": b, "preview": s["evidence"][key]["text"][a - 1 : b][:100]}
            for a, b in spots[:10]
        ]
        for key, spots in missing(s).items()
    }


# A scope is used symmetrically: an assertion about a different day can neither
# prove nor disprove this day's claim. Ambiguous times are never auto-discarded.
DATES = re.compile(
    r"昨天|昨日|今天|今日|明天|明日|前天|后天|去年|今年|明年|\b(?:last year|this year|next year)\b|(?<!\d)\d{4}[-./年]\d{1,2}[-./月]\d{1,2}日?(?!\d)|\b(?:today|yesterday|tomorrow)\b",
    re.I,
)
DATES_MAP = {
    "今天": "today",
    "今日": "today",
    "昨日": "yesterday",
    "昨天": "yesterday",
    "明日": "tomorrow",
    "明天": "tomorrow",
    "今年": "this year",
    "去年": "last year",
    "明年": "next year",
}


def when(text):
    hits = set()
    for t in DATES.findall(norm(text)):
        if t[0].isdigit():
            t = "-".join(str(int(x)) for x in re.findall(r"\d+", t))
        hits.add(DATES_MAP.get(t, t))
    return next(iter(hits)) if len(hits) == 1 else ""


def different(x, y):
    if not x or not y or x == y or x[0].isdigit() != y[0].isdigit():
        return False
    years = {"last year", "this year", "next year"}
    if (x in years) == (y in years):
        return True
    # Do not assume today's calendar date, or infer that yesterday was in the same year.
    day, year = (y, x) if x in years else (x, y)
    return (
        (day == "today" and year != "this year")
        or (day in ("yesterday", "前天") and year == "next year")
        or (day in ("tomorrow", "后天") and year == "last year")
    )


def sentences(text):
    for m in re.finditer(r".+?(?:[。！？；!?;]|\.(?=\s|$)|(?=\n)|$)", text):
        sentence = m[0].strip()
        if not sentence:
            continue
        # A comma is not an inference or time boundary by itself. Separate
        # independent clauses only when the speaker explicitly changes time.
        if not align.conditional_clause(sentence) and len(DATES.findall(sentence)) > 1:
            start = 0
            for sep in re.finditer(r"[,，]", sentence):
                left = when(sentence[start : sep.start()])
                right = when(re.split(r"[,，]", sentence[sep.end() :], maxsplit=1)[0])
                if different(left, right):
                    yield sentence[start : sep.start()].strip()
                    start = sep.end()
            sentence = sentence[start:].strip()
        if sentence:
            yield sentence


def in_scope(text, time):
    return "\n".join(z for z in sentences(text) if not different(time, when(z)))


def mentions_only(t):
    return bool(
        re.search(
            r"[?？]$|是否|能否|假设|不能把|不可把|无法断定|不能断言|不等于|不能说明|没有证据|未能证实|尚无法|不意味着|尚未证实|不代表|未必|未发现|无法|未知|可能|尚不确定|不能确认|计划|拟于|预计|(?:说法|表述|解读)(?:并不|是错|不正确)|\b(?:hypothesis|possibly|unknown|unclear|not necessarily|planned)\b",
            t,
            re.I,
        )
    )


def mentions(t, label):
    # Shared lexical material raises a question, it does not assign a truth value.
    key = DATES.sub("", norm(label))
    probe = norm(t)
    if len(key) < 2:
        return False
    grams = re.findall(r"(?=([\u3400-\u9fff]{2}))|\b([a-z]{3,})\b", key)
    return any((a or b) in probe for a, b in grams) or align.locate(align.canon(t), key) >= 0


def project(sentence, term, time):
    """Same projection for a citation, an excluded passage and every output field."""
    clock = when(sentence)
    if different(time, clock):
        return "other", set()
    if mentions_only(sentence):
        return "mention", set()
    if align.conditional_clause(sentence):
        return "condition", set()
    signs = set()
    # Analyse clauses separately: a later negation cannot mask a former assertion.
    for part in re.split(r"[，,：:|\t]", sentence):
        if not part.strip():
            continue
        signs.update(align.polarities(part, term))
        signs.update(align.exact_statements(part, term))
    if signs:
        return "assertion", signs
    return ("unresolved" if mentions(sentence, term) else "unrelated"), set()


@dataclass(frozen=True)
class Fact:
    symbol: str
    term: str
    value: bool
    clock: str
    source: str
    conditional: bool = False


def time_of(s, point, term=""):
    spec = s["plans"][-1]
    return (
        when(term)
        or when(spec["points"][point])
        or (when(s["question"]) if len(spec["points"]) == 1 else "")
    )


def atoms(s, tag, c, variables):
    if c["goal"] in ("observation", "gap"):
        return
    parent = c["parent"]
    decided = c["intent"] == "fact" and c["z"]["status"] in ("refuted", "entailed")
    node, sign = align.incident(align.syntax(c["goal"]))
    conditional = any(
        not h["refs"] or any(s["evidence"].get(k, {}).get("kind") == "hypothetical" for k in h["refs"])
        for h in c["premises"]
    )
    if decided and isinstance(node, ast.Name):
        label = variables[node.id][1]
        yield Fact(
            node.id,
            label,
            sign == (c["z"]["status"] == "entailed"),
            time_of(s, parent, label),
            "goal",
            conditional,
        )
    for h in c["premises"]:
        p, value = align.incident(align.syntax(h["expr"]))
        if not isinstance(p, ast.Name) or not any(k in s["evidence"] for k in h["refs"]):
            continue
        label = variables[p.id][1]
        yield Fact(p.id, label, value, time_of(s, parent, label), "premise")


def scoped_out(rows, question, sentence):
    for r in rows:
        d = r.get("distinction")
        if not d:
            continue
        require(d["target"] in question, "distinction.target must occur in this point or question")
        if d["source"] in sentence and d["target"] not in sentence and d["source"] not in question:
            return True
    return False


def condition_source(s, point, h, variables):
    """A citation for a conditional is a citation for the relation, not either word."""
    n = align.syntax(h["expr"])
    refs = [k for k in h["refs"] if k in s["evidence"]]
    if not refs or align.name(n) != "implies" or not all(isinstance(a, ast.Name) for a in n.args):
        return
    a, b = [variables[t.id][1] for t in n.args]
    for eid in refs:
        matches = []
        for ix, row in enumerate(s["evidence"][eid]["reviews"], 1):
            if row["point"] != point or row["role"] not in ("supports", "against"):
                continue
            if ix != h.get("cite", {}).get(eid, ix):
                continue
            excerpt = row["quote"]
            for sentence in sentences(excerpt):
                if different(when(sentence), time_of(s, point)):
                    continue
                if (
                    align.relationship(sentence, a, b) == {True}
                    and not mentions_only(sentence)
                    and not re.search(
                        r"并非|未必|不一定|不能推出|并不意味着|并不表示|[？?]$|(?:不能|无法)说明",
                        sentence,
                    )
                ):
                    # A condition with a negated atom is not the positive implication.
                    if any(
                        False in align.polarities(part, label)
                        for label in (a, b)
                        for part in re.split(
                            r"[，,]", re.sub("如果|只有|只要|假如|若|则|那么", "", sentence)
                        )
                    ):
                        continue
                    matches.append((ix, row))
                    break
        require(
            matches,
            "the quoted sentence does not establish this conditional in "
            + eid
            + "; cite the relation, correct the translation, or identify it as an assumption",
        )
        ix, row = min(matches, key=lambda p: len(p[1]["quote"]))
        h.setdefault("locations", {})[eid] = {
            "index": ix,
            "where": row["where"],
            "offset": row["anchor"]["offset"],
        }


def source_check(s, point, fact, peers):
    """Use every live original passage, also on the excluded and secondary paths."""
    if fact.conditional:
        return
    target = s["plans"][-1]["points"][point]
    for key, e in s["evidence"].items():
        if not e.get("usable") or e.get("withdrawn") or e["kind"] == "hypothetical":
            continue
        rows = [r for r in e["reviews"] if r["point"] == point]
        for sentence in sentences(e["text"]):
            kind, signs = project(sentence, fact.term, fact.clock)
            if kind in ("unrelated", "condition", "other", "mention"):
                continue
            if scoped_out(rows, s["question"] + " " + target, sentence):
                continue
            if not rows and len(s["plans"][-1]["points"]) > 1:
                if not signs or (not fact.clock and not align.exact_statements(sentence, fact.term)):
                    continue
            if (not fact.value) in signs:
                raise ValueError(
                    "conflicting direct observation about "
                    + fact.term
                    + " in "
                    + key
                    + "; resolve the scope, correct the source, or leave the claim open"
                )
            if kind != "unresolved":
                continue
            if any(
                v.symbol != fact.symbol
                and project(sentence, v.term, v.clock)[0] == "assertion"
                and not (
                    mentions(v.term, fact.term) and align.locate(align.canon(sentence), fact.term) >= 0
                )
                for v in peers
            ):
                continue
            # A same-topic span of uncertain meaning cannot disappear merely by
            # being marked as excluded or assigned a new heading.
            if any(r["role"] == "duplicate" for r in rows):
                continue
            supporting = [
                r for r in rows if r.get("quote") and r["role"] not in ("exclude", "duplicate")
            ]
            if any(
                (sentence in r["quote"] or r["quote"] in sentence)
                and (r["role"] in ("limits", "alternative", "against"))
                for r in supporting
            ):
                continue
            raise ValueError(
                "unresolved scope in "
                + key
                + " for "
                + fact.term
                + ": "
                + sentence[:110]
                + "; review that passage, identify a concrete distinction or keep the question open"
            )


def anchor_atom(s, point, fact, premises):
    for h in premises:
        root, value = align.incident(align.syntax(h["expr"]))
        if not isinstance(root, ast.Name) or root.id != fact.symbol:
            continue
        needle = h.get("source_phrase", fact.term)
        for key in h["refs"]:
            if key not in s["evidence"]:
                continue
            matches = []
            for i, z in enumerate(s["evidence"][key]["reviews"], 1):
                if (
                    z["point"] != point
                    or z["role"] not in ("supports", "against")
                    or h.get("cite", {}).get(key, i) != i
                ):
                    continue
                for t in sentences(z["quote"]):
                    if different(fact.clock, when(t)):
                        continue
                    kind, signs = project(t, needle, fact.clock)
                    # The first conjunct of "A and A implies B" is an independent A.
                    independent = re.split(r"并且|而且|且|\band\b", t, maxsplit=1, flags=re.I)
                    if len(independent) == 2 and not align.conditional_clause(independent[0]):
                        signs.update(project(independent[0], needle, fact.clock)[1])
                    if signs == {value} or (
                        not signs
                        and kind not in ("condition", "mention", "other")
                        and align.locate(align.canon(t), needle) >= 0
                        and value
                    ):
                        matches.append((i, z))
                        break
            require(
                matches,
                "the source does not assert "
                + fact.term
                + " at the requested time and polarity in "
                + key
                + "; verify the exact excerpt or keep this premise open",
            )
            i, z = min(matches, key=lambda entry: len(entry[1]["quote"]))
            h.setdefault("locations", {})[key] = {
                "index": i,
                "where": z["where"],
                "offset": z["anchor"]["offset"],
            }


def check_evidence(s, r):
    holes, apart = partition(s)
    if holes:
        eid = next(iter(holes))
        a, b = holes[eid][0]
        raise ValueError(
            "unaccounted source text; inspect progress.uncovered, quote or explain exact context ranges: "
            + eid
            + " "
            + str(a)
            + ".."
            + str(b)
        )
    contract = {"schema": 1, "sources": digest(s["evidence"]), "facts": {}, "out_of_scope": apart}
    for tag, c in r["claims"].items():
        if r.get("model"):
            continue
        for h in c["premises"]:
            condition_source(s, c["parent"], h, r["vars"])
        entries = list(atoms(s, tag, c, r["vars"]))
        for fact in entries:
            if fact.source == "premise":
                anchor_atom(s, c["parent"], fact, c["premises"])
            source_check(s, c["parent"], fact, entries)
        if entries:
            contract["facts"][tag] = [asdict(v) for v in entries]
    r["contract"] = contract


@dataclass(frozen=True)
class Part:
    tag: str
    role: str
    text: str
    anchor: str = ""


def check_part(t, role):
    require(
        role
        in ("formula", "condition", "verdict", "locator", "effect", "missing", "spacing", "citation"),
        "unregistered answer role",
    )
    if role == "citation":
        return
    if role == "spacing":
        require(t in (" ", " · "), "unexpected separator")
    require(
        not re.search(
            r"(?i):codex-|<script|[\u202a-\u202e\u2066-\u2069\u200b\ufeff]|(?:file|https?)://|\]\s*\(",
            t,
        ),
        "a plain answer part cannot inject a destination, instruction or markup: " + role,
    )
    if role == "locator":
        require(
            not re.search(r"[\r\n。；！？;!?].*\w", t),
            "locator must only identify a passage, not add another sentence",
        )


def compile_answer(s, run, blocks):
    """Validate the typed projection and the complete immutable rendering before Lean."""
    contract = run["contract"]
    require(contract["sources"] == digest(s["evidence"]), "sources changed; repeat test")
    visible = []
    ledger = []
    for tag, pieces in blocks:
        raw = "".join(p.text for p in pieces)
        offset = 0
        for p in pieces:
            require(
                p.tag == tag and raw[offset : offset + len(p.text)] == p.text, "unbound answer fragment"
            )
            check_part(p.text, p.role)
            ledger.append((p.tag, p.role, offset, len(p.text), p.anchor, fingerprint(p.text)))
            offset += len(p.text)
        require(offset == len(raw), "incomplete rendering")
        visible.append(raw)
        if not tag:
            continue
        c = run["claims"][tag]
        status = c["z"]["status"]
        vs = run["vars"]
        projection = "\n".join(p.text for p in pieces if p.role not in ("citation", "spacing"))
        core = next(p.text for p in pieces if p.role == "verdict")
        fields = [
            p
            for p in pieces
            if p.role not in ("citation", "spacing", "formula", "condition", "verdict")
        ]
        facts = [Fact(**item) for item in contract["facts"].get(tag, [])]
        clock = next((v.clock for v in facts if v.source == "goal"), "")
        if status == "observed":
            # This route can certify a verbatim observation only. Never append
            # commentary that was not in the original. Preserve opposing evidence
            # by requiring its own statement or a genuine unresolved result.
            require(
                all(p.role in ("locator", "citation", "spacing", "verdict") for p in pieces),
                "observation cannot acquire a free-form conclusion; separate the analysis from the literal excerpt",
            )
            for eid, e in s["evidence"].items():
                for row in e["reviews"]:
                    if row["point"] != tag or row["role"] in ("duplicate", "exclude"):
                        continue
                    require(
                        eid in c["z"]["sources"] and row.get("quote") and row["quote"] in core,
                        "observation must account for each relevant excerpt; report unresolved evidence separately",
                    )
        else:
            wording = in_scope(core, clock)
            require(wording, "answer only discusses a different time")
            align.text_check(c, vs, wording)
        for p in fields:
            if status in ("open", "gap") and p.role != "locator":
                align.check_unresolved(c, vs, p.text, main=False)
            if c.get("comparison"):
                groups.check_detail(c["comparison"], status, p.text)
            if c.get("literals") and p.role != "locator":
                labels = c["literals"]["labels"]
                if all(align.canon(x) in align.canon(p.text) for x in labels):
                    groups.literal_verdict(c["literals"], status, p.text, c["reading"])
            if status in ("entailed", "refuted"):
                node, sign = align.incident(align.syntax(c["goal"]))
                if isinstance(node, ast.Compare):
                    align.check_comparative(c, p.text)
                    if sign == (status == "entailed"):
                        align.numeric_order(node, vs, p.text, also=c["premises"])
                if align.name(node) == "implies" and all(isinstance(v, ast.Name) for v in node.args):
                    a, b = [vs[v.id][1] for v in node.args]
                    require(
                        False not in align.relationship(p.text, a, b),
                        "additional text reverses a conditional",
                    )
                if status == "entailed":
                    align.quant_order(node, p.text)
        tables.check_text(s, c["parent"], projection)
    # Compare every attributable assertion to the same set of unconditional
    # facts, including assertions placed under another point or in a locator.
    # Generated group verdicts mention their operands without endorsing them individually.
    checked_fields = 0
    known = tuple((owner, Fact(**item)) for owner, items in contract["facts"].items() for item in items)
    for tag, pieces in blocks:
        if not tag:
            continue
        c = run["claims"][tag]
        for piece in pieces:
            if piece.role in ("citation", "spacing", "formula"):
                continue
            if piece.role == "verdict" and (c.get("literals") or c.get("comparison")):
                continue
            for st in sentences(piece.text):
                checked_fields += 1
                for owner, fact in known:
                    if owner != tag and (fact.conditional or piece.role == "condition"):
                        continue
                    if owner != tag and not mentions(st, fact.term):
                        continue
                    kind, values = project(st, fact.term, fact.clock)
                    require(
                        (not fact.value) not in values,
                        "rendered "
                        + piece.role
                        + " in "
                        + tag
                        + " conflicts with "
                        + owner
                        + ": "
                        + fact.term,
                    )
                    if (
                        owner != tag
                        or kind != "unresolved"
                        or piece.role not in ("effect", "verdict")
                        or fact.source != "goal"
                    ):
                        continue
                    # A second, unprojectable assertion about the very same subject
                    # cannot piggyback on an earlier correct sentence. An explicit
                    # scope note or directly cited explanation can remain visible.
                    refs = s["evidence"].get(piece.anchor, {}).get("reviews", [])
                    anchored = any(st.rstrip("。") in row.get("quote", "") for row in refs)
                    label = align.canon(fact.term)
                    canonical = align.canon(st)
                    refers = any(canonical.endswith(label[:i]) for i in range(2, len(label)))
                    other = any(
                        v.symbol != fact.symbol and project(st, v.term, v.clock)[0] == "assertion"
                        for t, v in known
                        if t == tag
                    )
                    require(
                        anchored or refers or other,
                        "unmapped assertion about "
                        + fact.term
                        + "; check the original or state it as its own claim",
                    )
    body = "\n\n".join(visible)
    # Nothing except typed, signed annotation and attachment metadata may follow.
    return body, {
        "layout": digest(ledger),
        "body": fingerprint(body),
        "basis": digest(contract),
        "parts": len(ledger),
        "checked_fields": checked_fields,
    }
