"""Offline checks. Source text comes from the project's recorded PubMed fixtures."""
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from streamlit.testing.v1 import AppTest

import source_review as sr


@pytest.fixture
def records(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "validation/pubmed_records_multispecialty.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    monkeypatch.setattr(sr.pubmed_client, "verify_pmid",
                        lambda pid: dict(next(row for row in rows if row["pmid"] == pid), valid=True))
    monkeypatch.delenv("MRAI_ENABLE_REVIEW", raising=False)
    return rows


@pytest.fixture
def packet(records):
    rows, failures = sr.retrieve(records[:1] * 2, "empagliflozin secretword")
    assert not failures and len(rows) == 1
    assert "secretword" not in sr.prompt(rows)
    assert set(rows[0]) == {"pmid", "title", "passages"}
    return rows


def answer(packet):
    return {"pmid": packet[0]["pmid"], "quote": packet[0]["passages"][0], "claim": "Örnek yorum"}


def test_quote_is_bound_to_source(records, packet):
    item = answer(packet)
    for change, label in [({}, "Alıntı eşleşti"), ({"quote": item["quote"] + "!"}, "eşleşmedi"),
                          ({"pmid": records[1]["pmid"]}, "paketinde yok"),
                          ({"claim": "doi: ek atıf"}, "ek atıf")]:
        row = sr.audit(json.dumps([{**item, **change}]), packet)["checks"][0]
        assert label in row["status"]
        assert bool(row["claim"]) == (not change)


@pytest.mark.parametrize("raw", ["", "[]", "null", "oops", "[{}]", "[1]", "[[1]]", "x" * 24001])
def test_never_pass_empty_or_invalid(raw, packet):
    assert "error" in sr.audit(raw, packet)


def test_recheck_title_retraction_and_api_failure(records, monkeypatch):
    row = records[0]
    term = "empagliflozin"
    assert sr.retrieve([row], "zzzzzzz") == ([], [])
    assert not sr.retrieve([dict(row, title="Wrong")], term)[0]
    for fresh in [dict(row, publication_types=["Retracted Publication"], valid=True),
                  dict(row, abstract="", valid=True), {"valid": False, "error": "timeout"}]:
        monkeypatch.setattr(sr.pubmed_client, "verify_pmid", lambda _: fresh)
        assert sr.retrieve([row], term) == ([], [row["pmid"]])


@pytest.mark.parametrize("name", sr.PROVIDERS)
def test_gates_transport_and_response(name, packet, monkeypatch):
    prefix, _, url = sr.PROVIDERS[name]
    fake = Mock()
    monkeypatch.setattr(sr.requests, "post", fake)
    monkeypatch.delenv(prefix + "_API_KEY", raising=False)
    assert "error" in sr.review(name, packet, confirmed=True)
    monkeypatch.setenv(prefix + "_API_KEY", "test-only")
    assert "error" in sr.review(name, packet, confirmed=True)
    monkeypatch.setenv("MRAI_ENABLE_REVIEW", "1")
    assert "error" in sr.review(name, packet)
    assert "error" in sr.review(name, [], confirmed=True)
    fake.assert_not_called()
    raw = json.dumps([answer(packet)])
    part = {"type": "text", "text": raw}
    data = {"Grok": {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": raw}]}]},
            "Gemini": {"status": "completed", "steps": [{"type": "model_output", "content": [part]}]},
            "Claude": {"stop_reason": "end_turn", "content": [part]}}[name]
    fake.return_value.status_code = 200
    fake.return_value.json.return_value = data
    assert sr.review(name, packet, confirmed=True)["checks"][0]["status"] == "Alıntı eşleşti"
    args, kw = fake.call_args
    assert args == (url,) and not kw["allow_redirects"] and kw["timeout"]
    assert "test-only" not in str(kw["json"]) and "secretword" not in str(kw["json"])
    assert sr.prompt(packet) in (kw["json"]["messages"][0]["content"] if name == "Claude"
                                 else kw["json"]["input"])
    fake.return_value.status_code = 429
    assert "429" in sr.review(name, packet, confirmed=True)["error"]
    fake.side_effect = requests.Timeout("test-only")
    result = sr.review(name, packet, confirmed=True)
    assert "error" in result and "test-only" not in str(result)


def test_panel_manual_and_context_reset(records, packet, monkeypatch):
    post = Mock()
    monkeypatch.setattr(sr.requests, "post", post)
    app = AppTest.from_string("from review_panel import render_review\nrender_review()", default_timeout=12)
    app.session_state["search_results"] = {"articles": records[:1]}
    app.session_state["active_query"] = "empagliflozin"
    app.run()
    app.button[0].click().run()
    assert not app.exception
    assert [a.label for a in app.text_area] == list(sr.PROVIDERS)
    app.text_area[0].set_value(json.dumps([answer(packet)]))
    app.button[1].click().run()
    assert any("Alıntı eşleşti" in t.value for t in app.text)
    app.session_state["active_query"] = "changed"
    app.run()
    assert not app.text_area and not app.exception
    post.assert_not_called()


def test_remote_panel_selected_only_and_no_repeat(records, monkeypatch):
    monkeypatch.setenv("MRAI_ENABLE_REVIEW", "1")
    for prefix, _, _ in sr.PROVIDERS.values():
        monkeypatch.setenv(prefix + "_API_KEY", "test-only")
    request = Mock(return_value={"error": "Deneme"})
    monkeypatch.setattr(sr, "review", request)
    app = AppTest.from_string("from review_panel import render_review\nrender_review()", default_timeout=12)
    app.session_state["search_results"] = {"articles": records[:1]}
    app.session_state["active_query"] = "empagliflozin"
    app.run()
    app.button[0].click().run()
    app.multiselect[0].select("Gemini").run()
    app.button[-1].click().run()
    request.assert_not_called()
    app.checkbox[0].check()
    app.button[-1].click().run()
    app.run()
    assert not app.exception
    request.assert_called_once()
    assert request.call_args.args[0] == "Gemini"
    assert request.call_args.kwargs == {"confirmed": True}
