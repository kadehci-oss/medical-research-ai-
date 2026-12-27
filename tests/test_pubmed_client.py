import os
import unittest
import requests
from unittest.mock import patch, MagicMock
from pubmed_client import (
    build_author_search_query,
    parse_pubmed_xml,
    PubMedXMLParseError,
    search_pubmed,
    verify_pmid,
    verify_doi,
    normalize_title,
    normalize_doi,
    verify_citation,
    ncbi_request_headers,
    ncbi_tool_name,
    ncbi_contact_email,
    eutils_identity_params,
)

SAMPLE_PUBMED_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, 1st January 2019//EN" "https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_190101.dtd">
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation Status="MEDLINE">
      <PMID Version="1">34449189</PMID>
      <Article PubModel="Print-Electronic">
        <Journal>
          <Title>The New England Journal of Medicine</Title>
          <JournalIssue>
            <PubDate>
              <Year>2021</Year>
            </PubDate>
          </JournalIssue>
        </Journal>
        <ArticleTitle>Empagliflozin in Heart Failure with a Preserved Ejection Fraction</ArticleTitle>
        <Abstract>
          <AbstractText Label="BACKGROUND">SGLT2 inhibitors reduce the risk of hospitalization in heart failure.</AbstractText>
          <AbstractText Label="CONCLUSIONS">Empagliflozin reduced the combined risk of cardiovascular death or hospitalization for heart failure.</AbstractText>
        </Abstract>
        <AuthorList CompleteYN="Y">
          <Author ValidYN="Y">
            <LastName>Anker</LastName>
            <ForeName>Stefan D</ForeName>
          </Author>
          <Author ValidYN="Y">
            <LastName>Butler</LastName>
            <ForeName>Javed</ForeName>
          </Author>
        </AuthorList>
        <PublicationTypeList>
          <PublicationType UI="D016428">Journal Article</PublicationType>
          <PublicationType UI="D016449">Randomized Controlled Trial</PublicationType>
        </PublicationTypeList>
      </Article>
    </MedlineCitation>
    <PubmedData>
      <ArticleIdList>
        <ArticleId IdType="pubmed">34449189</ArticleId>
        <ArticleId IdType="doi">10.1056/NEJMoa2107038</ArticleId>
      </ArticleIdList>
    </PubmedData>
  </PubmedArticle>
