from fastapi import FastAPI, Query, HTTPException, Body
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field

from pubmed_client import (
    build_author_search_query,
    search_pubmed,
    verify_pmid,
    verify_doi,
    verify_citation,
)
from privacy_guard import validate_research_query
from evidence_guards import retraction_status  # [mrai-fixes]
from universal_evidence_engine import UniversalEvidenceEngine, run_universal_evidence_search, generate_universal_evidence_synthesis
from report_generator import (
    generate_turkish_evidence_report,
    perform_red_team_audit,
    generate_evidence_table_html,
    generate_html_report,
    extract_pico,
    extract_article_clinical_details,
    assess_risk_of_bias,
    validate_clinical_report_quality,
    apply_structured_sample_size,
)

app = FastAPI(
    title="Medical Research AI API",
    description="PubMed tabanlı klinik araştırma prototipi. Kayıt/özet tabanlıdır; uzman hekim tarafından klinik doğrulaması yapılmamıştır.",
    version="1.2.0"
)


class ArticleCitation(BaseModel):
    pmid: str = Field(..., min_length=1, max_length=20, description="PubMed PMID")
    title: Optional[str] = Field(None, max_length=1000, description="Optional title checked against PubMed")
    doi: Optional[str] = Field(None, max_length=256, description="Optional DOI checked against PubMed")


class ReportRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500, description="The clinical search query or medical topic")
    articles: List[ArticleCitation] = Field(
        ..., min_length=1, max_length=50,
        description="PMID references only; each is re-fetched from PubMed and only canonical PubMed metadata is used",
    )
    api_key: Optional[str] = Field(None, max_length=512, description="Optional OpenAI key; do not send patient-identifying data")
    use_llm: bool = Field(
        False,
        description="If true, the query and PubMed article metadata/abstracts are sent to OpenAI for synthesis.",
    )
    llm_data_transfer_confirmed: bool = Field(
        False,
        description="Confirm that the query contains no patient-identifying or confidential health data and may be sent with PubMed metadata/abstracts to OpenAI.",
    )
    model: str = Field("gpt-4o-mini", max_length=64, description="OpenAI model to use if use_llm is True")
    search_date: Optional[str] = Field(None, max_length=10, description="Date the source search was run, YYYY-MM-DD")


def _require_llm_transfer_confirmation(req: ReportRequest) -> None:
    if req.use_llm and not req.llm_data_transfer_confirmed:
        raise HTTPException(
            status_code=422,
            detail="OpenAI sentezi için sorgu ve PubMed verilerinin OpenAI'ye gönderileceğini ve hasta kimliği/gizli sağlık verisi içermediğini açıkça onaylayın.",
        )


def _require_research_query(query: str) -> None:
    try:
        validate_research_query(query)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _load_verified_articles(citations: List[ArticleCitation]):
    """Fetch canonical PubMed metadata and reject mismatched or unverifiable citations."""
    articles: List[Dict[str, Any]] = []
    verification_results: List[Dict[str, Any]] = []
    seen_pmids = set()

    for citation in citations:
        payload = citation.model_dump(exclude_none=True)
        pmid = str(payload.get("pmid", "")).strip().lower().removeprefix("pmid:").strip()
        if not pmid.isascii() or not pmid.isdigit() or not 1 <= len(pmid) <= 9 or pmid.startswith("0"):
            raise HTTPException(
                status_code=422,
                detail={"reason": "invalid_pmid", "message": "PMID must contain 1–9 ASCII digits."},
            )
        if pmid in seen_pmids:
            raise HTTPException(
                status_code=422,
                detail={"pmid": pmid, "reason": "duplicate_pmid", "message": "Duplicate PMIDs are not accepted."},
            )

        result = verify_citation(payload)
        status = result.get("status")
        if status != "verified":
            raise HTTPException(
                status_code=502 if status == "unverified" else 422,
                detail={
                    "pmid": pmid,
                    "reason": result.get("reason", "verification_failed"),
                    "message": result.get("error", "Citation could not be verified against PubMed."),
                },
            )

        fetched = result.get("fetched_article") or {}
        if not fetched.get("valid") or str(fetched.get("pmid", "")) != pmid:
            raise HTTPException(
                status_code=502,
                detail={"pmid": pmid, "reason": "missing_canonical_record", "message": "PubMed did not return canonical article metadata."},
            )

        if retraction_status(fetched) == "retracted":  # [mrai-fixes B9]
            raise HTTPException(
                status_code=422,
                detail={
                    "pmid": pmid,
                    "reason": "retracted",
                    "message": "Bu makale PubMed'de geri çekilmiş (Retracted Publication) olarak işaretli; rapora alınmadı.",
                },
            )
        seen_pmids.add(pmid)
        verification_results.append(result)
        articles.append({key: value for key, value in fetched.items() if key != "valid"})

    return articles, verification_results


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "Medical Research AI API"}


