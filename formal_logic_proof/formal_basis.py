# SPDX-License-Identifier: Zlib
"""Evidence identity and local, reproducible observation support for formal tasks."""

import re
import unicodedata
from hashlib import sha256

from .formal_capture import normalize
from .formal_logic import require


def norm(t):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", t)).strip().casefold()


def affected(s, ids):
    direct = set()
    for k in ids:
        direct.update(x["point"] for x in s["evidence"][k]["reviews"])
    if not s["rounds"]:
        return sorted(direct)
    claims = s["rounds"][-1]["claims"]
    for name, item in claims.items():
        refs = {v for h in item["premises"] for v in h["refs"]}
        if refs.intersection(ids) or refs.intersection(direct) or item.get("parent") in direct:
            direct.add(name)
    return sorted(direct)


def withdraw(s, key, why):
    require(key in s["evidence"], "unknown evidence")
    e = s["evidence"][key]
    require(not e.get("withdrawn"), "already withdrawn")
    impacts = affected(s, {key})
    s["history"].append(key + "　撤回：" + why + "　需重审：" + ("、".join(impacts) or "尚未引用"))
    for old in e["reviews"]:
        s["history"].append(key + "　撤回前：" + str(old))
    e.update(withdrawn=why, usable=False, reviews=[], affected=impacts)
    for other in s["evidence"].values():
        if any(x.get("of") == key for x in other["reviews"]):
            other["reviews"] = []
    return impacts


def duplicate(e, other):
    require(not other.get("withdrawn"), "duplicate refers to a withdrawn source")
    if e.get("kind") == "local" or other.get("kind") == "local":
        require(
            e.get("sha256") and e.get("sha256") == other.get("sha256") and e["text"] in other["text"],
            "different observation or source",
        )
        return
    a, b = e.get("url", ""), other.get("url", "")
    same = bool(a and b and normalize(a) == normalize(b))
    # Identical documents can have different mirrors; a matching URL by itself cannot erase new results.
    equality = e["text"] and norm(e["text"]) == norm(other["text"])
    require(
        same or (equality and norm(e["title"]) == norm(other["title"])),
        "source mismatch: not a duplicate",
    )
    require(
        e["kind"] == "candidate"
        and not e["text"]
        or e["text"]
        and norm(e["text"]) in norm(other["text"]),
        "duplicate would drop a distinct passage",
    )


def pages(t):
    ptn = (
        r"(?:第\s*(\d+)(?:\s*[-–~至]\s*(\d+))?\s*页|\b(?:pp?\.|pages?\b)\s*(\d+)(?:\s*[-–~]\s*(\d+))?)"
    )
    return [(int(a or c), int(b or d or a or c)) for a, b, c, d in re.findall(ptn, t, re.I)]


def intact(text, piece, index):
    # Do not turn "did not improve" into "improve" by cutting an operator.
    left = text[max(0, index - 50) : index].rstrip()
    if not left:
        return True
    if re.search(r"\b(?:did not|does not|not|never|no|without|cannot|failed to)$", left, re.I):
        return False
    if re.search(
        r"(?:并没有|并非|决不|从未|未能|并不|没有|不会|不能|未|不|否认|无法|缺乏|未发现|没有证据表明|并未证明)$",
        left,
    ):
        return False
    prev = text[index - 1 : index]
    if prev.isascii() and prev.isalnum() and piece[:1].isascii() and piece[:1].isalnum():
        return False
    return True


def anchors(e, record):
    if not record.get("quote"):
        return
    q = record["quote"]
    txt = e["text"]
    where = record["where"]
    claimed = re.search(r"第\s*(\d+)\s*行", where)
    cited = pages(where)
    marked = [
        (m.start(), int(m[1] or m[2]))
        for m in re.finditer(r"(?im)^[ \t]*(?:第\s*(\d+)\s*页|(?:page|p\.)\s*(\d+))[ \t]*$", txt)
    ]
    from bisect import bisect_right

    found = None
    newlines = [i for i, c in enumerate(txt) if c == "\n"]
    for m in re.finditer(re.escape(q), txt):
        idx = m.start()
        if not intact(txt, q, idx):
            continue
        start = bisect_right(newlines, idx - 1) + e.get("first", 1)
        end = start + q.count("\n")
        if claimed and not start <= int(claimed[1]) <= end:
            continue
        existing = pages(str(e.get("level", "")))
        if e.get("page_range"):
            existing.extend(pages("pp. " + e["page_range"]))
        if marked:
            where_index = bisect_right(marked, (idx, 10**12)) - 1
            if where_index >= 0:
                existing = [(marked[where_index][1], marked[where_index][1])]
        if cited and not existing:
            continue
        if cited and not all(any(lo <= a <= b <= hi for lo, hi in existing) for a, b in cited):
            continue
        found = dict(
            start=start,
            end=end,
            offset=idx + 1,
            length=len(q),
            content=sha256(txt.encode()).hexdigest(),
            page_matched=bool(existing and cited),
        )
        break
    require(found is not None, "check exact location and preserve negations before the quoted words")
    versions = re.findall(r"\bv\d+\b", str(e.get("edition", "")) + " " + str(e.get("level", "")), re.I)
    requested = re.findall(r"\bv\d+\b", where, re.I)
    if versions and requested:
        require(
            set(x.lower() for x in requested) <= set(x.lower() for x in versions),
            "source edition mismatch",
        )
    record["anchor"] = found


def verify_reviews(e, rows):
    if e.get("withdrawn"):
        require(all(r["role"] == "gap" for r in rows), "withdrawn evidence is only a gap")
        require(
            set(e["affected"]).intersection(x["point"] for x in rows) or not e["affected"],
            "account for original point on withdrawal",
        )
    for r in rows:
        if r["role"] == "exclude":
            terse = norm(r["why"]).strip("。.,！!")
            require(
                len(terse) > 3
                and not re.fullmatch(
                    r"(?:本项|这项|这个|内容|此项|该文献|与问题|认为|与本题|跟本题|完全|明显|不太|关系)*?(?:无关|不相关|重复|不合适|无需考虑|不重要|不适用|关系不大|无关紧要|irrelevant to the question)",
                    terse,
                ),
                "describe which population, condition, event or source differs",
            )
        anchors(e, r)
    for prior in e["reviews"]:
        if prior["role"] not in ("against", "limits", "alternative"):
            continue
        p = prior["point"]
        require(
            any(
                a["point"] == p
                and a["role"] not in ("exclude", "duplicate", "supports")
                and a.get("effect")
                for a in rows
            ),
            "an earlier adverse finding cannot simply disappear: resolve its effect, or withdraw it with a reason and review the gap",
        )
