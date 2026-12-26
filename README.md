# ictihat-mcp

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)

Türk içtihat kaynakları için **modüler** bir [MCP](https://modelcontextprotocol.io)
sunucusu. Yargıtay/Danıştay kararları (Bedesten), Anayasa Mahkemesi kararları
ve UYAP Emsal kararlarını yapay zekâ istemcilerinden (Claude Desktop, Claude
Code, OpenCode, Cursor vb.) arayıp tam metinlerini sayfalı olarak okumanızı sağlar.

> An MCP server for Turkish case law: Court of Cassation & Council of State
> (Bedesten), Constitutional Court (AYM) and UYAP Emsal. Modular sources,
> shared rate limiting, disk cache and paged full text. Unofficial; not legal advice.

## Ne sunar?

- **Üç varsayılan kaynak, yedi araç**: Bedesten, AYM ve Emsal için arama +
  belge getirme; ayrıca indirilmiş belgeler üstünde yerel arama.
- **Paylaşılan hız sınırı**: aynı makinedeki tüm MCP süreçleri tek token
  bucket'ı paylaşır; 429'da bekleyip yeniden dener, kaynağı kilitlemez.
- **Disk önbelleği**: karar metinleri `~/.cache/ictihat-mcp/documents`
  altında tutulur; ikinci çağrı kaynağa gitmez.
- **Türkçe duyarlı sorgu**: çift tırnak tam ifade, `+zorunlu`, `-hariç`;
  `exact_phrase` ve isteğe bağlı yeniden sıralama (`rerank_limit`).
- **Taşınabilir**: Linux, macOS ve Windows; Python 3.11+.

## Kaynaklar

| Kaynak | Kapsam | Varsayılan |
|---|---|---|
| `bedesten` | Bedesten API: Yargıtay, Danıştay, yerel hukuk, istinaf, KYB | açık |
| `aym` | Anayasa Mahkemesi Kararlar Bilgi Bankası: Norm Denetimi + Bireysel Başvuru | açık |
| `emsal` | UYAP Emsal kararları (Bedesten hostundaki emsal-karar servisi) | açık |
| `kik` | Kamu İhale Kurulu kararları (EKAP v2) | kapalı |
| `sayistay` | Sayıştay Genel Kurul / Temyiz Kurulu / daire kararları | kapalı |

KİK ve Sayıştay adaptörleri kodda hazırdır; açmak için
`ICTIHAT_SOURCES=bedesten,aym,emsal,kik,sayistay` verin.

> **Emsal notu:** Eski `/aramadetaylist` endpoint'i 405 dönüyordu. SPA bundle
> analizinde yeni sözleşme bulundu: servis Bedesten hostunda
> (`bedesten.adalet.gov.tr/emsal-karar/*`, `getEmsalKarar`/`getDocContent`),
> `itemTypeList` filtresi UI şemasıyla (`sortFieldKod`, `sortDirection:"DESC"`)
> çalışıyor. Uyuşmazlık/AYM/AİHM tipleri de bu servisten geliyor.

## Araçlar

| Araç | Ne yapar |
|---|---|
| `search_bedesten` | Bedesten'de arar. `court_types`, `chamber`, `date_start`/`date_end`, `exact_phrase`, `rerank_limit` (0-20); `page_size` 1-10 |
| `get_bedesten_document` | Bedesten kararının tam metnini sayfalı Markdown döndürür |
| `search_aym` | AYM kararlarında arar. `karar_tipi`: `NormDenetimi` veya `BireyselBasvuru`; `page_size` 1-50 |
| `get_aym_document` | AYM kararının tam metnini sayfalı getirir |
| `search_emsal` | Emsal kararlarında arar. `item_types` (`YARGITAYKARARI`, `YERELHUKUK`, `UYUSMAZLIK`, `ANAYASA`, `AIHM`, `KYB`), tarih aralığı; `page_size` 1-100 |
| `get_emsal_document` | Emsal kararının tam metnini sayfalı getirir |
| `search_semantic` | Daha önce çekilmiş belgeler üstünde yerel arama. Önce `get_*_document` ile korpus oluşturulmalı |

Belge araçları tam metni **sayfalı** döndürür (varsayılan 5000 karakter;
`ICTIHAT_CHUNK_SIZE`). `search_semantic` varsayılan olarak TF-IDF lexical
çalışır; `ICTIHAT_EMBEDDING=fastembed` ile ONNX embedding
(`paraphrase-multilingual-MiniLM-L12-v2`) kullanılır ve vektörler
`semantic/` altında saklanır.

## Hızlı başlangıç

Gereksinim: Python 3.11+ ve [uv](https://docs.astral.sh/uv/).

Klonlamadan, doğrudan GitHub'dan çalıştırın:

```bash
uvx --from "git+https://github.com/ozbayenes123-ops/ictihat-mcp@v0.1.0" ictihat-mcp
```

Git kurulu değilse aynı sürümün wheel'ini kullanın:

```bash
uvx --from "https://github.com/ozbayenes123-ops/ictihat-mcp/releases/download/v0.1.0/ictihat_mcp-0.1.0-py3-none-any.whl" ictihat-mcp
```

Kalıcı kurulum:

```bash
uv tool install --from "git+https://github.com/ozbayenes123-ops/ictihat-mcp@v0.1.0" ictihat-mcp
ictihat-mcp
```

Kaynaktan geliştirme:

```bash
git clone https://github.com/ozbayenes123-ops/ictihat-mcp
cd ictihat-mcp
uv sync
uv run ictihat-mcp            # stdio MCP sunucusu
uv run pytest                 # testler (canlı API gerektirmez)
```

Semantik aramada embedding kullanmak isterseniz:

```bash
uv tool install --with fastembed \
  --from "git+https://github.com/ozbayenes123-ops/ictihat-mcp@v0.1.0" ictihat-mcp
export ICTIHAT_EMBEDDING=fastembed
```

## MCP istemci ayarı

### Claude Desktop / `mcpServers` kullanan istemciler

```json
{
  "mcpServers": {
    "ictihat": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/ozbayenes123-ops/ictihat-mcp@v0.1.0",
        "ictihat-mcp"
      ]
    }
  }
}
```

### Claude Code

```bash
claude mcp add ictihat -- uvx --from \
  "git+https://github.com/ozbayenes123-ops/ictihat-mcp@v0.1.0" ictihat-mcp
```

### OpenCode

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "ictihat": {
      "type": "local",
      "command": [
        "uvx",
        "--from",
        "git+https://github.com/ozbayenes123-ops/ictihat-mcp@v0.1.0",
        "ictihat-mcp"
      ],
      "enabled": true
    }
  }
}
```

İlk çağrıda `uvx` depoyu ve bağımlılıkları indirir; sonraki açılışlar önbellekten gelir.

## Sorgu zekâsı ve yeniden sıralama

- Sorgu söz dizimi: `"tam ifade"`, `+zorunlu`, `-hariç` (Bedesten ve Emsal).
  Bedesten'de `exact_phrase: true` tüm sorguyu tam-ifade yapar — gevşek kelime
  aramasının yüz binlerce sonucunu iki rakama indirebilir.
- `rerank_limit` (0-20, varsayılan 0): ilk N kaydı belge metnine göre puanlar
  (tam-ifade yoğunluğu + hüküm bölümü ağırlığı + terim kapsama) ve yeniden
  sıralar; her kayda `score` alanı eklenir. Türkçe karakter duyarsızdır
  (İ/i, ş/s farkı puanlamayı etkilemez).
- Emsal'de boşlukla ayrılan terimler AND'lenir; `-terim` dışlar, `"ifade"`
  tam ifade arar.

## Ayarlar (ortam değişkenleri)

| Değişken | Varsayılan | Anlam |
|---|---|---|
| `ICTIHAT_SOURCES` | `bedesten,aym,emsal` | Açık kaynaklar (virgüllü) |
| `ICTIHAT_TIMEOUT_S` | `60` | İstek zaman aşımı |
| `ICTIHAT_CHUNK_SIZE` | `5000` | Belge sayfası karakter boyutu |
| `ICTIHAT_CACHE` | `1` | Disk önbelleği açık mı |
| `ICTIHAT_CACHE_DIR` | `~/.cache/ictihat-mcp/documents` | Önbellek dizini |
| `ICTIHAT_EMBEDDING` | `lexical` | `fastembed` ile vektör araması |
| `ICTIHAT_EMBED_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Embedding modeli |
| `EMSAL_VERIFY` | `1` | Emsal TLS doğrulaması (sertifika sorununda `0`) |
| `ICTIHAT_RATE_WAIT_MAX_S` | `20` | 429/bucket durumunda yeniden deneme bekleme üst sınırı |
| `ICTIHAT_SEARCH_CACHE_TTL_S` | `300` | Arama yanıtı bellek önbelleği (0=kapalı) |
| `<KAYNAK>_RATE_CAPACITY` | kaynağa göre | Bucket kapasitesi (burst) |
| `<KAYNAK>_RATE_REFILL_S` | kaynağa göre | İstekler arası ortalama saniye |
| `<KAYNAK>_RATE_MAX_WAIT_S` | kaynağa göre | Yerel kuyrukta bekleme üst sınırı |

