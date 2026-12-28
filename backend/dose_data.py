"""Fetching a patient's medicines and recent dose events. Callers decide what a missing one means."""

from __future__ import annotations

from datetime import datetime

from backend.db import doc_to_model, dose_events_col, prescriptions_col
from backend.models import Dosage, DoseEvent, Patient, Prescription


async def dosages_of(patient: Patient) -> list[Dosage]:
    """Every medicine on this patient's prescriptions."""
    return [
        m
        async for doc in prescriptions_col().find({"_id": {"$in": patient.prescription_ids}})
        for m in doc_to_model(Prescription, doc).medicines
    ]


async def dose_events_since(patient_id: str, since: datetime) -> list[DoseEvent]:
    """This patient's dose events scheduled at or after `since` (naive UTC)."""
    # Stored as ISO strings, so the range is a string comparison (see backend/views.py).
    return [
        doc_to_model(DoseEvent, d)
        async for d in dose_events_col().find({"patient_id": patient_id, "scheduled_at": {"$gte": since.isoformat()}})
    ]
