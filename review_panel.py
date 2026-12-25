"""Streamlit review panel. Keep model output separate from generated reports."""
import json
from uuid import uuid4

import streamlit as st

import source_review as sr


def render_review():
    st.subheader("Bağımsız kaynak kontrolü")
    st.caption(sr.NOTICE)
    state = st.session_state
    articles = (state.get("search_results") or {}).get("articles", [])
    query = state.get("active_query", "")
    if not articles or not query or state.get("active_search_mode") == "author":
        state.pop("review_data", None)
        st.info("Önce PubMed sekmesinde İngilizce konu terimleriyle arama yapın.")
        return
    context = sr.fingerprint([query, [{k: a.get(k) for k in
                              ("pmid", "title", "doi", "abstract", "publication_types")}
                              for a in articles]])
    if state.get("review_data", {}).get("context") != context:
        state["review_data"] = {"context": context}
    work = state["review_data"]
    st.write("Sorguyla ortak sözcük sayısına göre ilk üç uygun kaydı seçer. "
             "PubMed’den yeniden okur ve her özetten en fazla üç parça getirir. "
             "Bu seçim ilgili bulguları kaçırabilir.")
    if st.button("PubMed’den kaynakları yeniden kontrol et"):
        work.clear()
        work["context"] = context
        with st.spinner("Kayıtlar kontrol ediliyor…"):
            packet, rejected = sr.retrieve(articles, query)
        work.update(packet=packet, rejected=rejected, reviews={}, key=uuid4().hex)
    if work.get("rejected"):
        st.warning("Kayıt veya özet kontrolünden geçmedi, dışarıda bırakıldı. PMID " +
                   ", ".join(work["rejected"]))
    if not work.get("packet"):
        if "packet" in work:
            st.warning("Uygun parça bulunamadı. İngilizce arama terimlerini veya bağlantıyı kontrol edin.")
        return
    packet, key = work["packet"], work["key"]
    for record in packet:
        pid = record["pmid"]
        st.markdown(f"[PMID {pid}](https://pubmed.ncbi.nlm.nih.gov/{pid}/)")
        st.text(record["title"])
    with st.expander("Ortak istemi ve gönderilecek tüm metni gör", expanded=True):
        st.code(sr.prompt(packet), language=None)
    st.caption("Kişisel veri girmeyin. Arama sorgusu ve diğer modellerin yanıtları pakete eklenmez.")
    manual, remote = st.tabs(["Elle karşılaştır", "API ile karşılaştır"])
    with manual:
        st.write("Yukarıdaki istemi seçtiğiniz sohbetlere ayrı ayrı kopyalayın. "
                 "Sadece JSON yanıtını yapıştırın. Burada otomatik gönderim yapılmaz.")
        with st.form("manual_" + key):
            pasted = {name: st.text_area(name, max_chars=24000, key=key + name)
                      for name in sr.PROVIDERS}
            if st.form_submit_button("Yapıştırılan yanıtları denetle"):
                work["reviews"] = {name + " · elle": sr.audit(raw, packet)
                                   for name, raw in pasted.items() if raw.strip()}
                if not work["reviews"]:
                    st.info("En az bir yanıt ekleyin.")
    with remote:
        available = []
        for name in sr.PROVIDERS:
            model, ready = sr.settings(name)
            st.text(f"{name} · {model} · " + ("Ayarlı, bağlantı sınanmadı" if ready else "Kapalı"))
            if ready:
                available.append(name)
        if available:
            selected = st.multiselect("Sağlayıcılar", available, key="select_" + key)
            names = ", ".join(selected)
            with st.form("send_" + key + names, clear_on_submit=True):
                consent = st.checkbox(f"Yukarıdaki paketin kişisel veri içermediğini kontrol ettim. "
                                      f"Seçili servislere ({names or 'seçim yok'}) aktarımı ve "
                                      "olası API ücretini onaylıyorum.")
                if st.form_submit_button("Birer bağımsız yanıt al", disabled=not selected):
                    if consent:
                        work["reviews"] = {}
                        for name in selected:
                            with st.spinner(name + " yanıtı bekleniyor…"):
                                work["reviews"][name + " · API"] = sr.review(name, packet, confirmed=True)
                    else:
                        st.warning("Onay verilmedi. Gönderim yapılmadı.")
        else:
            st.info("Sunucu bağlantıları kapalı. Elle karşılaştırma kullanılabilir.")
    if work["reviews"]:
        st.markdown("#### Son karşılaştırma")
        st.caption("Elle girilen yanıtların hangi modelden geldiği doğrulanamaz. "
                   "Modellerin aynı fikirde olması doğruluk kanıtı değildir.")
        for name, result in work["reviews"].items():
            st.text(name)
            if "error" in result:
                st.warning(result["error"])
            for check in result.get("checks", []):
                st.text("PMID " + check["pmid"] + " · " + check["status"])
                if check["claim"]:
                    st.text("Model yorumu (incelenmedi) — " + check["claim"])
                    st.text("Kaynak — " + check["quote"])
        export = {"scope": sr.NOTICE, "sources": packet, "reviews": work["reviews"]}
        st.download_button("Kontrol kaydını indir", json.dumps(export, ensure_ascii=False, indent=2),
                           file_name="kaynak_kontrolu.json", mime="application/json")
