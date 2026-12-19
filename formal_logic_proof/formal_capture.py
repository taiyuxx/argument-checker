# SPDX-License-Identifier: Zlib
"""Source identifiers and passage checks. No host session or browser access."""

import ipaddress
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from .formal_logic import desc, require

SECRET = re.compile(
    r"(?i)(?:access_token|signature|token|api.?key|client_secret|authenticat|[?&]key=|[?&]sig=|[?&]code=|session.?id|x-amz-|x-goog-|password|bearer\s|https?://[^/\s]*@)"
)
RISK = re.compile(
    r"(?i)\b(?:however|nevertheless|in contrast|contrar(?:y|ily)|contradict\w*|counterexamples?|"
    r"failed to|did not|does not|do not|not (?:statistically |significantly )?(?:significant|consistent|replicated|associated|support\w*|"
    r"differ\w*|sufficient|observed|detected|necessarily|confirmed|established|true)|except(?:ion)?|null (?:effect|result|finding)s?|"
    r"no (?:significant |statistically significant |clear |convincing |reliable |consistent )?(?:association|evidence|effect|difference|benefit|support|improvement|increase|reduction|relationship|correlation)s?|"
    r"inconclusive|retract\w*|opposite|mixed (?:results|evidence)|unrelated|independent of|cannot|could not|"
    r"attenuated|non[- ]?significant|was not|were not|never|unlike|only if|unless|not all)\b"
    r"|然而|相反|相悖|未能|未复现|未重复|未见|未发现|没有发现|没有证据|并非|未达到|不能|并不|不代表|无(?:显著|明显|统计学|差异|效应|关[系联])|不(?:显著|一致|支持|成立|必然|等于)|例外|仅在|反例|撤稿|反驳|矛盾|反向|反转|不足以|排除后|控制.{0,12}后|虽然|但是|除非|只有.{1,50}才"
)


def public(url):
    try:
        if not isinstance(url, str) or len(url) > 1700 or re.search(r'[\x00-\x20<>\\"]', url):
            return ""
        u = urlsplit(url)
        host = (u.hostname or "").lower().strip(".")
        if (
            u.scheme not in ("https", "http")
            or "." not in host
            or u.username is not None
            or u.password is not None
        ):
            return ""
        try:
            if not ipaddress.ip_address(host).is_global:
                return ""
        except ValueError:
            if host.endswith((".local", ".internal", ".localdomain", ".localhost")) or re.fullmatch(
                r"[.0-9]+", host
            ):
                return ""
        if re.match(
            r"^(?:accounts|login|sso|myaccount|mail|inbox|outlook|auth|drive|canvas|portal|secure|localhost)\.",
            host,
        ):
            return ""
        if re.search(
            r"(?:^|\.)(?:chatgpt\.com|openathens\.net|duosecurity\.com|ezproxy\..+|instructure\.com|sharepoint\.com)$",
            host,
        ):
            return ""
        if SECRET.search(unquote(url)) or re.search(
            r"(?i)/(?:login|signin|oauth|saml|session|account|redirector)(?:/|[?#]|$)", url
        ):
            return ""
        return urlunsplit((u.scheme, u.netloc, u.path, u.query, u.fragment))
    except (ValueError, AttributeError):
        return ""


def significant(t):
    # Candidates for scrutiny, not a truth/stance classifier. Every source still needs a disposition.
    seen = set()
    out = {}
    carry = None
    for line in re.finditer(r".+?(?:[。！？；!?;]|[.](?=\s|$)|(?=\n)|$)", t):
        start = line.start() if carry is None else carry
        p = t[start : line.end()].strip()
        if re.fullmatch(
            r"(?i)(?:然而|但是|不过|相反|然而却|however|nevertheless|in contrast)[,，:：;；。.!！ ]*", p
        ):
            carry = start
            continue
        carry = None
        if len(p) < 3 or not RISK.search(p) or p in seen:
            continue
        seen.add(p)
        k = "C" + str(len(out) + 1)
        if len(p) > 500:
            a = max(0, RISK.search(p).start() - 140)
            p = p[a : a + 500]
        out[k] = p
    return out


