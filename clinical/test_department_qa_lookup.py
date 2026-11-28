"""A local answer must survive a question change, source check and scope check."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from department_knowledge import Knowledge, KnowledgeError
from department_qa_lookup import lookup


class LookupTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1] / "knowledge"
        Knowledge(root, mode="synthetic-demo")._ready()
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.carrier = Path(tmp) / "public.xml"
        self.carrier.write_bytes(b"Invented test carrier.")
        digest = hashlib.sha256(self.carrier.read_bytes()).hexdigest()
        self.source = {"id": "test-source", "title": "Invented study results", "disease": "ra", "pmid": "12345",
                       "evidence_kind": "xml_section", "xml_path": "test/public.xml", "xml_sha256": digest}
        self.chunk = {"id": "ft_" + "a"*24, "source_id": self.source["id"], "retrieval_eligible": True,
                      "evidence_kind": "xml_section", "text": "Rheumatoid arthritis (RA) is a synthetic disease in this test."}
        self.index = {"sources": [self.source], "chunks": [self.chunk]}
        self.service = Knowledge(root, mode="fulltext")
        self.enterContext(patch.object(self.service, "_ready", return_value={"index": self.index}))
        self.enterContext(patch("app.core.load_catalog", return_value={"sources": [], "claims": []}))
        self.enterContext(patch("app.fulltext.local_path", return_value=self.carrier))

    def test_answer_uses_direct_statement_and_eligible_carrier(self):
        result = lookup(self.service, "\u4ec0\u4e48\u662f\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\uff1f")
        self.assertEqual(result["answer"], self.chunk["text"])
        self.assertEqual(result["sources"][0]["quote"], result["answer"])
        self.assertTrue(result["sources"][0]["reader_url"].endswith(self.chunk["id"]))
        self.assertIsNone(lookup(self.service, "\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\u7684\u5371\u9669\u56e0\u7d20\u6709\u54ea\u4e9b\uff1f"))
        self.chunk["retrieval_eligible"] = False
        self.assertIsNone(lookup(self.service, "\u4ec0\u4e48\u662f\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\uff1f"))

    def test_associated_condition_and_criteria_mention_are_not_answers(self):
        self.chunk["text"] = "Rheumatoid arthritis is a risk factor for an unrelated outcome."
        self.assertIsNone(lookup(self.service, "\u4ec0\u4e48\u662f\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\uff1f"))
        self.assertIsNone(lookup(self.service, "2016 \u5e74\u5e72\u71e5\u7efc\u5408\u5f81\u5206\u7c7b\u6807\u51c6\u80fd\u5426\u9884\u6d4b\u598a\u5a20\u7ed3\u5c40\uff1f"))
        self.chunk["text"] = "\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\u7684\u5371\u9669\u56e0\u7d20\u5305\u62ec\u8fd9\u4efd\u865a\u6784\u8d44\u6599\u4e2d\u6240\u8ff0\u7684\u56e0\u7d20\u3002"
        self.assertIsNone(lookup(self.service, "\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\u7684\u75c5\u56e0\u662f\u4ec0\u4e48\uff1f"))

    def test_primary_endpoint_requires_named_publication(self):
        self.chunk["text"] = "The primary endpoint was a fictional outcome measured in weeks."
        self.assertEqual(lookup(self.service, "PMID 12345 \u7684\u4e3b\u8981\u7ec8\u70b9\u662f\u4ec0\u4e48\uff1f")["answer"], self.chunk["text"])
        self.assertIsNone(lookup(self.service, "PMID 54321 \u7684\u4e3b\u8981\u7ec8\u70b9\u662f\u4ec0\u4e48\uff1f"))

    def test_formula_ingredients_keep_each_registered_edition(self):
        result = lookup(self.service, "\u56db\u541b\u5b50\u6c64\u7531\u54ea\u4e9b\u4e2d\u836f\u7ec4\u6210\uff1f")
        self.assertEqual(len(result["sources"]), 2)
        self.assertIn("\u592a\u5e73\u60e0\u6c11\u548c\u5242\u5c40\u65b9", result["answer"])
        self.assertIn("\u533b\u65b9\u96c6\u89e3", result["answer"])
        self.assertNotEqual(result["sources"][0]["quote"], result["sources"][1]["quote"])
        self.assertIsNone(lookup(self.service, "\u56db\u541b\u5b50\u6c64\u52a0\u51cf\u540e\u80fd\u6cbb\u7597\u54ea\u4e9b\u75be\u75c5\uff1f"))

    def test_changed_source_is_service_error_and_not_a_miss(self):
        self.carrier.write_bytes(b"Changed.")
        with self.assertRaises(KnowledgeError) as ctx:
            lookup(self.service, "\u4ec0\u4e48\u662f\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\uff1f")
        self.assertEqual(ctx.exception.status, 503)

    def test_reported_diagnosis_wording_answers_locally_with_primary_sources(self):
        questions = (
            "\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6",
            "\u8bf7\u95ee\u539f\u53d1\u6027\u5e72\u71e5\u7efc\u5408\u5f81\u7684\u8bca\u65ad\u6807\u51c6\u662f\u4ec0\u4e48\uff1f",
            "\u5982\u4f55\u8bca\u65ad\u820d\u683c\u4f26\u7efc\u5408\u5f81\uff1f",
            "What are the diagnostic criteria for primary Sj\u00f6gren\u2019s syndrome?",
        )
        with patch("department_qa_kimi.answer_public_question") as remote:
            for question in questions:
                with self.subTest(question=question):
                    result = self.service.ask({"question": question, "public_question": True})
                    self.assertEqual(result["origin"], "knowledge_base")
                    self.assertIn("2016", result["answer"])
                    self.assertIn("0.1", result["answer"])
                    self.assertTrue(all(s["source_url"].startswith("https://") and s["section"]
                                        and not s["quote"] for s in result["sources"]))
            remote.assert_not_called()

    def test_conversational_grammar_preserves_the_supported_clinical_question(self):
        paraphrases = (
            ("\u60f3\u95ee\u4e00\u4e0b\uff0c\u5e72\u71e5\u7efc\u5408\u5f81\u4e00\u822c\u662f\u600e\u4e48\u786e\u8bca\u7684\u5440", "\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6"),
            ("\u5e72\u71e5\u7efc\u5408\u5f81\u7684\u8bca\u65ad\u6807\u51c6\u90fd\u770b\u54ea\u51e0\u9879", "\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6"),
            ("\u533b\u751f\u60a8\u597d\uff0c\u5e72\u71e5\u7efc\u5408\u5f81\u662f\u9760\u54ea\u4e9b\u68c0\u67e5\u6765\u786e\u8bca\u7684\uff1f", "\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6"),
            ("\u6297SSA\u662f\u9634\u6027\u7684\uff0c\u8fd8\u80fd\u8bca\u65ad\u5e72\u71e5\u7efc\u5408\u5f81\u5417", "\u5e72\u71e5\u7efc\u5408\u5f81\u6297SSA\u9634\u6027\u8fd8\u80fd\u8bca\u65ad\u5417"),
            ("\u5e72\u71e5\u7efc\u5408\u5f81\uff0c\u553e\u6db2\u817a\u8d85\u58f0\u80fd\u4e0d\u80fd\u4ee3\u66ff\u6d3b\u68c0\u5440\uff1f", "\u5e72\u71e5\u7efc\u5408\u5f81\u553e\u6db2\u817a\u8d85\u58f0\u80fd\u4ee3\u66ff\u6d3b\u68c0\u5417"),
            ("\u60f3\u4e86\u89e3\u4e00\u4e0b\uff0c\u5e72\u71e5\u7efc\u5408\u5f81\u7684\u53e3\u5e72\u548b\u62a4\u7406\u554a", "\u5e72\u71e5\u7efc\u5408\u5f81\u53e3\u5e72\u5982\u4f55\u62a4\u7406"),
            ("\u6211\u60f3\u95ee\u95ee\uff0c\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\u662f\u4e2a\u5565\u75c5\u5440", "\u4ec0\u4e48\u662f\u7c7b\u98ce\u6e7f\u5173\u8282\u708e"),
        )
        with patch("department_qa_kimi.answer_public_question") as remote:
            for spoken, plain in paraphrases:
                with self.subTest(spoken=spoken):
                    expected = lookup(self.service, plain)
                    self.assertIsNotNone(expected)
                    result = self.service.ask({"question": spoken, "public_question": True})
                    self.assertEqual((result["answer"], result["sources"]), (expected["answer"], expected["sources"]))
            remote.assert_not_called()

    def test_clinical_qualifiers_and_comparisons_reach_fallback_verbatim(self):
        for question in (
            "\u60f3\u95ee\u4e00\u4e0b\uff0c\u5e72\u71e5\u7efc\u5408\u5f81\u548c\u7c7b\u98ce\u6e7f\u7684\u8bca\u65ad\u6807\u51c6\u4e00\u6837\u5417",
            "\u513f\u7ae5\u5e72\u71e5\u7efc\u5408\u5f81\u4e00\u822c\u662f\u600e\u4e48\u786e\u8bca\u7684\u5440\uff1f",
            "\u5e72\u71e5\u7efc\u5408\u5f81\u7684\u8bca\u65ad\u6807\u51c6\u662f\u9760\u54ea\u4e9b\u68c0\u67e5\u6765\u9884\u6d4b\u7528\u836f\u7597\u6548\u7684\uff1f",
            "\u6297SSA\u662f\u9634\u6027\u7684\uff0c\u8fd8\u80fd\u8bca\u65ad\u5e72\u71e5\u7efc\u5408\u5f81\u5408\u5e76\u95f4\u8d28\u6027\u80ba\u708e\u5417\uff1f",
            "\u60f3\u95ee\u4e00\u4e0b\uff0c\u5e72\u71e5\u7efc\u5408\u5f81\u7684\u53e3\u5e72\u548b\u62a4\u7406\uff0c\u5b55\u671f\u80fd\u7528\u4ec0\u4e48\u836f\u5440",
        ):
            with self.subTest(question=question), patch("department_qa_kimi.answer_public_question") as remote:
                self.service.ask({"question": question, "public_question": True})
                remote.assert_called_once_with(question, True)

    def test_disease_name_requires_a_supported_unqualified_question(self):
        for question in (
            "What are the diagnostic criteria for rheumatoid arthritis and Sjogren disease?",
            "What are the 2002 diagnostic criteria for Sjogren syndrome?",
            "\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6\u80fd\u9884\u6d4b\u836f\u7269\u7597\u6548\u5417",
            "\u6211\u7684\u68c0\u67e5\u7ed3\u679c\u7b26\u5408\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6\u5417",
            "\u5e72\u71e5\u7efc\u5408\u5f81\u4e2d\u533b\u8bca\u65ad\u6807\u51c6",
            "\u5e72\u71e5\u7efc\u5408\u5f81",
        ):
            with self.subTest(question=question):
                self.assertIsNone(lookup(self.service, question))

    def test_sicca_symptom_care_is_distinct_from_an_objective_test(self):
        for symptom, test_fact, care_fact in (
            ("\u773c\u5e72", "Schirmer", "\u4eba\u5de5\u6cea\u6db2"),
            ("\u53e3\u5e72", "0.1", "\u542b\u6c1f\u7259\u818f"),
        ):
            with self.subTest(symptom=symptom):
                subject = "\u5e72\u71e5\u7efc\u5408\u5f81" + symptom
                test = lookup(self.service, subject + "\u600e\u4e48\u68c0\u67e5")
                care = lookup(self.service, subject + "\u600e\u4e48\u529e")
                self.assertIn(test_fact, test["answer"])
                self.assertIn(care_fact, care["answer"])
                self.assertNotEqual(test["answer"], care["answer"])

    def test_explicit_faq_supports_questions_outside_definition_templates(self):
        self.chunk["text"] = "Q: How long did the invented assay take?\nA: It took eleven minutes."
        result = lookup(self.service, "How long did the invented assay take?")
        self.assertEqual(result["answer"], "It took eleven minutes.")
        self.assertIsNone(lookup(self.service, "How long did a different assay take?"))

    def test_eye_comparison_links_the_method_only_when_the_local_paper_matches(self):
        question = "\u5e72\u71e5\u7efc\u5408\u5f81\u505a Schirmer \u8bd5\u9a8c\u548c\u773c\u8868\u67d3\u8272\u6709\u4ec0\u4e48\u533a\u522b\uff1f"
        quote = "wetting of the strips is measured using the millimeter scale on each strip"
        self.chunk["text"] = quote
        with patch("department_qa_kimi.answer_public_question") as remote:
            self.source["doi"] = "10.1016/j.ajo.2009.09.013"
            reply = self.service.ask({"question": question, "public_question": True})
            self.assertEqual(reply["origin"], "knowledge_base")
            methods = next(s for s in reply["sources"] if "PMC3459675" in s["source_url"])
            self.assertEqual((methods["reader_url"], methods["quote"]),
                             ("/api/department/knowledge/section/" + self.chunk["id"], quote))
            self.source["doi"] = "10.0000/invented-unrelated-source"
            reply = self.service.ask({"question": question, "public_question": True})
            methods = next(s for s in reply["sources"] if "PMC3459675" in s["source_url"])
            self.assertIsNone(methods["reader_url"])
            self.assertEqual(methods["quote"], "")
            remote.assert_not_called()
            qualified = question.rstrip("\uff1f") + "\uff0c\u8fd8\u9700\u8981\u7528\u4ec0\u4e48\u773c\u836f\u6c34\uff1f"
            self.service.ask({"question": qualified, "public_question": True})
            remote.assert_called_once_with(qualified, True)

    def test_eye_test_links_the_local_table_only_for_its_eligible_scoring_row(self):
        question = "\u5e72\u71e5\u7efc\u5408\u5f81Schirmer\u8bd5\u9a8c\u600e\u4e48\u8ba1\u5206"
        doi = "10.1002/art.39859"
        public_url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC5650478/"
        quote = "Schirmer \u2264 5 mm/5min on at least one eye | 1"
        reader = "/api/department/knowledge/section/" + self.chunk["id"]
        self.source.update(evidence_kind="html_section", html_path="test/public.html",
                           html_sha256=self.source["xml_sha256"])
        self.chunk["evidence_kind"] = "html_section"
        for label, source_doi, passage, eligible, expected in (
            ("scoring row", doi, quote, True, (reader, quote)),
            ("different paper", "10.0000/invented-source", quote, True, (None, "")),
            ("another section", doi, "Inclusion criteria in this synthetic section.", True, (None, "")),
            ("ineligible section", doi, quote, False, (None, "")),
        ):
            with self.subTest(label=label):
                self.source["doi"] = source_doi
                self.chunk.update(text=passage, retrieval_eligible=eligible)
                reply = self.service.ask({"question": question, "public_question": False})
                self.assertEqual((reply["status"], reply["origin"], reply["model"]),
                                 ("answered", "knowledge_base", None))
                table = next(source for source in reply["sources"] if source["source_url"] == public_url)
                self.assertIn("\u8868 3", table["section"])
                self.assertEqual((table["reader_url"], table["quote"]), expected)

    def test_eye_test_scoring_keeps_the_units_weights_and_classification_context(self):
        reply = self.service.ask({"question": "2016 ACR/EULAR \u539f\u53d1\u6027\u5e72\u71e5\u7efc\u5408\u5f81 Schirmer \u8bd5\u9a8c\u600e\u4e48\u8ba1\u5206\uff1f",
                                  "public_question": False})
        self.assertEqual(reply["origin"], "knowledge_base")
        for item in ("\u81f3\u5c11\u4e00\u773c Schirmer \u8bd5\u9a8c \u22645 mm/5 min \u8ba1 1 \u5206", "\u81f3\u5c11\u4e00\u773c OSS \u22655 \u6216 van Bijsterveld \u8bc4\u5206 \u22654",
                     "\u67d3\u8272\u9879\u8ba1 1 \u5206", "\u6700\u591a 2 \u5206", "\u603b\u5206 \u22654 \u5206\u8fbe\u5230\u7814\u7a76\u5206\u7c7b\u6807\u51c6"):
            with self.subTest(item=item):
                self.assertIn(item, reply["answer"])

    def test_negative_ssa_workup_answers_both_parts_and_links_the_biopsy_recommendation(self):
        questions = (
            "\u6297SSA\u9634\u6027\u8fd8\u53ef\u80fd\u662f\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff0c\u4e0b\u4e00\u6b65\u67e5\u4ec0\u4e48\uff1f",
            "\u5e72\u71e5\u7efc\u5408\u5f81\u6297SSA/Ro\u9634\u6027\u8fd8\u9700\u8981\u505a\u54ea\u4e9b\u68c0\u67e5\uff1f",
            "\u5e72\u71e5\u7efc\u5408\u5f81\u6297SSA\u9634\u6027\uff0c\u4e0b\u4e00\u6b65\u505a\u4ec0\u4e48\u68c0\u67e5\uff1f",
            "\u6297SSA\u9634\u6027\u80fd\u6392\u9664\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff1f\u8fd8\u9700\u8981\u505a\u54ea\u4e9b\u68c0\u67e5\uff1f",
            "\u6000\u7591\u5e72\u71e5\u7efc\u5408\u5f81\uff0c\u6297SSA\u9634\u6027\u8fd8\u8981\u67e5\u4ec0\u4e48\uff1f",
            "SSA\u9634\u6027\u8fd8\u53ef\u80fd\u662f\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff1f\u4e0b\u4e00\u6b65\u67e5\u4ec0\u4e48\uff1f",
            "Anti-SSA negative, what tests are useful for suspected Sj\u00f6gren disease?",
        )
        quote = "Consider a minor labial salivary gland biopsy to aid diagnosis"
        self.source["doi"] = "10.1093/rheumatology/keae152"
        self.chunk["text"] = quote + " in those with clinically suspected SjD."
        with patch("department_qa_kimi.answer_public_question") as remote:
            for question in questions:
                with self.subTest(question=question):
                    reply = self.service.ask({"question": question, "public_question": True})
                    self.assertEqual((reply["status"], reply["origin"], reply["model"]), ("answered", "knowledge_base", None))
                    for term in ("\u9634\u6027", "Schirmer", "\u773c\u8868\u67d3\u8272", "\u975e\u523a\u6fc0\u6027\u5168\u553e\u6db2\u6d41\u7387", "\u6d3b\u68c0", "3 \u5206", "1 \u5206", "\u5206\u7c7b"):
                        self.assertIn(term, reply["answer"])
                    sources = reply["sources"]
                    self.assertTrue(any("PMC5650478" in s["source_url"] and "\u8868 3" in s["section"] for s in sources))
                    self.assertEqual([(s["quote"], s["reader_url"]) for s in sources if s["reader_url"]],
                                     [(quote, "/api/department/knowledge/section/" + self.chunk["id"])])
            remote.assert_not_called()

    def test_negative_ssa_workup_does_not_drop_polarity_population_or_an_extra_question(self):
        questions = ("\u513f\u7ae5\u6297SSA\u9634\u6027\u8fd8\u53ef\u80fd\u662f\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff0c\u4e0b\u4e00\u6b65\u67e5\u4ec0\u4e48\uff1f",
                     "\u6297SSA\u9633\u6027\u8fd8\u53ef\u80fd\u662f\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff0c\u4e0b\u4e00\u6b65\u67e5\u4ec0\u4e48\uff1f", "\u6297SSB\u9634\u6027\u8fd8\u53ef\u80fd\u662f\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff0c\u4e0b\u4e00\u6b65\u67e5\u4ec0\u4e48\uff1f",
                     "\u5e72\u71e5\u7efc\u5408\u5f81\u6297SSA\u9634\u6027\u8981\u505a\u54ea\u4e9b\u68c0\u67e5\uff0c\u8be5\u600e\u4e48\u6cbb\u7597\uff1f", "\u6297SSA\u9634\u6027\uff0c\u4e0b\u4e00\u6b65\u67e5\u4ec0\u4e48\uff1f")
        for question in questions:
            with self.subTest(question=question), patch("department_qa_kimi.answer_public_question") as remote:
                self.service.ask({"question": question, "public_question": True})
                remote.assert_called_once_with(question, True)
        for question in ("\u5e72\u71e5\u7efc\u5408\u5f81\u6297SSA\u9633\u6027\u80fd\u786e\u8bca\u5417", "\u5e72\u71e5\u7efc\u5408\u5f81\u53ea\u6709SSB\u9633\u6027\u7b97\u51e0\u5206", "\u5e72\u71e5\u7efc\u5408\u5f81ANA\u548cRF\u8ba1\u5206\u5417"):
            with self.subTest(question=question):
                self.assertIn("\u5355\u72ec\u6297 SSB/La", lookup(self.service, question)["answer"])

    def test_combined_diagnosis_and_treatment_has_two_attributed_local_sections(self):
        disease = "\u5e72\u71e5\u7efc\u5408\u5f81"
        with patch("department_qa_kimi.answer_public_question") as remote:
            for suffix in ("\u600e\u4e48\u8bca\u65ad\u3001\u600e\u4e48\u6cbb\u7597", "\u5982\u4f55\u8bca\u65ad\u548c\u6cbb\u7597", "\u8bca\u65ad\u6807\u51c6\u548c\u6cbb\u7597\u539f\u5219",
                           "\u600e\u4e48\u6cbb\u7597\uff1f\u53c8\u600e\u4e48\u8bca\u65ad\uff1f", "\u600e\u4e48\u8bca\u65ad\uff0c\u600e\u4e48\u6cbb\uff1f", "\u600e\u4e48\u786e\u8bca\uff1f\u600e\u4e48\u6cbb\u7597\uff1f",
                           "\u600e\u4e48\u6cbb\u7597\u4ee5\u53ca\u5982\u4f55\u8bca\u65ad", "\u6cbb\u7597\u548c\u8bca\u65ad", "\u7684\u8bca\u65ad\u6807\u51c6\u3001\u6cbb\u7597\u539f\u5219\u662f\u4ec0\u4e48\uff1f"):
                with self.subTest(suffix=suffix):
                    reply = self.service.ask({"question": disease + suffix, "public_question": False})
                    self.assertEqual((reply["origin"], reply["status"], reply["model"]), ("knowledge_base", "answered", None))
                    self.assertIn("2016 ACR/EULAR", reply["answer"])
                    for cutoff in ("\u22654 \u5206", "\u22651 \u7076/4 mm\u00b2", "\uff08OSS\uff09\u22655", "van Bijsterveld \u8bc4\u5206 \u22654",
                                   "\u22645 mm/5 min", "\u22640.1 mL/min"):
                        self.assertIn(cutoff, reply["answer"])
                    self.assertIn("\u5206\u7c7b\u6807\u51c6", reply["answer"])
                    self.assertIn("\u4eba\u5de5\u6cea\u6db2", reply["answer"])
                    self.assertIn("\u7cfb\u7edf\u53d7\u7d2f", reply["answer"])
                    refs = {source["source_url"]: source["section"] for source in reply["sources"]}
                    self.assertIn("\u8bca\u65ad", refs["https://pmc.ncbi.nlm.nih.gov/articles/PMC5650478/"])
                    self.assertIn("\u8bca\u65ad", refs["https://doi.org/10.3760/cma.j.cn112138-20200113-00021"])
                    self.assertIn("\u6cbb\u7597", refs["https://doi.org/10.1136/annrheumdis-2019-216114"])
            remote.assert_not_called()
        diagnosis = lookup(self.service, disease + "\u5982\u4f55\u8bca\u65ad")
        treatment = lookup(self.service, disease + "\u5982\u4f55\u6cbb\u7597")
        self.assertNotIn("\u4eba\u5de5\u6cea\u6db2", diagnosis["answer"])
        self.assertNotIn("2016 ACR/EULAR", treatment["answer"])

    def test_combined_question_keeps_uncovered_qualifiers_for_fallback(self):
        for question in ("\u5b55\u671f\u5e72\u71e5\u7efc\u5408\u5f81\u5982\u4f55\u8bca\u65ad\u548c\u6cbb\u7597", "\u5e72\u71e5\u7efc\u5408\u5f81\u6297SSA\u9634\u6027\u600e\u4e48\u8bca\u65ad\u3001\u600e\u4e48\u6cbb\u7597",
                         "\u5e72\u71e5\u7efc\u5408\u5f81\u600e\u4e48\u8bca\u65ad\u3001\u6fc0\u7d20\u7528\u591a\u5c11", "\u5e72\u71e5\u7efc\u5408\u5f81\u5982\u4f55\u8bca\u65ad\u548c\u6cbb\u7597\uff0c\u8fd8\u8981\u591a\u4e45\u590d\u67e5",
                         "\u5e72\u71e5\u7efc\u5408\u5f81\u4e0e\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\u5982\u4f55\u8bca\u65ad\u548c\u6cbb\u7597", "\u5982\u4f55\u8bca\u65ad\u548c\u6cbb\u7597"):
            with self.subTest(question=question), patch("department_qa_kimi.answer_public_question") as remote:
                self.service.ask({"question": question, "public_question": True})
                remote.assert_called_once_with(question, True)

    def test_treatment_questions_return_local_guidelines_without_model_access(self):
        broad = "\u5e72\u71e5\u7efc\u5408\u5f81\u5982\u4f55\u6cbb\u7597"
        with patch("department_qa_kimi.answer_public_question") as remote:
            plain = self.service.ask({"question": broad, "public_question": False})
            self.assertEqual((plain["origin"], plain["status"], plain["model"]), ("knowledge_base", "answered", None))
            self.assertTrue(any("10.1136/annrheumdis-2019-216114" in s["source_url"] for s in plain["sources"]))
            for question in ("\u533b\u751f\u60a8\u597d\uff0c\u5e72\u71e5\u7efc\u5408\u5f81\u4e00\u822c\u5e94\u8be5\u600e\u4e48\u6cbb\u5462", "\u5982\u4f55\u6cbb\u7597\u539f\u53d1\u6027\u5e72\u71e5\u7efc\u5408\u5f81\uff1f",
                             "\u5e72\u71e5\u7efc\u5408\u5f81\u6709\u54ea\u4e9b\u6cbb\u7597\u65b9\u6cd5", "Sj\u00f6gren disease treatment options"):
                with self.subTest(question=question):
                    self.assertEqual(lookup(self.service, question), {"answer": plain["answer"], "sources": plain["sources"]})
            for detail, expected in (("\u773c\u5e72\u600e\u4e48\u6cbb\u7597", "\u4eba\u5de5\u6cea\u6db2"), ("\u53e3\u5e72\u600e\u4e48\u6cbb\u7597", "\u542b\u6c1f\u7259\u818f"),
                                     ("\u75b2\u52b3\u600e\u4e48\u529e", "\u7761\u7720"), ("\u7cfb\u7edf\u6cbb\u7597", "ESSDAI")):
                with self.subTest(detail=detail):
                    answer = lookup(self.service, "\u5e72\u71e5\u7efc\u5408\u5f81" + detail)["answer"]
                    self.assertIn(expected, answer)
                    self.assertNotEqual(answer, plain["answer"])
            remote.assert_not_called()

    def test_treatment_overview_does_not_answer_uncovered_clinical_details(self):
        for question in ("\u6211\u5f97\u4e86\u5e72\u71e5\u7efc\u5408\u5f81\uff0c\u5e94\u8be5\u600e\u4e48\u6cbb\u7597", "\u5e72\u71e5\u7efc\u5408\u5f81\u5b55\u671f\u5982\u4f55\u6cbb\u7597", "\u5e72\u71e5\u7efc\u5408\u5f81\u5982\u4f55\u7528\u4e2d\u533b\u6cbb\u7597",
                         "\u5e72\u71e5\u7efc\u5408\u5f81\u7684\u80ba\u95f4\u8d28\u75c5\u5982\u4f55\u6cbb\u7597", "\u5e72\u71e5\u7efc\u5408\u5f81\u80be\u5c0f\u7ba1\u9178\u4e2d\u6bd2\u600e\u4e48\u6cbb", "\u5e72\u71e5\u7efc\u5408\u5f81\u6fc0\u7d20\u7528\u591a\u5c11\u6beb\u514b"):
            with self.subTest(question=question):
                self.assertIsNone(lookup(self.service, question))

    def test_everyday_sicca_wording_keeps_eye_and_mouth_care_distinct(self):
        for detail, expected in (("\u53e3\u5e72\u600e\u4e48\u5904\u7406", "\u53e3\u5e72\u600e\u4e48\u529e"), ("\u5634\u5df4\u5e72\u600e\u4e48\u7f13\u89e3", "\u53e3\u5e72\u600e\u4e48\u529e"),
                                 ("\u773c\u775b\u5e72\u600e\u4e48\u529e", "\u773c\u5e72\u600e\u4e48\u529e"), ("\u773c\u775b\u5e72\u6da9\u600e\u4e48\u62a4\u7406", "\u773c\u5e72\u600e\u4e48\u529e")):
            with self.subTest(detail=detail):
                result = self.service.ask({"question": "\u5e72\u71e5\u7efc\u5408\u5f81" + detail, "public_question": False})
                self.assertEqual(result["origin"], "knowledge_base")
                self.assertEqual(result["answer"], lookup(self.service, "\u5e72\u71e5\u7efc\u5408\u5f81" + expected)["answer"])
        for detail in ("\u672f\u540e\u773c\u775b\u5e72\u600e\u4e48\u529e", "\u598a\u5a20\u671f\u53e3\u5e72\u600e\u4e48\u5904\u7406", "\u773c\u775b\u5e72\u4f34\u89c6\u529b\u4e0b\u964d\u600e\u4e48\u529e"):
            with self.subTest(detail=detail):
                self.assertIsNone(lookup(self.service, "\u5e72\u71e5\u7efc\u5408\u5f81" + detail))

    def test_combined_sicca_care_answers_both_symptoms_with_the_individual_sources(self):
        self.source["doi"] = "10.1093/rheumatology/keae152"
        excerpts = ("preservative free lubricating eye drop", "Suggest saliva substitutes for symptomatic relief",
                    "regular brushing with fluoride toothpaste")
        self.index["chunks"] = [dict(self.chunk, id=f"ft_{i:024x}", text=text) for i, text in enumerate(excerpts)]
        disease = "\u5e72\u71e5\u7efc\u5408\u5f81"
        eye = lookup(self.service, disease + "\u773c\u5e72\u600e\u4e48\u529e")
        mouth = lookup(self.service, disease + "\u53e3\u5e72\u600e\u4e48\u529e")
        expected_sources = eye["sources"] + mouth["sources"]
        self.assertEqual(len({s["reader_url"] for s in expected_sources if s["reader_url"]}), 3)
        for detail in ("\u53e3\u5e72\u3001\u773c\u5e72\u4e00\u8d77\u600e\u4e48\u62a4\u7406\uff1f", "\u773c\u5e72\u548c\u53e3\u5e72\u600e\u4e48\u529e\uff1f", "\u53e3\u773c\u5e72\u71e5\u600e\u4e48\u7f13\u89e3",
                       "\u53e3\u5e72\u773c\u5e72\u600e\u4e48\u529e", "\u773c\u5e72\u3001\u53e3\u5e72\u600e\u4e48\u5904\u7406", "\u5634\u5df4\u5e72\u548c\u773c\u775b\u5e72\u600e\u4e48\u7f13\u89e3"):
            with self.subTest(detail=detail), patch("department_qa_kimi.answer_public_question") as remote:
                result = self.service.ask({"question": disease + detail, "public_question": True})
                self.assertEqual(result["origin"], "knowledge_base")
                self.assertCountEqual(result["sources"], expected_sources)
                for term in ("\u4eba\u5de5\u6cea\u6db2", "\u553e\u6db2\u66ff\u4ee3", "\u542b\u6c1f\u7259\u818f"):
                    self.assertIn(term, result["answer"])
                remote.assert_not_called()

    def test_combined_dryness_does_not_override_the_question_scope(self):
        for question in ("\u53e3\u5e72\u3001\u773c\u5e72\u4e00\u8d77\u600e\u4e48\u62a4\u7406\uff1f", "\u5e72\u71e5\u7efc\u5408\u5f81\u773c\u5e72\u548c\u53e3\u5e72\u4f34\u89c6\u529b\u4e0b\u964d\u600e\u4e48\u529e\uff1f",
                         "\u5e72\u71e5\u7efc\u5408\u5f81\u5b55\u671f\u53e3\u5e72\u773c\u5e72\u600e\u4e48\u529e", "\u53e3\u5e72\u548c\u773c\u5e72\u80fd\u786e\u8bca\u5e72\u71e5\u7efc\u5408\u5f81\u5417\uff1f",
                         "\u5e72\u71e5\u7efc\u5408\u5f81\u53e3\u5e72\u773c\u5e72\u80fd\u505c\u6fc0\u7d20\u5417\uff1f", "\u5e72\u71e5\u7efc\u5408\u5f81\u53e3\u5e72\u773c\u5e72\u548c\u53d1\u70ed\u5982\u4f55\u5904\u7406"):
            with self.subTest(question=question):
                self.assertIsNone(lookup(self.service, question))

    def test_sicca_readers_only_link_to_the_matching_recommendation(self):
        self.source["doi"] = "10.1093/rheumatology/keae152"
        cases = (
            ("preservative free lubricating eye drop", "dry eye care", "dry mouth care"),
            ("Suggest saliva substitutes for symptomatic relief", "dry mouth care", "dry eye care"),
            ("regular brushing with fluoride toothpaste", "dry mouth care", "dry eye care"),
        )
        for quote, intended, unrelated in cases:
            with self.subTest(quote=quote):
                self.chunk["text"] = quote
                answer = lookup(self.service, "Sjogren disease " + intended)
                readers = [s for s in answer["sources"] if s["reader_url"]]
                self.assertEqual([(s["quote"], s["reader_url"]) for s in readers],
                                 [(quote, "/api/department/knowledge/section/" + self.chunk["id"])])
                other = lookup(self.service, "Sjogren disease " + unrelated)
                self.assertFalse(any(s["reader_url"] for s in other["sources"]))

    def test_guideline_reader_requires_doi_excerpt_eligibility_and_intact_source(self):
        question = "\u5e72\u71e5\u7efc\u5408\u5f81\u5982\u4f55\u6cbb\u7597"
        quote = ("conserving, replacing and stimulating secretions; "
                 "and preventing damage and suppressing systemic disease activity.")
        self.source["doi"] = "10.1093/rheumatology/keae152"
        self.chunk["text"] = quote.replace("; ", ";\n")
        result = lookup(self.service, question)
        rows = [s for s in result["sources"] if s["reader_url"]]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["reader_url"], "/api/department/knowledge/section/" + self.chunk["id"])
        self.assertEqual(rows[0]["quote"], quote)
        for row, field, value in ((self.source, "doi", "10.example/unrelated"),
                                  (self.chunk, "text", "Unrelated paragraph from the same guideline."),
                                  (self.chunk, "retrieval_eligible", False)):
            with self.subTest(field=field), patch.dict(row, {field: value}):
                answer = lookup(self.service, question)
                self.assertEqual(answer["answer"], result["answer"])
                self.assertTrue(all(s["source_url"] and not s["reader_url"] for s in answer["sources"]))
        self.carrier.write_bytes(b"Changed.")
        with patch("department_qa_kimi.answer_public_question") as remote, self.assertRaises(KnowledgeError) as error:
            self.service.ask({"question": question, "public_question": True})
        self.assertEqual(error.exception.status, 503)
        remote.assert_not_called()

    def test_topic_update_is_visible_in_running_service_and_invalid_file_is_an_error(self):
        path = self.carrier.with_name("topics.json")
        topic = {"questions": ["treatment"], "answer": "First.", "sources": [{"id": "example", "section": "Intro"}]}
        data = {"topics": {"test": topic}, "sources": {"example": {"title": "Fixture", "url": "https://example.org"}}}
        path.write_text(json.dumps(data), encoding="utf-8")
        saved = path.stat()
        with patch("sjd_lookup.TOPICS_PATH", path), patch("department_qa_kimi.answer_public_question") as remote:
            payload = {"question": "Sjogren disease treatment", "public_question": True}
            self.assertEqual(self.service.ask(payload)["answer"], "First.")
            topic["answer"] = "Later."
            path.write_text(json.dumps(data), encoding="utf-8")
            os.utime(path, ns=(saved.st_atime_ns, saved.st_mtime_ns))
            self.assertEqual(self.service.ask(payload)["answer"], "Later.")
            for corrupt in (b"{", b'{"sources": {}, "topics": []}', b'{"sources": {}, "topics": {"test": {"questions": []}}}'):
                with self.subTest(corrupt=corrupt):
                    path.write_bytes(corrupt)
                    with self.assertRaises(KnowledgeError) as error:
                        self.service.ask(payload)
                    self.assertEqual(error.exception.status, 503)
            remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
