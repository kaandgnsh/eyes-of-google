#!/usr/bin/env python3
"""Google arama sorgusu ve bağlantısı oluştur."""

import argparse
import csv
import io
import json
import re
import shlex
import sys
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from urllib.parse import urlencode

from branding import APP_NAME

SEARCH_MODES = {
    "all": ("Tümü", {}),
    "web": ("Web", {"udm": "14"}),
    "images": ("Görseller", {"udm": "2"}),
    "videos": ("Videolar", {"udm": "7"}),
    "news": ("Haberler", {"tbm": "nws"}),
    "forums": ("Forumlar", {"udm": "6"}),
    "shopping": ("Alışveriş", {"udm": "28"}),
}

RESULT_LANGUAGES = {
    "tr": "Türkçe",
    "en": "İngilizce",
    "de": "Almanca",
    "ar": "Arapça",
    "zh-CN": "Çince (Basitleştirilmiş)",
    "zh-TW": "Çince (Geleneksel)",
    "id": "Endonezce",
    "fr": "Fransızca",
    "nl": "Hollandaca",
    "es": "İspanyolca",
    "sv": "İsveççe",
    "it": "İtalyanca",
    "ja": "Japonca",
    "ko": "Korece",
    "pl": "Lehçe",
    "pt": "Portekizce",
    "ru": "Rusça",
    "el": "Yunanca",
}


def search_mode(value):
    mode = value.lower()
    if mode not in SEARCH_MODES:
        raise ValueError(f"Şu türlerden birini kullan: {', '.join(SEARCH_MODES)}.")
    return "" if mode == "all" else mode


def result_language(value):
    for code in RESULT_LANGUAGES:
        if value.lower() == code.lower():
            return code
    raise ValueError(f"Desteklenen dil kodları: {', '.join(RESULT_LANGUAGES)}.")


def phrase(value):
    value = " ".join(value.split())
    if not value or '"' in value or not value.isprintable():
        raise ValueError("Boş olmayan, çift tırnaksız bir metin gir.")
    return value


def site_prefix(value):
    if not value or not value.isprintable() or re.search(r'\s|["<>()]', value):
        raise ValueError("Boşluksuz bir alan adı veya URL öneki gir.")
    return value


def site_list(value):
    return ", ".join(
        dict.fromkeys(site_prefix(item.strip()) for item in value.split(","))
    )


def number_range(value):
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*\.\.\s*([0-9]+(?:\.[0-9]+)?)", value)
    if not match:
        raise ValueError("1990..2010 gibi iki sayı gir.")
    lower, upper = match.groups()
    if Decimal(lower) > Decimal(upper):
        raise ValueError("İlk sayı son sayıdan büyük olamaz.")
    return f"{lower}..{upper}"


def file_extension(value):
    extension = value.removeprefix(".")
    if not re.fullmatch(r"[a-zA-Z0-9]+", extension):
        raise ValueError("Dosya uzantılarını virgülle ayır. Örnek: pdf, csv, xlsx.")
    return extension.lower()


def file_extensions(value):
    return ", ".join(
        dict.fromkeys(file_extension(item.strip()) for item in value.split(","))
    )


def iso_date(value):
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise ValueError("YYYY-AA-GG biçiminde geçerli bir tarih gir.")


def comma_list(value):
    return ", ".join(phrase(item) for item in value.split(","))


def search_term(value):
    if re.fullmatch(r"[^\s:()\-][^\s:()]*", value) and value not in {"OR", "AND"}:
        return value
    return f'"{value}"'


def alternatives(parts):
    return f"({' OR '.join(parts)})" if len(parts) > 1 else parts[0]


# Alan etiketleri ve doğrulayıcılar CLI ile masaüstü arayüzünde ortaktır.
FIELDS = {
    "query": ("Tam ifade", phrase),
    "all_words": ("Tüm kelimeler", phrase),
    "any_words": ("Herhangi biri", comma_list),
    "exclude": ("Dışlananlar", comma_list),
    "site": ("Dahil edilen siteler", site_list),
    "exclude_sites": ("Dışlanan siteler", site_list),
    "filetype": ("Dosya türleri", file_extensions),
    "title": ("Başlıkta", phrase),
    "inurl": ("URL’de", phrase),
    "intext": ("Sayfa metninde", phrase),
    "date_after": ("Başlangıç tarihi", iso_date),
    "date_before": ("Bitiş tarihi", iso_date),
    "number_range": ("Sayı aralığı", number_range),
    "mode": ("Sonuç türü", search_mode),
    "language": ("Sonuç dili", result_language),
}

OUTPUTS = ("-", "url", "jsonl", "csv", "markdown")


