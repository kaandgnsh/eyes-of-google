"""Masaüstü sorgu sekmelerinin oturum ve proje biçimleri."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace

from branding import APP_NAME
from library import search_key
from search import FIELDS, GoogleDorkSearch
from sources import STATUSES, Source, markdown_text, notebook_sections, restore_sources

PROJECT_KIND = f"{APP_NAME}-project"
LEGACY_PROJECT_KIND = "google-dork-tool-project"
PROJECT_VERSION = 1


@dataclass
class Draft:
    fields: dict[str, str] = field(default_factory=dict)
    title: str = ""
    favorite: str = ""
    sources: list[Source] = field(default_factory=list)

    def label(self):
        if self.title:
            return self.title
        for key in ("query", "all_words", "any_words", "site"):
            value = " ".join(self.fields.get(key, "").split())
            if value:
                return value
        return self.sources[0].title if self.sources else "Yeni sorgu"

    def has_content(self):
        return bool(self.title or self.sources or any(self.fields.values()))

    def copy(self):
        return Draft(self.fields.copy(), self.title, self.favorite, self.sources.copy())


def serialize_workspace(drafts, active_index):
    return json.dumps(
        {"tabs": [asdict(draft) for draft in drafts], "active": active_index},
        ensure_ascii=False,
    )


def decode_draft(tab):
    if not isinstance(tab, dict):
        return Draft()
    raw_fields = tab.get("fields")
    fields = {}
    if isinstance(raw_fields, dict):
        fields = {
            key: value
            for key, value in raw_fields.items()
            if key in FIELDS and isinstance(value, str) and value
        }
    for key in ("mode", "language"):
        if key in fields:
            try:
                value = FIELDS[key][1](fields.pop(key).strip())
            except ValueError:
                continue
            if value:
                fields[key] = value
    title = tab.get("title")
    favorite = tab.get("favorite")
    return Draft(
        fields,
        title if isinstance(title, str) and title.isprintable() else "",
        favorite if isinstance(favorite, str) else "",
        restore_sources(tab.get("sources")),
    )


def restore_workspace(raw):
    try:
        workspace = json.loads(raw)
    except (TypeError, ValueError):
        return [Draft()], 0
    if not isinstance(workspace, dict) or not isinstance(workspace.get("tabs"), list):
        return [Draft()], 0

    drafts = [decode_draft(tab) for tab in workspace["tabs"]]
    if not drafts:
        return [Draft()], 0
    active = workspace.get("active")
    return drafts, active if valid_index(active, drafts) else 0


def valid_index(index, drafts):
    return type(index) is int and 0 <= index < len(drafts)


def project_json(drafts, active_index):
    records = [
        {
            "fields": draft.fields,
            "title": draft.title,
            "sources": [asdict(source) for source in draft.sources],
        }
        for draft in drafts
    ]
    data = {
        "kind": PROJECT_KIND,
        "version": PROJECT_VERSION,
        "active": active_index,
        "tabs": records,
    }
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def read_project(raw):
    project = json.loads(raw)
    if not isinstance(project, dict) or project.get("kind") not in (
        PROJECT_KIND,
        LEGACY_PROJECT_KIND,
    ):
        raise ValueError("Bu dosya bir araştırma projesi değil.")
    version = project.get("version")
    if type(version) is not int or version != PROJECT_VERSION:
        raise ValueError("Proje dosyasının sürümü desteklenmiyor.")
    tabs = project.get("tabs")
    active = project.get("active")
    if not isinstance(tabs, list) or not valid_index(active, tabs):
        raise ValueError("Projenin sekme listesi veya seçili sekmesi geçersiz.")
    drafts = []
    for index, record in enumerate(tabs, 1):
        if not isinstance(record, dict):
            raise TypeError(f"{index}. sekme okunamadı.")
        draft = decode_draft(record)
        if (
            record.get("fields") != draft.fields
            or record.get("title") != draft.title
            or record.get("sources") != [asdict(source) for source in draft.sources]
        ):
            raise ValueError(f"{index}. sekmede geçersiz alan veya kaynak var.")
        draft.favorite = ""
        drafts.append(draft)
    return drafts, active


def draft_key(draft):
    return draft.title, tuple(sorted(draft.fields.items())), tuple(draft.sources)


def merge_project(current, incoming, incoming_active):
    merged = list(current)
    has_workspace = len(incoming) > 1 or incoming[0].has_content()
    if has_workspace and len(merged) == 1 and not merged[0].has_content():
        merged.clear()
    slots = defaultdict(list)
    for index, draft in enumerate(merged):
        slots[draft_key(draft)].append(index)

    seen = Counter()
    selected = 0
    added = 0
    for index, draft in enumerate(incoming):
        key = draft_key(draft)
        occurrence = seen[key]
        seen[key] += 1
        if occurrence == len(slots[key]):
            slots[key].append(len(merged))
            merged.append(draft)
            added += 1
        if index == incoming_active:
            selected = slots[key][occurrence]
    return merged, selected, added


@dataclass(frozen=True)
class WorkspaceHit:
    tab: int
    source: int | None
    title: str
    location: str


@dataclass(frozen=True)
class ReadingEntry:
    tab: int
    position: int
    title: str
    source: Source


def reading_entries(drafts, text="", status=""):
    tokens = search_key(text).split()
    return [
        ReadingEntry(index, position, draft.label(), source)
        for index, draft in enumerate(drafts)
        for position, source in enumerate(draft.sources)
        if (not status or source.status == status)
        and (not tokens or source.matches(tokens, draft.label()))
    ]


def find_workspace(drafts, text):
    tokens = search_key(text).split()
    tabs = []
    for index, draft in enumerate(drafts):
        name = draft.label()
        fields = search_key(" ".join((name, *draft.fields.values())))
        if all(token in fields for token in tokens):
            tabs.append(WorkspaceHit(index, None, name, f"{index + 1}. sorgu sekmesi"))
    if not tokens:
        return tabs
    return tabs + [
        WorkspaceHit(
            entry.tab,
            entry.position,
            entry.source.title,
            f"{entry.title} · {entry.source.host()}",
        )
        for entry in reading_entries(drafts, text)
    ]


def project_markdown(drafts, entries=None):
    if entries is None:
        heading = "Araştırma raporu"
        tabs = [draft for draft in drafts if draft.has_content()]
    else:
        heading = "Okuma listesi"
        selected = defaultdict(list)
        for entry in entries:
            selected[entry.tab].append(entry.source)
        tabs = [
            replace(draft, sources=selected[index])
            for index, draft in enumerate(drafts)
            if index in selected
        ]
    counts = Counter(source.status for draft in tabs for source in draft.sources)
    lines = [
        f"# {heading}",
        "",
        f"{len(tabs)} sekme · {sum(counts.values())} kaynak",
        "",
    ]
    if counts:
        lines.extend(
            f"- {label}: {counts[status]}" for status, label in STATUSES.items()
        )
        lines.append("")

    for draft in tabs:
        name = markdown_text(" ".join(draft.label().split()))
        lines.extend((f"## {name}", ""))
        result = None
        if draft.fields:
            try:
                result = GoogleDorkSearch(**draft.fields).validated().result()
            except ValueError:
                lines.extend(("### Taslak sorgu", ""))
                for key, text in draft.fields.items():
                    label = FIELDS[key][0]
                    lines.append(
                        f"- **{label}** — {markdown_text(' '.join(text.split()))}"
                    )
                lines.append("")
        if result or draft.sources:
            lines.extend(notebook_sections(draft.sources, result, level=3))
        if result and not draft.sources:
            lines.extend(("Bu sekmede kaynak kaydı yok.", ""))
    return "\n".join(lines).rstrip() + "\n"
