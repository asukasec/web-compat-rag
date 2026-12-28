"""Resolve a conversation turn, retrieve its evidence and verify the model's proposed facts."""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from html import unescape
from pathlib import Path

from baseline import K
from build import classify, version_key
from source import BROWSERS, load_bcd

IDENT = re.compile(
    r"<[A-Za-z][\w-]*>|(?:(?:::?|\.)?[A-Za-z_@-])[A-Za-z0-9_@.-]*(?:\(\))?", re.ASCII
)
VERSION = re.compile(
    r"(?<![A-Za-z0-9_.])v?(\d+(?:\.\d+)*)(?![A-Za-z0-9_.])", re.IGNORECASE
)
BROWSER = re.compile(
    r"(?<![A-Za-z._])(Chrome|Firefox|Safari)(?![A-Za-z._])|谷歌浏览器|火狐",
    re.IGNORECASE,
)
OUTSIDE = re.compile(
    r"安卓|移动|手机|(?<![A-Za-z0-9.-])(?:android|iOS|iPad|iPhone|WebView|Opera|Samsung|Edge|Chromium|IE|Firefox OS)(?![A-Za-z0-9.-])",
    re.IGNORECASE,
)
UNPINNED = re.compile(
    r"\d+\.(?:x|\*)|\bbeta\b|\bpreview\b|technology preview|最新版|最新版本|夜间版|预览版|\d\s*[+～~]|\d\s*(?:及以下|以下|以前)",
    re.IGNORECASE,
)
FOLLOW_WORDS = re.compile(
    r"放到|换作|这回|换用|的话|有没有|能用|还要|行不行|行|才|至少|得|升到|那么|如果|换成|换到|改成|改用|桌面|这个|沿用|同一|刚才|上次|这项|特性|最低|最早|"
    r"需要|升级到|升到|哪个|多少|版本|可以|支持|开始|直接|使用|那|换|的|它|该|要|哪|一|"
    r"个|版|能|吗|呢|从|也|在|上|用|是|[0-9.]+|[\s?？!！。,.，、]+"
)
# Familiar Chinese names with a single catalog target. Ambiguous terms such as “弹窗” need clarification.
CHINESE_NAMES = {
    "父选择器": "css.selectors.has",
    "关系伪类": "css.selectors.has",
    "对话框元素": "html.elements.dialog",
    "表单数据对象": "api.FormData",
}
DOMAINS = {"css", "html", "javascript", "web", "api", "bcd", "mdn"}


@dataclass(frozen=True)
class State:
    feature: str | None = None
    browser: str | None = None
    version: str | None = None


def aliases(key, compat):
    parts = key.split(".")
    yield key
    if parts[0] == "api":
        yield key[4:]
    elif parts[:2] == ["javascript", "builtins"]:
        yield ".".join(parts[2:])
        if len(parts) == 4:
            specs = compat.get("spec_url", [])
            if isinstance(specs, str):
                specs = [specs]
            anchor = f"#sec-{parts[2]}.prototype.{parts[3]}".lower()
            if any(url.lower().endswith(anchor) for url in specs):
                yield f"{parts[2]}.prototype.{parts[3]}"
    elif len(parts) == 3 and parts[:2] == ["css", "properties"]:
        yield parts[2]
    elif len(parts) == 3 and parts[:2] == ["html", "elements"]:
        yield f"<{parts[2]}>"


