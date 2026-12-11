"""Sarvam Document AI OCR adapter for scanned PDFs."""

from __future__ import annotations

import asyncio
import hashlib

import httpx
from fastapi import HTTPException

from src.config import settings
from src.ingestion.schemas import Evidence, Modality

API_BASE = "https://api.sarvam.ai/doc-ai/v1/job"
TERMINAL_STATES = {"completed", "partially_completed", "failed", "rejected"}


async def ocr_pdf(filename: str, data: bytes, page_count: int) -> list[Evidence]:
    """OCR a PDF with Sarvam Document AI and return page-scoped text evidence."""
    key = settings.sarvam_api_key
    if not key:
        return []
    if page_count > 20:
        raise HTTPException(422, "Sarvam OCR supports up to 20 pages per request")

    headers = {"api-subscription-key": key}
    timeout = httpx.Timeout(connect=20.0, read=45.0, write=45.0, pool=10.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{API_BASE}/parse",
                headers=headers,
                files={"file": (filename, data, "application/pdf")},
                data={"language": "indic", "output_format": "json"},
            )
            response.raise_for_status()
            job_id = response.json()["job_id"]
            status = "pending"
            result = {}
            for _ in range(40):
                await asyncio.sleep(3)
                poll = await client.get(f"{API_BASE}/{job_id}/status", headers=headers)
                poll.raise_for_status()
                result = poll.json()
                status = result.get("status", "")
                if status in TERMINAL_STATES:
                    break
            if status not in {"completed", "partially_completed"}:
                raise HTTPException(502, "Sarvam OCR did not complete successfully")
            parsed = await client.get(f"{API_BASE}/{job_id}/results", headers=headers)
            parsed.raise_for_status()
            payload = parsed.json()
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        # Provider details may contain request metadata; keep them out of API responses.
        raise HTTPException(502, "Sarvam OCR is unavailable or returned an invalid response") from None

    evidence: list[Evidence] = []
    documents = payload.get("documents", []) if isinstance(payload, dict) else []
    for document in documents:
        if not isinstance(document, dict):
            continue
        for page in document.get("pages", []):
            if not isinstance(page, dict):
                continue
            try:
                page_number = max(1, min(page_count, int(page.get("page_num", 1))))
            except (TypeError, ValueError):
                page_number = 1
            blocks = page.get("blocks", [])
            parts = [
                str(block.get("text", "")).strip()
                for block in sorted(
                    (item for item in blocks if isinstance(item, dict)),
                    key=lambda item: item.get("reading_order", 0),
                )
                if str(block.get("text", "")).strip()
            ]
            text = "\n".join(parts)[:100_000]
            if not text:
                continue
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
            evidence.append(Evidence(
                evidence_id=f"p{page_number}-text-sarvam-{digest}",
                modality=Modality.TEXT, page_number=page_number, content=text,
            ))
    if not evidence:
        # `results` can vary by account/API version. A Markdown string is still
        # useful as one page-scoped unit and is handled without dumping it to logs.
        markdown = payload.get("markdown") if isinstance(payload, dict) else None
        if isinstance(markdown, str) and markdown.strip():
            text = markdown.strip()[:100_000]
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
            evidence.append(Evidence(
                evidence_id=f"p1-text-sarvam-{digest}", modality=Modality.TEXT,
                page_number=1, content=text,
            ))
    if not evidence:
        raise HTTPException(502, "Sarvam OCR completed without readable text")
    return evidence
