"""Fetching a record for a route that answers 404 when it isn't there."""

from __future__ import annotations

from fastapi import HTTPException

from backend.db import find_by_id


async def load_or_404(model_cls, col, doc_id: str | None, what: str):
    """The record with this id, or 404 "<what> not found"."""
    found = await find_by_id(model_cls, col, doc_id)
    if found is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return found