class Catalog:
    def __init__(self, docs, bcd):
        self.cards = {}
        self.names = defaultdict(set)
        for doc in docs:
            if doc["kind"] != "fact":
                continue
            reference = next(iter(doc["support"].values()))
            parts = reference["pointer"][1:].split("/")[:-3]
            parts = [p.replace("~1", "/").replace("~0", "~") for p in parts]
            key = ".".join(parts)
            node = bcd
            for part in parts:
                node = node[part]
            raw = node["__compat"]["support"]
            extra = {}
            for browser in BROWSERS:
                if browser not in doc["support"] and browser in raw:
                    extra[browser] = {
                        "statement": raw[browser],
                        "source": reference["source"],
                        "pointer": reference["pointer"].rsplit("/", 1)[0]
                        + "/"
                        + browser,
                    }
            self.cards[key] = dict(doc, feature=key, qualified=extra)
            for alias in aliases(key, node["__compat"]):
                self.names[alias.lower()].add(key)
            if parts[:2] == ["css", "selectors"] and len(parts) == 3:
                slug = doc["page"].rsplit("/", 1)[-1].replace("_colon_", ":")
                if slug.startswith(":"):
                    self.names[slug.lower()].add(key)

    def enrich(self, docs):
        return [self.cards[self.key(d)] if d["kind"] == "fact" else d for d in docs]

    def retrieval_question(self, state):
        title = self.cards[state.feature]["title"]
        return f"桌面 {BROWSERS[state.browser]} {state.version or ''} " + (
            f"可以直接使用 {title} 吗？最低从哪版支持？"
            if state.version
            else f"最低从哪个稳定版本无条件支持 {title}？"
        )

    def ranked(self, state, hits):
        card = self.cards[state.feature]
        return [
            card,
            *[d for d in self.enrich(hits) if d.get("feature") != state.feature],
        ][:K]

    @staticmethod
    def key(doc):
        pointer = next(iter(doc["support"].values()))["pointer"]
        return ".".join(
            p.replace("~1", "/").replace("~0", "~") for p in pointer[1:].split("/")[:-3]
        )

    def resolve(self, question, previous):
        text = question.strip()
        if not 1 <= len(text) <= 600:
            return previous, "请输入 1 至 600 个字符的问题。"
        if OUTSIDE.search(text):
            return (
                State(),
                "当前数据只覆盖桌面 Chrome、Firefox 和 Safari，无法确定所问平台的支持情况。",
            )
        if UNPINNED.search(text):
            return State(), "请给出一个明确的桌面稳定版本号，或直接询问最低支持版本。"
        browsers = {m.group().lower() for m in BROWSER.finditer(text)}
        translated = {"谷歌浏览器": "chrome", "火狐": "firefox"}
        browsers = {translated.get(b, b) for b in browsers}
        if len(browsers) > 1:
            return State(), "请一次选择一个桌面浏览器。"
        remaining = BROWSER.sub(" ", text)
        matches = {
            key
            for name, key in CHINESE_NAMES.items()
            if name in remaining and key in self.cards
        }
        unknown = []

        # Remove identifiers before extracting versions so digits inside h3 or an API cannot become a version.
        def match_name(m):
            token = m.group().removesuffix("()").lower()
            if token in DOMAINS:
                return " "
            if re.fullmatch(r"v\d+(?:\.\d+)*", token):
                return m.group()
            values = self.names.get(token)
            if values:
                matches.update(values)
            else:
                unknown.append(token)
            return " "

        residue = IDENT.sub(match_name, remaining)
        numbers = list(dict.fromkeys(VERSION.findall(residue)))
        if len(numbers) > 1:
            return State(), "请一次指定一个要核对的浏览器版本。"
        browser = next(iter(browsers), previous.browser)
        version = numbers[0] if numbers else None
        if unknown or len(matches) > 1:
            return State(
                browser=browser
            ), "请给出一个完整且唯一的特性标识，例如 CSS :has() 或 FormData.has()。"
        feature = next(iter(matches), None)
        if feature is None:
            # Inherit a feature only on a short, recognisable follow-up; never attach a new free-form topic.
            if (residue.strip() or browsers) and not FOLLOW_WORDS.sub("", residue):
                feature = previous.feature
            if feature is None:
                return State(
                    browser=browser, version=version
                ), "无法确定所问特性，请提供完整名称。"
        if browser is None:
            return State(
                feature=feature, version=version
            ), "请指定桌面 Chrome、Firefox 或 Safari。"
        if version is None and not re.search("最低|最早", text):
            same_subject = previous.feature in (None, feature) and previous.browser in (
                None,
                browser,
            )
            filling_slot = previous.feature is None or previous.browser is None
            refers_to_version = re.search(r"(?:这个|该|同一|刚才的|上次的)版本", text)
            if same_subject and (filling_slot or refers_to_version):
                version = previous.version
            if refers_to_version and version is None:
                return State(feature, browser), "请给出要核对的桌面版本号。"
        return State(feature, browser, version), None


def clean_note(value):
    return unescape(re.sub(r"<[^>]+>", "", str(value)))


