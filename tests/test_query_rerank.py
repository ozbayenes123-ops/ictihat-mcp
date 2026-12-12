import asyncio

from ictihat_mcp.core.models import DecisionDocument, SearchHit, SearchResult
from ictihat_mcp.core.query import (
    ascii_fold,
    build_bedesten_phrase,
    parse_query,
    score_text,
    tr_lower,
)
from ictihat_mcp.tools.common import rerank_results


def test_tr_lower_and_fold():
    assert tr_lower("İSTANBUL IĞDIR") == "istanbul ığdır"
    assert ascii_fold("İSTANBUL IĞDIR ŞÖHRET") == "istanbul igdir sohret"


def test_parse_query_components():
    spec = parse_query('"evlilik öncesi soyadını" tek başına +kadın -koca')
    assert spec.phrases == ("evlilik öncesi soyadını",)
    assert spec.terms == ("tek", "başına")
    assert spec.required == ("kadın",)
    assert spec.excluded == ("koca",)


def test_parse_query_curly_quotes():
    spec = parse_query("“fuhuşa teşvik”")
    assert spec.phrases == ("fuhuşa teşvik",)


def test_build_bedesten_phrase():
    spec = parse_query('"evlilik öncesi soyadını" tek başına +kadın -koca')
    assert build_bedesten_phrase(spec) == '"evlilik öncesi soyadını" tek başına +kadın -koca'


def test_build_bedesten_phrase_operator_passthrough():
    spec = parse_query("kira OR tahliye")
    assert spec.has_operators
    assert build_bedesten_phrase(spec) == "kira OR tahliye"


def test_score_phrase_in_hukum_beats_scattered_terms():
    spec = parse_query('"evlilik öncesi soyadını"')
    hukum_doc = "Gerekçe... HÜKÜM: evlilik öncesi soyadını tek başına kullanmasına izin verilmiştir."
    scattered = "evlilik ve öncesi dönemlerde soyadı üzerine uzun bir tartışma yapılmıştır. " * 3
    assert score_text(hukum_doc, spec) > score_text(scattered, spec)


def test_score_excluded_penalty():
    spec = parse_query("kira -tahliye")
    with_excluded = score_text("kira sözleşmesi tahliye taahhüdü içerir", spec)
    without = score_text("kira sözleşmesi yenileme şartları", spec)
    assert without > with_excluded


def test_score_sonuc_section_and_density_differentiate():
    spec = parse_query('"koruma tedbirleri nedeniyle tazminat"')
    templated = "DAVA : Koruma tedbirleri nedeniyle tazminat. Başka konular konuşuldu. SONUÇ: BOZULMASINA"
    discursive = (
        "Koruma tedbirleri nedeniyle tazminat davasında süre. Koruma tedbirleri nedeniyle "
        "tazminat miktarı ölçüte göre. SONUÇ: koruma tedbirleri nedeniyle tazminat isteminin kabulüne"
    )
    assert score_text(discursive, spec) > score_text(templated, spec)


def test_clean_date_str_rejects_garbage_years():
    from ictihat_mcp.core.query import clean_date_str

    assert clean_date_str("21.09.6006") is None
    assert clean_date_str("2026-03-04T00:00:00") == "2026-03-04"
    assert clean_date_str("04.11.2026") == "04.11.2026"
    assert clean_date_str(None) is None
    assert clean_date_str("bilinmiyor") is None


def test_score_synonym_canonicalization():
    spec = parse_query('"bekarlik soyadini"')
    doc = "kızlık soyadını kullanma hakkı evlilik öncesi soyadı"
    assert score_text(doc, spec) > 0


def test_score_bounded_100():
    spec = parse_query('"kira"')
    doc = ("kira " * 500) + "HÜKÜM kira kira kira"
    assert score_text(doc, spec) <= 100.0


def test_score_turkish_insensitive():
    spec = parse_query('"İSTANBUL"')
    assert score_text("istanbul sözleşmesi", spec) > 0


class _FakeSource:
    def __init__(self, docs, failing=()):
        self.docs = docs
        self.failing = set(failing)

    async def get_document(self, doc_id, **kwargs):
        if doc_id in self.failing:
            raise RuntimeError("boom")
        return DecisionDocument(source="fake", doc_id=doc_id, markdown=self.docs[doc_id])


def test_rerank_results_orders_by_score():
    docs = {
        "a": "ilgisiz metin",
        "b": "HÜKÜM: evlilik öncesi soyadını tek başına kullanır. evlilik öncesi soyadını kullanır.",
        "c": "evlilik öncesi soyadını bir kez anar",
    }
    source = _FakeSource(docs, failing={"a"})
    result = SearchResult(
        source="fake",
        total=3,
        hits=[
            SearchHit(source="fake", doc_id="a"),
            SearchHit(source="fake", doc_id="c"),
            SearchHit(source="fake", doc_id="b"),
        ],
    )
    out = asyncio.run(rerank_results(source, result, '"evlilik öncesi soyadını"', limit=3))
    ids = [h.doc_id for h in out.hits]
    assert ids[0] == "b"  # hükümde yoğun geçiş en üstte
    assert ids[-1] == "a"  # çekilemeyen kayıt sona
    assert out.hits[0].score is not None
