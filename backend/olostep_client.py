"""Operator-only supplier lookups. Never expose the SDK or its key to the web app."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from olostep import Olostep, RetryStrategy

BASE = "https://api.olostep.com/v1"


def hosted_text(url: str) -> str:
    """Read documented S3 overflow content without forwarding Bearer credentials."""
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or not host.endswith(".amazonaws.com")
        or "s3" not in host.split(".")
    ):
        raise ValueError("Unexpected Olostep hosted content location")
    with httpx.stream("GET", url, timeout=20, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > 24 * 1024 * 1024:
                raise ValueError("Supplier page too large")
            data.extend(chunk)
    return data.decode("utf-8")


def scrape(url: str) -> dict:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    key = os.getenv("OLOSTEP_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OLOSTEP_API_KEY is not configured")
    target = urlsplit(url)
    if target.scheme != "https" or not target.hostname or target.username is not None:
        raise ValueError("Provide a public HTTPS supplier page without credentials")

    # SDK 1.2.3 counts the initial attempt in range(max_retries); zero sends nothing.
    client = Olostep(api_key=key, _base_url=BASE, retry_strategy=RetryStrategy(max_retries=1))
    result = client.scrapes.create(url_to_scrape=url, formats=["markdown"])
    status = (getattr(result, "page_metadata", None) or {}).get("status_code")
    if status is not None and not 200 <= status < 300:
        raise RuntimeError(f"Supplier page returned HTTP {status}")
    if not (getattr(result, "size_exceeded", False) or getattr(result, "markdown_content", None)):
        retrieve_id = getattr(result, "retrieve_id", None)
        if retrieve_id:
            result = client.retrieve.get(retrieve_id=retrieve_id)
    if getattr(result, "size_exceeded", False):
        markdown = hosted_text(getattr(result, "markdown_hosted_url", ""))
    else:
        markdown = getattr(result, "markdown_content", None)
    extra = getattr(result, "json_content", None)
    if isinstance(extra, str) and extra:
        extra = json.loads(extra)
    if not isinstance(markdown, str) or not markdown.strip() or key in markdown:
        raise ValueError("No usable supplier content")
    return {"supplier": target.hostname, "markdown": markdown, "json": extra}
