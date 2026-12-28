"""The caregiver's side: mark alerts as seen, and a socket that tells their page when to refresh.

Caregiver socket  /ws/caregivers/{id}  server -> snapshot | alert | alerts_seen | call_started | call_ended
                                       (each one means "refetch /api/app/caregivers/{id}/home")
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, WebSocket

from backend import clock, pubsub
from backend.access import require_caregiver, ws_require_caregiver
from backend.db import caregiver_notifications_col, caregivers_col, find_by_id
from backend.live_calls import active_patient_ids
from backend.models import Caregiver
from backend.routers.live import serve_socket
from backend.routers.lookup import load_or_404

router = APIRouter(tags=["caregivers"])


async def _mark_seen(caregiver: Caregiver, query: dict) -> None:
    await caregiver_notifications_col().update_many(
        {"caregiver_id": caregiver.id, "seen_at": None, **query},
        {"$set": {"seen_at": clock.utcnow().isoformat()}},
    )
    pubsub.families.publish(caregiver.patient_id, {"type": "alerts_seen"})


@router.post("/api/caregivers/{caregiver_id}/alerts/{alert_id}/seen", status_code=204,
             dependencies=[Depends(require_caregiver)])
async def mark_alert_seen(caregiver_id: str, alert_id: str) -> None:
    caregiver = await load_or_404(Caregiver, caregivers_col(), caregiver_id, "caregiver")
    await _mark_seen(caregiver, {"_id": alert_id})


@router.post("/api/caregivers/{caregiver_id}/alerts/seen", status_code=204, dependencies=[Depends(require_caregiver)])
async def mark_all_alerts_seen(caregiver_id: str) -> None:
    caregiver = await load_or_404(Caregiver, caregivers_col(), caregiver_id, "caregiver")
    await _mark_seen(caregiver, {})


@router.websocket("/ws/caregivers/{caregiver_id}", dependencies=[Depends(ws_require_caregiver)])
async def caregiver_events(ws: WebSocket, caregiver_id: str) -> None:
    await ws.accept()
    caregiver = await find_by_id(Caregiver, caregivers_col(), caregiver_id)
    if caregiver is None:
        await ws.close(code=4404)
        return
    with pubsub.families.listen(caregiver.patient_id) as queue:
        await ws.send_json({"type": "snapshot", "in_call": caregiver.patient_id in set(active_patient_ids())})
        await serve_socket(ws, queue)
