"""In-flight web-chat calls (one per patient) and the events around them.

Nothing here is polled: the patient's page and the operator dashboard each hold a WebSocket and
listen on a feed (backend/pubsub.py); call start / message / end are pushed to it as they happen. Also
owns reminder timers -- a patient who says "I'll take it later" gets a call back at the time they
asked for, armed with `asyncio.sleep`, not a scan loop.

State is in-process only: a server restart drops live calls (their Call document keeps whatever
logs were flushed) and re-arms still-pending reminders from Mongo (see `rearm_pending_reminders`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from backend import clock, demo, pubsub, push_fcm
from backend.db import reminders_col
from backend.livekit_client import create_call_room as create_livekit_room
from backend.models import Reminder, ReminderStatus
from core.transport.livekit_transport import LiveKitTransport
from core.transport.queue_transport import Message, QueueTransport
from domains.med_adherence.bot import PatientNotReady, create_call_session, run_call_session, run_voice_call
from domains.med_adherence.caregiver import notify_caregiver_unreachable

log = logging.getLogger(__name__)

# A reminder that comes due while the patient is still in a call waits and tries again.
REMINDER_RETRY_SECONDS = 15
# After a server restart, reminders more than this late are dropped rather than fired out of the blue.
REMINDER_MAX_LATE = timedelta(minutes=30)


@dataclass(kw_only=True)
class OngoingCall:
    """What chat and voice calls share: the running agent, and where a hand-off to a doctor has got to."""
    call_id: str
    task: asyncio.Task | None = None
    # Set once the agent has escalated: the patient's line stays open (held, then merged with the
    # doctor) and backend/escalations.py drives it from there.
    escalation_id: str | None = None
    escalation_status: str | None = None
    escalation_doctor: str | None = None

    def escalation_event(self) -> dict | None:
        """The hand-off as the patient's page is told about it; None if the call hasn't been handed off."""
        if self.escalation_status is None:
            return None
        return {
            "type": "escalation",
            "call_id": self.call_id,
            "status": self.escalation_status,
            "doctor_name": self.escalation_doctor,
        }


@dataclass
class LiveCall(OngoingCall):
    transport: QueueTransport

    @property
    def active(self) -> bool:
        return not self.transport.ended


@dataclass
class VoiceCall(OngoingCall):
    """A call carried by a LiveKit room: the agent runs in-process (`task`, then `transport` after an
    escalation), the patient's browser joins with `patient_token`."""
    room_name: str
    room_url: str
    patient_token: str
    transport: LiveKitTransport
    # Everything logged so far (transcript, tool calls, escalation events) as JSON-able dicts, so a
    # reloaded page can show the whole call; the same entries are written to Mongo with the call.
    entries: list[dict] = field(default_factory=list)
    # Called (with the call id) instead of the caregiver's "couldn't be reached" alert when nobody joins
    # in time: the dose-time scheduler rings once more first (backend/dose_scheduler.py).
    on_unanswered: Callable[[str], Awaitable[None]] | None = None


_live_calls: dict[str, LiveCall] = {}
_voice_calls: dict[str, VoiceCall] = {}
_reminder_tasks: set[asyncio.Task] = set()


# --- events --------------------------------------------------------------------------------

def publish_patient(patient_id: str, event: dict) -> None:
    pubsub.patients.publish(patient_id, event)


def publish_operator(event: dict) -> None:
    pubsub.operators.publish(pubsub.OPERATORS, event)
    # The caregiver's page shows whether the patient is on a call, and refreshes after one.
    if "patient_id" in event:
        pubsub.families.publish(event["patient_id"], {"type": event["type"]})


# --- state for a newly connected socket ----------------------------------------------------

def snapshot_patient(patient_id: str) -> dict:
    live = _live_calls.get(patient_id)
    voice = _voice_calls.get(patient_id)
    if voice is not None:
        return {"type": "snapshot", "call_id": None, "active": False, "messages": [],
                "escalation": voice.escalation_event(), "voice": _voice_event(voice), "log": voice.entries}
    if live is None:
        return {"type": "snapshot", "call_id": None, "active": False, "messages": [], "escalation": None}
    return {
        "type": "snapshot",
        "call_id": live.call_id,
        "active": live.active,
        "messages": [asdict(m) for m in live.transport.messages],
        "escalation": live.escalation_event(),
    }


def set_escalation_state(
    patient_id: str, status: str, *, escalation_id: str | None = None, doctor_name: str | None = None
) -> None:
    """Record where the patient's escalated call has got to (ringing / briefing / merged) and tell
    their page, so it can show the hold notice or let them talk to the doctor."""
    call = _voice_calls.get(patient_id) or _live_calls.get(patient_id)
    if call is None:
        return
    call.escalation_status = status
    if escalation_id is not None:
        call.escalation_id = escalation_id
    if doctor_name is not None:
        call.escalation_doctor = doctor_name
    publish_patient(patient_id, call.escalation_event())


