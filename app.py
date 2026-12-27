import os
import re
import time
import streamlit as st
import pandas as pd
from privacy_guard import validate_research_query
from evidence_guards import filter_eligible_articles, retraction_status
from pubmed_client import build_author_search_query, verify_pmid, verify_doi, verify_citation
from universal_evidence_engine import UniversalEvidenceEngine, require_canonical_verification
import evidence_model
import report_verification
from question_framework import select_question_framework
from version import APP_VERSION, APP_VERSION_NOTE
import datetime
from report_generator import _is_turkish_query

_CURRENT_YEAR = datetime.date.today().year
from report_generator import (
    generate_turkish_evidence_report,
    generate_evidence_table_html,
    generate_html_report,
    perform_red_team_audit,
    classify_study_design,
    extract_pico,
    extract_article_clinical_details,
    assess_risk_of_bias,
    display_bias_rating,
    display_bias_tool,
    validate_clinical_report_quality,
)

def _render_specialty_caption(search_res: dict) -> None:
    """Show the detected specialty without hiding the query that was actually sent."""
    enhancement = search_res.get("query_enhancement") or {}
    specialty = enhancement.get("specialty") or {}
    if specialty.get("specialty_name"):
        alternatives = specialty.get("alternatives") or []
        alternative_text = ""
        if alternatives:
            names = ", ".join(
                item.get("specialty_name") or item.get("id", "")
                for item in alternatives[:2]
                if item.get("specialty_name") or item.get("id")
            )
            if names:
                alternative_text = f" Diğer olası eşleşmeler: {names}."
        st.caption(
            f"Algılanan uzmanlık: {specialty['specialty_name']} "
            f"({specialty.get('specialty_name_en', '')}). "
            "Özgün sorgu terimleri korundu. Eş anlamlı genişletme yalnızca güvenli kısaltmalar için uygulandı."
            f"{alternative_text}"
        )
    executed = (search_res.get("executed_query") or "").strip()
    original = (search_res.get("query") or "").strip()
    if executed and executed != original:
        st.caption(f"PubMed sorgusu (eş anlamlı genişletme): {executed}")
    if enhancement.get("fallback_to_original"):
        st.caption("Genişletilmiş sorgu kayıt döndürmedi. Sonuçlar özgün sorgu ile alındı.")
    ranking = search_res.get("evidence_ranking") or {}
    if ranking.get("applied"):
        st.caption(
            "Etkinlik sorusu olduğu için randomize çalışmalar ve sistematik derlemeler listenin başına alındı. "
            f"Sonuç sınırı nedeniyle {ranking.get('omitted_by_cap', 0)} benzersiz aday listede yer almadı."
        )


