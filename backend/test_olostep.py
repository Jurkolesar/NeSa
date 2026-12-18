"""Offline SDK contract tests. No real account or supplier is contacted."""

import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from backend import olostep_client
from scripts import fetch_part


class OlostepTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"OLOSTEP_API_KEY": "test-only-token"}))
        self.enterContext(patch.object(olostep_client, "load_dotenv"))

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
            TemporaryDirectory() as folder,
            patch.object(fetch_part, "DATA", Path(folder)),
            patch("sys.argv", ["fetch_part", "--part", "coating", "--url", "https://example.com"]),
            patch.object(
                fetch_part,
                "scrape",
                return_value={
                    "supplier": "example.com",
                    "markdown": "Coating\ncatalog",
                    "json": {"internal": True},
                },
            ),
        ):
            fetch_part.main()
            entry = json.loads((Path(folder) / "part_notes.json").read_text())["coating"]
        self.assertEqual(set(entry), {"supplier", "excerpt", "fetched_at"})
        self.assertEqual(entry["excerpt"], "Coating catalog")

    def test_missing_key_fails_before_request(self):
        os.environ["OLOSTEP_API_KEY"] = ""
        with patch.object(olostep_client, "Olostep") as sdk, self.assertRaises(RuntimeError):
            olostep_client.scrape("https://example.com")
        sdk.assert_not_called()