def add_voice_entry(patient_id: str, entry) -> None:
    """Show a call-log entry on the patient's page and keep it for pages that connect later."""
    voice = _voice_calls.get(patient_id)
    if voice is None:
        return
    data = entry.model_dump(mode="json")
    voice.entries.append(data)
    publish_patient(patient_id, {"type": "log_entry", "call_id": voice.call_id, "entry": data})


def get_voice_call(patient_id: str) -> VoiceCall | None:
    return _voice_calls.get(patient_id)


def get_live_call(patient_id: str) -> LiveCall | None:
    """The patient's current call, or their most recent one if it has just ended (so the page can
    show the closing message); None if they haven't had one since the server started."""
    return _live_calls.get(patient_id)


def active_patient_ids() -> list[str]:
    return [pid for pid, live in _live_calls.items() if live.active] + list(_voice_calls)


# --- calls ---------------------------------------------------------------------------------

async def start_call(
    patient_id: str, *, slot_at: datetime | None = None, dosage_ids: list[str] | None = None,
) -> LiveCall:
    """A chat call about one dose slot: the one given, or the one due now (see create_call_session)."""
    existing = _live_calls.get(patient_id)
    if existing is not None and existing.active:
        return existing

    if await demo.until(patient_id) is not None:
        await demo.take_message(patient_id)  # the agent's opening line
    session = await create_call_session(
        patient_id, slot_at=slot_at, dosage_ids=dosage_ids, on_reminder_created=arm_reminder,
    )
    call_id = session.call.id

    def on_message(message: Message) -> None:
        publish_patient(patient_id, {"type": "message", "call_id": call_id, **asdict(message)})

    transport = QueueTransport(on_message=on_message)
    task = asyncio.create_task(_run(patient_id, call_id, session, transport))
    _live_calls[patient_id] = LiveCall(call_id=call_id, transport=transport, task=task)

    # No await between create_task and here, so the session can't have produced a message yet:
    # subscribers always see call_started before the first message.
    publish_patient(patient_id, {"type": "call_started", "call_id": call_id})
    publish_operator({"type": "call_started", "patient_id": patient_id})
    return _live_calls[patient_id]


async def _hand_off(patient_id: str, session, call_id: str) -> bool:
    """Ring a doctor if the agent escalated. True if it did: the patient then stays on the line, and
    backend/escalations.py ends the call."""
    if session.context.escalation is None:
        return False
    from backend import escalations  # imported here: escalations.py builds on this module

    await escalations.begin(patient_id, session.patient.name, call_id, session.context.escalation)
    return True


async def _run(patient_id: str, call_id: str, session, transport: QueueTransport) -> None:
    handed_off = False
    try:
        await run_call_session(session, transport)
        handed_off = await _hand_off(patient_id, session, call_id)
    except Exception:
        log.exception("call %s crashed", call_id)
        await transport.send_text("Sorry, something went wrong on our side. We'll try again shortly.")
    finally:
        # run_chat_session only reaches transport.end() on a clean exit, and skips it on hand-off.
        if not handed_off:
            await finish_call(patient_id, call_id)


async def finish_call(patient_id: str, call_id: str) -> None:
    """Hang up on the patient and tell their page and the operator dashboard."""
    live = _live_calls.get(patient_id)
    if live is not None and live.call_id == call_id:
        await live.transport.end()
    publish_patient(patient_id, {"type": "call_ended", "call_id": call_id})
    publish_operator({"type": "call_ended", "patient_id": patient_id})


def _voice_event(voice: VoiceCall) -> dict:
    return {"type": "voice_call", "call_id": voice.call_id, "url": voice.room_url, "token": voice.patient_token}


async def start_voice_call(
    patient_id: str, *, slot_at: datetime | None = None, dosage_ids: list[str] | None = None,
    skip_device_id: str | None = None,
    on_unanswered: Callable[[str], Awaitable[None]] | None = None,
) -> VoiceCall:
    """Put the patient and the agent in a LiveKit room: the agent joins now (in-process), the
    patient's page joins with the token it is sent, and their phones are rung (except
    `skip_device_id`, the phone that started this call itself).

    Every voice call starts here, so this is also where a demo visitor's calls are counted
    (raises demo.LimitReached) and given their time limit."""
    existing = _voice_calls.get(patient_id)
    if existing is not None:
        return existing
    if (chat := _live_calls.get(patient_id)) is not None and chat.active:
        raise PatientNotReady("patient is already in a chat call")
    is_demo = await demo.until(patient_id) is not None
    if is_demo:
        await demo.take_call(patient_id)
    session = await create_call_session(
        patient_id, slot_at=slot_at, dosage_ids=dosage_ids, on_reminder_created=arm_reminder,
    )
    call_id = session.call.id
    room = create_livekit_room(f"call-{call_id}")
    voice = VoiceCall(
        call_id=call_id, room_name=room.name, room_url=room.url, patient_token=room.patient_token,
        transport=LiveKitTransport(room.url, room.bot_token, room.name), on_unanswered=on_unanswered,
    )
    session.context.on_log_entry = lambda entry: add_voice_entry(patient_id, entry)
    voice.task = asyncio.create_task(_run_voice(patient_id, session, voice))
    _voice_calls[patient_id] = voice
    if is_demo:  # cancelling hangs up, the same as the operator's End call
        asyncio.get_running_loop().call_later(demo.call_seconds(), voice.task.cancel)
    publish_patient(patient_id, _voice_event(voice))
    publish_operator({"type": "call_started", "patient_id": patient_id})
    push_fcm.spawn(push_fcm.ring(patient_id, call_id, skip_device_id=skip_device_id), f"ring {call_id}")
    return voice


