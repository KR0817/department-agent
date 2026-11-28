"""Return an attributable local answer without running a language model."""
import hashlib
import re
from functools import partial
from itertools import chain

from department_knowledge import KnowledgeError, _formula_sources
from sjd_lookup import sjd_answer


# Answers require the requested relationship in the source sentence. Lexical
# retrieval supplies candidate ordering, never proof that a sentence answers.
RELATIONS = (
    (r"(.+?)\u662f(?:\u4e2a)?(?:\u5565|\u4ec0\u4e48)(?:\u75c5|\u75be\u75c5)",
     r"(?:\u662f(?:\u4e00\u79cd|\u4e00\u7c7b)?[^\u3002\uff1b;]{0,32}(?:\u75be\u75c5|\u6027\u75c5\u53d8)(?=[\u3002\uff1b\uff0c;,.]|$)| is (?:an? |the )"
     r"(?=(?:[\w-]+ ){0,7}(?:disease|disorder|syndrome|arthritis)(?:[.,;]| (?:of|in|that|with)\b|$)))"),
    (r"(?:(.+?)(?:\u6709\u54ea\u4e9b|\u6709\u4ec0\u4e48)(?:\u4e34\u5e8a\u8868\u73b0|\u75c7\u72b6)|(.+?)\u7684(?:\u4e34\u5e8a\u8868\u73b0|\u75c7\u72b6)(?:\u6709\u54ea\u4e9b|\u662f\u4ec0\u4e48)|"
     r"what are the (?:clinical manifestations|symptoms) of (.+))",
     r"(?:\u7684?(?:\u4e34\u5e8a\u8868\u73b0|\u75c7\u72b6)(?:\u4e3b\u8981)?(?:\u5305\u62ec|\u6709|\u4e3a)|(?:\u5178\u578b)?\u8868\u73b0\u4e3a|"
     r" (?:typically |commonly )?(?:presents? with|manifests? as)|"
     r" symptoms (?:include|are)| is clinically characteri[sz]ed by)"),
    (r"(?:(.+?)\u7684(?:\u75c5\u56e0|\u4e3b\u8981\u75c5\u56e0)(?:\u6709\u54ea\u4e9b|\u662f\u4ec0\u4e48)|"
     r"what (?:causes|are the causes of) (.+))",
     r"(?:\u7684?(?:\u4e3b\u8981)?\u75c5\u56e0(?:\u5305\u62ec|\u4e3a|\u662f)| is caused by)"),
    (r"(?:(.+?)\u7684\u5371\u9669\u56e0\u7d20(?:\u6709\u54ea\u4e9b|\u662f\u4ec0\u4e48)|what are the risk factors for (.+))",
     r"(?:\u7684?\u5371\u9669\u56e0\u7d20(?:\u5305\u62ec|\u4e3a|\u662f)| risk factors include)"),
    (r"(?:\u4ec0\u4e48\u662f(.+)|\u4f55\u8c13(.+)|(.+?)(?:\u7684\u5b9a\u4e49\u662f\u4ec0\u4e48|\u662f\u4ec0\u4e48)|what (?:is|are) (.+))",
     r"(?:\u662f(?:\u4e00\u79cd|\u4e00\u7c7b|\u6307)|\u6307\u7684\u662f| is (?:an? |the )(?=(?:[\w-]+ ){0,7}(?:disease|disorder|syndrome|"
     r"arthritis|drug|medication|inhibitor|antibody|marker|test|measure|procedure|method|class)\b)|"
     r" are (?:a group of |a class of ))"),
)

ALIASES = {
    "\u7c7b\u98ce\u6e7f\u5173\u8282\u708e": ("rheumatoid arthritis",),
    "\u5e72\u71e5\u7efc\u5408\u5f81": ("sjogren's syndrome", "sj\u00f6gren's syndrome", "sj\u00f6gren\u2019s syndrome", "sj\u00f6gren disease"),
    "\u75db\u98ce": ("gout",),
    "\u7f9f\u6c2f\u55b9": ("hydroxychloroquine",),
    "\u7532\u6c28\u8776\u5464": ("methotrexate",),
}


