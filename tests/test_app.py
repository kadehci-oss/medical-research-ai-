import os
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest


class TestAppRegression(unittest.TestCase):

    @patch("pubmed_client.search_pubmed")
    @patch("report_generator.generate_turkish_evidence_report")
    @patch("report_generator.generate_html_report")
    @patch("report_generator.verify_citation")
    def test_new_search_clears_old_generated_report(
        self, mock_verify_cit, mock_gen_html, mock_gen_report, mock_search
    ):
        mock_verify_cit.side_effect = lambda art: {"status": "verified", "verified": True, "reason": "match", "pmid": art["pmid"], "fetched_article": {"valid": True, **art}}
        mock_search.return_value = {
            "articles": [
                {
                    "pmid": "11111",
                    "title": "Study 1",
                    "authors": ["Author 1"],
                    "journal": "Journal 1",
                    "pub_year": "2023",
                    "publication_types": ["Journal Article"],
                    "abstract": "Abstract 1",
                    "doi": "10.1000/1",
                    "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/11111/",
                    "doi_url": "https://doi.org/10.1000/1"
                }
            ],
            "total_count": 1,
            "query": "query 1",
            "search_date": "2023-10-01"
        }
        from report_generator import generate_rule_based_turkish_report
        mock_gen_report.side_effect = lambda **kw: generate_rule_based_turkish_report(kw["query"], kw["articles"], search_metadata=kw.get("search_metadata"), audit=kw.get("audit"))
        mock_gen_html.return_value = "<html>Report 1</html>"

        app_path = os.path.abspath("app.py")
        at = AppTest.from_file(app_path, default_timeout=10)
        at.run()

        # Input query 1 and click search button ("🔍 Ara")
        search_btn = [b for b in at.button if "Ara" in b.label][0]
        at.text_input[0].input("query 1")
        search_btn.click().run()

        # Click report generation button ("📑 Türkçe Kanıt Raporunu ve Tabloları Oluştur")
        report_btn = [b for b in at.button if "Türkçe Kanıt Raporu" in b.label][0]
        report_btn.click().run()

        self.assertIn("generated_report", at.session_state)
        self.assertIn("query 1", at.session_state["generated_report"])
        metric_labels = [metric.label for metric in at.metric]
        metric_values = [str(metric.value) for metric in at.metric]
        self.assertIn("Uzman Hekim Değerlendirmesi", metric_labels)
        self.assertIn("Yapılmadı", metric_values)
        self.assertTrue(at.error or at.warning)
        self.assertEqual(mock_verify_cit.call_count, 1)

        # Now perform a NEW search
        mock_search.return_value = {
            "articles": [
                {
                    "pmid": "22222",
                    "title": "Study 2",
                    "authors": ["Author 2"],
                    "journal": "Journal 2",
                    "pub_year": "2024",
                    "publication_types": ["Journal Article"],
                    "abstract": "Abstract 2",
                    "doi": "10.1000/2",
                    "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/22222/",
                    "doi_url": "https://doi.org/10.1000/2"
                }
            ],
            "total_count": 1,
            "query": "query 2",
            "search_date": "2023-10-02"
        }

        at.text_input[0].input("query 2")
        search_btn = [b for b in at.button if "Ara" in b.label][0]
        search_btn.click().run()

        # Verify old generated_report and generated_html_report are removed from session_state
        self.assertNotIn("generated_report", at.session_state)
        self.assertNotIn("generated_html_report", at.session_state)

    @patch("report_generator.perform_red_team_audit")
    @patch("universal_evidence_engine.UniversalEvidenceEngine.generate_synthesis_report")
    @patch("pubmed_client.search_pubmed")
    def test_synthesis_error_is_not_saved_as_downloadable_report(
        self, mock_search, mock_synthesize, mock_audit
    ):
        mock_search.return_value = {
            "articles": [{
                "pmid": "12345",
                "title": "Test study",
                "authors": ["Author One"],
                "journal": "Test Journal",
                "pub_year": "2024",
                "publication_types": ["Journal Article"],
                "abstract": "A study enrolled 100 patients and reported outcomes.",
                "doi": "10.1000/test",
                "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/12345/",
                "doi_url": "https://doi.org/10.1000/test",
            }],
            "total_count": 1,
            "query": "test query",
            "search_date": "2024-01-01",
        }
        mock_audit.return_value = {
            "status": "DENETLEME TAMAMLANDI",
            "citation_integrity": {"verified_citations": 1},
            "grade_rating_policy": {
                "notice": "GRADE değerlendirilmedi.",
                "grade_status": "GRADE Değerlendirilmedi",
            },
            "expert_physician_review": "Yapılmadı",
            "verification_results": [{"status": "verified", "verified": True, "pmid": "12345", "fetched_article": {"valid": True, **mock_search.return_value["articles"][0]}}],
        }
        mock_synthesize.return_value = {
            "status": "error",
            "error": "Sentez sırasında beklenmeyen bir hata oluştu. Lütfen daha sonra tekrar deneyin.",
        }

        at = AppTest.from_file(os.path.abspath("app.py"), default_timeout=20)
        at.run()
        at.text_input[0].input("test query")
        next(button for button in at.button if "Ara" in button.label).click().run()
        next(button for button in at.button if "Türkçe Kanıt Raporu" in button.label).click().run()

        self.assertTrue(any("Sentez sırasında beklenmeyen" in item.value for item in at.error))
        self.assertNotIn("generated_report", at.session_state)
        self.assertNotIn("generated_html_report", at.session_state)
        self.assertNotIn("generated_structured_json", at.session_state)

    def test_streamlit_displays_version_and_commit_info(self):
        app_path = os.path.abspath("app.py")
        at = AppTest.from_file(app_path, default_timeout=10)
        at.run()
        sidebar_captions = [c.value for c in at.sidebar.caption]
        has_version_caption = any("Sürüm:" in cap and "Commit:" in cap for cap in sidebar_captions)
        self.assertTrue(has_version_caption, f"Expected version/commit caption in sidebar, got: {sidebar_captions}")

    @patch("pubmed_client.search_pubmed")
    def test_author_search_ui_queries_by_full_researcher_name(self, mock_search):
        mock_search.return_value = {
            "articles": [],
            "total_count": 0,
            "query": "Jane Doe[FAU]",
            "search_date": "2026-11-02",
        }
        at = AppTest.from_file(os.path.abspath("app.py"), default_timeout=15)
        at.run()
        at.radio[0].set_value("Araştırmacı adı-soyadı").run()
        inputs_by_label = {item.label: item for item in at.text_input}
        inputs_by_label["Araştırmacının adı"].input("Jane")
        inputs_by_label["Araştırmacının soyadı"].input("Doe")
        next(button for button in at.button if "Ara" in button.label).click().run()

        self.assertEqual(mock_search.call_args.kwargs["query"], '"Jane Doe"[FAU]')
        self.assertEqual(at.session_state["active_search_label"], "Jane Doe")
        self.assertEqual(at.session_state["active_search_mode"], "author")

    @patch("app.evidence_model.build_studies", return_value=([], {}))
    @patch("app.perform_red_team_audit")
    @patch("app.UniversalEvidenceEngine")
    def test_author_search_results_are_not_offered_for_clinical_report(
        self, mock_engine_cls, mock_audit, mock_build_studies
    ):
        mock_engine_cls.return_value.search_and_verify.return_value = {
            "articles": [{
                "pmid": "12345",
                "title": "Jane Doe study",
                "authors": ["Jane Doe"],
                "journal": "Test Journal",
                "pub_year": "2024",
                "publication_types": ["Journal Article"],
                "abstract": "A study abstract.",
                "doi": "10.1000/test",
                "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/12345/",
                "doi_url": "https://doi.org/10.1000/test",
            }],
            "total_count": 1,
            "query": '"Jane Doe"[FAU]',
            "search_date": "2026-11-02",
        }
        mock_audit.return_value = {
            "citation_integrity": {"verified_citations": 1},
            "grade_rating_policy": {"notice": "GRADE değerlendirilmedi."},
            "expert_physician_review": "Yapılmadı",
            "verification_results": [],
        }

        at = AppTest.from_file(os.path.abspath("app.py"), default_timeout=15)
        at.run()
        at.radio[0].set_value("Araştırmacı adı-soyadı").run()
        inputs_by_label = {item.label: item for item in at.text_input}
        inputs_by_label["Araştırmacının adı"].input("Jane")
        inputs_by_label["Araştırmacının soyadı"].input("Doe")
        next(button for button in at.button if "Ara" in button.label).click().run()

        self.assertTrue(
            any("Araştırmacı sonuçlarından klinik kanıt raporu üretilmez" in item.value for item in at.info)
        )
        self.assertFalse(any("Türkçe Kanıt Raporunu" in item.label for item in at.button))
        mock_audit.assert_not_called()
        mock_engine_cls.return_value.generate_synthesis_report.assert_not_called()

    def test_openai_data_transfer_is_disabled_by_default(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            at = AppTest.from_file(os.path.abspath("app.py"), default_timeout=10)
            at.run()

        llm_toggle = next(item for item in at.sidebar.checkbox if item.label == "OpenAI Sentez Motorunu Kullan")
        self.assertFalse(llm_toggle.value)
        key_input = next(item for item in at.sidebar.text_input if "API Key" in item.label)
        self.assertEqual(key_input.value, "")

    @patch("pubmed_client.search_pubmed")
    def test_article_identifiers_are_rendered_as_plain_text(self, mock_search):
        malicious_doi = '<img src=x onerror="alert(1)">'
        mock_search.return_value = {
            "query": "test query",
            "total_count": 1,
            "articles": [{
                "pmid": "12345",
                "title": "Test article",
                "authors": [],
                "journal": "Test journal",
                "pub_year": "2024",
                "publication_types": ["Journal Article"],
                "abstract": "Test abstract",
                "doi": malicious_doi,
                "pubmed_url": "",
                "doi_url": "",
            }],
        }
        at = AppTest.from_file(os.path.abspath("app.py"), default_timeout=10)
        at.run()
        at.text_input[0].input("test query")
        [button for button in at.button if "Ara" in button.label][0].click().run()

        displayed_text = [element.value for element in at.text]
        rendered_markdown = [element.value for element in at.markdown]
        self.assertIn(f"PMID: 12345 | DOI: {malicious_doi}", displayed_text)
        self.assertFalse(any(malicious_doi in value for value in rendered_markdown))


if __name__ == "__main__":
    unittest.main()
