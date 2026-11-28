"""Match whole clinical questions to the department's source-backed SjD summaries."""
import json
import re
from functools import lru_cache
from pathlib import Path


# English boundaries exclude letters and digits but allow adjacent Chinese text.
DISEASE = re.compile(
    r"(?:(?:\u539f\u53d1\u6027)?(?:\u5e72\u71e5\u7efc\u5408[\u5f81\u75c7]|\u5e72\u71e5\u75c5|"
    r"\u820d\u683c\u4f26(?:\u6c0f?\u7efc\u5408\u5f81|\u75c5))|"
    r"(?<![a-z0-9])(?:primary\s+)?(?:sjogren(?:['\u2019]?s)?(?:\s+(?:syndrome|disease))?|pss|sjd)(?![a-z0-9]))"
    r"(?:\s*\u7684)?"
)
CRITERIA_EDITION = re.compile(r"(?<![0-9])2016(?![0-9])(?:\s*\u5e74)?|(?<![a-z])acr\s*/\s*eular(?![a-z])")
CRITERIA_TOPICS = {"diagnosis", "eligibility", "antibodies", "biopsy", "ocular_tests", "salivary_flow"}
TOPICS_PATH = Path(__file__).with_name("sjd_topics.json")


def _key(text):
    text = text.strip(" \t\n,:\uff0c\uff1a?\uff1f.\u3002")
    text = re.sub(r"^(?:\u8bf7\u95ee|\u8bf7\u4ecb\u7ecd\u4e00\u4e0b|what (?:are|is) (?:the )?)\s*", "", text)
    text = re.sub(r"\s+(?:for|of|in)$", "", text)
    text = re.sub(r"\s+", "", text).strip(",:\uff0c\uff1a")
    # Canonicalize interrogatives and grammatical particles on both the
    # registered questions and the input. Keep negation, numbers, clinical
    # qualifiers and unrecognized words so another question cannot collide.
    text = re.sub(r"(?:\u600e\u4e48|\u600e\u6837|\u548b\u6837?|\u5982\u4f55)", "\u5982\u4f55", text)
    text = re.sub(r"(?:\u4e00\u822c(?:\u6765\u8bf4)?|\u901a\u5e38|\u5230\u5e95|\u5e73\u65f6|\u5e94\u8be5|\u662f|\u8981)+(?=\u5982\u4f55)", "", text)
    text = text.replace("\u80fd\u4e0d\u80fd", "\u80fd").replace("\u786e\u8bca", "\u8bca\u65ad")
    text = re.sub(r"(?:\u662f)?(?:\u9760|\u6839\u636e|\u9700\u8981\u505a?)(?:\u4ec0\u4e48|\u5565|\u54ea\u4e9b)(?:\u68c0\u67e5|\u6307\u6807)?(?:\u6765|\u624d\u80fd|\u53ef\u4ee5)?(?=\u8bca\u65ad)", "\u5982\u4f55", text)
    text = re.sub(r"\u662f(?=[\u9634\u9633]\u6027)|(?<=[\u9634\u9633]\u6027)(?:(?:\u7684\u8bdd|\u7684)?[,\uff0c]|(?:\u7684\u8bdd|\u7684)(?=\u8fd8\u80fd))", "", text)
    text = re.sub(r"(?:\u662f\u4ec0\u4e48|\u90fd?\u6709\u54ea\u4e9b|[\u5417\u5462\u5440\u554a])+$", "", text)
    text = re.sub(r"(?<=[\u65ad\u7406\u67e5\u7597\u8bbf])\u7684$", "", text)
    return re.sub(r"(?<=\u6807\u51c6)(?:\u90fd|\u4e3b\u8981|\u5177\u4f53)?(?:\u8981\u770b|\u770b|\u5305\u542b|\u5305\u62ec)?\u54ea(?:\u51e0|\u4e9b)(?:\u9879|\u6761|\u4e2a)(?:\u76ee|\u6307\u6807|\u6761\u4ef6)?$", "", text)


@lru_cache(maxsize=1)
def _questions(content):
    from app.answerability import normalized_text

    data = json.loads(content)
    if not isinstance(data, dict) or not isinstance(data["topics"], dict) or not isinstance(data["sources"], dict):
        raise ValueError("invalid_sjd_question_index")
    aliases = {}
    for topic_id, topic in data["topics"].items():
        if not isinstance(topic["questions"], list) or not topic["questions"]:
            raise ValueError("invalid_sjd_question_alias")
        for question in topic["questions"]:
            key = _key(normalized_text(question))
            if not key or aliases.setdefault(key, topic_id) != topic_id:
                raise ValueError("invalid_sjd_question_alias")
    if not aliases:
        raise ValueError("empty_sjd_question_index")
    return data, aliases


def sjd_answer(question, local_passage=None):
    from app.answerability import normalized_text

    text, found = DISEASE.subn(" ", normalized_text(question))
    if not found:
        return None
    # Keep all remaining clinical qualifiers. A familiar disease name or a
    # criteria mention in an unrelated study question cannot establish an answer.
    text = re.sub(r"\(\s*\)", " ", text)
    text, edition = CRITERIA_EDITION.subn(" ", text)
    # A content-keyed cache also detects same-size replacements between requests.
    data, aliases = _questions(TOPICS_PATH.read_bytes())
    topic_id = aliases.get(_key(text))
    if topic_id is None or (edition and topic_id not in CRITERIA_TOPICS):
        return None
    topic = data["topics"][topic_id]
    citations = []
    for reference in topic["sources"]:
        source = data["sources"][reference["id"]]
        citation = {"title": source["title"], "section": reference["section"], "quote": "",
                    "source_url": source["url"], "reader_url": None}
        if local_passage and reference.get("local_quote"):
            passage = local_passage(source["doi"], reference["local_quote"])
            if passage:
                citation.update(quote=passage["quote"], reader_url=passage["reader_url"])
        citations.append(citation)
    return {"answer": topic["answer"], "sources": citations}