@dataclass
class GoogleDorkSearch:
    query: str = ""
    site: str = ""
    filetype: str = ""
    inurl: str = ""
    intext: str = ""
    date_before: str = ""
    date_after: str = ""
    all_words: str = ""
    any_words: str = ""
    exclude: str = ""
    title: str = ""
    exclude_sites: str = ""
    number_range: str = ""
    mode: str = ""
    language: str = ""

    def validated(self):
        values = {}
        for name, (label, validator) in FIELDS.items():
            value = getattr(self, name).strip()
            if value:
                try:
                    values[name] = validator(value)
                except ValueError as error:
                    raise ValueError(f"{label} · {error}") from error

        positive_fields = (
            "query",
            "all_words",
            "any_words",
            "site",
            "filetype",
            "title",
            "inurl",
            "intext",
        )
        if not any(values.get(name) for name in positive_fields):
            raise ValueError(
                "Bir arama terimi, site, dosya türü, başlık, URL veya sayfa metni gir."
            )

        after, before = values.get("date_after"), values.get("date_before")
        if after and before and after >= before:
            raise ValueError("Başlangıç tarihi bitiş tarihinden önce olmalı.")

        return replace(self, **{name: values.get(name, "") for name in FIELDS})

    def build_dork(self):
        parts = [f'"{self.query}"'] if self.query else []
        parts.extend(search_term(word) for word in self.all_words.split())
        if self.any_words:
            parts.append(
                alternatives(
                    [search_term(item.strip()) for item in self.any_words.split(",")]
                )
            )
        if self.exclude:
            parts.extend(
                f"-{search_term(item.strip())}" for item in self.exclude.split(",")
            )
        if self.site:
            sites = [f"site:{item.strip()}" for item in self.site.split(",")]
            parts.append(alternatives(sites))
        if self.exclude_sites:
            parts.extend(
                f"-site:{item.strip()}" for item in self.exclude_sites.split(",")
            )
        if self.filetype:
            parts.append(
                alternatives(
                    [f"filetype:{item.strip()}" for item in self.filetype.split(",")]
                )
            )

        for operator, value in (
            ("intitle", self.title),
            ("inurl", self.inurl),
            ("intext", self.intext),
            ("after", self.date_after),
            ("before", self.date_before),
        ):
            if value:
                if " " in value:
                    value = f'"{value}"'
                parts.append(f"{operator}:{value}")
        if self.number_range:
            parts.append(self.number_range)
        return " ".join(parts)

    def result(self):
        dork = self.build_dork()
        params = {"q": dork, **SEARCH_MODES[self.mode or "all"][1]}
        if self.language:
            params["lr"] = f"lang_{self.language}"
        url = "https://www.google.com/search?" + urlencode(params)
        return dork, url

    def shell_command(self):
        args = ["./search.py"]
        for name in FIELDS:
            if value := getattr(self, name):
                args.append(f"--{name.replace('_', '-')}={value}")
        return shlex.join(args)


def format_output(dork, url, output):
    if output == "url":
        return f"{url}\n"
    if output == "jsonl":
        return json.dumps({"dork": dork, "url": url}, ensure_ascii=False) + "\n"
    if output == "csv":
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(("dork", "url"))
        writer.writerow((dork, url))
        return buffer.getvalue()
    if output == "markdown":
        return f"## Google arama sorgusu\n\n    {dork}\n\n[Google’da ara](<{url}>)\n"
    return f"Sorgu  {dork}\nGoogle {url}\n"


def main():
    parser = argparse.ArgumentParser(
        description=f"{APP_NAME} · Google arama sorgusu ve bağlantısı oluştur.",
        allow_abbrev=False,
    )
    cli_help = {
        "any_words": "Alternatif kelimeler veya ifadeler (virgülle ayır)",
        "exclude": "Hariç tutulacak kelimeler veya ifadeler (virgülle ayır)",
        "site": "Dahil edilecek alan adları veya URL önekleri (virgülle ayır)",
        "exclude_sites": "Dışlanacak alan adları veya URL önekleri (virgülle ayır)",
        "date_after": "Başlangıç tarihi (YYYY-AA-GG)",
        "date_before": "Bitiş tarihi (YYYY-AA-GG)",
        "number_range": "Sayı aralığı (ör. 1990..2010)",
        "filetype": "Dosya uzantıları (virgülle ayır)",
        "mode": f"Sonuç türü ({', '.join(SEARCH_MODES)})",
        "language": f"Sonuç dili ({', '.join(RESULT_LANGUAGES)})",
    }
    for name, (label, _) in FIELDS.items():
        parser.add_argument(
            f"--{name.replace('_', '-')}", default="", help=cli_help.get(name, label)
        )
    parser.add_argument(
        "--output",
        choices=OUTPUTS,
        default="-",
        help="Çıktı biçimi (varsayılan terminal)",
    )
    parser.add_argument(
        "--menu", action="store_true", help="Etkileşimli terminal menüsünü aç"
    )
    args = parser.parse_args()

    search = GoogleDorkSearch(**{name: getattr(args, name) for name in FIELDS})
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if args.menu or (interactive and len(sys.argv) == 1):
        if not interactive:
            parser.error("Menüyü etkileşimli bir terminalde aç.")
        import curses

        from terminal_menu import run_menu

        try:
            output = run_menu(search, args.output)
        except KeyboardInterrupt:
            return
        except curses.error as error:
            parser.error(f"Terminal menüsü açılamadı. {error}")
        if output is not None:
            print(output, end="")
        return

    try:
        search = search.validated()
    except ValueError as error:
        parser.error(str(error))

    print(format_output(*search.result(), args.output), end="")


if __name__ == "__main__":
    main()
