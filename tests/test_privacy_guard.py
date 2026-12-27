from unittest.mock import patch

import pytest
from privacy_guard import validate_research_query, PRIVACY_ERROR
from pubmed_client import search_pubmed


@pytest.mark.parametrize("query", ["Hasta adı: Kurgusal Örnek", "hasta soyadı = Kurgu", "T.C. Kimlik No: 00000000000", "TCKN: 00000000000", "example@example.invalid", "telefon: 000 000 0000", "+90 500 000 00 00", "patient ID: synthetic", "protokol no: 12345"])
def test_rejects_obvious_identifiers_without_echo(query):
    with pytest.raises(ValueError) as exc:
        validate_research_query(query)
    assert str(exc.value) == PRIVACY_ERROR
    assert query not in str(exc.value)


@pytest.mark.parametrize("query", ['"Kurgusal Örnek"[FAU]', 'Smith J[AU]', 'hasta yaşı 45 ve kronik sinüzit', '10.1234/01234567890[AID]', 'randomized trial 12345678[PMID]'])
def test_non_identifying_research_queries_preserved(query):
    assert validate_research_query(query) == query


@patch("pubmed_client._get_with_retry")
def test_direct_pubmed_call_blocks_before_network(get):
    result = search_pubmed("hasta adı: Kurgusal Örnek")
    get.assert_not_called()
    assert result["error"] == PRIVACY_ERROR
    assert result["query"] == ""
    assert result["pagination"]["complete_result_set"] is False


@pytest.mark.parametrize("invalid", ["00000000000", "１２３", "1234567890", "pmid:1pmid:2"])
def test_invalid_pmid_never_sent_or_echoed(invalid):
    from unittest.mock import patch
    from pubmed_client import verify_pmid, verify_citation
    with patch("pubmed_client._get_with_retry") as get:
        assert verify_pmid(invalid)["pmid"] == ""
        assert verify_citation({"pmid": invalid})["pmid"] == ""
        get.assert_not_called()
