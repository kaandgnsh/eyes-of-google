"""Yerel favorilerin eski ve taşınabilir biçimleri."""

import json
import unicodedata
from dataclasses import asdict, dataclass

from search import FIELDS, GoogleDorkSearch

BACKUP_VERSION = 1


def search_key(text):
    folded = unicodedata.normalize("NFKD", text.casefold()).replace("ı", "i")
    return "".join(char for char in folded if not unicodedata.combining(char))


def normalize_tags(tags):
    normalized = {}
    for tag in tags:
        tag = " ".join(tag.split())
        if tag:
            if not tag.isprintable() or "," in tag:
                raise ValueError("Etiketleri virgülle ayır.")
            normalized.setdefault(search_key(tag), tag)
    return tuple(normalized.values())


@dataclass
class Favorite:
    search: GoogleDorkSearch
    tags: tuple = ()
    note: str = ""

    def matches(self, tokens, name):
        content = search_key(
            " ".join((name, *self.tags, self.note, self.search.build_dork()))
        )
        return all(token in content for token in tokens)

    def to_dict(self):
        return {
            "search": asdict(self.search),
            "tags": list(self.tags),
            "note": self.note,
        }


def decode_entries(stored, *, legacy=False):
    if not isinstance(stored, dict):
        raise TypeError("Geçersiz favori listesi.")
    entries = {}
    for name, record in stored.items():
        if not name.strip() or not name.isprintable() or not isinstance(record, dict):
            raise ValueError("Geçersiz favori kaydı.")
        if legacy and "search" not in record:
            record = {"search": record}
        data = record.get("search")
        tags = record.get("tags", [])
        note = record.get("note", "")
        if (
            not isinstance(data, dict)
            or not isinstance(tags, list)
            or not isinstance(note, str)
            or not all(isinstance(tag, str) for tag in tags)
        ):
            raise TypeError(f"Favori kaydı okunamadı · {name}")
        if not data.keys() <= FIELDS.keys() or not all(
            isinstance(value, str) for value in data.values()
        ):
            raise ValueError(f"Geçersiz sorgu alanı · {name}")
        search = GoogleDorkSearch(**data).validated()
        entries[name] = Favorite(search, normalize_tags(tags), note.strip())
    return entries


def encode_entries(entries):
    return {name: favorite.to_dict() for name, favorite in entries.items()}


def backup_json(entries):
    return (
        json.dumps(
            {"version": BACKUP_VERSION, "favorites": encode_entries(entries)},
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )


def read_backup(text):
    data = json.loads(text)
    if not isinstance(data, dict) or type(data.get("version")) is not int:
        raise ValueError("Favori yedeği biçimi geçersiz.")
    if data["version"] != BACKUP_VERSION:
        raise ValueError("Favori yedeğinin sürümü desteklenmiyor.")
    return decode_entries(data.get("favorites"))


def merge_entries(current, incoming):
    merged = dict(current)
    for name, favorite in incoming.items():
        candidate = name
        index = 2
        while candidate in merged and merged[candidate] != favorite:
            candidate = f"{name} ({index})"
            index += 1
        merged[candidate] = favorite
    return merged
