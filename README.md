# eyes-of-google

**Google aramalarını terminalde kur, dene ve tekrar kullan.** Tam ifade, site, dosya türü, tarih ve dil filtrelerini tek sorguda birleştir. Sonucu Google’da aç, panoya kopyala veya doğrudan dosyaya yaz.

![Terminal menüsünde Türkçe forum araması ve sorgu önizlemesi](docs/images/terminal-menu.png)

[Hızlı başlangıç](#hızlı-başlangıç) · [Terminal kısayolları](#terminal-kısayolları) · [Komut satırı](#komut-satırı) · [Masaüstü](#masaüstü)

## Hızlı başlangıç

Linux’ta Python 3.9 veya üzeri yeterli. Terminal menüsü için Python’un `curses` modülü, tarayıcıda açma için varsayılan bir tarayıcı gerekir. Proje klasöründe çalıştır:

```bash
./search.py
```

1. **Tüm kelimeler** alanına konunu yaz. Örneğin `mekanik klavye önerileri`.
2. **Sonuç türü** alanından Forumlar, Görseller, Videolar, Haberler, Alışveriş veya Web’i seç.
3. **Sorguyu önizle** ile Google’a gönderilecek ifadeyi ve bağlantıyı gör. **Google’da aç** ile aramayı başlat.

**Site ve dosya türüyle başla.** Anahtar kelime vermeden bir sitedeki belirli dosyaları arayabilirsin. Dosya türleri menüsünde birden fazla uzantıyı `Boşluk` ile işaretle, sonra **Seçimi uygula** satırını seç.

## Terminalde neler var?

| İşlem | Menüden yapabileceklerin |
| --- | --- |
| Sorgu oluştur | Tam ifade, alternatif ve hariç tutulan kelimeler, çoklu site, başlık, URL, sayfa metni, dosya türü, tarih ve sayı aralığı |
| Sonucu daralt | Tümü, Web, Görseller, Videolar, Haberler, Forumlar veya Alışveriş ve sonuç dili |
| Hızlı başla | Görsel, video, haber, forum, ürün, teknik yardım ve açık veri şablonları |
| Aramayı sakla | Favorileri kaydet, ad veya nota göre bul ve bir favorinin filtrelerini mevcut kelimelere uygula |
| Sorguları karşılaştır | Ayrı taslaklar aç, çoğalt, değişen alanları gör veya yalnız filtreleri sıfırla |
| Çıktı al | Sorguyu, bağlantıyı veya terminal komutunu panoya kopyala. Metin, URL, JSONL, CSV ya da Markdown yaz |

### Komut arama

`Ctrl+K` ile menüler arasında arama yap. `site:` yazınca site alanına, `video` yazınca Videolar’a, `Türkçe` yazınca dil seçimine, `JSONL` yazınca çıktı biçimine geçebilirsin.

![Ctrl+K komut aramasında dahil edilen ve hariç tutulan site seçenekleri](docs/images/terminal-finder.png)

### Çalışma alanı

Her taslak kendi kelimelerini, filtrelerini ve sonuç türünü tutar. **Taslakları karşılaştır** yalnız değişen alanları gösterir. Terminali normal kapattığında açık taslaklar ve son seçimin yerelde saklanır. Çalışma alanını `.eyes-of-google.json` dosyasıyla taşıyabilirsin. Favoriler için terminal ve masaüstü aynı JSON yedek biçimini kullanır.

![Forum ve video araması taslakları arasında site, tür ve dil farkları](docs/images/terminal-compare.png)

### Terminal kısayolları

| Tuş | İşlem |
| --- | --- |
| `↑` / `↓`, `Enter` | Gezin ve seç |
| `Esc` | Geri dön |
| `Ctrl+K` | Komut ara |
| `Tab` / `Shift+Tab` | Sonraki veya önceki taslağa geç |
| `W` | Çalışma alanı |
| `F` / `T` | Favoriler veya şablonlar |
| `/` / `P` | Filtreler veya sorgu önizlemesi |
| `C` / `S` | Panoya kopyala veya dosyaya yaz |

Terminalden panoya kopyalama Wayland’da `wl-copy`, X11’de `xclip` veya `xsel` kullanır.

## Komut satırı

Menüyü açmadan bağlantı veya yapılandırılmış çıktı oluşturabilirsin:

```bash
# Türkçe forum aramasının bağlantısını üret
./search.py --all-words "mekanik klavye önerileri" --mode forums --language tr --output url

# Açık veri sitesinde kelime kullanmadan CSV ve XLSX ara
./search.py --site data.gov --filetype "csv, xlsx" --output url

# Sorguyu ve bağlantıyı JSONL olarak kaydet
./search.py --query "climate report" --site nasa.gov --filetype pdf \
  --date-after 2024-01-01 --output jsonl > sorgu.jsonl

# Hazır parametrelerle etkileşimli menüye gir
./search.py --menu --all-words "kablosuz kulaklık" --mode shopping
```

| Seçenek | İşlev |
| --- | --- |
| `--query`, `--all-words` | Tam ifade ve tüm kelimeler |
| `--any-words`, `--exclude` | Virgülle ayrılmış alternatifler ve hariç tutulacak ifadeler |
| `--site`, `--exclude-sites` | Virgülle ayrılmış alan adları veya URL önekleri |
| `--filetype` | Virgülle ayrılmış dosya uzantıları |
| `--title`, `--inurl`, `--intext` | Başlıkta, URL’de veya sayfa metninde ifade |
| `--date-after`, `--date-before` | `YYYY-AA-GG` biçiminde güncellenme tarihi |
| `--number-range` | `2020..2030` biçiminde sayı aralığı |
| `--mode` | `all`, `web`, `images`, `videos`, `news`, `forums`, `shopping` |
| `--language` | `tr`, `en` veya `de` gibi sonuç dili kodu |
| `--output` | `-` (metin), `url`, `jsonl`, `csv`, `markdown` |

Doğrudan komutlar sorgu ve bağlantı üretir. Etkileşimli menüdeki **Google’da aç** tarayıcıya gönderir. Google’ın operatörleri ve dil filtresi sonuç türüne göre farklı davranabilir. [Google arama operatörleri](https://support.google.com/websearch/answer/2466433?hl=en) · [Sonuç dili](https://support.google.com/websearch/answer/13511324?hl=en)

## Masaüstü

PySide6, aynı sorgu motorunu sekmeli bir Qt arayüzüyle açar. Arama önizlemesi, etiketli favoriler, kaynak defteri, okuma listesi ve Markdown raporları da bulunur.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install PySide6
./desktop.py
```

![Koyu Breeze temasında sekmeli Qt sorgu arayüzü ve görsel arama önizlemesi](docs/images/desktop.png)

Masaüstünde `Ctrl+T` sekme açar, `Ctrl+K` sekme veya kaynak bulur, `Ctrl+O` proje açar ve `Ctrl+Shift+S` projeyi kaydeder.

## Geliştirme

```bash
python3 -m unittest -v test_search
```

Terminal favorileri ve çalışma alanı, `$XDG_DATA_HOME/eyes-of-google/` altında saklanır. `XDG_DATA_HOME` ayarlı değilse dizin `~/.local/share/eyes-of-google/` olur.

README’nin ekran görüntüsü, örnek komut ve kısayol düzeni için incelenen projeler. [fzf](https://github.com/junegunn/fzf) · [Lazygit](https://github.com/jesseduffield/lazygit) · [Gum](https://github.com/charmbracelet/gum)

Geliştiren [Kaan](https://github.com/kaandgnsh).
