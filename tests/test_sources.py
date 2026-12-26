import asyncio

import pytest

from ictihat_mcp.config import Settings
from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.sources.aym import AymSource, build_document_url, encode_document_token
from ictihat_mcp.sources.bedesten import BedestenSource
from ictihat_mcp.sources.emsal import EmsalSource, _keyword_elements


def test_bedesten_payload_chamber_mapping():
    payload = BedestenSource._build_payload(
        "kira", court_types=["YARGITAYKARARI"], chamber="H3", page=1, page_size=99,
        date_start=None, date_end=None,
    )
    assert payload["data"]["birimAdi"] == "3. Hukuk Dairesi"
    assert payload["data"]["pageSize"] == 10  # Bedesten üst sınırı 10


def test_bedesten_payload_all_chamber_omitted():
    payload = BedestenSource._build_payload(
        "kira", court_types=["DANISTAYKARAR"], chamber="ALL", page=2, page_size=5,
        date_start="2024-01-01", date_end=None,
    )
    assert "birimAdi" not in payload["data"]
    # Tek uç bile iki uçlu aralığa tamamlanır (API tek ucu yok sayıyor - canlıda ölçüldü).
    assert payload["data"]["kararTarihiStart"] == "2024-01-01T00:00:00"
    assert payload["data"]["kararTarihiEnd"] == "2099-12-31T23:59:59"


def test_bedesten_payload_date_formats():
    payload = BedestenSource._build_payload(
        "kira", court_types=["YARGITAYKARARI"], chamber="ALL", page=1, page_size=5,
        date_start="01.01.2025", date_end="31.12.2025",
    )
    assert payload["data"]["kararTarihiStart"] == "2025-01-01T00:00:00"
    assert payload["data"]["kararTarihiEnd"] == "2025-12-31T23:59:59"
    no_dates = BedestenSource._build_payload(
        "kira", court_types=["YARGITAYKARARI"], chamber="ALL", page=1, page_size=5,
        date_start=None, date_end=None,
    )
    assert "kararTarihiStart" not in no_dates["data"]


def test_bedesten_parse_search():
    raw = {
        "data": {
            "total": 1,
            "emsalKararList": [
                {
                    "documentId": "abc123",
                    "itemType": {"name": "YARGITAYKARARI", "description": "Yargıtay Kararı"},
                    "birimAdi": "3. Hukuk Dairesi",
                    "esasNoYil": 2023, "esasNoSira": 45,
                    "kararNoYil": 2024, "kararNoSira": 67,
                    "kararTarihiStr": "12.03.2024",
                }
            ],
        }
    }
    result = BedestenSource._parse_search(raw, page=1, page_size=10)
    assert result.total == 1
    hit = result.hits[0]
    assert hit.doc_id == "abc123"
    assert hit.case_no == "2023/45"
    assert hit.decision_no == "2024/67"
    assert hit.url.endswith("/abc123")


def test_aym_token_roundtrip_url():
    uuid = "123e4567-e89b-12d3-a456-426614174000"
    url = build_document_url("NormDenetimi", uuid)
    assert encode_document_token(uuid) in url
    assert "NormDenetimi" in url


def test_aym_parse_search_skips_without_id():
    raw = {"total": 2, "data": [{"id": "u1", "kararTarihi": "2024-01-01"}, {"foo": 1}]}
    result = AymSource._parse_search(raw, "NormDenetimi", page=1, page_size=10)
    assert result.total == 2
    assert [h.doc_id for h in result.hits] == ["u1"]


def test_emsal_payload_new_service_schema():
    payload = EmsalSource._build_payload("kira", page=1, page_size=10)
    data = payload["data"]
    assert data["andKelimeler"] == ["kira"]
    assert data["pageSize"] == 10
    assert "itemTypeList" not in data


def test_emsal_payload_item_types_and_dates():
    payload = EmsalSource._build_payload(
        "kira", page=1, page_size=5, start_date="01.01.2025",
        item_types=["UYUSMAZLIK", "BOGUS"],
    )
    data = payload["data"]
    assert data["itemTypeList"] == ["UYUSMAZLIK"]
    assert data["kararTarihiStart"] == "2025-01-01T00:00:00"
    assert data["kararTarihiEnd"] == "2099-12-31T23:59:59"


def test_emsal_parse_search():
    raw = {"data": {"emsalKararList": [{"documentId": "3014",
                                        "itemType": {"name": "AIHM", "description": "Avrupa İnsan Hakları Mahkemesi Kararı"},
                                        "kararTarihiStr": "02.02.2006"}],
                     "total": 42, "start": 0}}
    result = EmsalSource._parse_search(raw, page=1, page_size=10)
    assert result.total == 42
    assert result.hits[0].doc_id == "3014"
    assert result.hits[0].court == "Avrupa İnsan Hakları Mahkemesi Kararı"


def test_bedesten_chambers_generated():
    assert BedestenSource._build_payload("x", court_types=[], chamber="C7", page=1,
                                         page_size=10, date_start=None, date_end=None)["data"]["birimAdi"] == "7. Ceza Dairesi"
    with pytest.raises(Exception):
        BedestenSource._build_payload("x", court_types=[], chamber="ALL", page=1,
                                      page_size=10, date_start=None, date_end=None)["data"]["birimAdi"]


def _offline_source(cls, tmp_path, monkeypatch, fake_post):
    settings = Settings(cache_dir=tmp_path / "docs")
    src = cls(settings, DocumentCache(tmp_path / "docs", enabled=False))
    monkeypatch.setattr(src, "post_json", fake_post)
    return src


def test_bedesten_page_size_reported_clamped(tmp_path, monkeypatch):
    seen = {}

    async def fake_post(url, payload):
        seen.update(payload["data"])
        return {"data": {"total": 0, "emsalKararList": []}}

    src = _offline_source(BedestenSource, tmp_path, monkeypatch, fake_post)
    result = asyncio.run(src.search("kira", page_size=99))
    assert result.page_size == 10
    assert seen["pageSize"] == 10


def test_aym_page_size_reported_clamped(tmp_path, monkeypatch):
    seen = {}

    async def fake_post(url, body):
        seen.update(body)
        return {"total": 0, "data": []}

    src = _offline_source(AymSource, tmp_path, monkeypatch, fake_post)
    result = asyncio.run(src.search("x", page_size=999))
    assert result.page_size == 50
    assert seen["size"] == 50


def test_emsal_page_size_reported_clamped(tmp_path, monkeypatch):
    seen = {}

    async def fake_post(url, payload):
        seen.update(payload["data"])
        return {"data": {"total": 0, "emsalKararList": []}}

    src = _offline_source(EmsalSource, tmp_path, monkeypatch, fake_post)
    result = asyncio.run(src.search("kira", page_size=999))
    assert result.page_size == 100
    assert seen["pageSize"] == 100


def test_emsal_keyword_elements():
    assert _keyword_elements("") == []
    assert _keyword_elements("kira tahliye") == ["kira", "tahliye"]
    assert _keyword_elements('"kira tahliye" -tahliye') == ['"kira tahliye"', "-tahliye"]
    assert _keyword_elements("+kira -tahliye") == ["kira", "-tahliye"]
    assert _keyword_elements("kira AND tahliye") == ["kira AND tahliye"]
    assert _keyword_elements("kira OR tahliye") == ["kira OR tahliye"]
