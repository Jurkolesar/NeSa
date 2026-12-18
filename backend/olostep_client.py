"""Operator-only supplier lookups. Never expose the SDK or its key to the web app."""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from olostep import Olostep, RetryStrategy

BASE = "https://api.olostep.com/v1"
VERIFY_URL = "https://example.com"


def supplier_urls(part: str) -> tuple[str, str | None]:
    """Only accept operator-provided public catalog paths, never discovered links."""
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    config = json.loads(os.getenv("OLOSTEP_SUPPLIERS_JSON", "{}"))
    entry = config.get(part) if isinstance(config, dict) else None
    if not isinstance(entry, dict) or not entry.get("url"):
        raise ValueError("Missing supplier configuration")
    product, sheet = entry["url"], entry.get("datasheet_url")
    key = os.getenv("OLOSTEP_API_KEY", "").strip()
    for url in (product, sheet):
        if url is None:
            continue
        if not isinstance(url, str) or re.search(r"[\s\\?#\x00-\x1f\x7f]", url):
            raise ValueError("Expected a public HTTPS path")
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() != host
            or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)
            or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa"))
            or (key and key in url)
        ):
            raise ValueError("Expected a public HTTPS supplier domain")
    return product, sheet


_PROPERTY = re.compile(
    r"\b(?:material|finish|rating|type|model|part no|catalog|standard|class|grade|"
    r"voltage|current|creepage|load|strength|diameter|length|width|height|weight|"
    r"thickness|thread|torque|temperature|coverage|drying|curing|resistance|"
    r"dimensions|capacity|colour|color|IEC|ASTM|ISO|ANSI)\b|"
    r"\d\s*(?:kV|kN|mm|cm|µm|μm|kg|MPa|Nm|°C|Hz)\b",
    re.IGNORECASE,
)
_NOISE = re.compile(
    r"https?://|<[^>]+>|cookie|privacy policy|sign in|add to cart|skip to|access denied|captcha",
    re.IGNORECASE,
)


def evidence(markdown: str) -> tuple[str, list[str]]:
    """Quote bounded page text; do not infer missing ratings or follow links."""
    lines, specs = [], []
    for raw in markdown.splitlines():
        if len(raw) > 4096:
            continue
        line = re.sub(r"!?\[([^]]*)\]\([^)]*\)", r"\1", raw)
        line = " ".join(line.split()).strip("#* |")
        if _NOISE.search(line) or not re.search(r"\w", line):
            continue
        if len(lines) < 8:
            lines.append(line)
        if (
            len(line) <= 200
            and _PROPERTY.search(line)
            and re.search(r"[:|]\s*[*_]*\w|\d", line)
            and line not in specs
        ):
            specs.append(line)
            if len(specs) == 8:
                break
    if not lines:
        raise ValueError("No supplier evidence")
    return " ".join(lines)[:650], specs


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


def scrape(url: str, *, part: str | None = None) -> dict:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    key = os.getenv("OLOSTEP_API_KEY", "").strip()
    if not key:
        raise RuntimeError("OLOSTEP_API_KEY is not configured")
    if not url or url not in (supplier_urls(part) if part else (VERIFY_URL,)):
        raise ValueError("Not an approved supplier URL")
    target = urlsplit(url)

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