def normalize(k):
    try:
        u = urlsplit(k)
        fields = [
            (a, b)
            for a, b in parse_qsl(u.query)
            if not a.lower().startswith(("utm_", "gclid", "fbclid"))
        ]
        return urlunsplit((u.scheme, u.netloc.lower(), u.path.rstrip("/"), urlencode(fields), ""))
    except ValueError:
        return k


def review_signals(e, rows, clean):
    # Each challenge must be accounted for once per affected point, not once per quotation.
    # A material response belongs to the row that carries its consequence.
    flags = e.get("signals", {})
    by_point = {}
    for raw, data in zip(rows, clean):
        checks = raw.get("checks", {})
        require(
            isinstance(checks, dict) and set(checks) <= set(flags),
            "unknown signal; inspect original passages",
        )
        by_point.setdefault(data["point"], []).append((raw, data))
    for entries in by_point.values():
        pending = set(flags)
        for raw, data in entries:
            assigned = set(raw.get("checks", {}))
            if data["role"] in ("against", "limits", "alternative"):
                assigned.update(k for k, part in flags.items() if part in data.get("quote", ""))
            challenge_review({"signals": {k: flags[k] for k in flags if k in assigned}}, raw, data)
            pending.difference_update(assigned)
        if pending:
            k = next(t for t in flags if t in pending)
            raise ValueError("review passage " + k + ": " + flags[k][:90])


def challenge_review(e, review, data):
    # An exact quote can cover a signal; otherwise each candidate needs its own disposition.
    flags = e.get("signals", {})
    answers = review.get("checks", {})
    require(
        isinstance(answers, dict) and set(answers) <= set(flags),
        "unknown signal; use evidence for actual passages",
    )
    kept = {}
    for k, part in flags.items():
        answer = answers.get(k)
        if (
            answer is None
            and data.get("quote")
            and part in data["quote"]
            and data["role"] in ("against", "limits", "alternative")
        ):
            answer = {"kind": "material", "why": data["why"]}
        require(isinstance(answer, dict), "review passage " + k + ": " + part[:90])
        mode = answer.get("kind")
        require(
            mode in ("material", "different", "not_objection", "duplicate"),
            "signal kind: material / different / not_objection / duplicate",
        )
        why = desc(answer.get("why"), "explain signal " + k)
        require(
            not re.fullmatch(
                "(?i)(无关|不相关|略|不适用|忽略|irrelevant|n/?a|skip|none|不重要|其他|不涉及)[.。 ]*",
                why,
            ),
            "give specific reason for " + k,
        )
        if mode == "material":
            require(
                data.get("effect") and data["role"] in ("against", "limits", "alternative", "gap"),
                "material challenge needs a consequence: " + k,
            )
        kept[k] = dict(kind=mode, why=why)
    if kept:
        data["checks"] = kept
    if data["role"] == "exclude":
        require(
            not re.fullmatch(
                "(?i)(无关|不相关|不适用|忽略|irrelevant|n/?a|skip|none|不重要|其他|不涉及|相关性较低)[.。 ]*",
                data["why"],
            ),
            "exclusion must identify the mismatch",
        )


def match(s, point, query):
    # A discovery is not evidence. Bind it to a fetched or separately attributed passage or account for the gap.
    e = s["evidence"][query]
    if e["kind"] != "candidate" or not e["url"]:
        return None
    url = normalize(e["url"])
    for k, other in s["evidence"].items():
        if k == query or not other["usable"] or not other["url"] or normalize(other["url"]) != url:
            continue
        if any(r["point"] == point and r.get("quote") for r in other["reviews"]):
            return k
    return None


def coverage(s):
    return dict(
        receipts=sum(len(t["events"]) for t in s.get("turns", {}).values()),
        sources=len(s["evidence"]),
        needs_review=[k for k, e in s["evidence"].items() if not e.get("reviews")],
        signals=sum(len(e.get("signals", {})) for e in s["evidence"].values()),
        awaiting=s.get("waiting", []),
    )
