"""Offline SDK contract tests. No real account or supplier is contacted."""

import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from backend import olostep_client
from scripts import fetch_part


class OlostepTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"OLOSTEP_API_KEY": "test-only-token"}))
        os.environ["ELO_WORKSPACE"] = "operational"
        os.environ.pop("DATABASE_URL", None)
        os.environ.pop("ELO_DATA_DIR", None)
        self.enterContext(patch.object(olostep_client, "load_dotenv"))
        folder = self.enterContext(TemporaryDirectory())
        self.cache = Path(folder) / "part_notes.json"
        self.enterContext(patch.object(fetch_part, "DATA", Path(folder)))
        self.product = "https://supplier.example/coating"
        self.sheet = "https://supplier.example/technical"
        self.configure(self.product)

    def configure(self, url, sheet=None):
        os.environ["OLOSTEP_SUPPLIERS_JSON"] = json.dumps(
            {"coating": {"url": url, "datasheet_url": sheet}}
        )

    def test_verify_sends_one_authenticated_scrape(self):
        requests = []

        async def reply(client, request, **kwargs):
            requests.append(request)
            return httpx.Response(
                200,
                request=request,
                json={
                    "id": "scrape_example",
                    "created": 1,
                    "url": "https://example.com/",
                    "result": {
                        "markdown_content": "This domain is for use in documentation examples.",
                        "page_metadata": {"status_code": 200},
                    },
                },
            )

        with (
            patch.object(httpx.AsyncClient, "send", reply),
            patch("sys.argv", ["fetch_part", "--verify"]),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            fetch_part.main()
        self.assertNotIn("test-only-token", output.getvalue())
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(
            (request.method, str(request.url)), ("POST", "https://api.olostep.com/v1/scrapes")
        )
        self.assertEqual(request.headers["Authorization"], "Bearer test-only-token")
        self.assertEqual(
            json.loads(request.content),
            {"url_to_scrape": "https://example.com/", "formats": ["markdown"]},
        )

    def test_retrieve_and_parse_json(self):
        with patch.object(olostep_client, "Olostep") as sdk:
            client = sdk.return_value
            client.scrapes.create.return_value = SimpleNamespace(retrieve_id="ref")
            client.retrieve.get.return_value = SimpleNamespace(
                markdown_content="Insulator", json_content='{"type":"glass"}'
            )
            result = olostep_client.scrape("https://example.com")
            client.retrieve.get.assert_called_once_with(retrieve_id="ref")
            self.assertEqual(result["json"], {"type": "glass"})

    def test_oversized_content_uses_hosted_copy(self):
        url = "https://example.s3.amazonaws.com/page"
        with (
            patch.object(olostep_client, "Olostep") as sdk,
            patch.object(olostep_client, "hosted_text", return_value="Full page") as hosted,
        ):
            sdk.return_value.scrapes.create.return_value = SimpleNamespace(
                size_exceeded=True, markdown_content="Truncated", markdown_hosted_url=url
            )
            self.assertEqual(olostep_client.scrape("https://example.com")["markdown"], "Full page")
            hosted.assert_called_once_with(url)

    def test_cache_only_exports_public_excerpt(self):
        with (
            patch("sys.argv", ["fetch_part", "--part", "coating"]),
            patch.object(
                fetch_part,
                "scrape",
                return_value={
                    "supplier": "supplier.example",
                    "markdown": "Coating\ncatalog",
                    "json": {"internal": True},
                },
            ),
        ):
            fetch_part.main()
            entry = json.loads(self.cache.read_text())["coating"]
        self.assertEqual(set(entry), {"supplier", "excerpt", "fetched_at", "url",
                                      "datasheet_url", "specifications"})
        self.assertEqual(entry["excerpt"], "Coating catalog")
        self.assertEqual(entry["specifications"], [])
        self.assertIsNone(entry["datasheet_url"])

    def test_only_approved_urls_before_spending(self):
        with patch.object(olostep_client, "Olostep") as sdk:
            with self.assertRaises(ValueError):
                olostep_client.scrape(self.sheet, part="coating")
            with self.assertRaises(ValueError):
                fetch_part.fetch("fastener")
            for bad in ("http://supplier.example", "https://user@host.example",
                        "https://localhost", "https://127.0.0.1", "https://[::1]",
                        "https://supplier.example/?token=x", "https://foo.internal"):
                self.configure(self.product, bad)
                with self.subTest(url=bad), self.assertRaises(ValueError):
                    fetch_part.fetch("coating")
            sdk.assert_not_called()

    def test_source_evidence_and_cache(self):
        self.configure(self.product, self.sheet)
        with patch.object(olostep_client, "Olostep") as sdk:
            create = sdk.return_value.scrapes.create
            create.side_effect = [
                SimpleNamespace(markdown_content="# Coating\nMaterial: zinc\n[Details](https://other.example)"),
                SimpleNamespace(markdown_content="| Thickness | 80 µm |\n| Thickness | 80 µm |"),
            ]
            note = fetch_part.fetch("coating")
            self.assertEqual(fetch_part.fetch("coating"), note)
            self.assertEqual([call.kwargs["url_to_scrape"] for call in create.call_args_list],
                             [self.product, self.sheet])
        self.assertEqual(note["specifications"], ["Material: zinc", "Datasheet: Thickness | 80 µm"])
        self.assertEqual(note["datasheet_url"], self.sheet)
        self.assertNotIn("other.example", self.cache.read_text())

    def test_failed_sheet_does_not_repeat_paid_product(self):
        self.configure(self.product, self.sheet)
        with patch.object(fetch_part, "scrape", side_effect=[
            {"markdown": "Primer", "supplier": "supplier.example"},
            RuntimeError(), {"markdown": "Finish: matte"}
        ]) as scrape:
            with self.assertRaises(RuntimeError):
                fetch_part.fetch("coating")
            self.assertIsNone(json.loads(self.cache.read_text())["coating"]["datasheet_url"])
            self.assertEqual(fetch_part.fetch("coating")["specifications"], ["Datasheet: Finish: matte"])
            self.assertEqual([c.args[0] for c in scrape.call_args_list],
                             [self.product, self.sheet, self.sheet])

    def test_expiry_and_config_change(self):
        with patch.object(fetch_part, "scrape", return_value={
            "markdown": "Primer", "supplier": "supplier.example"
        }) as scrape:
            self.configure(self.product, self.product)
            note = fetch_part.fetch("coating")
            note["fetched_at"] = "2000-01-01T00:00:00Z"
            self.cache.write_text(json.dumps({"coating": note}))
            fetch_part.fetch("coating")
            self.configure(self.product + "-new")
            fetch_part.fetch("coating")
            self.assertEqual(scrape.call_count, 3)

    def test_data_directory_override(self):
        from backend.storage import Store

        folder = self.cache.parent / "custom"
        os.environ["ELO_DATA_DIR"] = str(folder)
        with patch.object(fetch_part, "scrape", return_value={
            "markdown": "Primer", "supplier": "supplier.example"
        }):
            note = fetch_part.fetch("coating")
        self.assertEqual(json.loads((folder / self.cache.name).read_text()), {"coating": note})
        self.assertEqual(Store(folder, url="").read()["part_notes"], {"coating": note})
        self.assertFalse(self.cache.exists())

    def test_database_merges_latest_snapshot_and_reuses_cache(self):
        self.configure(self.product, self.sheet)
        os.environ["DATABASE_URL"] = "postgresql://offline.invalid"
        store = MagicMock()
        latest = {"part_notes": {"fastener": {"excerpt": "Bolt"}}, "sequence": 5}
        store.read.side_effect = [{}, latest]
        store.edit.return_value.__enter__.return_value = latest
        with (
            patch.dict("sys.modules", {"backend.storage": SimpleNamespace(store=store)}),
            patch.object(fetch_part, "scrape", side_effect=[
                {"markdown": "Primer", "supplier": "supplier.example"},
                {"markdown": "Finish: matte"},
            ]) as scrape,
        ):
            note = fetch_part.fetch("coating")
            self.assertEqual(fetch_part.fetch("coating"), note)
        self.assertEqual(scrape.call_count, 2)
        self.assertEqual(store.edit.call_count, 2)
        self.assertEqual(latest, {"sequence": 5, "part_notes": {
            "fastener": {"excerpt": "Bolt"}, "coating": note
        }})
        self.assertEqual(note["specifications"], ["Datasheet: Finish: matte"])
        self.assertFalse(self.cache.exists())

    def test_missing_key_fails_before_request(self):
        os.environ["OLOSTEP_API_KEY"] = ""
        with patch.object(olostep_client, "Olostep") as sdk, self.assertRaises(RuntimeError):
            olostep_client.scrape("https://example.com")
        sdk.assert_not_called()
