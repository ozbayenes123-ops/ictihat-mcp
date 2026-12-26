"""Canlı duman testi: her kaynakta bir arama + ilk kayıtta bir belge sayfası.

Kullanım: uv run python scripts/live_smoke.py
Not: Bedesten/Emsal hız sınırlıdır; bucket gereği istekler aralıklı gider.
"""

import asyncio
import sys

sys.path.insert(0, "src")

from ictihat_mcp.server import build  # noqa: E402


async def main() -> None:
    _app, sources, settings = build()
    had_error = False
    for name, source in sources.items():
        print(f"== {name} ==")
        try:
            if name == "bedesten":
                result = await source.search("kira", court_types=["YARGITAYKARARI"], page=1, page_size=3)
            elif name == "aym":
                result = await source.search("mülkiyet", karar_tipi="NormDenetimi", page=1, page_size=3)
            elif name == "emsal":
                result = await source.search("kira", page=1, page_size=3)
            else:
                continue
            print(f"  toplam={result.total} gelen={len(result.hits)}")
            if result.hits:
                hit = result.hits[0]
                print(f"  ilk kayıt: {hit.doc_id} {hit.case_no or ''} {hit.decision_no or ''} {hit.date or ''}")
                if name == "aym":
                    doc = await source.get_document(hit.doc_id, karar_tipi="NormDenetimi")
                else:
                    doc = await source.get_document(hit.doc_id)
                print(f"  belge: {doc.total_chars} karakter, ilk 120: {doc.markdown[:120]!r}")
        except Exception as exc:  # noqa: BLE001 - duman testi, her kaynak bağımsız raporlanır
            had_error = True
            print(f"  HATA: {type(exc).__name__}: {exc}")
        finally:
            await source.aclose()
    if had_error:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