</PubmedArticleSet>
"""

class TestPubMedClient(unittest.TestCase):

    def test_build_author_search_query_uses_full_author_field(self):
        query = build_author_search_query("  John   Paul ", "O’Neil-Smith ")
        self.assertEqual(query, '"John Paul O’Neil-Smith"[FAU]')

    def test_build_author_search_query_rejects_query_syntax(self):
        for first_name, last_name in (("John[AU]", "Smith"), ("John", "Smith OR cancer"), ("", "Smith")):
            with self.subTest(first_name=first_name, last_name=last_name):
                with self.assertRaises(ValueError):
                    build_author_search_query(first_name, last_name)

    def test_parse_pubmed_xml(self):
        articles = parse_pubmed_xml(SAMPLE_PUBMED_XML)
        self.assertEqual(len(articles), 1)
        art = articles[0]
        self.assertEqual(art["pmid"], "34449189")
        self.assertEqual(art["title"], "Empagliflozin in Heart Failure with a Preserved Ejection Fraction")
        self.assertEqual(art["pub_year"], "2021")
        self.assertEqual(art["doi"], "10.1056/NEJMoa2107038")
        self.assertIn("Stefan D Anker", art["authors"])
        self.assertIn("Javed Butler", art["authors"])
        self.assertIn("BACKGROUND: SGLT2 inhibitors", art["abstract"])

    def test_parse_pubmed_xml_malformed_response_is_not_empty_result(self):
        with self.assertRaises(PubMedXMLParseError):
            parse_pubmed_xml("<PubmedArticleSet><PubmedArticle>")

    def test_parse_pubmed_xml_rejects_entity_expansion(self):
        unsafe_xml = (
            '<!DOCTYPE PubmedArticleSet [<!ENTITY xxe SYSTEM "file:///dev/null">]>'
            '<PubmedArticleSet><PubmedArticle><ArticleTitle>&xxe;</ArticleTitle>'
            '</PubmedArticle></PubmedArticleSet>'
        )
        with self.assertRaises(PubMedXMLParseError):
            parse_pubmed_xml(unsafe_xml)

    @patch("requests.get")
    def test_search_pubmed_success(self, mock_get):
        # Mock esearch response then efetch response
        mock_esearch_resp = MagicMock()
        mock_esearch_resp.json.return_value = {
            "esearchresult": {
                "count": "1",
                "idlist": ["34449189"]
            }
        }
        mock_esearch_resp.raise_for_status.return_value = None

        mock_efetch_resp = MagicMock()
        mock_efetch_resp.text = SAMPLE_PUBMED_XML
        mock_efetch_resp.raise_for_status.return_value = None

        mock_get.side_effect = [mock_esearch_resp, mock_efetch_resp]

        res = search_pubmed("empagliflozin", max_results=5)
        self.assertEqual(res["total_count"], 1)
        self.assertEqual(len(res["articles"]), 1)
        self.assertEqual(res["articles"][0]["pmid"], "34449189")
        self.assertIn("search_date", res)
        self.assertIn("search_params", res)
        self.assertTrue(res["pagination"]["complete_result_set"])

    @patch("requests.get")
    def test_search_pubmed_paginates_and_reports_remaining_results(self, mock_get):
        def response():
            item = MagicMock()
            item.status_code = 200
            item.headers = {}
            item.raise_for_status.return_value = None
            return item

        def xml_for(pmids):
            records = "".join(
                f"<PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article><ArticleTitle>Study {pmid}</ArticleTitle></Article></MedlineCitation></PubmedArticle>"
                for pmid in pmids
            )
            return f"<PubmedArticleSet>{records}</PubmedArticleSet>"

        first_search, first_fetch = response(), response()
        first_search.json.return_value = {"esearchresult": {"count": "4", "idlist": ["10001", "10002"]}}
        first_fetch.text = xml_for(["10001", "10002"])
        second_search, second_fetch = response(), response()
        second_search.json.return_value = {"esearchresult": {"count": "4", "idlist": ["10003", "10004"]}}
        second_fetch.text = xml_for(["10003", "10004"])
        mock_get.side_effect = [first_search, first_fetch, second_search, second_fetch]

        first_page = search_pubmed("diabetes", max_results=2, retstart=0)
        second_page = search_pubmed("diabetes", max_results=2, retstart=2)

        self.assertEqual([a["pmid"] for a in first_page["articles"]], ["10001", "10002"])
        self.assertEqual([a["pmid"] for a in second_page["articles"]], ["10003", "10004"])
        self.assertEqual(first_page["total_count"], 4)
        self.assertEqual(first_page["pagination"]["next_retstart"], 2)
        self.assertTrue(first_page["pagination"]["has_more"])
        self.assertTrue(first_page["pagination"]["truncated"])
        self.assertTrue(first_page["pagination"]["limit_applied"])
        self.assertFalse(second_page["pagination"]["has_more"])
        self.assertFalse(second_page["pagination"]["truncated"])
        self.assertIsNone(second_page["pagination"]["next_retstart"])
        calls = mock_get.call_args_list
        self.assertEqual(calls[0].kwargs["params"]["retstart"], 0)
        self.assertEqual(calls[0].kwargs["params"]["retmax"], 2)
        self.assertEqual(calls[2].kwargs["params"]["retstart"], 2)
        self.assertEqual(calls[2].kwargs["params"]["retmax"], 2)
        self.assertEqual(calls[3].kwargs["params"]["id"], "10003,10004")

    @patch("requests.get")
    def test_empty_id_page_with_positive_count_does_not_repeat_offset(self, mock_get):
        esearch = MagicMock()
        esearch.raise_for_status.return_value = None
        esearch.json.return_value = {"esearchresult": {"count": "4", "idlist": []}}
        mock_get.return_value = esearch

        result = search_pubmed("diabetes", max_results=2, retstart=0)

        self.assertEqual(result["total_count"], 4)
        self.assertTrue(result["pagination"]["has_more"])
        self.assertTrue(result["pagination"]["truncated"])
        self.assertIsNone(result["pagination"]["next_retstart"])
        self.assertEqual(mock_get.call_count, 1)

    @patch("requests.get")
    def test_search_pubmed_clamps_page_at_10000_id_window(self, mock_get):
        esearch = MagicMock()
        esearch.status_code = 200
        esearch.headers = {}
        esearch.raise_for_status.return_value = None
        esearch.json.return_value = {"esearchresult": {"count": "20000", "idlist": ["99999"]}}
        efetch = MagicMock()
        efetch.status_code = 200
        efetch.headers = {}
        efetch.raise_for_status.return_value = None
        efetch.text = "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>99999</PMID><Article><ArticleTitle>Study</ArticleTitle></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
        mock_get.side_effect = [esearch, efetch]

        result = search_pubmed("diabetes", max_results=50, retstart=9999)

        self.assertEqual(mock_get.call_args_list[0].kwargs["params"]["retmax"], 1)
        self.assertEqual(result["pagination"]["page_size"], 1)
        self.assertTrue(result["pagination"]["limit_applied"])
        self.assertTrue(result["pagination"]["retrieval_window_exhausted"])
        self.assertTrue(result["pagination"]["has_more"])
        self.assertIsNone(result["pagination"]["next_retstart"])

    @patch("requests.get")
    def test_search_pubmed_rejects_offset_past_retrieval_window(self, mock_get):
        result = search_pubmed("diabetes", max_results=1, retstart=10_000)
        self.assertIn("error", result)
        self.assertEqual(mock_get.call_count, 0)

    @patch("requests.get")
    def test_search_pubmed_deduplication(self, mock_get):
        # XML containing 2 identical articles with same PMID
        DUPLICATE_PUBMED_XML = """<?xml version="1.0" encoding="UTF-8"?>
        <PubmedArticleSet>
          <PubmedArticle>
            <MedlineCitation Status="MEDLINE"><PMID Version="1">10001</PMID>
              <Article><ArticleTitle>Dup Paper</ArticleTitle></Article>
            </MedlineCitation>
          </PubmedArticle>
          <PubmedArticle>
            <MedlineCitation Status="MEDLINE"><PMID Version="1">10001</PMID>
              <Article><ArticleTitle>Dup Paper</ArticleTitle></Article>
            </MedlineCitation>
          </PubmedArticle>
        </PubmedArticleSet>"""

        mock_esearch = MagicMock()
        mock_esearch.json.return_value = {"esearchresult": {"count": "2", "idlist": ["10001", "10001"]}}
        mock_efetch = MagicMock()
        mock_efetch.text = DUPLICATE_PUBMED_XML

        mock_get.side_effect = [mock_esearch, mock_efetch]

        res = search_pubmed("duplicate query")
        self.assertEqual(len(res["articles"]), 1)
        self.assertEqual(res["articles"][0]["pmid"], "10001")

    @patch("requests.get")
    def test_search_pubmed_api_error(self, mock_get):
        mock_esearch_resp = MagicMock()
        mock_esearch_resp.json.return_value = {
            "esearchresult": {
                "ERROR": "authorization=sentinel-secret"
            }
        }
        mock_esearch_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_esearch_resp

        res = search_pubmed("invalid_term")
        self.assertIn("error", res)
        self.assertNotIn("sentinel-secret", res["error"])
        self.assertEqual(res["error"], "PubMed arama isteği işlenemedi. Sorgu biçimini kontrol edin veya daha sonra tekrar deneyin.")

    @patch("requests.get")
    def test_search_pubmed_network_exception(self, mock_get):
        mock_get.side_effect = Exception(
            "Connection timeout for https://eutils.ncbi.nlm.nih.gov/?api_key=test-secret"
        )

        with patch.dict(os.environ, {"NCBI_API_KEY": "test-secret"}, clear=False):
            res = search_pubmed("diabetes")
        self.assertIn("error", res)
        self.assertEqual(res["error"], "PubMed'e erişim sırasında geçici bir hata oluştu.")
        self.assertNotIn("test-secret", res["error"])
        self.assertEqual(mock_get.call_count, 1)

    @patch("requests.get", side_effect=Exception("request failed"))
    def test_verify_pmid_network_exception_is_generic(self, _mock_get):
        result = verify_pmid("34449189")
        self.assertFalse(result["valid"])
        self.assertEqual(result["reason"], "upstream_error")
        self.assertEqual(result["error"], "PubMed kaydı doğrulanırken geçici bir hata oluştu.")

    @patch("pubmed_client.time.sleep")
    @patch("requests.get")
    def test_search_pubmed_retries_transient_timeout(self, mock_get, mock_sleep):
        ok = MagicMock()
        ok.status_code = 200
        ok.headers = {}
        ok.raise_for_status.return_value = None
        ok.json.return_value = {"esearchresult": {"count": "0", "idlist": []}}
        mock_get.side_effect = [requests.exceptions.Timeout("transient timeout"), ok]

        result = search_pubmed("heart failure")

        self.assertEqual(result["total_count"], 0)
        self.assertNotIn("error", result)
        self.assertEqual(mock_get.call_count, 2)
        mock_sleep.assert_called_once_with(1.0)

    @patch("pubmed_client.time.sleep")
    @patch("requests.get")
    def test_search_pubmed_retries_http_429(self, mock_get, mock_sleep):
        too_many = MagicMock()
        too_many.status_code = 429
        too_many.headers = {"Retry-After": "0"}

        ok = MagicMock()
        ok.status_code = 200
        ok.headers = {}
        ok.raise_for_status.return_value = None
        ok.json.return_value = {"esearchresult": {"count": "0", "idlist": []}}

        mock_get.side_effect = [too_many, ok]
        res = search_pubmed("heart failure")
        self.assertEqual(res["total_count"], 0)
        self.assertEqual(res["articles"], [])
        self.assertNotIn("error", res)
        self.assertEqual(mock_get.call_count, 2)
        mock_sleep.assert_called_once_with(0.0)
        for call in mock_get.call_args_list:
            params = call.kwargs["params"]
            headers = call.kwargs["headers"]
            self.assertEqual(params["tool"], ncbi_tool_name())
            if ncbi_contact_email():
                self.assertEqual(params["email"], ncbi_contact_email())
                self.assertIn(f"mailto:{ncbi_contact_email()}", headers["User-Agent"])
            else:
                self.assertNotIn("email", params)
                self.assertNotIn("mailto:", headers["User-Agent"])

    @patch("requests.get")
    def test_verify_pmid_valid(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.text = SAMPLE_PUBMED_XML
        mock_resp.raise_for_status.return_value = None
        mock_get.return_value = mock_resp

        res = verify_pmid("34449189")
        self.assertTrue(res["valid"])
        self.assertEqual(res["pmid"], "34449189")
        self.assertEqual(res["doi"], "10.1056/NEJMoa2107038")

    def test_verify_pmid_invalid_format(self):
        res = verify_pmid("invalid_pmid_123abc")
        self.assertFalse(res["valid"])
        self.assertIn("yalnızca rakamlardan oluşmalıdır", res["error"])

    def test_normalize_title(self):
        self.assertEqual(normalize_title(" <b>Empagliflozin</b> in Heart Failure! "), "empagliflozin in heart failure")
        self.assertEqual(normalize_title(None), "")

    def test_normalize_doi(self):
        self.assertEqual(normalize_doi("https://doi.org/10.1056/NEJMoa2107038 "), "10.1056/nejmoa2107038")
        self.assertEqual(normalize_doi("doi: 10.1056/NEJMoa2107038"), "10.1056/nejmoa2107038")
        self.assertEqual(normalize_doi(None), "")

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_valid_match(self, mock_verify_pmid):
        mock_verify_pmid.return_value = {
            "valid": True,
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure with a Preserved Ejection Fraction",
            "doi": "10.1056/NEJMoa2107038"
        }

        citation = {
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure with a Preserved Ejection Fraction",
            "doi": "10.1056/NEJMoa2107038"
        }

        res = verify_citation(citation)
        self.assertEqual(res["status"], "verified")
        self.assertTrue(res["verified"])
        self.assertEqual(res["reason"], "match")

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_title_mismatch_rejection(self, mock_verify_pmid):
        mock_verify_pmid.return_value = {
            "valid": True,
            "pmid": "34449189",
            "title": "Real PubMed Title Here",
            "doi": "10.1056/NEJMoa2107038"
        }

        citation = {
            "pmid": "34449189",
            "title": "Fabricated Title Mismatch",
            "doi": "10.1056/NEJMoa2107038"
        }

        res = verify_citation(citation)
        self.assertEqual(res["status"], "rejected")
        self.assertFalse(res["verified"])
        self.assertEqual(res["reason"], "title_mismatch")
        self.assertIn("Başlık uyuşmazlığı nedeniyle reddedildi", res["error"])

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_doi_mismatch_rejection(self, mock_verify_pmid):
        mock_verify_pmid.return_value = {
            "valid": True,
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure",
            "doi": "10.1056/NEJMoa2107038"
        }

        citation = {
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure",
            "doi": "10.9999/wrong-doi"
        }

        res = verify_citation(citation)
        self.assertEqual(res["status"], "rejected")
        self.assertFalse(res["verified"])
        self.assertEqual(res["reason"], "doi_mismatch")
        self.assertIn("DOI uyuşmazlığı nedeniyle reddedildi", res["error"])

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_doi_missing_from_record_remains_unverified(self, mock_verify_pmid):
        mock_verify_pmid.return_value = {
            "valid": True,
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure",
            "doi": "",
        }

        result = verify_citation({
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure",
            "doi": "10.1056/NEJMoa2107038",
        })

        self.assertEqual(result["status"], "unverified")
        self.assertFalse(result["verified"])
        self.assertEqual(result["reason"], "doi_missing_from_pubmed_record")

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_api_failure_unverified(self, mock_verify_pmid):
        mock_verify_pmid.return_value = {
            "valid": False,
            "pmid": "34449189",
            "error": "Doğrulama sırasında hata oluştu: Connection timeout"
        }

        citation = {
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure"
        }

        res = verify_citation(citation)
        self.assertEqual(res["status"], "unverified")
        self.assertFalse(res["verified"])
        self.assertEqual(res["reason"], "api_failure")

    def test_verify_citation_invalid_pmid_rejection(self):
        res = verify_citation({"pmid": "abc"})
        self.assertEqual(res["status"], "rejected")
        self.assertEqual(res["reason"], "missing_or_invalid_pmid")

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_not_found_rejection(self, mock_verify_pmid):
        mock_verify_pmid.return_value = {
            "valid": False,
            "pmid": "999999999",
            "error": "PMID 999999999 PubMed veritabanında bulunamadı."
        }

        citation = {
            "pmid": "999999999",
            "title": "Non-existent Paper Title"
        }

        res = verify_citation(citation)
        self.assertEqual(res["status"], "rejected")
        self.assertFalse(res["verified"])
        self.assertEqual(res["reason"], "not_found")

    def test_verify_citation_auto_rejection_regression(self):
        """Regression test ensuring mismatched titles, DOIs, and non-existent PMIDs are strictly auto-rejected."""
        # 1. Invalid PMID non-numeric
        res_invalid_pmid = verify_citation({"pmid": "PMID12345XYZ", "title": "Some Title"})
        self.assertEqual(res_invalid_pmid["status"], "rejected")
        self.assertFalse(res_invalid_pmid["verified"])
        self.assertEqual(res_invalid_pmid["reason"], "missing_or_invalid_pmid")

        # 2. Empty or non-dict input
        res_empty = verify_citation(None)
        self.assertEqual(res_empty["status"], "rejected")
        self.assertFalse(res_empty["verified"])
        self.assertEqual(res_empty["reason"], "invalid_input")

    @patch("pubmed_client.verify_pmid")
    def test_verify_citation_mismatch_auto_rejection_regression(self, mock_verify_pmid):
        # Mock PMID lookup returns real article data
        mock_verify_pmid.return_value = {
            "valid": True,
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure with a Preserved Ejection Fraction",
            "doi": "10.1056/NEJMoa2107038"
        }

        # Case A: Title mismatch
        bad_title = verify_citation({
            "pmid": "34449189",
            "title": "Fabricated Title About Diabetes Insipidus",
            "doi": "10.1056/NEJMoa2107038"
        })
        self.assertEqual(bad_title["status"], "rejected")
        self.assertFalse(bad_title["verified"])
        self.assertEqual(bad_title["reason"], "title_mismatch")

        # Case B: DOI mismatch
        bad_doi = verify_citation({
            "pmid": "34449189",
            "title": "Empagliflozin in Heart Failure with a Preserved Ejection Fraction",
            "doi": "10.1000/fabricated-doi"
        })
        self.assertEqual(bad_doi["status"], "rejected")
        self.assertFalse(bad_doi["verified"])
        self.assertEqual(bad_doi["reason"], "doi_mismatch")

    @patch("requests.get")
    def test_verify_doi_crossref_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "message": {
                "DOI": "10.1056/NEJMoa2107038",
                "title": ["Empagliflozin Test Article"],
                "author": [{"given": "Stefan", "family": "Anker"}],
                "container-title": ["NEJM"],
                "published-print": {"date-parts": [[2021, 8, 27]]}
            }
        }
        mock_resp.raise_for_status.return_value = None

        # Also mock internal search_pubmed call inside verify_doi
        with patch("pubmed_client.search_pubmed") as mock_search:
            mock_search.return_value = {"articles": []}
            mock_get.return_value = mock_resp

            res = verify_doi("10.1056/NEJMoa2107038")
            self.assertTrue(res["valid"])
            self.assertEqual(res["doi"], "10.1056/NEJMoa2107038")
            self.assertEqual(res["title"], "Empagliflozin Test Article")
            sent_headers = mock_get.call_args.kwargs["headers"]
            self.assertNotIn("api_key", sent_headers)
            if ncbi_contact_email():
                self.assertIn(f"mailto:{ncbi_contact_email()}", sent_headers["User-Agent"])
            else:
                self.assertNotIn("mailto:", sent_headers["User-Agent"])

    def test_eutils_identity_uses_env_and_omits_empty_api_key(self):
        """Configured NCBI contact/key are sent; unset optional values are omitted."""
        with patch.dict(
            os.environ,
            {
                "NCBI_TOOL": "LabTool",
                "NCBI_EMAIL": "lab-contact@example.com",
                "NCBI_API_KEY": "  ",
            },
            clear=False,
        ):
            params = eutils_identity_params()
            self.assertEqual(params["tool"], "LabTool")
            self.assertEqual(params["email"], "lab-contact@example.com")
            self.assertNotIn("api_key", params)
            self.assertEqual(
                ncbi_request_headers()["User-Agent"],
                "LabTool/1.0 (mailto:lab-contact@example.com)",
            )

        with patch.dict(os.environ, {"NCBI_TOOL": "", "NCBI_EMAIL": "", "NCBI_API_KEY": ""}, clear=False):
            params = eutils_identity_params()
            self.assertEqual(params["tool"], "MedicalResearchAI")
            self.assertNotIn("email", params)
            self.assertNotIn("api_key", params)
            self.assertEqual(ncbi_request_headers()["User-Agent"], "MedicalResearchAI/1.0")

    @patch("requests.get")
    def test_search_pubmed_sends_tool_email_and_api_key(self, mock_get):
        """esearch and efetch both receive tool, email, and api_key."""
        mock_esearch_resp = MagicMock()
        mock_esearch_resp.json.return_value = {
            "esearchresult": {"count": "1", "idlist": ["34449189"]}
        }
        mock_esearch_resp.raise_for_status.return_value = None
        mock_efetch_resp = MagicMock()
        mock_efetch_resp.text = SAMPLE_PUBMED_XML
        mock_efetch_resp.raise_for_status.return_value = None
        mock_get.side_effect = [mock_esearch_resp, mock_efetch_resp]

        with patch.dict(
            os.environ,
            {
                "NCBI_TOOL": "LabTool",
                "NCBI_EMAIL": "lab-contact@example.com",
                "NCBI_API_KEY": "test-ncbi-key",
            },
            clear=False,
        ):
            res = search_pubmed("empagliflozin", max_results=1)

        self.assertEqual(res["articles"][0]["pmid"], "34449189")
        self.assertEqual(mock_get.call_count, 2)
        for call in mock_get.call_args_list:
            params = call.kwargs["params"]
            headers = call.kwargs["headers"]
            self.assertEqual(params["tool"], "LabTool")
            self.assertEqual(params["email"], "lab-contact@example.com")
            self.assertEqual(params["api_key"], "test-ncbi-key")
            self.assertEqual(headers["User-Agent"], "LabTool/1.0 (mailto:lab-contact@example.com)")


if __name__ == "__main__":
    unittest.main()