def condition_summary(stmt):
    if not isinstance(stmt, dict):
        return "记录缺少可核实的起始版本"
    fields = []
    for key, desc in (
        ("version_added", "起始"),
        ("version_removed", "移除"),
        ("prefix", "前缀"),
        ("alternative_name", "替代名"),
    ):
        if key in stmt:
            fields.append(f"{desc} {stmt[key]}")
    if stmt.get("partial_implementation"):
        fields.append("部分实现")
    if stmt.get("flags"):
        fields.append("需要开关 " + "、".join(f["name"] for f in stmt["flags"]))
    notes = stmt.get("notes", [])
    fields.extend(
        clean_note(n) for n in (notes if isinstance(notes, list) else [notes])
    )
    return "；".join(fields)


def verified(card, state):
    browser = state.browser
    exact = card["support"].get(browser)
    record = exact or card["qualified"].get(browser)
    label = f"桌面 {BROWSERS[browser]} 的 {card['title']}"
    if record is None:
        return abstain(f"{label} 缺少可核实的浏览器记录。")
    ref = {"zh": card["source"], "bcd": record["source"], "pointer": record["pointer"]}
    status, minimum = "unknown", None
    if exact:
        minimum = record["version"]
        ref["version"] = minimum
        status = "supported"
        answer = f"{label} 从 {minimum} 开始支持。"
        if state.version:
            ok = version_key(state.version) >= version_key(minimum)
            status = "supported" if ok else "unsupported"
            answer = f"{label} 在 {state.version} {'可以直接使用' if ok else '不支持'}，最低支持版本为 {minimum}。"
    else:
        stmt = record["statement"]
        kind = classify(stmt)
        if kind == "unsupported":
            status, answer = "unsupported", f"BCD 将{label}记为不支持。"
        elif kind == "upper_bound":
            bound = stmt["version_added"][1:]
            if state.version and version_key(state.version) >= version_key(bound):
                status = "supported"
            answer = f"{label} 的起始版本只给出了上界 {stmt['version_added']}，确切最低版本未知。"
            if state.version:
                answer += f"对 {state.version}，" + (
                    "可确认支持。" if status == "supported" else "证据不足。"
                )
        elif kind == "supported_start_unknown":
            answer = f"{label} 已有支持记录，确切起始版本未知。"
        elif isinstance(stmt, dict) and stmt.get("version_added") == "preview":
            answer = f"{label} 只有预览版记录，无法确定稳定版的最低版本。"
        else:
            items = stmt if isinstance(stmt, list) else [stmt]
            details = " / ".join(condition_summary(s) for s in items)
            answer = f"{label} 无法据此给出单一的无条件最低版本。BCD 记录：{details}。"
    return {
        "answer": answer,
        "status": status,
        "version_added": minimum,
        "reference": ref,
        "citations": [ref["zh"], ref["bcd"] + "#" + ref["pointer"]],
    }


def abstain(message):
    return {
        "answer": message,
        "status": "unknown",
        "version_added": None,
        "reference": {},
        "citations": [],
    }


class Dialogue:
    def __init__(self, engine, inputs=Path("inputs")):
        self.engine = engine
        self.catalog = Catalog(engine.search.docs, load_bcd(inputs))

    def batch(self, turns):
        """Each (question, State) is from a separate session or a completed prior turn."""
        results = [None] * len(turns)
        pending = []
        for i, (q, prior) in enumerate(turns):
            state, reason = self.catalog.resolve(q, prior)
            if reason:
                results[i] = dict(
                    **abstain(reason),
                    state=asdict(state),
                    route="clarify",
                    retrieved=[],
                    draft=None,
                )
                continue
            card = self.catalog.cards[state.feature]
            prompt = self.catalog.retrieval_question(state)
            pending.append((i, state, prompt, card))
        if pending:
            questions = [item[2] for item in pending]
            groups = [
                self.catalog.ranked(state, hits)
                for (_, state, _, _), hits in zip(
                    pending, self.engine.search.batch(questions, K), strict=True
                )
            ]
            drafts = self.engine.answer_batch(questions, groups)
            for (i, state, _, card), docs, draft in zip(
                pending, groups, drafts, strict=True
            ):
                result = verified(card, state)
                agrees = all(
                    draft[k] == result[k]
                    for k in ("status", "version_added", "citations")
                )
                results[i] = dict(
                    **result,
                    state=asdict(state),
                    route="verified" if agrees else "corrected",
                    draft=draft,
                    retrieved=[d["title"] for d in docs],
                )
        return results
