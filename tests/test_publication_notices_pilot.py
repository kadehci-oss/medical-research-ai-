import pytest
from pubmed_client import parse_pubmed_xml

@pytest.mark.parametrize("kind,publication_type,expected", [
    ("", "Journal Article", "no_notice_found"),
    ("ErratumIn", "Journal Article", "review_required"),
    ("RetractionIn", "Journal Article", "retracted"),
    ("ExpressionOfConcernIn", "Journal Article", "review_required"),
    ("", "Retracted Publication", "retracted"),
    ("ErratumFor", "Published Erratum", "review_required"),
    ("RetractionOf", "Retraction of Publication", "review_required"),
])
def test_publication_status(kind, publication_type, expected):
    notice = f'<CommentsCorrectionsList><CommentsCorrections RefType="{kind}"><PMID>23456789</PMID></CommentsCorrections></CommentsCorrectionsList>' if kind else ""
    xml = f'<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>12345678</PMID><Article><ArticleTitle>Synthetic article</ArticleTitle><PublicationTypeList><PublicationType>{publication_type}</PublicationType></PublicationTypeList></Article>{notice}</MedlineCitation></PubmedArticle></PubmedArticleSet>'
    record = parse_pubmed_xml(xml)[0]
    assert record["publication_status"] == expected
    if kind in {"ErratumIn", "RetractionIn", "ExpressionOfConcernIn"}:
        assert record["publication_notices"] == [{"type": kind, "pmid": "23456789"}]
    else:
        assert record["publication_notices"] == []
