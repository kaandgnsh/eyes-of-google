"""Sorgu sekmelerine bağlı kaynak kayıtları ve Markdown çıktısı."""

import html
import re
from dataclasses import dataclass, replace
from urllib.parse import quote, urlsplit

from library import search_key

STATUSES = {"todo": "Okunacak", "reading": "Okunuyor", "done": "Okundu"}


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    status: str = "todo"
    note: str = ""

    def validated(self):
        url = self.url.strip()
        if not url.isprintable() or re.search(r'[\s<>"\\]', url):
            raise ValueError("Boşluksuz bir HTTP veya HTTPS bağlantısı gir.")
        try:
            parts = urlsplit(url)
            host = parts.hostname
            port = parts.port
        except ValueError as error:
            raise ValueError("Geçerli bir HTTP veya HTTPS bağlantısı gir.") from error
        if (
            parts.scheme not in ("http", "https")
            or not host
            or parts.username is not None
            or port == 0
        ):
            raise ValueError("Geçerli bir HTTP veya HTTPS bağlantısı gir.")
        title = " ".join(self.title.split()) or host
        if not title.isprintable():
            raise ValueError("Kaynak başlığını kontrol et.")
        if self.status not in STATUSES:
            raise ValueError("Geçerli bir okuma durumu seç.")
        return replace(self, title=title, url=url, note=self.note.strip())

    def key(self):
        parts = urlsplit(self.url)
        return (
            parts.scheme,
            parts.hostname,
            parts.port or (443 if parts.scheme == "https" else 80),
            parts.path or "/",
            parts.query,
            parts.fragment,
        )

    def host(self):
        return urlsplit(self.url).hostname or ""

    def matches(self, tokens, context=""):
        content = search_key(
            " ".join((context, self.title, self.url, self.note, STATUSES[self.status]))
        )
        return all(token in content for token in tokens)


def restore_sources(records):
    if not isinstance(records, list):
        return []
    sources = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        data = {
            name: record[name]
            for name in ("title", "url", "status", "note")
            if name in record
        }
        if (
            "title" not in data
            or "url" not in data
            or not all(isinstance(value, str) for value in data.values())
        ):
            continue
        try:
            source = Source(**data).validated()
        except ValueError:
            continue
        sources.setdefault(source.key(), source)
    return list(sources.values())


def markdown_text(text):
    escaped = html.escape(text, quote=False)
    return re.sub(r"([\\`*_\[\]{}()#|~!+\-])", r"\\\1", escaped)


def notebook_sections(sources, search_result=None, level=2):
    heading = "#" * level
    lines = []
    if search_result:
        dork, url = search_result
        lines.extend(
            (f"{heading} Sorgu", "", f"    {dork}", "", f"[Google’da aç](<{url}>)", "")
        )
    lines.extend((f"{heading} Kaynaklar", ""))
    for source in sources:
        url = html.escape(quote(source.url, safe=":/?#[]@!$&'()*+,;=%"), quote=False)
        lines.extend(
            (
                f"{heading}# [{markdown_text(source.title)}](<{url}>)",
                "",
                STATUSES[source.status],
                "",
            )
        )
        if source.note:
            lines.extend(
                f"> {markdown_text(line)}" for line in source.note.splitlines()
            )
            lines.append("")
    return lines


def notebook_markdown(title, sources, search_result=None):
    lines = [
        f"# {markdown_text(title)}",
        "",
        *notebook_sections(sources, search_result),
    ]
    return "\n".join(lines).rstrip() + "\n"
