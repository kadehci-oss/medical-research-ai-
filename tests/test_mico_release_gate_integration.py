"""Offline release-gate regressions. Every article and model output is synthetic."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

import api
import pubmed_client
import report_generator as rg
from universal_evidence_engine import UniversalEvidenceEngine

QUERY = "Synthetic trial of intervention A"
BAD = "UNSUPPORTED_MICO_SENTENCE: Intervention A eliminates every adverse event."
ARTICLE = {
    "pmid": "90000001",
    "title": "Synthetic clinical trial of intervention A",
    "authors": ["Synthetic Author"],
    "journal": "Synthetic Journal",
    "pub_year": "2024",
    "publication_types": ["Randomized Controlled Trial", "Journal Article"],
    "abstract": "We randomly assigned 40 participants to intervention A or placebo. Follow-up lasted 12 weeks.",
    "doi": "10.9999/synthetic-a",
    "pubmed_url": "https://pubmed.ncbi.nlm.nih.gov/90000001/",
    "doi_url": "https://doi.org/10.9999/synthetic-a",
}
EXPORT_FIELDS = (
    "report_markdown", "report_html", "report_markdown_export",
    "structured_evidence_json", "cross_comparison",
)


def canonical(article=ARTICLE):
    return {
        "status": "verified",
        "verified": True,
        "pmid": article["pmid"],
        "reason": "match",
        "fetched_article": dict(article, valid=True),
    }


@pytest.fixture(autouse=True)
def prohibit_network(monkeypatch):
    """Fail rather than contact PubMed, Crossref or OpenAI by accident."""
    def forbidden(*args, **kwargs):
        pytest.fail("external HTTP call attempted in offline release-gate test")
    monkeypatch.setattr("requests.sessions.Session.request", forbidden)
    monkeypatch.setattr(rg, "OpenAI", forbidden)


def test_engine_never_exports_retracted_rejected_or_unverified_records(monkeypatch):
    rejected = dict(ARTICLE, pmid="90000002", title="SYNTHETIC_REJECTED_RECORD")
    retracted = dict(ARTICLE, pmid="90000003", title="SYNTHETIC_RETRACTED_RECORD",
                     publication_types=["Retracted Publication"])
    unverified = dict(ARTICLE, pmid="90000004", title="SYNTHETIC_UNVERIFIED_RECORD")
    records = [rejected, retracted, unverified]
    results = [
        {"status": "rejected", "verified": False, "pmid": rejected["pmid"], "reason": "doi_mismatch"},
        canonical(retracted),
        {"status": "unverified", "verified": False, "pmid": unverified["pmid"], "reason": "api_failure"},
    ]
    generate = Mock(side_effect=AssertionError("ineligible evidence reached clinical generation"))
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", generate)
    result = UniversalEvidenceEngine().generate_synthesis_report(QUERY, records, verification_results=results)
    assert result["status"] == "no_eligible_evidence"
    assert not result.get("report_html")
    assert not result.get("report_markdown_export")
    assert not result.get("structured_evidence_json")
    assert not result.get("cross_comparison")
    assert all(record["title"] not in (result.get("report_markdown") or "") for record in records)
    generate.assert_not_called()


@pytest.mark.parametrize("malformed", [
    BAD,
    "\n".join(rg.MANDATORY_CLINICAL_REPORT_SECTIONS) + "\n" + BAD + "\n" +
    rg.EXPERT_PHYSICIAN_REVIEW_LINE + "\nGRADE Değerlendirilmedi (Not Assessed)\nabstract",
    "kriterlere uygun makale bulunamamıştır\n" + BAD + "\n" + rg.EXPERT_PHYSICIAN_REVIEW_LINE,
])
def test_engine_quarantines_malformed_generation(monkeypatch, malformed):
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", Mock(return_value=malformed))
    result = UniversalEvidenceEngine().generate_synthesis_report(
        QUERY, [ARTICLE], verification_results=[canonical()]
    )
    assert result["status"] == "quarantined"
    assert all(not result.get(field) or BAD not in str(result[field]) for field in EXPORT_FIELDS)
    assert not result.get("report_markdown_export")
    assert not result.get("report_html")
    assert not result.get("structured_evidence_json")


@pytest.mark.parametrize("include_citation", [False, True])
def test_llm_unsubstantiated_claim_cannot_pass_with_or_without_valid_pmid(monkeypatch, include_citation):
    forged = "\n".join(rg.MANDATORY_CLINICAL_REPORT_SECTIONS)
    forged += "\n" + BAD + (f" PMID: {ARTICLE['pmid']}" if include_citation else "")
    forged += "\n" + rg.EXPERT_PHYSICIAN_REVIEW_LINE + "\nGRADE Değerlendirilmedi (Not Assessed)\nabstract"
    fake_model = Mock()
    fake_model.return_value.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=forged))]
    )
    monkeypatch.setattr(rg, "OpenAI", fake_model)
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    audit = rg.perform_red_team_audit(QUERY, [ARTICLE], verification_results=[canonical()])
    report = rg.generate_turkish_evidence_report(
        QUERY, [ARTICLE], audit=audit, use_llm=True, api_key="synthetic-test-key",
        allow_external_data_transfer=True,
    )
    assert BAD not in report
    assert rg.EXPERT_PHYSICIAN_REVIEW_LINE in report


@pytest.mark.parametrize("route", ["/api/report", "/api/universal_engine/synthesize"])
def test_api_does_not_return_or_render_invalid_report(monkeypatch, route):
    monkeypatch.setattr(api, "verify_citation", Mock(return_value=canonical()))
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", Mock(return_value=BAD))
    # Legacy routes may use direct imports; patch both boundaries.
    if hasattr(api, "generate_turkish_evidence_report"):
        monkeypatch.setattr(api, "generate_turkish_evidence_report", Mock(return_value=BAD))
    response = TestClient(api.app).post(route, json={"query": QUERY, "articles": [{"pmid": ARTICLE["pmid"]}]})
    assert response.status_code == 500
    assert BAD not in response.text
    assert not ({"report", "html_report", "report_markdown_export"} & response.json().keys())


@pytest.mark.parametrize("route", ["/api/report", "/api/universal_engine/synthesize"])
def test_api_rejects_doi_mismatch_from_canonical_record_before_synthesis(monkeypatch, route):
    monkeypatch.setattr(pubmed_client, "verify_pmid", Mock(return_value=dict(ARTICLE, valid=True)))
    # Real verification function, with only the record fetch mocked.
    generate = Mock(side_effect=AssertionError("DOI mismatch reached synthesis"))
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", generate)
    response = TestClient(api.app).post(
        route, json={"query": QUERY, "articles": [
            {"pmid": ARTICLE["pmid"], "doi": "10.9999/other-synthetic-record"}
        ]}
    )
    assert response.status_code == 422
    assert response.json()["detail"]["reason"] == "doi_mismatch"
    generate.assert_not_called()


def test_streamlit_rejected_generation_never_becomes_report_or_download(monkeypatch):
    monkeypatch.setattr("pubmed_client.search_pubmed", Mock(return_value={
        "articles": [ARTICLE], "total_count": 321, "query": QUERY, "search_date": "2024-01-01",
    }))
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", Mock(return_value=BAD))
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    at.run()
    at.text_input[0].input(QUERY)
    next(button for button in at.button if "Ara" in button.label).click().run()
    next(button for button in at.button if "Türkçe Kanıt Raporu" in button.label).click().run()
    assert not at.exception
    assert at.error
    for key in ("generated_report", "generated_html_report", "generated_report_export", "generated_structured_json"):
        assert key not in at.session_state
    assert not any(BAD in str(item.value) for item in at.markdown)
    assert not at.get("download_button")


def test_unsupplied_search_total_is_not_manufactured_from_selected_record_count(monkeypatch):
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    audit = rg.perform_red_team_audit(QUERY, [ARTICLE], verification_results=[canonical()])
    report = rg.generate_turkish_evidence_report(QUERY, [ARTICLE], audit=audit)
    assert "toplam eşleşme **1** idi" not in report


def test_doi_verification_never_accepts_unrelated_crossref_or_pubmed_records(monkeypatch):
    wrong = dict(ARTICLE, doi="10.9999/other-synthetic-record")
    crossref = Mock(status_code=200)
    crossref.json.return_value = {"message": {"DOI": wrong["doi"], "title": [wrong["title"]]}}
    monkeypatch.setattr(pubmed_client, "_get_with_retry", Mock(return_value=crossref))
    monkeypatch.setattr(pubmed_client, "search_pubmed", Mock(return_value={"articles": [wrong]}))
    result = pubmed_client.verify_doi(ARTICLE["doi"])
    assert result["valid"] is False
    assert result["reason"] == "upstream_error"  # mismatched 200 is not a confirmed absence
    response = TestClient(api.app).get("/api/verify/doi/" + ARTICLE["doi"])
    assert response.status_code == 502


def test_engine_good_source_set_can_succeed_and_preserves_true_search_count(monkeypatch):
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    result = UniversalEvidenceEngine().generate_synthesis_report(
        QUERY, [ARTICLE], search_metadata={"total_count": 321, "query": QUERY},
        verification_results=[canonical()],
    )
    assert result["status"] == "success", result.get("report_verification")
    assert result["quality_control"]["valid"]
    assert ARTICLE["pmid"] in result["report_markdown"]
    assert result["report_html"]
    assert result["report_markdown_export"]
    assert result["structured_evidence_json"]
    assert "321" in result["report_markdown"]
    assert "toplam eşleşme **1** idi" not in result["report_markdown"]


def test_mixed_evidence_keeps_only_verified_canonical_content_in_clinical_exports(monkeypatch):
    tampered = dict(ARTICLE, abstract="SYNTHETIC_UNTRUSTED_ABSTRACT")
    rejected = dict(ARTICLE, pmid="90000002", title="SYNTHETIC_REJECTED_RECORD")
    results = [
        canonical(),
        {"status": "rejected", "verified": False, "pmid": rejected["pmid"], "reason": "doi_mismatch"},
    ]
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    result = UniversalEvidenceEngine().generate_synthesis_report(
        QUERY, [tampered, rejected], verification_results=results
    )
    assert result["status"] == "success", result.get("report_verification")
    assert len(result["eligible_articles"]) == 1
    assert result["eligible_articles"][0]["abstract"] == ARTICLE["abstract"]
    for field in EXPORT_FIELDS:
        content = str(result[field])
        assert "SYNTHETIC_REJECTED_RECORD" not in content
        assert "SYNTHETIC_UNTRUSTED_ABSTRACT" not in content
        assert rejected["pmid"] not in content


@pytest.mark.parametrize("route", ["/api/report", "/api/universal_engine/synthesize"])
def test_api_retracted_record_does_not_reach_generator(monkeypatch, route):
    record = dict(ARTICLE, publication_types=["Retracted Publication"])
    monkeypatch.setattr(pubmed_client, "verify_pmid", Mock(return_value=dict(record, valid=True)))
    generate = Mock(side_effect=AssertionError("retracted record reached clinical generation"))
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", generate)
    response = TestClient(api.app).post(route, json={"query": QUERY, "articles": [{"pmid": ARTICLE["pmid"]}]})
    assert response.status_code == 422
    generate.assert_not_called()


def test_streamlit_report_uses_retrieval_count_not_selected_article_count(monkeypatch):
    monkeypatch.setattr("pubmed_client.search_pubmed", Mock(return_value={
        "articles": [ARTICLE], "total_count": 321, "query": QUERY, "search_date": "2024-01-01",
    }))
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    at.run()
    at.text_input[0].input(QUERY)
    next(button for button in at.button if "Ara" in button.label).click().run()
    next(button for button in at.button if "Türkçe Kanıt Raporu" in button.label).click().run()
    assert not at.exception
    report = at.session_state["generated_report"]
    assert "321" in report
    assert "toplam eşleşme **1** idi" not in report


def test_engine_fails_closed_if_verification_claim_lacks_canonical_source(monkeypatch):
    generate = Mock(side_effect=AssertionError("no canonical source reached synthesis"))
    monkeypatch.setattr(rg, "generate_turkish_evidence_report", generate)
    verification = {"status": "verified", "verified": True, "pmid": ARTICLE["pmid"], "reason": "match"}
    result = UniversalEvidenceEngine().generate_synthesis_report(
        QUERY, [ARTICLE], verification_results=[verification]
    )
    assert result["status"] == "no_eligible_evidence"
    assert not result.get("report_html")
    generate.assert_not_called()


@pytest.mark.parametrize("route", ["/api/report", "/api/universal_engine/synthesize"])
def test_api_verified_record_count_is_not_presented_as_search_total(monkeypatch, route):
    monkeypatch.setattr(api, "verify_citation", Mock(return_value=canonical()))
    monkeypatch.setattr(rg, "verify_citation", Mock(return_value=canonical()))
    response = TestClient(api.app).post(route, json={"query": QUERY, "articles": [{"pmid": ARTICLE["pmid"]}]})
    assert response.status_code == 200, response.text
    report = response.json()["report_markdown"]
    assert ARTICLE["pmid"] in report
    assert "toplam eşleşme **1** idi" not in report


def test_streamlit_source_refresh_invalidates_prior_pdf_markdown_and_structured_exports(monkeypatch):
    monkeypatch.setattr("pubmed_client.search_pubmed", Mock(return_value={
        "articles": [ARTICLE], "total_count": 321, "query": QUERY, "search_date": "2024-01-01",
    }))
    verify = Mock(return_value=canonical())
    monkeypatch.setattr(rg, "verify_citation", verify)
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20)
    at.run()
    at.text_input[0].input(QUERY)
    next(button for button in at.button if "Ara" in button.label).click().run()
    next(button for button in at.button if "Türkçe Kanıt Raporu" in button.label).click().run()
    assert not at.exception
    assert at.session_state["generated_report"]
    assert at.session_state["generated_html_report"]
    assert at.get("download_button")

    # The same canonical PMID is subsequently marked as retracted by PubMed.
    verify.return_value = canonical(dict(ARTICLE, publication_types=["Retracted Publication"]))
    next(button for button in at.button if "Kaynak doğrulamasını yenile" in button.label).click().run()
    assert not at.exception
    for key in ("generated_report", "generated_html_report", "generated_report_export",
                "generated_structured_json", "generated_report_verification", "generated_cross_comp"):
        assert key not in at.session_state
    assert not at.get("download_button")
    assert next(button for button in at.button if "Türkçe Kanıt Raporu" in button.label).disabled
