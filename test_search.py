"""Sorgu üretimi ve favori yedeği gerileme testleri."""

import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from branding import APP_NAME, PROJECT_EXTENSION
from library import (
    Favorite,
    backup_json,
    decode_entries,
    merge_entries,
    normalize_tags,
    read_backup,
    search_key,
)
from search import GoogleDorkSearch
from sources import Source, notebook_markdown, restore_sources
from terminal_clipboard import copy_text
from terminal_commands import find_commands
from terminal_favorites import TerminalFavorites, save_backup
from terminal_workspace import TerminalWorkspace, compare_drafts
from workspace import (
    Draft,
    find_workspace,
    merge_project,
    project_json,
    project_markdown,
    read_project,
    reading_entries,
    restore_workspace,
    serialize_workspace,
)


class SearchTests(unittest.TestCase):
    def test_modes_route_to_separate_google_result_views(self):
        for mode, params in (
            ("all", {}),
            ("web", {"udm": ["14"]}),
            ("images", {"udm": ["2"]}),
            ("videos", {"udm": ["7"]}),
            ("news", {"tbm": ["nws"]}),
            ("forums", {"udm": ["6"]}),
            ("shopping", {"udm": ["28"]}),
        ):
            with self.subTest(mode=mode):
                dork, url = (
                    GoogleDorkSearch(
                        all_words="mekanik klavye", mode=mode, language="TR"
                    )
                    .validated()
                    .result()
                )
                self.assertEqual(dork, "mekanik klavye")
                self.assertEqual(
                    parse_qs(urlsplit(url).query),
                    {"q": [dork], "lr": ["lang_tr"], **params},
                )

    def test_multiple_file_types_work_without_a_keyword(self):
        search = GoogleDorkSearch(
            site="example.org", filetype=".CSV, xlsx, CSV"
        ).validated()
        self.assertEqual(
            search.build_dork(), "site:example.org (filetype:csv OR filetype:xlsx)"
        )

    def test_domains_and_number_range(self):
        search = GoogleDorkSearch(
            query="energy forecast",
            site="iea.org, irena.org, iea.org",
            exclude_sites="iea.org/events, irena.org/news",
            number_range="3.5 .. 7.1",
        ).validated()
        dork, url = search.result()
        self.assertEqual(
            dork,
            '"energy forecast" (site:iea.org OR site:irena.org) '
            "-site:iea.org/events -site:irena.org/news 3.5..7.1",
        )
        self.assertEqual(parse_qs(urlsplit(url).query), {"q": [dork]})

    def test_malformed_filters(self):
        cases = (
            {"site": "iea.org,,irena.org"},
            {"exclude_sites": "iea.org irena.org"},
            {"number_range": "2030..2020"},
            {"number_range": "2020...2030"},
            {"mode": "other"},
            {"language": "unknown"},
            {"filetype": "csv,,xlsx"},
        )
        for fields in cases:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                GoogleDorkSearch(query="forecast", **fields).validated()

    def test_copied_command_round_trips(self):
        search = GoogleDorkSearch(
            all_words="İklim araştırması",
            query="-enerji 'raporu' & $(örnek)",
            site="iea.org, irena.org",
            number_range="2020..2030",
            mode="videos",
            language="zh-CN",
        ).validated()
        args = shlex.split(search.shell_command())
        file = Path(__file__).with_name("search.py")
        run = subprocess.run(
            [sys.executable, str(file), *args[1:], "--output", "url"],
            check=True,
            text=True,
            capture_output=True,
        )
        self.assertEqual(run.stdout.strip(), search.result()[1])


