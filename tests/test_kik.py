from ictihat_mcp.config import Settings
from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.sources.kik import _SIGNING_KEY, KikSource, sign_value


def test_kik_payload_wrappers():
    crit = {"KararMetni": "kira", "KararNo": "", "BasvuranAdi": "", "IdareAdi": "", "BaslangicTarihi": "", "BitisTarihi": ""}
    assert "sorgulaKurulKararlari" in KikSource._build_payload("uyusmazlik", crit)
    assert "sorgulaKurulKararlariDk" in KikSource._build_payload("duzenleyici", crit)
    assert "sorgulaKurulKararlariMk" in KikSource._build_payload("mahkeme", crit)
    pairs = KikSource._build_payload("uyusmazlik", crit)["sorgulaKurulKararlari"]["keyValuePairs"]["keyValueOfstringanyType"]
    assert pairs == [{"key": "KararMetni", "value": "kira"}]


def test_kik_sign_roundtrip(tmp_path):
    import base64

    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.padding import PKCS7

    src = KikSource(Settings(cache_dir=tmp_path), DocumentCache(tmp_path, enabled=True))
    headers = src._extra_headers()
    assert set(headers) >= {"X-Custom-Request-Guid", "X-Custom-Request-R8id", "X-Custom-Request-Siv", "X-Custom-Request-Ts"}
    iv = base64.b64decode(headers["X-Custom-Request-Siv"])
    cipher = Cipher(algorithms.AES(_SIGNING_KEY), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded = decryptor.update(base64.b64decode(headers["X-Custom-Request-R8id"])) + decryptor.finalize()
    plain = PKCS7(128).unpadder()
    assert plain.update(padded) + plain.finalize() == headers["X-Custom-Request-Guid"].encode()


def test_kik_parse_search():
    raw = {
        "SorgulaKurulKararlariResponse": {
            "SorgulaKurulKararlariResult": {
                "hataKodu": "0",
                "hataMesaji": "",
                "KurulKararTutanakDetayListesi": [
                    {
                        "kurulKararTutanakDetayi": [
                            {
                                "kararNo": "2025/UH.II-1801",
                                "kararTarihi": "2025-06-01T00:00:00",
                                "basvuran": "ABC İnşaat",
                                "idareAdi": "Belediye",
                                "basvuruKonusu": "Aşırı düşük teklif",
                                "gundemMaddesiId": "177280",
                                "karar": "KİK KARAR METNİ",
                            }
                        ]
                    }
                ],
            }
        }
    }
    result, details = KikSource._parse_search(raw, "uyusmazlik", page=1, page_size=10)
    assert result.total == 1
    hit = result.hits[0]
    assert hit.doc_id == "177280"
    assert hit.case_no == "2025/UH.II-1801"
    assert hit.date == "2025-06-01"
    assert details[0]["karar"] == "KİK KARAR METNİ"


def test_kik_cache_details_roundtrip(tmp_path):
    cache = DocumentCache(tmp_path, enabled=True)
    src = KikSource(Settings(cache_dir=tmp_path), cache)
    src._cache_details([{"gundemMaddesiId": "55", "karar": "Tam metin burada"}])
    got = cache.get("kik", "55")
    assert got is not None
    assert got.markdown == "Tam metin burada"