Örnek: `BEDESTEN_RATE_REFILL_S=5`, `AYM_RATE_CAPACITY=3`.

## Hız sınırı ve önbellek

Bedesten/Emsal varsayılanı burst 3 + ortalama 1 istek/3,5 sn (ölçülen IP
sınırı ~10 istek/30 sn), AYM burst 5 + 1/sn. Bucket durumu önbellek dizini
altında `ratelimit/<kaynak>.json` dosyasında paylaşılır — aynı makinedeki
birden çok süreç aynı limiti görür. 429'da bir kez (sınırlı beklemeyle)
yeniden denenir; ikinci 429 yapılandırılmış `rate_limited` hatası olarak döner.

Lütfen varsayılanları düşürmeyin: bu sınırlar hem kaynak siteleri korumak
hem de hesabınızın/IP'nizin engellenmesini önlemek için ölçülmüştür.

## Mimari

- `core/http.py` — `BaseSourceClient`: tembel httpx istemcisi, token bucket,
  429 → yapılandırılmış `RateLimited`, sınırlı yeniden deneme.
- `core/ratelimit.py` — kaynaklar arası paylaşılan, taşınabilir dosya kilitli
  token bucket (`filelock`: Linux/macOS'ta flock, Windows'ta msvcrt).
- `core/models.py` — kaynaktan bağımsız `SearchHit` / `SearchResult` /
  `DecisionDocument` / `DocumentPage` şemaları.