# Page config
st.set_page_config(
    page_title="Medical Research AI - Evrensel Klinik Kanıt Motoru",
    page_icon="🩺",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
<style>
    .main-header {
        font-size: 2.2rem;
        color: #1E3A8A;
        font-weight: 700;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        font-size: 1.1rem;
        color: #4B5563;
        margin-bottom: 1.5rem;
    }
    .stCard {
        border: 1px solid #E5E7EB;
        border-radius: 8px;
        padding: 16px;
        margin-bottom: 12px;
        background-color: #FFFFFF;
    }
    .badge-pmid {
        background-color: #DBEAFE;
        color: #1E40AF;
        padding: 2px 8px;
        border-radius: 4px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .badge-doi {
        background-color: #E0E7FF;
        color: #3730A3;
        padding: 2px 8px;
        border-radius: 4px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .audit-card {
        background-color: #F0FDF4;
        border: 1px solid #BBF7D0;
        border-radius: 8px;
        padding: 15px;
        margin-bottom: 15px;
    }
    .grade-notice-card {
        background-color: #FEF3C7;
        border: 1px solid #FDE68A;
        border-radius: 8px;
        padding: 12px;
        margin-bottom: 15px;
        color: #92400E;
        font-size: 0.9em;
    }
</style>
""", unsafe_allow_html=True)


def main():
    st.markdown('<div class="main-header">🩺 Medical Research AI - PubMed Tabanlı Araştırma Prototipi</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-header">PubMed tabanlı ön tarama, kaynak eşleşme kontrolü, yapılandırılmış kanıt tablosu ve Türkçe araştırma sentezi</div>', unsafe_allow_html=True)

    # Sidebar Configuration
    st.sidebar.title("⚙️ Ayarlar & Yapılandırma")

    openai_api_key_env = os.environ.get("OPENAI_API_KEY", "")
    openai_api_key = st.sidebar.text_input(
        "OpenAI API Key (Opsiyonel)",
        value="",
        type="password",
        help="LLM destekli rapor sentezi için API anahtarı. Girilmezse yerel kural tabanlı ön rapor üretilir."
    )

    # Never inject a server-held secret into a browser widget.
    openai_api_key = openai_api_key or openai_api_key_env
    use_llm_synth = st.sidebar.checkbox(
        "OpenAI Sentez Motorunu Kullan",
        value=False,
        help="Deneysel ve rutin araştırma için önerilmez. Onay verirseniz sorgu ve uygun PubMed kayıtları OpenAI’ye gönderilir; yeni klinik ifadeler doğrulanamadığında yerel rapor kullanılır. Hasta bilgisi girmeyin."
    )
    llm_data_transfer_confirmed = False
    if use_llm_synth:
        st.sidebar.warning("LLM veri aktarımı: sorgu ve PubMed makale bilgileri/özetleri OpenAI'ye gönderilir. Hasta kimliği veya gizli sağlık verisi eklemeyin.")
        llm_data_transfer_confirmed = st.sidebar.checkbox(
            "Sorgu ve kaynakların hasta kimliği/gizli sağlık verisi içermediğini ve OpenAI'ye gönderilmesini onaylıyorum.",
            value=False,
        )
        if not llm_data_transfer_confirmed:
            st.sidebar.info("Açık onay verilmezse rapor yalnızca yerel kural tabanlı yöntemle oluşturulur.")

    llm_model = st.sidebar.selectbox(
        "Model Seçimi",
        ["gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo"],
        index=0
    )

    st.sidebar.markdown("---")
    st.sidebar.info(
        "**🔍 PubMed kaynak kapsamı:**\n"
        "Arama PubMed sonuçlarına dayalı bir ön taramadır; sistematik derleme veya kapsamlı tarama değildir. "
        "Kaynak kontrolü PMID ile mevcut başlık/DOI alanlarını PubMed'de yeniden eşleştirir; eksik alanları doğrulanmış saymaz. "
        "Özet sentezi klinik doğrulama veya resmi GRADE değerlendirmesi değildir."
    )
    # Canlı Streamlit Sürüm ve Commit Doğrulama Bilgisi
    import subprocess
    app_version = APP_VERSION
    git_commit_hash = os.environ.get("GIT_COMMIT", "").strip()
    if not git_commit_hash:
        try:
            git_commit_hash = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL
            ).decode("utf-8").strip()
        except Exception:
            git_commit_hash = "bilinmiyor"

    st.sidebar.markdown("---")
    st.sidebar.caption(f"📌 **Sürüm:** `{app_version}` | **Commit:** `{git_commit_hash}`")
    st.sidebar.caption(
        f"🧬 **Kanıt veri modeli:** `{evidence_model.EVIDENCE_MODEL_VERSION}` — {APP_VERSION_NOTE}"
    )
    last_check = st.session_state.get("generated_report_verification")
    if last_check:
        st.sidebar.caption(f"🔐 **Son rapor doğrulama durumu:** {last_check.get('status')}")

    # Main Tabs
    tab1, tab2, tab3 = st.tabs([
        "🔎 PubMed Literatür Taraması",
        "✅ PMID / DOI Doğrulama",
        "📑 Türkçe Klinik Kanıt Raporu"
    ])

    # Tab 1: PubMed Search
    with tab1:
        st.subheader("PubMed Gerçek Zamanlı Literatür Arama (Evrensel Motor)")
        st.warning("Arama sorgusu NCBI PubMed’e gönderilir. Hasta adı, kimlik, protokol numarası veya gizli sağlık bilgisi girmeyin. Otomatik tarama sınırlıdır; anonimlik garantisi vermez.")

        search_mode = st.radio(
            "Arama türü",
            ["Klinik konu / terimler", "Araştırmacı adı-soyadı"],
            horizontal=True,
            key="search_mode",
        )
        author_search_mode = search_mode == "Araştırmacı adı-soyadı"
        author_first_name = ""
        author_last_name = ""
        if not author_search_mode:
            col_search, col_type, col_count = st.columns([3, 1.5, 1])
            with col_search:
                search_query = st.text_input("Klinik Sorgu veya Tıbbi Terimler (İngilizce/Latince)", placeholder="örneğin, SGLT2 inhibitors in heart failure with preserved ejection fraction")
            with col_type:
                pub_type_filter = st.selectbox(
                    "Yayın Türü Filtresi",
                    ["Tümü", "Clinical Trial", "Randomized Controlled Trial", "Systematic Review", "Meta-Analysis", "Review"]
                )
            with col_count:
                max_results = st.number_input("Sonuç Sayısı", min_value=1, max_value=50, value=10)
            search_label = search_query
        else:
            col_first, col_last, col_type, col_count = st.columns([1.5, 1.5, 1.5, 1])
            with col_first:
                author_first_name = st.text_input("Araştırmacının adı", placeholder="Örn. John")
            with col_last:
                author_last_name = st.text_input("Araştırmacının soyadı", placeholder="Örn. Smith")
            with col_type:
                pub_type_filter = st.selectbox(
                    "Yayın Türü Filtresi",
                    ["Tümü", "Clinical Trial", "Randomized Controlled Trial", "Systematic Review", "Meta-Analysis", "Review"]
                )
            with col_count:
                max_results = st.number_input("Sonuç Sayısı", min_value=1, max_value=50, value=10)
            search_label = " ".join((author_first_name.strip(), author_last_name.strip())).strip()
            try:
                search_query = build_author_search_query(author_first_name, author_last_name)
            except ValueError:
                search_query = ""
            st.caption(
                "Ad-soyad araması PubMed'in tam yazar adı alanını kullanır; tam ad bilgisi özellikle 2002 sonrası "
                "kayıtların yalnızca bir bölümünde bulunduğundan sonuçlar eksiksiz olmayabilir."
            )
        if not author_search_mode and search_query and _is_turkish_query(search_query):
            st.info(
                "Sorgu Türkçe görünüyor. PubMed İngilizce terimlerle arar; Türkçe sorgu az sonuç verebilir veya hiç "
                "sonuç vermeyebilir. Arama terimlerini İngilizce yazın (örn. 'SGLT2 inhibitors heart failure mortality')."
            )

        col_y1, col_y2, col_sort, col_btn = st.columns([1, 1, 1.5, 1])
        with col_y1:
            start_year = st.number_input("Başlangıç Yılı", min_value=1950, max_value=_CURRENT_YEAR, value=None, placeholder="Örn: 2018")
        with col_y2:
            end_year = st.number_input("Bitiş Yılı", min_value=1950, max_value=_CURRENT_YEAR, value=None,
                                       placeholder=f"Örn: {_CURRENT_YEAR}")
        with col_sort:
            sort_by = st.selectbox("Sıralama", ["relevance", "pub_date"])
        with col_btn:
            st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
            search_submitted = st.button("🔍 Ara", use_container_width=True)

        if search_submitted and author_search_mode and not search_query:
            st.warning("PubMed'de araştırmacı aramak için geçerli bir ad ve soyad girin.")
        if search_submitted and search_query:
            try:
                validate_research_query(search_query)
            except ValueError as exc:
                st.error(str(exc))
                search_submitted = False
        if search_submitted and search_query:
            st.session_state.pop("source_audit", None)
            st.session_state.pop("source_audit_time", None)
            st.session_state.pop("generated_report", None)
            st.session_state.pop("generated_html_report", None)
            st.session_state.pop("generated_report_query", None)
            st.session_state.pop("generated_cross_comp", None)
            st.session_state.pop("generated_report_verification", None)
            st.session_state.pop("generated_structured_json", None)
            st.session_state.pop("generated_report_export", None)
            start_yr = int(start_year) if start_year and not pd.isna(start_year) else None
            end_yr = int(end_year) if end_year and not pd.isna(end_year) else None
            with st.spinner("PubMed veritabanı sorgulanıyor (Evrensel Kanıt Motoru)..."):
                engine = UniversalEvidenceEngine()
                search_res = engine.search_and_verify(
                    query=search_query,
                    max_results=max_results,
                    sort=sort_by,
                    publication_type=pub_type_filter,
                    start_year=start_yr,
                    end_year=end_yr,
                    enhance_with_specialty=not author_search_mode,
                    prefer_high_level_evidence=not author_search_mode,
                )
                st.session_state["search_results"] = search_res
                st.session_state["active_query"] = search_query
                st.session_state["active_search_mode"] = "author" if author_search_mode else "clinical"
                st.session_state["active_search_label"] = search_label

        if "search_results" in st.session_state:
            res = st.session_state["search_results"]
            articles = res.get("articles", [])
            total_count = res.get("total_count", 0)
            error_msg = res.get("error")

            if error_msg:
                st.error(f"❌ PubMed API Hatası: {error_msg}")
            elif not articles:
                st.warning("Belirtilen kriterlere uygun literatür kaydı bulunamadı.")
            else:
                st.markdown(f"**Ana sorgu toplamı:** {total_count if total_count is not None else 'doğrulanamadı'} | **Gösterilen:** {len(articles)}")
                _render_specialty_caption(res)
                active_query = st.session_state.get("active_query", "")
                if st.session_state.get("active_search_mode") == "author":
                    st.caption(
                        f"Araştırmacı: {st.session_state.get('active_search_label', '')}. "
                        "Yazar adı, PubMed'in tam ad alanında arandı."
                    )
                else:
                    framework = select_question_framework(active_query)
                    st.caption(
                        f"Soru türü: {framework['question_type_tr']} — çerçeve: {framework['framework']}. "
                        "Kartlar, rapor bölüm 5/6 ve dışa aktarılan raporla aynı yapılandırılmış veri nesnesinden üretilir."
                    )
                # Excluded citations remain bibliographic search results only; no clinical cards.
                articles, excluded = filter_eligible_articles(articles)
                if excluded:
                    st.warning(f"{len(excluded)} kayıt klinik kanıt kartlarından çıkarıldı: " + ", ".join(
                        f"PMID {item['pmid']} ({item['reason']})" for item in excluded
                    ))
                studies, relation_summary = evidence_model.build_studies(articles, active_query)
                for idx, (art, study) in enumerate(zip(articles, studies), 1):
                    rob = study.legacy["rob"]
                    with st.expander(f"{idx}. {art['title']} ({art['pub_year']}) - {study.design_label}", expanded=(idx <= 3)):
                        st.markdown(f"**Yazarlar:** {', '.join(art['authors']) if art['authors'] else 'Bilinmiyor'}")
                        st.markdown(f"**Dergi:** {art['journal']} ({art['pub_year']})")
                        st.markdown(f"**Çalışma Tasarımı:** `{study.design_label}`")
                        st.markdown(f"**Kanıt düzeyi:** `{study.evidence_level}`")
                        st.caption(study.evidence_level_note or "")
                        st.markdown(f"**Yanlılık aracı ({display_bias_tool(study.risk_of_bias.tool)}):** `{display_bias_rating(rob['overall_rating'])}`")
                        st.caption(rob.get("rating_policy") or "Değerlendirme yapılmadan risk derecesi verilmez.")
                        source_validation = evidence_model.validate_study(study, art)
                        source_status = "Yapısal olarak uygun" if source_validation.get("valid") else "Kaynak incelemesi gerekli"
                        st.caption(
                            f"Kaynak alanı kontrolü: {source_status}; bu yapısal kontrol klinik doğrulama/GRADE değildir."
                        )
                        for line in evidence_model.render_study_card_lines(study)[2:]:
                            st.markdown(line)

                        badges_text = []
                        if art.get('pmid'):
                            badges_text.append(f'PMID: {art["pmid"]}')
                        if art.get('doi'):
                            badges_text.append(f'DOI: {art["doi"]}')
                        if badges_text:
                            st.text(" | ".join(badges_text))

                        st.markdown("**Özet (Abstract):**")
                        st.text_area("Makale Özeti (Abstract)", art['abstract'], height=150, key=f"abs_{idx}")

                        links = []
                        if art.get('pubmed_url'):
                            links.append(f"[PubMed Sayfası]({art['pubmed_url']})")
                        if art.get('doi_url'):
                            links.append(f"[DOI Bağlantısı]({art['doi_url']})")
                        st.markdown(" | ".join(links))

    # Tab 2: PMID/DOI Verification
    with tab2:
        st.subheader("PMID veya DOI Kimlik Doğrulama Servisi")
        st.write("Şüpheli veya doğrulanması gereken PMID veya DOI numarasını girerek PubMed ve CrossRef veritabanlarında geçerliliğini kontrol edin.")

        v_col1, v_col2 = st.columns([3, 1])
        with v_col1:
            identifier_input = st.text_input("PMID veya DOI Giriniz", placeholder="Örn: 33264510 veya 10.1056/NEJMoa2022190")
        with v_col2:
            st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
            verify_btn = st.button("✅ Doğrula", use_container_width=True)

        if verify_btn and identifier_input:
            clean_input = identifier_input.strip()
            with st.spinner("Doğrulanıyor..."):
                if clean_input.isdigit() or clean_input.lower().startswith("pmid:"):
                    v_cit = verify_citation({"pmid": clean_input})
                    if v_cit.get("status") == "verified":
                        result = v_cit.get("fetched_article", {})
                        result["valid"] = True
                    else:
                        result = {
                            "valid": False,
                            "status": v_cit.get("status"),
                            "error": v_cit.get("error")
                        }
                else:
                    result = verify_doi(clean_input)

            if result.get("valid"):
                st.success("✅ Yayın Başarıyla Doğrulandı! Veritabanlarında Mevcut.")
                cd = classify_study_design(result.get("publication_types", []), result.get("title", ""), result.get("abstract", ""))
                col_info1, col_info2 = st.columns(2)
                with col_info1:
                    st.markdown(f"**Başlık:** {result.get('title')}")
                    st.markdown(f"**Yazarlar:** {', '.join(result.get('authors', []))}")
                    st.markdown(f"**Dergi / Yıl:** {result.get('journal')} ({result.get('pub_year')})")
                    st.markdown(f"**Çalışma Tasarımı:** `{cd['design']}` ({cd['level']})")
                with col_info2:
                    if result.get("pmid"):
                        st.markdown(f"**PMID:** [{result.get('pmid')}]({result.get('pubmed_url')})")
                    if result.get("doi"):
                        st.markdown(f"**DOI:** [{result.get('doi')}]({result.get('doi_url')})")

                st.markdown("**Özet / Yayın Detayı:**")
                st.info(result.get("abstract", "Özet bilgisi bulunamadı."))
            else:
                status_label = result.get("status")
                if status_label == "unverified":
                    st.warning(f"⚠️ Doğrulama Tamamlanamadı (API Failure): {result.get('error', 'API yanıt vermedi.')}")
                else:
                    st.error(f"❌ Doğrulama Başarısız (Reddedildi): {result.get('error', 'Kayıt bulunamadı veya uyuşmazlık tespit edildi.')}")

    # Tab 3: Turkish Evidence Report Generator & Structured Evidence Module
    with tab3:
        st.subheader("Türkçe Klinik Kanıt Raporu ve Yapılandırılmış Kanıt Tablosu Engine")
        st.write("PubMed arama sonuçlarından çalışma tasarımları, ön kanıt notları, güvenlik denetimi ve indirilebilir araştırma raporları üretin.")

        if st.session_state.get("active_search_mode") == "author":
            st.info(
                "Araştırmacı sonuçlarından klinik kanıt raporu üretilmez. "
                "Klinik rapor için konu/terim araması yapın."
            )
        elif "search_results" in st.session_state and st.session_state["search_results"].get("articles"):
            articles = st.session_state["search_results"]["articles"]
            query = st.session_state.get("active_query", "Klinik Araştırma")

            if st.session_state.get("generated_report_query") != query:
                st.session_state.pop("generated_report", None)
                st.session_state.pop("generated_html_report", None)
                st.session_state.pop("generated_cross_comp", None)
                st.session_state.pop("generated_report_verification", None)
                st.session_state.pop("generated_structured_json", None)
                st.session_state.pop("generated_report_export", None)

            refresh_audit = st.button("Kaynak doğrulamasını yenile", key="refresh_source_audit")
            if (refresh_audit or "source_audit" not in st.session_state
                    or time.time() - st.session_state.get("source_audit_time", 0) > 600):
                st.session_state["source_audit"] = perform_red_team_audit(query, articles)
                st.session_state["source_audit_time"] = time.time()
                for key in ("generated_report", "generated_html_report", "generated_cross_comp",
                            "generated_structured_json", "generated_report_export", "generated_report_verification"):
                    st.session_state.pop(key, None)
            audit_res = st.session_state["source_audit"]
            original_articles = articles
            original_verification = require_canonical_verification(audit_res.get("verification_results", []))
            if len(original_verification) == len(articles):
                articles, excluded = filter_eligible_articles(articles, original_verification)
            else:
                articles, excluded = [], []
                st.warning("Kaynak doğrulama listesi eksik; klinik rapor oluşturulamaz.")
            if excluded:
                st.warning(f"{len(excluded)} kaynağın doğrulama/uygunluk denetiminde elendiği saptandı.")
            model_studies, _ = evidence_model.build_studies(articles, query)
            model_checks = [
                evidence_model.validate_study(study, article)
                for study, article in zip(model_studies, articles)
            ]
            structurally_valid = sum(1 for check in model_checks if check.get("valid"))

            # Audit Summary Cards
            col_a1, col_a2, col_a3, col_a4, col_a5 = st.columns(5)
            with col_a1:
                st.metric("Uygun kaynak / taranan", f"{len(articles)}/{len(original_articles)}")
            with col_a2:
                st.metric("PubMed ile eşleşen uygun kaynak", len(articles))
            with col_a3:
                st.metric("Veri Kapsamı", "Yalnızca Özet (Abstract)")
            with col_a4:
                st.metric("GRADE Statüsü", "Değerlendirilmedi")
            with col_a5:
                st.metric("Uzman Hekim Değerlendirmesi", audit_res.get("expert_physician_review", "Yapılmadı"))
            st.caption("Eşleşme; PMID'nin yeniden alınmasını ve yalnızca sağlanmış başlık/DOI alanlarının kontrolünü ifade eder.")
            st.caption(
                f"Kaynak alanı yapısal kontrolü: {structurally_valid}/{len(articles)} uygun; "
                "bu kontrol bağımsız klinik doğrulama veya GRADE değildir."
            )

            st.markdown(
                f"""<div class="grade-notice-card">
                📌 <strong>GRADE Derecelendirme Politikası:</strong> {audit_res['grade_rating_policy']['notice']}<br>
                ⚠️ <strong>Uzman Hekim Değerlendirmesi: Yapılmadı</strong> — bu çıktı klinik onay veya imza anlamına gelmez.
                </div>""",
                unsafe_allow_html=True
            )
            st.caption("Bağımsız uzman hekim değerlendirmesi yapılmadı; depodaki değerlendirme formu boş protokoldür.")

            if st.button("📑 Türkçe Kanıt Raporunu ve Tabloları Oluştur", type="primary", use_container_width=True, disabled=not articles):
                st.session_state.pop("generated_report", None)
                st.session_state.pop("generated_html_report", None)
                st.session_state.pop("generated_cross_comp", None)
                st.session_state.pop("generated_report_verification", None)
                st.session_state.pop("generated_structured_json", None)
                st.session_state.pop("generated_report_export", None)
                with st.spinner("PubMed tabanlı ön rapor, kural tabanlı denetim ve tablolar hazırlanıyor..."):
                    search_meta = {
                        key: st.session_state["search_results"].get(key)
                        for key in ("search_date", "query", "executed_query", "query_enhancement",
                                    "evidence_ranking", "search_params", "pagination", "total_count")
                    }
                    search_meta["query"] = query
                    engine = UniversalEvidenceEngine(
                        api_key=openai_api_key if use_llm_synth else None,
                        use_llm=use_llm_synth,
                        model=llm_model,
                        allow_external_data_transfer=llm_data_transfer_confirmed,
                    )
                    synth_res = engine.generate_synthesis_report(
                        query=query,
                        articles=original_articles,
                        search_metadata=search_meta,
                        verification_results=original_verification,
                    )
                    if not isinstance(synth_res, dict) or synth_res.get("status") != "success":
                        error_message = synth_res.get("error") if isinstance(synth_res, dict) else None
                        st.error(error_message or "Sentez tamamlanamadı. Lütfen daha sonra tekrar deneyin.")
                    elif (not synth_res.get("quality_control", {}).get("valid")
                          or synth_res.get("report_verification", {}).get("status")
                          not in (report_verification.STATUS_OK, report_verification.STATUS_WARN)):
                        st.error("Rapor kalite veya kaynak denetiminden geçmedi; rapor ve indirme engellendi.")
                    else:
                        articles = synth_res.get("eligible_articles", articles)
                        report_md = synth_res.get("report_markdown", "")
                        st.session_state["generated_report_verification"] = synth_res.get("report_verification") or {}
                        st.session_state["generated_structured_json"] = synth_res.get("structured_evidence_json") or ""
                        st.session_state["generated_report_export"] = synth_res.get("report_markdown_export") or report_md
                        html_report = synth_res.get("report_html", "")
                        cross_comp = synth_res.get("cross_comparison", {})
                        st.session_state["generated_report"] = report_md
                        st.session_state["generated_html_report"] = html_report
                        st.session_state["generated_cross_comp"] = cross_comp
                        st.session_state["generated_report_query"] = query

            if "generated_report" in st.session_state:
                cached_verification = st.session_state.get("generated_report_verification") or {}
                cached_quality = validate_clinical_report_quality(st.session_state["generated_report"])
                if (not cached_quality.get("valid") or cached_verification.get("status")
                        not in (report_verification.STATUS_OK, report_verification.STATUS_WARN)):
                    for key in ("generated_report", "generated_html_report", "generated_cross_comp",
                                "generated_structured_json", "generated_report_export", "generated_report_verification"):
                        st.session_state.pop(key, None)
                    st.error("Kalite veya kaynak kontrolü geçemeyen rapor kaldırıldı.")
            if "generated_report" in st.session_state:
                st.markdown("---")
                verification = st.session_state.get("generated_report_verification") or {}
                if verification:
                    v_status = verification.get("status", "")
                    v_text = (
                        f"🔐 Rapor doğrulama durumu: **{v_status}** — sürüm `{APP_VERSION}`, kanıt veri modeli "
                        f"`{verification.get('evidence_model_version', evidence_model.EVIDENCE_MODEL_VERSION)}`. "
                        f"Alıntı kontrolü: {verification.get('quotes_checked', 0)} alıntı, "
                        f"{len(verification.get('quotes_failed') or [])} başarısız; yapılandırılmış kaynak: "
                        f"{verification.get('structured_sources_verified', 0)}/{verification.get('structured_sources', 0)}."
                    )
                    if v_status == report_verification.STATUS_OK:
                        st.success(v_text)
                    elif v_status == report_verification.STATUS_WARN:
                        st.warning(v_text + " " + "; ".join(verification.get("warnings") or []))
                    else:
                        st.error(v_text + " " + "; ".join(verification.get("problems") or []))
                quality_qc = validate_clinical_report_quality(st.session_state["generated_report"])
                if not quality_qc.get("valid"):
                    problems = []
                    if quality_qc.get("missing_sections"):
                        problems.append("Eksik zorunlu bölümler: " + "; ".join(quality_qc["missing_sections"]))
                    if quality_qc.get("detected_false_claims"):
                        problems.append("Yasaklı aşırı iddialar: " + "; ".join(quality_qc["detected_false_claims"]))
                    st.error("Rapor kalite kontrolü başarısız. " + " ".join(problems))
                if quality_qc.get("warnings"):
                    st.warning("Rapor kalite kontrolü uyarıları: " + "; ".join(quality_qc["warnings"]))

                pico_res = extract_pico(query)
                cross_comp = st.session_state.get("generated_cross_comp", {})

                report_subtab1, report_subtab2, report_subtab3, report_subtab4, report_subtab5 = st.tabs([
                    "📄 Tam Kanıt Raporu (Markdown)",
                    "🔄 Çapraz Çalışma Karşılaştırması",
                    "📊 Yapılandırılmış Kanıt Tablosu",
                    "🎯 PICO & RoB Değerlendirmesi",
                    "🛡️ Red Team Denetim Detayları"
                ])

                with report_subtab1:
                    st.markdown(st.session_state["generated_report"])

                with report_subtab2:
                    st.subheader("🔄 Çapraz Çalışma Karşılaştırma Matrisi (Cross-Study Evidence Matrix)")
                    st.write("Bu bölüm, özetlerden metin tabanlı sezgisel eşleştirme yapar. Sonuçlar klinik eşdeğerlik veya tedavi karşılaştırılabilirliği kanıtı değildir; uzman incelemesi gerekir.")

                    # 1. Bireysel Çalışma Sentezi ve Etki Ölçütleri
                    st.markdown("#### 🔬 1. Çalışma Bazlı Klinik Sonlanımlar & Etki Ölçütleri")
                    ind_summaries = cross_comp.get("individual_article_summaries", [])
                    if ind_summaries:
                        for s_idx, s_item in enumerate(ind_summaries, 1):
                            with st.expander(f"Çalışma #{s_idx}: {s_item.get('authors_short')} ({s_item.get('pub_year')}) — {s_item.get('study_design')}", expanded=(s_idx == 1)):
                                st.markdown(f"**Başlık:** {s_item.get('title')}")
                                st.markdown(f"**Atıf & Kaynak Bağlantıları:** {s_item.get('source_citations')}")
                                st.markdown(f"**Çalışma tasarımı:** `{s_item.get('study_design')}`")
                                st.markdown(f"**Kanıt düzeyi:** `{s_item.get('evidence_level')}`")
                                st.caption(s_item.get("evidence_level_note") or "Kanıt düzeyi çalışma tasarımından üretilmez.")
                                st.markdown(f"**Popülasyon:** {s_item.get('patient_population')} | **Örneklem (n):** {s_item.get('sample_size_n') or 'özette bildirilmedi'}")
                                st.markdown(f"**Müdahale:** {s_item.get('intervention')} | **Karşılaştırma:** {s_item.get('comparison')}")
                                st.markdown(f"**Yanlılık durumu:** `{s_item.get('risk_of_bias')}`")
                                st.caption("Araç seçilmiş olsa da değerlendirme yapılmadan risk derecesi verilmez.")

                                st.markdown("**Klinik Sonlanımlar ve Etki Ölçütleri:**")
                                outcome_lines = s_item.get("outcome_lines") or []
                                if outcome_lines:
                                    for line in outcome_lines:
                                        st.markdown(f"- 📌 {line}")
                                else:
                                    st.write("Özette doğrudan bağlı nicel sonlanım ölçütü tespit edilmemiştir.")

                                st.info(f"**Gerçek Bulgular Sentezi:** {s_item.get('real_findings')}")
                    else:
                        st.info("Çalışma bazlı özet verisi bulunamadı.")

                    st.markdown("---")

                    # 2. Tutarlı Klinik Bulgular
                    st.markdown("#### ✅ 2. Tutarlı Klinik Bulgular")
                    consistent_list = cross_comp.get("consistent_findings", [])
                    if consistent_list:
                        for c_item in consistent_list:
                            st.success(f"**Sonlanım:** {c_item.get('outcome')}\n\n**Kaynak Atıfları:** {c_item.get('source_citations')}\n\n{c_item.get('details')}")
                    else:
                        st.info("💡 Doğrudan eşleşen PICO ve çalışma tasarımına sahip makaleler arasında tutarlı sonlanım çifti saptanmamıştır veya çalışmalar metodolojik açıdan heterojendir.")

                    st.markdown("---")

                    # 3. Çelişkili Klinik Bulgular
                    st.markdown("#### ⚠️ 3. Çelişkili Klinik Bulgular")
                    conflicting_list = cross_comp.get("conflicting_findings", [])
                    if conflicting_list:
                        for cf_item in conflicting_list:
                            st.warning(f"**Sonlanım:** {cf_item.get('outcome')}\n\n**Kaynak Atıfları:** {cf_item.get('source_citations')}\n\n{cf_item.get('details')}")
                    else:
                        st.info("💡 Doğrudan eşleşen PICO ve çalışma tasarımına sahip makaleler arasında zıt yönde istatistiksel çelişki tespit edilmemiştir.")

                    st.markdown("---")

                    # 4. Karşılaştırılamama Durumları ve Gerekçeleri
                    st.markdown("#### 🚫 4. Karşılaştırılamama Durumları ve Gerekçeleri")
                    non_comp_list = cross_comp.get("non_comparable_studies", [])
                    if non_comp_list:
                        for nc_item in non_comp_list:
                            st.markdown(f"- **Kaynak Atıfları:** {nc_item.get('source_citations')}\n  - **Karşılaştırılamama Gerekçesi:** {nc_item.get('reason')}")
                    else:
                        st.info("💡 Sezgisel eşleştirme kurallarına göre karşılaştırılamama işareti bulunmadı; bu, çalışmaların klinik olarak eşdeğer olduğunu göstermez.")

                    st.markdown("---")

                    # 5. Metodolojik Heterojenlik ve Sınırlılıklar
                    st.markdown("#### 📉 5. Metodolojik Heterojenlik & Kanıt Sınırlılıkları")
                    st.write(f"**Metodolojik Heterojenlik:** {cross_comp.get('methodological_heterogeneity', 'Veri yok.')}")
                    st.caption(f"📌 **Kanıt Sınırlılığı Uyarısı:** {cross_comp.get('evidence_limitation_notice', 'Veri yok.')}")

                with report_subtab3:
                    st.subheader("📊 Yapılandırılmış Tıbbi Kanıt Tablosu")
                    html_table = generate_evidence_table_html(articles)
                    st.components.v1.html(html_table, height=500, scrolling=True)

                with report_subtab4:
                    st.subheader("🎯 Klinik PICO Çerçevesi")
                    p1, p2, p3, p4 = st.columns(4)
                    with p1:
                        st.info(f"**P (Hasta Grubu):**\n\n{pico_res['population']}")
                    with p2:
                        st.success(f"**I (Müdahale):**\n\n{pico_res['intervention']}")
                    with p3:
                        st.warning(f"**C (Karşılaştırma):**\n\n{pico_res['comparison']}")
                    with p4:
                        st.error(f"**O (Sonlanım):**\n\n{pico_res['outcome']}")

                    st.markdown("---")
                    st.subheader("🔬 Makale Bazlı Klinik Parametreler ve Yanlılık Riski (RoB)")
                    for a_idx, a_item in enumerate(articles, 1):
                        a_rob = assess_risk_of_bias(a_item)
                        a_details = extract_article_clinical_details(a_item, query)
                        with st.expander(f"Makale #{a_idx}: {a_item.get('title')} — {a_rob['overall_rating']}"):
                            st.markdown(f"**Tasarım:** {a_details['study_design']} | **Kanıt düzeyi:** {a_details.get('evidence_level', 'Değerlendirilemedi')} | **Örneklem:** {a_details['sample_size']}")
                            st.markdown(f"**Hasta Grubu:** {a_details['patient_group']}")
                            st.markdown(f"**Müdahale:** {a_details['intervention']} | **Karşılaştırma:** {a_details['comparison']}")
                            st.markdown(f"**Sonlanımlar:** {a_details['outcomes_summary']}")
                            st.markdown(f"**Gerçek Bulgular:** {a_details['real_findings']}")
                            st.markdown("---")
                            st.markdown(f"**Yanlılık aracı:** {a_rob['tool']} — `{a_rob['overall_rating']}`")
                            st.caption(a_rob.get("rating_policy") or "Değerlendirme yapılmadan risk derecesi verilmez.")
                            st.markdown("**Domain Detayları:**")
                            st.json(a_rob["domains"])

                with report_subtab5:
                    st.subheader("🛡️ Red Team Denetimi & Metodolojik Değerlendirme")
                    st.json(audit_res)

                st.markdown("---")
                col_dl1, col_dl2, col_dl3 = st.columns(3)
                with col_dl1:
                    st.download_button(
                        label="📥 Kanıt Raporunu İndir (.md)",
                        data=st.session_state.get("generated_report_export") or st.session_state["generated_report"],
                        file_name=f"turkce_kanit_raporu_{query.replace(' ', '_')}.md",
                        mime="text/markdown",
                        use_container_width=True
                    )
                with col_dl2:
                    st.download_button(
                        label="🌐 Basılmaya Hazır HTML Raporunu İndir (.html)",
                        data=st.session_state["generated_html_report"],
                        file_name=f"turkce_kanit_raporu_{query.replace(' ', '_')}.html",
                        mime="text/html",
                        use_container_width=True
                    )
                with col_dl3:
                    st.download_button(
                        label="🧬 Yapılandırılmış Kanıt Verisi (.json)",
                        data=st.session_state.get("generated_structured_json") or "{}",
                        file_name=f"yapilandirilmis_kanit_{query.replace(' ', '_')}.json",
                        mime="application/json",
                        use_container_width=True
                    )
        else:
            st.info("💡 Henüz bir arama yapılmadı. Lütfen önce **'🔎 PubMed Literatür Taraması'** sekmesinden bir sorgu çalıştırınız.")

if __name__ == "__main__":
    main()