def _question_text(question):
    """Discard conversational framing for local retrieval, retaining all clinical qualifiers."""
    text = question.strip().rstrip("?\uff1f\u3002\uff01!").strip()
    text = re.sub(r"^(?:(?:\u533b\u751f|\u8001\u5e08)?\u60a8\u597d[\uff0c, ]*|(?:\u8bf7\u95ee|\u8bf7\u6559|\u8bf7\u4ecb\u7ecd\u4e00\u4e0b|(?:\u6211)?\u60f3(?:\u8bf7\u6559|\u4e86\u89e3|\u77e5\u9053|\u95ee\u95ee?))"
                  r"(?:\u4e00\u4e0b)?[\uff0c,\uff1a: ]*)+", "", text)
    return re.sub(r"[\u5440\u554a\u5462\u561b\u54c8]+$", "", text).strip()


def _relation(text):
    for query, predicate in RELATIONS:
        match = re.fullmatch(query, text, re.I)
        if match:
            topic = next(value.strip() for value in match.groups() if value)
            if not 2 <= len(topic) <= 80 or re.search(r"[\u3002\uff01\uff1f\uff0c\uff1b?;\n]", topic):
                break
            aliases = (topic, *ALIASES.get(topic, ()))
            subject = "(?:" + "|".join(re.escape(alias) for alias in aliases) + ")"
            return re.compile(r"^" + subject + r"(?:\s*[(\uff08][\w-]{1,12}[)\uff09])?" + predicate, re.I)
    return None


def _row(source, chunk, quote):
    route = "section" if chunk.get("evidence_kind") in ("xml_section", "html_section") else "page"
    return {"title": source.get("title_zh") or source["title"], "quote": quote,
            "reader_url": "/api/department/knowledge/" + route + "/" + chunk["id"]}


def _guideline_passage(index, sources, doi, quote):
    """Link a curated citation only when the identified full text contains its excerpt."""
    from app.extractive import check_context

    ids = {key for key, source in sources.items() if (source.get("doi") or "").casefold() == doi.casefold()}
    if not ids:
        return None
    for chunk in index["chunks"]:
        if chunk["source_id"] not in ids or chunk.get("retrieval_eligible") is not True:
            continue
        if quote in " ".join(chunk["text"].split()):
            check_context([chunk], sources)
            return _row(sources[chunk["source_id"]], chunk, quote)
    return None


def _study_question(question, sources):
    """An endpoint or design belongs to one identified study, not to its disease."""
    match = re.fullmatch(r"\s*(.{4,300}?)(?:\u8fd9\u7bc7|\u8fd9\u9879|\u7684)?(?:\u6587\u732e|\u8bba\u6587|\u7814\u7a76|\u8bd5\u9a8c)?\u7684?"
                         r"(\u4e3b\u8981(?:\u7ec8\u70b9|\u7ed3\u5c40)|\u7814\u7a76\u8bbe\u8ba1)(?:\u662f\u4ec0\u4e48|\u662f\u4ec0\u4e48\u6837\u7684|\u5982\u4f55|\u662f\u600e\u6837\u7684)[\uff1f?\u3002]?\s*", question)
    if not match:
        return None
    subject = match.group(1).strip(" \u300a\u300b").casefold()
    subject = re.sub(r"^(?:pmid|doi|pmcid)\s*[:\uff1a]?\s*|^https?://doi\.org/", "", subject)
    matches = [source["id"] for source in sources.values()
               if any(str(source.get(key) or "").strip().casefold() == subject
                      for key in ("title", "title_zh", "doi", "pmid", "pmcid"))]
    if len(matches) != 1:
        return None
    pattern = (r"^(?:(?:the|our) (?:primary (?:study )?(?:outcome|end\s?point)|primary efficacy end\s?point)"
               r" (?:was|were|is|consisted of)\b|(?:\u672c(?:\u7814\u7a76|\u8bd5\u9a8c)\u7684?)?\u4e3b\u8981(?:\u7ed3\u5c40|\u7ec8\u70b9)(?:\u662f|\u4e3a|\u5305\u62ec))"
               if match.group(2).startswith("\u4e3b\u8981") else
               r"^(?:(?:this (?:study|trial) (?:was|is)|this was) (?:an? )?"
               r"(?:[\w-]+[, -]+){0,8}(?:trial|study)\b|\u672c(?:\u7814\u7a76|\u8bd5\u9a8c)(?:\u662f|\u4e3a|\u91c7\u7528)(?:\u4e00\u9879)?(?:\u968f\u673a|\u524d\u77bb|\u56de\u987e|\u6a2a\u65ad|\u53cc\u76f2|\u5f00\u653e))")
    return matches[0], re.compile(pattern, re.I)


