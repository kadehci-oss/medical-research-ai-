from unittest.mock import MagicMock, patch

import pytest
from pubmed_client import normalize_doi, search_pubmed, verify_doi


@pytest.mark.parametrize("invalid", ["not-a-real-doi", "10.12/no", "10.1234/", "10.1234/a b", "10.1234/a\u00a0b", '10.1234/a" OR', "10.1234/../works", "https://doi.org/10.1234/a?foo=bar"])
@patch("pubmed_client._get_with_retry")
@patch("pubmed_client.search_pubmed")
def test_invalid_format_never_sent_to_services(search, get, invalid):
    assert normalize_doi(invalid) == ""
    assert not verify_doi(invalid)["valid"]
    search.assert_not_called()
    get.assert_not_called()


def response(doi=None, status=200):
    result = MagicMock(status_code=status)
    result.json.return_value = {"message": {"DOI": doi, "title": ["Fictional Test"]}}
    return result


@patch("pubmed_client.search_pubmed")
@patch("pubmed_client._get_with_retry")
def test_crossref_mismatched_doi_pubmed_mismatch_rejected(get, search):
    get.return_value = response("10.1234/wrong")
    search.return_value = {"articles": [{"doi": "10.1234/other", "pmid": "42"}]}
    assert not verify_doi("10.1234/right")["valid"]


@patch("pubmed_client.search_pubmed")
@patch("pubmed_client._get_with_retry")
def test_crossref_matching_doi_does_not_attach_wrong_pubmed_metadata(get, search):
    get.return_value = response("10.1234/RIGHT")
    search.return_value = {"articles": [{"doi": "10.1234/wrong", "pmid": "42", "abstract": "Wrong study"}]}
    result = verify_doi("https://doi.org/10.1234/right")
    assert result["valid"]
    assert result["pmid"] is None
    assert result["abstract"] != "Wrong study"


@patch("pubmed_client.search_pubmed")
@patch("pubmed_client._get_with_retry")
def test_fallback_requires_exact_doi_even_if_first_result_wrong(get, search):
    get.return_value = response(status=404)
    search.return_value = {"articles": [{"doi": "10.1234/wrong", "pmid": "41"}, {"doi": "10.1234/RIGHT", "pmid": "42"}]}
    assert verify_doi("doi: 10.1234/right")["pmid"] == "42"


@patch("pubmed_client.search_pubmed")
@patch("pubmed_client._get_with_retry")
def test_crossref_url_special_chars_escaped(get, search):
    get.return_value = response("10.1234/a?b#c")
    search.return_value = {"articles": []}
    assert verify_doi("https://doi.org/10.1234/a%3Fb%23c")["valid"]
    assert get.call_args.args[0].endswith("10.1234/a%3Fb%23c")


@patch("pubmed_client._get_with_retry")
@pytest.mark.parametrize("actual", [[], ["101"], ["101", "999"]])
def test_missing_or_unrequested_fetched_records_do_not_mark_complete(get, actual):
    esearch = MagicMock()
    esearch.json.return_value = {"esearchresult": {"count": "2", "idlist": ["101", "102"]}}
    efetch = MagicMock()
    efetch.text = "<PubmedArticleSet>" + "".join(f"<PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article><ArticleTitle>Fictional</ArticleTitle></Article></MedlineCitation></PubmedArticle>" for pmid in actual) + "</PubmedArticleSet>"
    get.side_effect = [esearch, efetch]
    result = search_pubmed("fictional trial")
    assert result["pagination"]["complete_result_set"] is False
    assert result["pagination"]["missing_record_count"] >= 1
    assert "999" not in [article["pmid"] for article in result["articles"]]


@patch("pubmed_client.search_pubmed")
@patch("pubmed_client._get_with_retry")
def test_upstream_unavailable_is_not_doi_not_found(get, search):
    get.return_value = response(status=503)
    search.return_value = {"articles": [], "error": "service unavailable"}
    assert verify_doi("10.1234/fictional")["reason"] == "upstream_error"
    search.assert_called_once()


@patch("pubmed_client.search_pubmed")
@patch("pubmed_client._get_with_retry")
def test_completed_unmatched_doi_is_not_found(get, search):
    get.return_value = response(status=404)
    search.return_value = {"articles": [], "pagination": {"complete_result_set": True}}
    assert verify_doi("10.1234/fictional")["reason"] == "not_found"
