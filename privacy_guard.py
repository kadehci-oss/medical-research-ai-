"""Conservative preflight screening; not a de-identification guarantee."""
import re

PRIVACY_ERROR = (
    "Sorguda kişisel tanımlayıcı olabilecek bilgiler tespit edildi. "
    "Hasta adı, kimlik numarası, telefon, e-posta ve kayıt numaralarını kaldırıp "
    "genel klinik soruyu tekrar girin."
)

# Do not look for arbitrary names: legitimate literature author searches use names.
# Explicit patient identifiers, email addresses and recognizable telephone numbers
# are high-signal patterns. Do not echo matched content or claim anonymization.
_PATTERNS = (
    re.compile(r"(?<![\w/.-])\d{11}(?![\w/.-])"),
    re.compile(r"(?i)\b[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b"),
    re.compile(r"(?i)(?<!\w)(?:t\.?\s*c\.?\s*(?:kimlik\s*(?:no(?:su)?|numarası)?|no(?:su)?)?|tckn|kimlik\s*(?:no(?:su)?|numarası))\s*[:=.#-]?\s*\d(?:[\s.-]?\d){5,}"),
    re.compile(r"(?i)\b(?:hasta\s*(?:adı\s*(?:ve\s*)?soyadı|adı|ismi|soyadı|ad\s*soyad|kimliği|no(?:su)?|numarası)|(?:hasta\s*)?(?:protokol|dosya|sicil)\s*(?:no(?:su)?|numarası)|patient\s*(?:name|id|number)|medical\s*record\s*(?:number|no\.?|id)|mrn)\s*[:=#]\s*\S"),
    re.compile(r"(?i)\b(?:telefon|tel\.?|phone|mobile|cep\s*telefonu)\s*[:=]?\s*\+?\d(?:[\s().-]*\d){6,}"),
    re.compile(r"(?<![\w/])(?:\+90\s*|0090\s*|0\s*)\(?[2-5]\d{2}\)?[\s.-]*\d{3}[\s.-]*\d{2}[\s.-]*\d{2}(?!\d)"),
)


def validate_research_query(query: str) -> str:
    """Return unchanged text or reject obvious identifiers with a generic error.

    Unlabeled names and other personal data can evade pattern matching. Users
    must still de-identify queries before they are sent to an external service.
    """
    if not isinstance(query, str):
        raise ValueError("Araştırma sorgusu metin olmalıdır.")
    if any(pattern.search(query) for pattern in _PATTERNS):
        raise ValueError(PRIVACY_ERROR)
    return query