class LibraryTests(unittest.TestCase):
    def test_legacy_settings_and_backup_round_trip(self):
        legacy = decode_entries(
            {"İklim": {"query": "climate", "site": "nasa.gov"}}, legacy=True
        )
        self.assertEqual(legacy["İklim"].search.build_dork(), '"climate" site:nasa.gov')
        legacy["İklim"].tags = normalize_tags((" Ölçüm ", "ölçüm", "enerji"))
        legacy["İklim"].note = "Isınma tahminleri"
        self.assertEqual(read_backup(backup_json(legacy)), legacy)
        self.assertTrue(
            legacy["İklim"].matches(search_key("iklim olcum").split(), "İklim")
        )

    def test_conflicting_backup_import_is_repeatable(self):
        first = Favorite(GoogleDorkSearch(query="wind").validated())
        second = Favorite(GoogleDorkSearch(query="solar").validated())
        current = {"Rapor": first}
        incoming = {"Rapor": second}
        merged = merge_entries(current, incoming)
        self.assertEqual(merged, {"Rapor": first, "Rapor (2)": second})
        self.assertEqual(merge_entries(merged, incoming), merged)
        self.assertEqual(current, {"Rapor": first})

    def test_invalid_backup_is_rejected(self):
        for backup in (
            '{"version":2,"favorites":{}}',
            '{"version":1,"favorites":{"A":{"search":{"query":123}}}}',
            '{"version":1,"favorites":{"A":{"search":{"query":"climate"},"tags":"not a list"}}}',
        ):
            with (
                self.subTest(backup=backup),
                self.assertRaises((TypeError, ValueError)),
            ):
                read_backup(backup)


class TerminalFavoritesTests(unittest.TestCase):
    def test_previous_favorites_are_available_after_rename(self):
        entry = Favorite(GoogleDorkSearch(query="climate").validated())
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            previous = directory / "google-dork-tool" / "terminal-favorites.json"
            TerminalFavorites(previous).save("Rapor", entry, None)
            with patch.dict("os.environ", {"XDG_DATA_HOME": temporary}):
                store = TerminalFavorites()
                self.assertEqual(store.path.parent.name, APP_NAME)
                self.assertEqual(store.load(), {"Rapor": entry})
                store.remove("Rapor", entry)
                self.assertEqual(store.load(), {})
            self.assertEqual(TerminalFavorites(previous).load(), {"Rapor": entry})

    def test_import_preserves_local_entry_and_is_repeatable(self):
        first = Favorite(GoogleDorkSearch(query="climate").validated())
        second = Favorite(
            GoogleDorkSearch(query="weather").validated(), ("ölçüm",), "Not"
        )
        with TemporaryDirectory() as temporary:
            path = Path(temporary)
            store = TerminalFavorites(path / "local" / "favorites.json")
            store.save("Rapor", first, None)
            backup = path / "desktop.json"
            save_backup(backup, {"Rapor": second})
            self.assertEqual(store.import_backup(backup), 1)
            self.assertEqual(store.import_backup(backup), 0)
            self.assertEqual(store.load(), {"Rapor": first, "Rapor (2)": second})

    def test_stale_update_and_existing_export_preserve_data(self):
        first = Favorite(GoogleDorkSearch(query="climate").validated())
        second = Favorite(GoogleDorkSearch(query="weather").validated())
        with TemporaryDirectory() as temporary:
            file = Path(temporary) / "favorites.json"
            store = TerminalFavorites(file)
            store.save("Rapor", first, None)
            with self.assertRaises(ValueError):
                store.remove("Rapor", second)
            with self.assertRaises(FileExistsError):
                save_backup(file, {"Başka": second})
            self.assertEqual(store.load(), {"Rapor": first})