def _formula_ingredients(question):
    """Keep separate editions and their recorded qualifications together."""
    query = re.fullmatch(r"(?:\u8bf7\u95ee)?(.+?)(?:\u7531\u54ea\u4e9b(?:\u836f\u5473|\u4e2d\u836f|\u836f\u7269)\u7ec4\u6210|\u7684\u7ec4\u6210(?:\u662f\u4ec0\u4e48|\u6709\u54ea\u4e9b)|"
                         r"(?:\u7684)?\u7ec4\u6210\u836f\u5473\u6709\u54ea\u4e9b|(?:\u5305\u62ec|\u5305\u542b|\u6709)\u54ea\u4e9b(?:\u836f\u5473|\u4e2d\u836f|\u836f\u7269))[\uff1f?\u3002]?", question)
    if not query:
        return None
    subject = query.group(1).strip().casefold()
    for formula in _formula_sources()["formulas"]:
        if subject not in {v.casefold() for v in [formula["name"], *formula["aliases"]]}:
            continue
        answers, sources = [], []
        for edition in formula["editions"]:
            ingredients = "\u3001".join(edition["ingredients"])
            answers.append(f"\u300a{edition['work']}\u300b\uff08{edition['publisher']}\uff09\uff1a{ingredients}\u3002"
                           + edition.get("note", ""))
            sources.append({"title": edition["publisher"] + " \u00b7 " + edition["locator"], "quote": ingredients,
                            "reader_url": None, "source_url": edition["url"]})
        return {"answer": "\n\n".join(answers), "sources": sources}
    return None


def _standard(index, question, sources):
    from app.answerability import criteria_candidates
    from app.criteria_chinese import translate_criteria_extracts
    from app.extractive import check_context

    # Other clinical questions may *mention* the criteria without asking for
    # the table, for example whether they work in pregnancy or predict response.
    remaining = re.sub(
        r"\u539f\u53d1\u6027|\u5e72\u71e5\u7efc\u5408\u5f81|\u5206\u7c7b\u6807\u51c6|\u6761\u76ee|\u9879\u76ee|\u8bc4\u5206|\u603b\u5206|\u79ef\u5206|\u6743\u91cd|\u7eb3\u5165|\u6392\u9664|\u6761\u4ef6|"
        r"\u9002\u7528|\u4eba\u7fa4|\u9608\u503c|\u5e74|\u5206\u914d|\u6709\u54ea\u4e9b|\u662f\u4ec0\u4e48|\u5982\u4f55|\u591a\u5c11|\u600e\u6837|\u8981\u6c42|\u8bf7\u95ee|\u4f9d\u636e|\u5185\u5bb9|\u54ea\u4e9b|\u7684|\u4e2d|\u548c|\u4e0e|\u4e3a|\u5206\u503c|\u5206\u6570|\u5206|\u5305\u62ec|"
        r"\b(?:ACR|EULAR|SjD|primary|classification|criteria|sj[o\u00f6]gren.?s?|syndrome|disease|"
        r"how|what|are|the|is|of|for|in|score|scoring|weights?|eligibility|exclusions?|items?|threshold)\b|"
        r"\d{4}|[\s/.,;\uff0c\u3002\uff1b\uff1a:?\uff1f()\uff08\uff09-]", "", question, flags=re.I)
    if remaining:
        return None
    chunks = criteria_candidates(index, question, "all", "all", 3)
    if not chunks:
        return None
    check_context(chunks, sources)
    excerpts = [{"source_id": c["source_id"], "chunk_id": c["id"], "quote": c["text"],
                 "quote_sha256": hashlib.sha256(c["text"].encode()).hexdigest()} for c in chunks]
    if chunks[0]["source_id"] == "pmc-sjd-criteria-2016":
        excerpts = translate_criteria_extracts(excerpts)["extracts"]
    return {"answer": "\n\n".join(e.get("answer_zh") or e["quote"] for e in excerpts),
            "sources": [_row(sources[c["source_id"]], c, c["text"]) for c in chunks]}