async def _run_voice(patient_id: str, session, voice: VoiceCall) -> None:
    handed_off = False
    try:
        await run_voice_call(session, voice.transport)
        handed_off = await _hand_off(patient_id, session, voice.call_id)
    except asyncio.CancelledError:
        pass
    except TimeoutError:
        log.info("patient %s never joined call %s", patient_id, voice.call_id)
        if voice.on_unanswered is not None:
            await voice.on_unanswered(voice.call_id)
        else:
            await notify_caregiver_unreachable(patient_id, voice.call_id)
    except Exception:
        log.exception("voice call %s failed", voice.call_id)
    finally:
        if not handed_off:
            await finish_voice_call(patient_id, voice.call_id, speak=None)


async def finish_voice_call(patient_id: str, call_id: str, *, speak: str | None) -> None:
    """Hang up on the patient (saying `speak` first, if given) and tell their page and the operator."""
    voice = _voice_calls.get(patient_id)
    if voice is None or voice.call_id != call_id:
        return
    del _voice_calls[patient_id]
    if speak and not voice.transport.ended:
        await voice.transport.send_text(speak)
        await voice.transport.end()  # waits for the line to be spoken
    else:
        await voice.transport.abort()
    publish_patient(patient_id, {"type": "voice_call_ended", "call_id": call_id})
    publish_operator({"type": "call_ended", "patient_id": patient_id})
    push_fcm.spawn(push_fcm.cancel_ring(patient_id, call_id), f"cancel ring {call_id}")


async def end_call(patient_id: str) -> None:
    """The operator's End call: closes the conversation, or the doctor leg if the call has escalated."""
    voice, live = _voice_calls.get(patient_id), _live_calls.get(patient_id)
    call = voice or (live if live is not None and live.active else None)
    if call is None:
        return
    if call.escalation_id is not None:
        from backend import escalations  # imported here: escalations.py builds on this module

        await escalations.end(call.escalation_id, by="operator")
    elif voice is None:
        call.transport.hang_up()  # a chat call: its session loop then ends it
    elif call.task is not None:
        call.task.cancel()  # _run_voice hangs up and announces the end


async def forget(patient_id: str) -> None:
    """The patient is being deleted (a finished demo): hang up, wait until nothing is written about them
    any more, and drop what is kept in memory."""
    voice, live = _voice_calls.get(patient_id), _live_calls.get(patient_id)
    tasks = [call.task for call in (voice, live) if call is not None and call.task is not None]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    _live_calls.pop(patient_id, None)


# --- reminders -----------------------------------------------------------------------------

def arm_reminder(reminder: Reminder) -> None:
    delay = max(0.0, (reminder.remind_at - clock.utcnow()).total_seconds())
    task = asyncio.create_task(_fire_reminder(reminder, delay))
    _reminder_tasks.add(task)
    task.add_done_callback(_reminder_tasks.discard)


def patient_busy(patient_id: str) -> bool:
    live = _live_calls.get(patient_id)
    return patient_id in _voice_calls or (live is not None and live.active)


async def _fire_reminder(reminder: Reminder, delay: float) -> None:
    try:
        await asyncio.sleep(delay)
        # Wait for any call the patient is on (chat or voice) to finish, then ring them: a voice call,
        # so their phone rings (push) as well as their open web page.
        while patient_busy(reminder.patient_id):
            await asyncio.sleep(REMINDER_RETRY_SECONDS)
        dosage_ids = reminder.dosage_ids or ([reminder.dosage_id] if reminder.dosage_id else None)
        await start_voice_call(reminder.patient_id, slot_at=reminder.slot_at, dosage_ids=dosage_ids)
        await reminders_col().update_one(
            {"_id": reminder.id}, {"$set": {"status": ReminderStatus.fired.value}}
        )
    except (PatientNotReady, demo.LimitReached) as e:
        log.info("reminder %s not fired: %s", reminder.id, e)
    except Exception:
        log.exception("reminder %s could not be fired", reminder.id)


async def rearm_pending_reminders() -> None:
    """On startup: timers don't survive a restart, but the Reminder documents do."""
    now = clock.utcnow()
    async for doc in reminders_col().find({"status": ReminderStatus.pending.value}):
        reminder = Reminder(**doc)
        if now - reminder.remind_at > REMINDER_MAX_LATE:
            await reminders_col().update_one(
                {"_id": reminder.id}, {"$set": {"status": ReminderStatus.missed.value}}
            )
        else:
            arm_reminder(reminder)
