"""
limitations_generator.py — Dinamik sınırlılık bölümü.
"""
from typing import List, Dict, Any, Optional

def generate_limitations(records: List[Dict],
                         search_query: str = "",
                         total_hits: Optional[int] = None) -> str:
    """Limitations that follow from the search itself.

    Geography, RoB 2 ratings, and funnel-plot results are not stated unless the
    records actually carry that assessment. Absence of the letters "turk" is
    not evidence about the studied population.
    """
    lines = ["## Sınırlılıklar", ""]
    n = len(records)
    # The selected/retrieved count is not the search universe. A missing count
    # must remain unknown; an explicitly reported zero is a genuine count.
    count_text = (
        f"ana arama için bildirilen toplam eşleşme **{total_hits}** idi."
        if isinstance(total_hits, int) and not isinstance(total_hits, bool) and total_hits >= 0
        else "ana arama için toplam eşleşme sayısı bilinmiyor."
    )
    lines.append(
        f"- Bu sentez **{n}** PubMed kaydı üzerinden üretildi; {count_text} "
        "Sistematik derleme değildir; kayıtlar bir dahil etme/hariç tutma "
        "protokolüyle elenmemiştir."
    )
    lines.append(
        "- Tam metin değerlendirmesi yapılmadı. Sayılar, tasarım ve sınırlılık "
        "ifadeleri yalnızca özete dayanır."
    )

    designs = set()
    for record in records:
        design = record.get("study_design_info") or record.get("study_design") or ""
        if isinstance(design, dict):
            label = design.get("design") or design.get("design_key") or ""
        else:
            label = str(design or "")
        if label and label not in {"unknown", "-"}:
            designs.add(label)

    if len(designs) > 1:
        lines.append(
            "- Bu kayıt kümesinde atanan çalışma tasarımı etiketleri heterojendir: %s. "
            "Bu etiketler bir GRADE başlangıç düzeyi değildir."
            % ", ".join(sorted(designs))
        )

    lines.append(
        "- Arama tarihi raporda belirtilmiştir; sonraki yayınlar bu sentezde yer almaz."
    )
    lines.append("")
    lines.append(
        "> **Önemli:** Bu rapor tıbbi tavsiye değildir. Klinik karar, hastanın "
        "bireysel özellikleri ve güncel kılavuzlar ışığında hekim tarafından "
        "verilmelidir. Uzman hekim değerlendirmesi yapılmamıştır."
    )
    return "\n".join(lines)
