"""Terminalde aranabilen komutlar ve seçenekler."""

from library import search_key
from search import FIELDS, RESULT_LANGUAGES, SEARCH_MODES

FORMATS = {
    "-": "Terminal",
    "url": "Bağlantı",
    "jsonl": "JSONL",
    "csv": "CSV",
    "markdown": "Markdown",
}

COMMANDS = {
    "open": ("Google’da aç", "Tarayıcı"),
    "preview": ("Sorguyu önizle", "Sorgu ve bağlantı"),
    "filters": ("Sorgu ve filtreler", "Operatörler"),
    "mode": ("Sonuç türünü seç", "Arama kategorisi"),
    "language": ("Sonuç dilini seç", "Dil filtresi"),
    "files": ("Dosya türlerini seç", "filetype"),
    "format": ("Çıktı biçimini seç", "Metin, bağlantı, JSONL, CSV, Markdown"),
    "copy:link": ("Bağlantıyı kopyala", "Pano URL"),
    "copy:query": ("Sorguyu kopyala", "Pano Google operatörleri"),
    "copy:command": ("Terminal komutunu kopyala", "Pano CLI"),
    "file": ("Çıktıyı dosyaya yaz", "Dışa aktar"),
    "favorites": ("Favoriler", "Kayıtlı aramalar ve JSON yedeği"),
    "templates": ("Şablonlar", "Hazır sorgular"),
    "workspace": ("Çalışma alanı", "Taslaklar ve proje"),
    "compare": (
        "Taslakları karşılaştır",
        "Farklı filtreleri ve arama alanlarını göster",
    ),
    "print": ("Çıktıyı yazdır ve çık", "Standart çıktı"),
    "clear": ("Sorguyu temizle", "Alanları sıfırla"),
}

FIELD_HINTS = {
    "query": "Tam eşleşme",
    "all_words": "Anahtar kelimeler",
    "any_words": "Alternatif ifadeler · OR",
    "exclude": "Hariç tut",
    "site": "site: Alan adı veya URL öneki",
    "exclude_sites": "-site: Alan adı hariç tut",
    "title": "intitle: Sayfa başlığı",
    "inurl": "inurl: URL içinde",
    "intext": "intext: Sayfa metninde",
    "date_after": "after: Tarihten sonra",
    "date_before": "before: Tarihten önce",
    "number_range": "Sayısal aralık",
}

CLIPBOARD_ITEMS = {
    "query": "Sorguyu kopyala",
    "link": "Bağlantıyı kopyala",
    "command": "Terminal komutunu kopyala",
}


def find_commands(text):
    tokens = search_key(text).split()
    choices = list(COMMANDS.items())
    if tokens:
        choices.extend(
            (f"field:{field}", (FIELDS[field][0], hint))
            for field, hint in FIELD_HINTS.items()
        )
        choices.extend(
            (f"mode:{code}", (label, f"Sonuç türü · {code}"))
            for code, (label, _) in SEARCH_MODES.items()
        )
        choices.extend(
            (f"language:{code}", (label, f"Sonuç dili · {code}"))
            for code, label in {"": "Fark etmez", **RESULT_LANGUAGES}.items()
        )
        choices.extend(
            (f"output:{code}", (label, "Çıktı biçimi"))
            for code, label in FORMATS.items()
        )
    phrase = " ".join(tokens)
    matched = []
    for action, (label, hint) in choices:
        name = search_key(label)
        content = f"{name} {search_key(hint)}"
        if all(token in content for token in tokens):
            rank = (name != phrase, not name.startswith(phrase))
            matched.append((rank, (action, label, hint)))
    return [entry for _, entry in sorted(matched, key=lambda item: item[0])]
