"""Sorgu zekâsı: Türkçe-duyarlı ayrıştırma, Bedesten ifadesi kurma, metin puanlama.

Bedesten kelime araması gevşek eşleşir (bugün ölçüldü: `"fuhuşa teşvik"`
tam-ifadesi bile 1.206 sonuç verdi). Bu modül iki iş yapar:
1. Kullanıcı sorgusunu (tırnaklı ifade, +zorunlu, -hariç) ayrıştırıp Bedesten'e
   doğru söz dizimiyle gönderir.
2. Çekilen belgeleri yerel olarak puanlar (ifade yoğunluğu + hüküm bölümü ağırlığı)
   — rerank katmanının kalbi budur.
"""

import re
from dataclasses import dataclass


def tr_lower(text: str) -> str:
    """Türkçe'ye doğru küçük harf: İ->i, I->ı (Python'un varsayılanı I'yı i yapar)."""
    return text.replace("İ", "i").replace("I", "ı").lower()


_FOLD_TABLE = str.maketrans({"ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c", "ı": "i"})


def ascii_fold(text: str) -> str:
    """Karşılaştırma için Türkçe karakterleri ASCII'ye indirir (ş->s, ı->i...)."""
    return tr_lower(text).translate(_FOLD_TABLE)


@dataclass(frozen=True)
class QuerySpec:
    raw: str
    phrases: tuple[str, ...] = ()
    terms: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    has_operators: bool = False  # AND/OR/NOT varsa Bedesten söz dizimi aynen korunur

    @property
    def all_positive_terms(self) -> tuple[str, ...]:
        seen: list[str] = []
        for term in self.terms + self.required:
            if term not in seen:
                seen.append(term)
        return tuple(seen)


_TOKEN_RE = re.compile(r'"([^"]+)"|(\S+)')
_OPERATORS = {"AND", "OR", "NOT"}


def parse_query(query: str) -> QuerySpec:
    """Sorguyu bileşenlerine ayırır. Tırnaklar (düz veya kıvrımlı) ifade sayılır."""
    cleaned = (
        query.replace("“", '"')
        .replace("”", '"')
        .replace("‘", "'")
        .replace("’", "'")
        .strip()
    )
    phrases: list[str] = []
    terms: list[str] = []
    required: list[str] = []
    excluded: list[str] = []
    has_operators = False
    for match in _TOKEN_RE.finditer(cleaned):
        phrase, token = match.group(1), match.group(2)
        if phrase is not None:
            phrases.append(phrase.strip())
            continue
        if token in _OPERATORS:
            has_operators = True
            terms.append(token)
        elif token.startswith("+") and len(token) > 1:
            required.append(token[1:])
        elif token.startswith("-") and len(token) > 1:
            excluded.append(token[1:])
        elif token:
            terms.append(token)
    return QuerySpec(
        raw=cleaned,
        phrases=tuple(phrases),
        terms=tuple(terms),
        required=tuple(required),
        excluded=tuple(excluded),
        has_operators=has_operators,
    )


def build_bedesten_phrase(spec: QuerySpec) -> str:
    """Ayrıştırılmış sorgudan Bedesten `phrase` alanını kurar.

    Operatörlü (AND/OR/NOT) sorgular aynen geçer; yoksa ifadeler tırnaklanır,
    zorunlu terimler + ile, hariç terimler - ile işaretlenir.
    """
    if spec.has_operators:
        return re.sub(r"\s+", " ", spec.raw).strip()
    parts: list[str] = [f'"{p}"' for p in spec.phrases]
    parts.extend(spec.terms)
    parts.extend(f"+{t}" for t in spec.required)
    parts.extend(f"-{t}" for t in spec.excluded)
    return " ".join(parts).strip()


def _count(haystack: str, needle: str) -> int:
    if not needle:
        return 0
    return haystack.count(needle)


# Eş anlamlı hukuki terimler puanlamada aynı kavram sayılır (kızlık=bekârlık).
_SYNONYMS = {
    "kizlik": "bekarlik",
    "evlilikoncesi": "bekarlik",
    "evlenmedenonceki": "bekarlik",
}


def canonicalize(folded: str) -> str:
    """Katlanmış metinde eş anlamlıları kanonik biçime çevirir."""
    for source, target in _SYNONYMS.items():
        folded = folded.replace(source, target)
    return folded


def clean_date_str(value: str | None) -> str | None:
    """Kaynak tarihi alanlarını temizler: yıl 1900-2100 dışındaysa None.

    Eski kayıtlarda `21.09.6006` gibi bozuk yıllar görüldü (canlı ölçüm);
    bozuk tarih sıralamayı zehirlemesin diye elenir.
    """
    if not value:
        return None
    text = str(value).strip()
    match = re.search(r"(19|20)\d\d", text)
    if not match:
        return None
    year = int(text[match.start() : match.start() + 4])
    if year < 1900 or year > 2100:
        return None
    return text[:10] if len(text) > 10 and text[4] == "-" else text


def score_text(text: str, spec: QuerySpec) -> float:
    """Belge metnini 0-100 aralığında puanlar. Yüksek = daha ilgili.

    Bileşenler (sınırlı, belgeli):
    - tam-ifade varlığı: en çok 3 geçişe kadar 30 puan
    - hüküm/SONUÇ bölümünde ifade veya terim: 20 puan
    - başlık (ilk 600 krk) geçişi: 10 puan
    - terim kapsama oranı: 20 puan; ifade kurucu kelime yoğunluğu: en çok 15 puan
    - hariç terim geçişi: terim başına -10 (en çok -30)
    Eş anlamlılar (kızlık/bekârlık/evlilik öncesi) kanonikleştirilir.
    """
    if not text:
        return 0.0
    folded = canonicalize(ascii_fold(text))

    hukum_idx = max(folded.rfind("hukum"), folded.rfind("sonuc"))
    segment = folded[hukum_idx:] if hukum_idx >= 0 else ""
    head = folded[:600]

    score = 0.0
    phrase_word_counts: dict[str, int] = {}
    for phrase in spec.phrases:
        needle = canonicalize(ascii_fold(phrase))
        hits = _count(folded, needle)
        score += min(hits, 3) * 10.0
        if _count(head, needle):
            score += 10.0
        if _count(segment, needle):
            score += 20.0
        for word in re.findall(r"[a-z0-9]{3,}", needle):
            phrase_word_counts[word] = phrase_word_counts.get(word, 0) + _count(folded, word)
    score += sum(min(count, 20) * 0.25 for count in phrase_word_counts.values())

    terms = [
        canonicalize(ascii_fold(t))
        for t in spec.all_positive_terms
        if t.upper() not in _OPERATORS
    ]
    if terms:
        present = sum(1 for t in terms if t in folded)
        score += (present / len(terms)) * 20.0
        if segment and any(t in segment for t in terms):
            score += 10.0
        score += sum(min(_count(folded, t), 20) for t in terms) * 0.25

    excluded_hits = sum(1 for term in spec.excluded if canonicalize(ascii_fold(term)) in folded)
    score -= min(excluded_hits * 10.0, 30.0)

    return round(max(0.0, min(100.0, score)), 3)