@app.get("/api/search")
def api_search_pubmed(
    query: str = Query(..., min_length=1, max_length=2000, description="Clinical query or medical term"),
    max_results: int = Query(10, ge=1, le=50, description="Max results to return"),
    retstart: int = Query(0, ge=0, le=9999, description="Zero-based PubMed result offset (single-query retrieval window: 10,000 IDs)"),
    sort: Literal["relevance", "pub_date"] = Query("relevance", description="Sort order: relevance or pub_date"),
    publication_type: Optional[str] = Query("Tümü", max_length=100, description="Filter by publication type"),
    start_year: Optional[int] = Query(None, ge=1800, le=2100, description="Start publication year"),
    end_year: Optional[int] = Query(None, ge=1800, le=2100, description="End publication year")
):
    if start_year is not None and end_year is not None and start_year > end_year:
        raise HTTPException(status_code=422, detail="start_year end_year değerinden büyük olamaz.")
    _require_research_query(query)
    result = search_pubmed(
        query=query,
        max_results=max_results,
        retstart=retstart,
        sort=sort,
        publication_type=publication_type,
        start_year=start_year,
        end_year=end_year
    )
    if "error" in result and not result.get("articles"):
        raise HTTPException(
            status_code=502,
            detail="PubMed araması tamamlanamadı. Sorgu biçimini kontrol edin veya daha sonra tekrar deneyin.",
        )
    return result


@app.get("/api/search/author")
def api_search_author(
    first_name: str = Query(..., min_length=1, max_length=100, description="Researcher's first name"),
    last_name: str = Query(..., min_length=1, max_length=100, description="Researcher's last name"),
    max_results: int = Query(10, ge=1, le=50, description="Max results to return"),
    retstart: int = Query(0, ge=0, le=9999, description="Zero-based PubMed result offset"),
    sort: Literal["relevance", "pub_date"] = Query("relevance", description="Sort order: relevance or pub_date"),
    publication_type: Optional[str] = Query("Tümü", max_length=100, description="Filter by publication type"),
    start_year: Optional[int] = Query(None, ge=1800, le=2100, description="Start publication year"),
    end_year: Optional[int] = Query(None, ge=1800, le=2100, description="End publication year"),
):
    """Search PubMed by a researcher's first and last name using the FAU field."""
    try:
        query = build_author_search_query(first_name, last_name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if start_year is not None and end_year is not None and start_year > end_year:
        raise HTTPException(status_code=422, detail="start_year end_year değerinden büyük olamaz.")
    result = search_pubmed(
        query=query,
        max_results=max_results,
        retstart=retstart,
        sort=sort,
        publication_type=publication_type,
        start_year=start_year,
        end_year=end_year,
    )
    if "error" in result and not result.get("articles"):
        raise HTTPException(
            status_code=502,
            detail="PubMed araması tamamlanamadı. Sorgu biçimini kontrol edin veya daha sonra tekrar deneyin.",
        )
    return result


@app.get("/api/verify/pmid/{pmid}")
def api_verify_pmid(pmid: str):
    result = verify_pmid(pmid)
    if not result.get("valid"):
        status_code = 502 if result.get("reason") == "upstream_error" else 404
        raise HTTPException(status_code=status_code, detail=result.get("error", "PMID not found or invalid"))
    return result


@app.get("/api/verify/doi/{doi:path}")
def api_verify_doi(doi: str):
    result = verify_doi(doi)
    if not result.get("valid"):
        raise HTTPException(status_code=502 if result.get("reason") == "upstream_error" else 404, detail=result.get("error", "DOI not found or invalid"))
    return result


@app.post("/api/verify/citation")
def api_verify_citation(citation: Dict[str, Any] = Body(...)):
    """
    Independently verifies a citation payload by re-fetching PMID from NCBI PubMed
    and comparing normalized title and DOI values. Rejects mismatches and reports API failures as unverified.
    """
    return verify_citation(citation)


def _synthesize_verified_report(req: ReportRequest):
    """A single source gate and report release gate for both API routes."""
    _require_research_query(req.query)
    _require_llm_transfer_confirmation(req)
    articles, verification_results = _load_verified_articles(req.articles)
    result = generate_universal_evidence_synthesis(
        query=req.query,
        articles=articles,
        api_key=req.api_key,
        use_llm=req.use_llm,
        allow_external_data_transfer=req.llm_data_transfer_confirmed,
        model=req.model,
        search_metadata={"search_date": req.search_date, "query": req.query, "total_count": None},
        verification_results=verification_results,
    )
    if not isinstance(result, dict) or result.get("status") != "success":
        status = result.get("status") if isinstance(result, dict) else None
        detail = result.get("error") if isinstance(result, dict) else None
        raise HTTPException(
            status_code=422 if status == "no_eligible_evidence" else 500,
            detail=detail or "Sentez tamamlanamadı. Lütfen daha sonra tekrar deneyin.",
        )
    return result


@app.post("/api/report")
def api_generate_report(req: ReportRequest):
    result = _synthesize_verified_report(req)
    articles = result.get("eligible_articles", [])
    # Keep the legacy keys but use exactly the approved source set and report.
    return {
        **result,
        "report": result.get("report_markdown"),
        "html_report": result.get("report_html"),
        "risk_of_bias": [assess_risk_of_bias(art) for art in articles],
        "article_clinical_details": [
            apply_structured_sample_size(extract_article_clinical_details(art, req.query), art)
            for art in articles
        ],
    }


@app.post("/api/universal_engine/synthesize")
def api_universal_engine_synthesize(req: ReportRequest):
    """Return only report artifacts which passed common source and output gates."""
    return _synthesize_verified_report(req)