- `core/markdown.py` — hafif HTML→Markdown (markdownify) + PDF (pypdf);
  ağır dönüştürme zinciri yok.
- `core/semantic.py` — önbellekteki belgeler üstünde lexical/vektör arama.
- `sources/` — ince kaynak adaptörleri; `tools/` — kaynak başına tool kaydı.

Yeni kaynak eklemek: `sources/` altına adaptör, `tools/` altına kayıt,
`FACTORIES`/`_REGISTRARS` sözlüklerine birer satır.

## Geliştirme ve katkı

```bash
uv sync
uv run pytest                     # birim testleri
uv run python scripts/live_smoke.py   # canlı duman testi (yavaş, gerçek API)
```

Testler Linux, macOS ve Windows'ta Python 3.11+ ile çalışacak şekilde
yazıldı. Hata bildirimi ve katkı için GitHub Issues/PR kullanabilirsiniz.
Kod stili mevcut dosyalardaki düzeni izler; yeni davranış için test ekleyin.

## Yasal uyarı

- Bu proje **resmî değildir**; Adalet Bakanlığı, UYAP, Yargıtay, Danıştay veya
  Anayasa Mahkemesi ile bağlantılı değildir.
- Yalnızca kamuya açık arama servislerini kullanır; veriler makinenizden
  dışarıya gönderilmez, telemetri yoktur.
- Kararların güncel ve doğru olduğunu **resmî kaynaktan teyit edin**. Çıktılar
  hukuki görüş değildir; sorumluluk kullanıcıdadır.
- Kaynak sitelerin kullanım koşullarına ve makul kullanım sınırlarına uyun.
  Varsayılan hız sınırlarını düşürmeyin, toplu kazıma (scraping) yapmayın.
- Yazılım MIT lisansıyla, **garanti olmaksızın** sunulur.

## Lisans ve atıf

MIT — bkz. [LICENSE](LICENSE).

Yük desenleri (Bedesten/UYAP/AYM KBB) `saidsurucu/yargi-mcp` (MIT) projesinden
doğrulanarak alındı; kod bu projede yeniden yazıldı. Kaynak servislerin
kendisi ilgili kurumlara aittir.
