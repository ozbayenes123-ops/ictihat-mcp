from ictihat_mcp.sources.sayistay import SayistaySource


def test_sayistay_form_contains_token_and_text_field():
    form = dict(SayistaySource._build_form("daire", query="kira", start=0, length=10, token="TOK"))
    assert form["__RequestVerificationToken"] == "TOK"
    assert form["KararlarDaireAra.WEBKARARMETNI"] == "kira"
    assert form["columns[2][data]"] == "KARARNO"
    assert form["draw"] == "1"


def test_sayistay_form_genel_kurul_dates_default():
    form = dict(SayistaySource._build_form("genel_kurul", query="ihale", start=0, length=10, token="T"))
    assert form["KararlarGenelKurulAra.KARARTARIHBaslangic"] == "Başlangıç Tarihi"
    assert form["KararlarGenelKurulAra.KARARTAMAMI"] == "ihale"


def test_sayistay_parse_daire():
    raw = {
        "recordsTotal": 7,
        "data": [
            {
                "Id": 123,
                "YARGILAMADAIRESI": 3,
                "KARARTRH": "12.03.2024",
                "KARARNO": "2024/55",
                "ILAMNO": "9",
                "MADDENO": 1,
                "KAMUIDARESITURU": "Belediye",
                "HESAPYILI": 2023,
                "WEBKARARKONUSU": "Kira",
                "WEBKARARMETNI": "metin",
            }
        ],
    }
    result = SayistaySource._parse_search(raw, "daire", page=1, page_size=10)
    assert result.total == 7
    hit = result.hits[0]
    assert hit.doc_id == "daire:123"
    assert hit.chamber == "3"
    assert hit.case_no == "2024/55"
    assert hit.url.endswith("/KararlarDaire/Detay/123/")


def test_sayistay_parse_genel_kurul():
    raw = {"recordsTotal": 1, "data": [{"Id": 9, "KARARNO": "5415/1", "KARARTARIH": "01.01.2024", "KARAROZETI": "özet"}]}
    result = SayistaySource._parse_search(raw, "genel_kurul", page=1, page_size=10)
    assert result.hits[0].doc_id == "genel_kurul:9"
    assert result.hits[0].subject == "özet"
