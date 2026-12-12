# ictihat-mcp

Türk içtihat kaynakları için **modüler** bir MCP sunucusu. Upstream `yargi-mcp`
deneyiminin üzerine, daha iyi mimariyle sıfırdan yazıldı: ortak çekirdek
(HTTP tabanı, genelleştirilmiş token bucket, ortak modeller, disk cache)
+ ince kaynak adaptörleri + kaynak başına tool modülleri.

## Kaynaklar (MVP)

| Kaynak | Kapsam |
|---|---|
| `bedesten` | Bedesten API: Yargıtay, Danıştay, yerel hukuk, istinaf, KYB kararları |
| `aym` | Anayasa Mahkemesi Kararlar Bilgi Bankası: NormDenetimi + BireyselBaşvuru |
| `emsal` | UYAP Emsal kararları (yeni emsal-karar servisi, Bedesten hostunda) |
| `kik` | Kamu İhale Kurulu kararları (EKAP v2: uyuşmazlık/düzenleyici/mahkeme; imzalı istekler) |

Yeni kaynak eklemek: `sources/` altına adaptör + `tools/` altına kayıt +
`FACTORIES`/`_REGISTRARS` sözlüklerine birer satır.

> **Durum notu (12 Ara 2026):** Üç kaynak da canlıda doğrulandı.
> Emsal'in eski `/aramadetaylist` endpoint'i 405 dönüyordu; SPA bundle
> analizinde yeni sözleşme bulundu: servis Bedesten hostunda
> (`bedesten.adalet.gov.tr/emsal-karar/*`, `getEmsalKarar`/`getDocContent`),
> `itemTypeList` filtresi UI şemasıyla (`sortFieldKod`, `sortDirection:"DESC"`)
> çalışıyor. Uyuşmazlık/AYM/AİHM tipleri de bu servisten geliyor.

## Araçlar (tool'lar)

Her kaynak için bir arama ve bir belge aracı:

- `search_bedesten` / `get_bedesten_document`
- `search_aym` / `get_aym_document`
- `search_emsal` / `get_emsal_document` (yeni emsal-karar servisi; `item_types` filtresi destekler)
- `search_semantic` — önceden çekilmiş belgeler üstünde yerel arama; `ICTIHAT_EMBEDDING=fastembed` ise ONNX embedding (paraphrase-multilingual-MiniLM-L12-v2, ilk kullanımda iner ~470 MB), değilse TF-IDF lexical yedek. Vektörler `semantic/` cache'inde saklanır

Belge araçları tam metni **sayfalı** döndürür (varsayılan 5000 karakter;
`ICTIHAT_CHUNK_SIZE`). Karar metinleri disk cache'inde tutulur
(`~/.cache/ictihat-mcp/documents`), ikinci çağrıda kaynağa gidilmez.

## Sorgu zekâsı ve rerank

- Sorgu söz dizimi: `"tam ifade"`, `+zorunlu`, `-hariç` (Bedesten). Bedesten
  aracında `exact_phrase: true` tüm sorguyu tam-ifade yapar — gevşek kelime
  aramasının yüz binlerce sonucunu iki rakama indirebilir.
- `rerank_limit` (0-20, varsayılan 0): ilk N kaydı belge metnine göre puanlar
  (tam-ifade yoğunluğu + hüküm bölümü ağırlığı + terim kapsama) ve yeniden
  sıralar; her kayda `score` alanı eklenir. Türkçe karakter duyarsızdır
  (İ/i, ş/s farkı puanlamayı etkilemez).
- Arka plan: bkz. `src/ictihat_mcp/core/query.py`.

## Kurulum / çalıştırma

```bash
uv sync
uv run ictihat-mcp            # stdio MCP sunucusu
uv run pytest                 # testler (canlı API gerektirmez)
```

MCP istemci ayarı (örn. OpenCode / Claude Desktop):

```json
{
  "mcp": {
    "ictihat": {
      "type": "local",
      "command": ["uv", "--directory", "/home/keke/Applications/ictihat-mcp", "run", "ictihat-mcp"]
    }
  }
}
```

## Ayarlar (env)

| Değişken | Varsayılan | Anlam |
|---|---|---|
| `ICTIHAT_SOURCES` | `bedesten,aym,emsal` | Açık kaynaklar (virgüllü) |
| `ICTIHAT_TIMEOUT_S` | `60` | İstek zaman aşımı |
| `ICTIHAT_CHUNK_SIZE` | `5000` | Belge sayfa boyutu |
| `ICTIHAT_CACHE` | `1` | Disk cache açık mı |
| `ICTIHAT_CACHE_DIR` | `~/.cache/ictihat-mcp/documents` | Cache dizini |
| `<KAYNAK>_RATE_*` | kapasite 1, dolum 3,5 sn | Kaynak başına hız sınırı; örn. `BEDESTEN_RATE_REFILL_S`. Ad kalıbı: `<KAYNAK>_RATE_CAPACITY`, `<KAYNAK>_RATE_REFILL_S`, `<KAYNAK>_RATE_MAX_WAIT_S` |
| `EMSAL_VERIFY` | `1` | Emsal TLS doğrulaması (sertifika sorununda `0`) |
| `ICTIHAT_RATE_WAIT_MAX_S` | `20` | 429/bucket durumunda yeniden deneme bekleme üst sınırı |
| `ICTIHAT_SEARCH_CACHE_TTL_S` | `300` | Arama yanıtı bellek cache süresi (0=kapalı) |

Hız sınırı notları: Bedesten/Emsal varsayılanı burst 3 + ortalama 1 istek/3,5 sn
(ölçülen IP sınırı ~10 istek/30 sn), AYM burst 5 + 1/sn. Bucket durumu cache
dizini altında `ratelimit/<kaynak>.json` dosyasında paylaşılır — aynı makinedeki
birden çok süreç aynı limiti görür. 429'da bir kez (sınırlı beklemeyle) yeniden
denenir; ikinci 429 yapılandırılmış `rate_limited` hatası olarak döner.

## Mimari notlar

- `core/http.py` `BaseSourceClient`: tembel httpx istemcisi, token bucket,
  429 → yapılandırılmış `RateLimited`, sınırlı yeniden deneme.
- `core/ratelimit.py`: Bedesten/Emsal için upstream'de kopyalanmış sınıfın
  tek genelleştirilmiş hâli.
- `core/models.py`: kaynaktan bağımsız `SearchHit` / `SearchResult` /
  `DecisionDocument` / `DocumentPage` şemaları.
- `core/markdown.py`: hafif HTML→Markdown (markdownify) + PDF (pypdf);
  MarkItDown'ın ağır bağımlılık zinciri yok.
- Yük desenleri (Bedesten/UYAP/AYM KBB) `saidsurucu/yargi-mcp` (MIT)
  projesinden doğrulanarak alındı; kod bu projede yeniden yazıldı.

## Canlı duman testi

```bash
uv run python scripts/live_smoke.py   # her kaynakta 1 arama + 1 belge (canlı, yavaş olabilir)
```