class TerminalCommandTests(unittest.TestCase):
    def test_lookup_suggests_direct_form_fields_and_result_options(self):
        for text, expected in (
            ("Site:", "field:site"),
            ("baslik", "field:title"),
            ("video", "mode:videos"),
            ("turkce", "language:tr"),
            ("jsonl", "output:jsonl"),
        ):
            with self.subTest(text=text):
                self.assertEqual(find_commands(text)[0][0], expected)
        self.assertEqual(find_commands("eslesmeyen ifade"), [])

    def test_clipboard_preserves_utf8_and_uses_next_available_provider(self):
        commands = [("first-copy",), ("second-copy",)]
        failed = subprocess.CompletedProcess(commands[0], 1)
        success = subprocess.CompletedProcess(commands[1], 0)
        with (
            patch("terminal_clipboard.clipboard_commands", return_value=iter(commands)),
            patch(
                "terminal_clipboard.subprocess.run", side_effect=(failed, success)
            ) as run,
        ):
            self.assertTrue(copy_text("İklim & ölçüm"))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.kwargs["input"], "İklim & ölçüm".encode())


class TerminalWorkspaceTests(unittest.TestCase):
    def test_previous_workspace_and_project_format_are_read_after_rename(self):
        drafts = [Draft({"all_words": "İklim"}, "Rapor")]
        raw = project_json(drafts, 0).replace(
            "eyes-of-google-project", "google-dork-tool-project"
        )
        self.assertEqual(read_project(raw), (drafts, 0))
        with TemporaryDirectory() as temporary:
            old = Path(temporary) / "google-dork-tool" / "terminal-workspace.gdt.json"
            old.parent.mkdir()
            old.write_text(raw, encoding="utf-8")
            with patch.dict("os.environ", {"XDG_DATA_HOME": temporary}):
                store = TerminalWorkspace()
                self.assertEqual(store.drafts, drafts)
                store.add(Draft({"site": "example.org"}, "İkinci"))
                store.save()
                self.assertEqual(
                    store.path.name, f"terminal-workspace{PROJECT_EXTENSION}"
                )
                self.assertEqual(TerminalWorkspace().active, 1)
            self.assertEqual(old.read_text(encoding="utf-8"), raw)

    def test_comparison_displays_only_fields_with_changes(self):
        first = Draft(
            {"query": "mekanik klavye", "mode": "videos", "site": "example.org"}
        )
        second = Draft(
            {"query": "mekanik klavye", "language": "tr", "date_before": "2029-"}
        )
        self.assertEqual(
            compare_drafts(first, second),
            [
                ("Dahil edilen siteler", "example.org", "—"),
                ("Bitiş tarihi", "—", "2029-"),
                ("Sonuç türü", "Videolar", "Tümü"),
                ("Sonuç dili", "Fark etmez", "Türkçe"),
            ],
        )
        self.assertEqual(compare_drafts(first, first.copy()), [])

    def test_saves_independent_drafts_and_restores_selected_one(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / f"terminal{PROJECT_EXTENSION}"
            workspace = TerminalWorkspace(path)
            workspace.seed(GoogleDorkSearch(all_words="İlk sorgu", mode="web"))
            workspace.add(
                Draft({"all_words": "İkinci sorgu", "date_after": "2028-"}, "Taslak")
            )
            workspace.save()
            reloaded = TerminalWorkspace(path)
            self.assertEqual(reloaded.current.title, "Taslak")
            self.assertEqual(reloaded.current.fields["date_after"], "2028-")
            self.assertEqual(reloaded.drafts[0].fields["mode"], "web")
            reloaded.close_current()
            self.assertTrue(reloaded.reopen())
            self.assertEqual(reloaded.current.title, "Taslak")

    def test_concurrent_terminal_sessions_preserve_both_drafts(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / f"terminal{PROJECT_EXTENSION}"
            first = TerminalWorkspace(path)
            second = TerminalWorkspace(path)
            first.seed(GoogleDorkSearch(all_words="Görsel", mode="images"))
            second.seed(GoogleDorkSearch(all_words="Video", mode="videos"))
            first.save()
            second.save()
            self.assertEqual(
                [draft.fields["mode"] for draft in TerminalWorkspace(path).drafts],
                ["images", "videos"],
            )


class WorkspaceTests(unittest.TestCase):
    def test_round_trip_preserves_unfinished_fields_and_selected_tab(self):
        drafts = [
            Draft({"query": "İklim raporu"}, favorite="Araştırma"),
            Draft({"date_after": "2026-"}, title="Taslak"),
        ]
        self.assertEqual(restore_workspace(serialize_workspace(drafts, 1)), (drafts, 1))

    def test_copy_does_not_modify_original_tab(self):
        source = Source("Rapor", "https://iea.org/").validated()
        original = Draft({"query": "Enerji", "site": "iea.org"}, sources=[source])
        duplicate = original.copy()
        duplicate.fields["site"] = "irena.org"
        duplicate.sources.clear()
        self.assertEqual(original.fields["site"], "iea.org")
        self.assertEqual(original.sources, [source])
        self.assertEqual(
            restore_workspace(serialize_workspace([original], 0)), ([original], 0)
        )

    def test_restore_discards_unknown_fields_and_recovers_active_index(self):
        raw = (
            '{"active":9,"tabs":['
            '{"fields":{"query":"Rapor","bad":"alan","date_before":123},"title":"Taslak"}'
            "]}"
        )
        self.assertEqual(
            restore_workspace(raw), ([Draft({"query": "Rapor"}, "Taslak")], 0)
        )
        self.assertEqual(restore_workspace("bozuk ayar"), ([Draft()], 0))

    def test_portable_project_keeps_sources_and_unfinished_fields(self):
        source = Source(
            "Rapor", "https://iea.org/", "reading", "Ölçüm notu"
        ).validated()
        drafts = [
            Draft(
                {"query": "Enerji", "mode": "news", "language": "tr"},
                "Raporlar",
                "Favori",
                [source],
            ),
            Draft({"date_after": "2026-"}, "Taslak"),
        ]
        expected = [Draft(drafts[0].fields, "Raporlar", sources=[source]), drafts[1]]
        self.assertEqual(read_project(project_json(drafts, 1)), (expected, 1))

    def test_project_merges_multiple_occurrences_without_losing_open_tab(self):
        local = Draft({"query": "İklim"})
        incoming = [Draft({"query": "Enerji"}), Draft({"query": "Enerji"})]
        combined, selected, added = merge_project([local], incoming, 1)
        self.assertEqual((combined, selected, added), ([local, *incoming], 2, 2))
        self.assertIs(combined[0], local)
        self.assertEqual(merge_project(combined, incoming, 1), (combined, 2, 0))
        self.assertEqual(merge_project([Draft()], incoming, 1), (incoming, 1, 2))

    def test_project_rejects_bad_source_without_partially_opening(self):
        source = Source("Rapor", "https://iea.org/").validated()
        raw = project_json([Draft({"query": "Enerji"}, sources=[source])], 0)
        with self.assertRaises(ValueError):
            read_project(raw.replace("https://iea.org/", "file:///tmp/notes"))
        with self.assertRaises(ValueError):
            read_project(raw.replace('"version": 1', '"version": 2'))

    def test_workspace_search_finds_source_notes_and_status(self):
        source = Source(
            "Yıllık rapor", "https://iea.org/", "done", "Ölçüm notu"
        ).validated()
        drafts = [
            Draft({"query": "İklim"}, sources=[source]),
            Draft({"query": "Enerji"}),
        ]
        hits = find_workspace(drafts, "olcum okundu")
        self.assertEqual(
            [(hit.tab, hit.source, hit.title) for hit in hits], [(0, 0, "Yıllık rapor")]
        )
        self.assertEqual(
            [(hit.tab, hit.source) for hit in find_workspace(drafts, "")],
            [(0, None), (1, None)],
        )

    def test_reading_list_filters_by_status_and_source_context(self):
        reading = Source(
            "Üretim", "https://example.org/production", "reading", "Ölçüm"
        ).validated()
        done = Source(
            "Yıllık rapor", "https://example.org/report", "done", "Ölçüm"
        ).validated()
        drafts = [
            Draft(title="Enerji", sources=[reading]),
            Draft(title="İklim", sources=[done]),
        ]
        filtered = reading_entries(drafts, "iklim olcum", "done")
        self.assertEqual(
            [(item.tab, item.position, item.source) for item in filtered],
            [(1, 0, done)],
        )
        self.assertEqual(reading_entries(drafts, "olcum", "todo"), [])

    def test_project_report_contains_notes_completed_queries_and_unfinished_tabs(self):
        source = Source(
            "Üretim", "https://example.org/production", "done", "Kontrol edildi."
        ).validated()
        tabs = [
            Draft({"query": "Enerji"}, title="Raporlar", sources=[source]),
            Draft({"date_after": "2026-"}, title="Yarım kalan"),
            Draft(),
        ]
        report = project_markdown(tabs)
        self.assertIn("2 sekme · 1 kaynak", report)
        self.assertIn("- Okundu: 1", report)
        self.assertIn('## Raporlar\n\n### Sorgu\n\n    "Enerji"', report)
        self.assertIn("#### [Üretim](<https://example.org/production>)", report)
        self.assertIn("> Kontrol edildi.", report)
        self.assertIn("## Yarım kalan\n\n### Taslak sorgu", report)
        self.assertIn("**Başlangıç tarihi**", report)
        self.assertNotIn("Yeni sorgu", report)

    def test_filtered_reading_report_uses_only_visible_sources(self):
        done = Source("Yıllık rapor", "https://example.org/report", "done").validated()
        todo = Source("Teknik not", "https://example.org/note", "todo").validated()
        tabs = [
            Draft({"query": "Enerji"}, sources=[done, todo]),
            Draft({"query": "İklim"}, sources=[todo]),
        ]
        report = project_markdown(tabs, reading_entries(tabs, status="done"))
        self.assertTrue(report.startswith("# Okuma listesi"))
        self.assertIn("1 sekme · 1 kaynak", report)
        self.assertIn("Yıllık rapor", report)
        self.assertIn("Enerji", report)
        self.assertNotIn("Teknik not", report)
        self.assertNotIn("İklim", report)


class SourceTests(unittest.TestCase):
    def test_source_identity_preserves_section_and_uses_default_port(self):
        first = Source("", "HTTPS://EXAMPLE.ORG:443").validated()
        second = Source("Another label", "https://example.org/").validated()
        section = Source("A section", "https://example.org/#results").validated()
        self.assertEqual(first.title, "example.org")
        self.assertEqual(first.key(), second.key())
        self.assertNotEqual(first.key(), section.key())

    def test_restore_skips_invalid_and_duplicate_sources(self):
        records = [
            {"title": "A", "url": "https://example.org"},
            {"title": "B", "url": "https://example.org/"},
            {"title": "C", "url": "javascript:alert(1)"},
            {"title": "D", "url": "https://name:password@example.org"},
            {"title": "E", "url": "https://example.org:70000"},
        ]
        self.assertEqual(
            restore_sources(records), [Source("A", "https://example.org").validated()]
        )

    def test_markdown_keeps_query_and_escapes_titles_and_notes(self):
        source = Source(
            "[Rapor] <2026>",
            "https://example.org/ölçüm",
            "done",
            "İlk satır\n![resim](link)",
        ).validated()
        query = GoogleDorkSearch(query="Enerji").validated().result()
        report = notebook_markdown("Enerji", [source], query)
        self.assertIn(query[1], report)
        self.assertIn(r"\[Rapor\] &lt;2026&gt;", report)
        self.assertIn("https://example.org/%C3%B6l%C3%A7%C3%BCm", report)
        self.assertIn("Okundu", report)
        self.assertIn(r"> \!\[resim\]\(link\)", report)


if __name__ == "__main__":
    unittest.main()