def _fulltext(index, question, catalog):
    from app.answerability import question_intent, requested_disease
    from app.core import search
    from app.extractive import check_context, selection_units
    from app.fulltext import retrieve

    sources = {s["id"]: s for s in index["sources"]}
    text = _question_text(question)
    local_passage = partial(_guideline_passage, index, sources)
    if question_intent(text) == "classification_criteria":
        return _standard(index, text, sources) or sjd_answer(text, local_passage)
    curated = sjd_answer(text, local_passage)
    if curated is not None:
        return curated
    study = _study_question(text, sources)
    scope, predicate = study or ("all", _relation(text))
    if predicate and not study:
        disease = requested_disease(question) or "all"
        if disease == "multiple":
            return None
        reviewed = search(catalog, {"question": question, "disease": disease, "mode": "answer"})
        allowed = {claim["id"] for claim in reviewed["claims"]}
        for hit in reviewed["references"]:
            answer = hit["claim"]["text"]
            if hit["claim"]["id"] in allowed and predicate.match(answer):
                return {"answer": answer, "sources": [{"title": hit["source"]["title"], "quote": hit["passage"]["text"],
                                                       "reader_url": None}]}
    # An explicitly paired FAQ can answer a free-form question without a
    # generative step. A heading or keyword hit alone does not count.
    prompt = re.escape(question.strip().rstrip("?\uff1f\u3002").strip())
    faq = re.compile(r"(?:^|\n)\s*(?:\u95ee|Q(?:uestion)?)\s*[:\uff1a]\s*" + prompt
                     + r"[?\uff1f\u3002]?\s*(?:\u7b54|A(?:nswer)?)\s*[:\uff1a]\s*([^\n]{4,1200})(?=\n|$)", re.I)
    ranked = retrieve(index, question, source_id=scope, limit=8)
    seen = {c["id"] for c in ranked}
    eligible = (c for c in index["chunks"] if c.get("retrieval_eligible") is True and c["id"] not in seen
                and (scope == "all" or c["source_id"] == scope))
    for chunk in chain(ranked, eligible):
        text = chunk["text"]
        match = faq.search(text)
        answer = match.group(1).strip() if match else None
        if not answer and predicate:
            for unit in selection_units([chunk]):
                sentence = unit["text"]
                if (12 <= len(sentence) <= 1200 and sentence.endswith(("\u3002", ".", "\uff01", "!"))
                        and predicate.match(sentence)):
                    answer = sentence
                    break
        if answer:
            check_context([chunk], sources)
            return {"answer": answer, "sources": [_row(sources[chunk["source_id"]], chunk, answer)]}
    return None


def lookup(knowledge, question):
    """None denotes a completed lookup with no directly supported answer."""
    extractor = knowledge._ready()
    try:
        if knowledge._mode == "synthetic-demo":
            catalog = extractor["catalog"]()
            result = knowledge.extract({"question": question, "disease": "all", "source_id": "all",
                                        "index_sha256": catalog["index_sha256"]})
            if result["status"] == "insufficient":
                return None
            if result["status"] != "extracts" or not result["extracts"]:
                raise KnowledgeError(503, "fulltext_unavailable")
            item = result["extracts"][0]
            return {"answer": item["answer_zh"], "sources": [{"title": item["title_zh"], "quote": item["quote"],
                                                              "reader_url": item["page_url"]}]}
        from app.core import load_catalog
        from app.fulltext import load_combined_index
        index = extractor.get("index")
        if index is None:  # Separately installed engines may predate the in-process index accessor.
            index = load_combined_index()
            if index["sha256"] != extractor["catalog"]()["index_sha256"]:
                raise KnowledgeError(409, "stale_fulltext_index")
        formula = _formula_ingredients(_question_text(question))
        return formula if formula is not None else _fulltext(index, question, load_catalog())
    except (KeyError, OSError, ValueError, TypeError) as exc:
        raise KnowledgeError(503, "fulltext_unavailable") from exc
