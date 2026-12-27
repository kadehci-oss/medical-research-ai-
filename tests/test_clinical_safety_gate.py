from unittest.mock import patch, MagicMock

import evidence_guards
import evidence_model
import report_generator
import report_verification as rv


def article(pmid="99123456", title="Synthetic trial", abstract="Treatment was associated with HR 0.50 (95% CI 0.30-0.80)."):
    return {"pmid": pmid, "title": title, "abstract": abstract,
            "publication_types": ["Randomized Controlled Trial"], "journal": "Synthetic",
            "authors": [], "pub_year": "2025"}


def test_filter_blocks_explicit_negatives_and_retractions():
    good, denied, unavailable, retracted, notice = [article(str(i)) for i in range(1, 6)]
    retracted["publication_types"].append("Retracted Publication")
    notice["pub_types"] = ["Retraction of Publication"]
    notice["publication_types"] = []
    eligible, excluded = evidence_guards.filter_eligible_articles(
        [good, denied, unavailable, retracted, notice],
        [{"status": x} for x in ["verified", "rejected", "unverified", "verified", "verified"]])
    assert [x["pmid"] for x in eligible] == ["1"]
    assert len(excluded) == 4


def test_canonical_source_replaces_untrusted_abstract_and_flags():
    source = article()
    canonical = article(abstract="No difference was reported.")
    eligible, _ = evidence_guards.filter_eligible_articles(
        [source], [{"status": "verified", "fetched_article": dict(canonical, valid=True)}])
    assert eligible[0]["abstract"] == canonical["abstract"]
    assert "0.50" not in eligible[0]["abstract"]
    wrong = dict(canonical, pmid="99999999", valid=True)
    assert not evidence_guards.filter_eligible_articles(
        [source], [{"status": "verified", "fetched_article": wrong}])[0]


def test_no_rejected_or_retracted_clinical_findings_rendered():
    for status, types in [
        ("rejected", ["Randomized Controlled Trial"]),
        ("verified", ["Randomized Controlled Trial", "Retracted Publication"]),
    ]:
        a = dict(article(), publication_types=types)
        audit = report_generator.perform_red_team_audit("Synthetic question", [a], [{"status": status}])
        report = report_generator.generate_rule_based_turkish_report("Synthetic question", [a], audit=audit)
        assert "Sonuç Bulunamadı" in report
        assert a["title"] not in report
        assert "0.50" not in report
        assert "Doğrulanmış Kaynakça" not in report


def test_mixed_report_does_not_render_rejected_article():
    good, bad = article("111", "Eligible study"), article("222", "Disallowed study")
    audit = report_generator.perform_red_team_audit(
        "Synthetic question", [good, bad], [{"status": "verified"}, {"status": "rejected"}])
    report = report_generator.generate_rule_based_turkish_report("Synthetic question", [good, bad], audit=audit)
    assert "Eligible study" in report
    assert "Disallowed study" not in report
    assert "1 kayıt" in report


def test_zero_source_or_citation_never_verifies_clinical_claim():
    assertion = "Tedavi mortaliteyi yüzde 90 azaltır. Tavsiye edilir."
    studies, _ = evidence_model.build_studies([article()])
    assert rv.verify_report(assertion, [])["status"] == rv.STATUS_FAIL
    assert rv.verify_report(assertion, studies)["status"] == rv.STATUS_FAIL
    empty = report_generator.generate_rule_based_turkish_report("Synthetic question", [])
    assert rv.verify_report(empty, [])["status"] == rv.STATUS_FAIL
    assert rv.verify_report(empty, studies)["status"] == rv.STATUS_FAIL
    assert rv.verify_report(empty + assertion, [])["status"] == rv.STATUS_FAIL
    # Smuggled assertion before the no-result heading must not be verified.
    assert rv.verify_report(empty.replace("\n---\n", "\n" + assertion + "\n---\n", 1), [])["status"] == rv.STATUS_FAIL


def test_llm_mutated_clinical_claim_always_uses_local_fallback():
    a = article()
    audit = report_generator.perform_red_team_audit("Synthetic question", [a], [{"status": "verified"}])
    local = report_generator.generate_rule_based_turkish_report("Synthetic question", [a], audit=audit)
    false_claim = "Tedavi mortaliteyi yüzde 90 azaltır (PMID: 99123456)."
    fake = MagicMock()
    fake.chat.completions.create.return_value.choices[0].message.content = local + "\n" + false_claim
    with patch("report_generator.OpenAI", return_value=fake):
        report = report_generator.generate_llm_turkish_report(
            "Synthetic question", [a], "test", audit=audit, allow_external_data_transfer=True)
    assert false_claim not in report
    assert "kural tabanlı rapor kullanıldı" in report
    assert "OpenAI'ye sorgu ve makale bilgileri gönderildi" in report
