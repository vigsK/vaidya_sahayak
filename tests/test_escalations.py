"""The doctor leg of an escalated call: what the patient, the doctor and the database see, from the
hand-off to the end of the call, and what a page that reloads half way through is sent.

Real live_calls and escalations, with both agents, the LiveKit rooms and the summary faked out.
Throwaway database via the `mongo` fixture.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace

import pytest

from backend import escalations, live_calls, pubsub, push_fcm
from backend.db import model_to_doc
from backend.models import Call, CallLogEntry, CallLogEntryType, CallType, Doctor, Patient
from domains.med_adherence.context import EscalationRequest

pytestmark = pytest.mark.anyio

PATIENT = "p1"
HAND_OFF_LINE = "Please hold while I get a doctor."
TIMEOUT = 5


# --- listening, the only place that knows how to subscribe ----------------------------------

def patient_feed(patient_id: str):
    return pubsub.patients.listen(patient_id)


def doctor_feed(doctor_id: str):
    return pubsub.doctors.listen(doctor_id)


def call_feed(escalation_id: str):
    return pubsub.escalations.listen(escalation_id)


class Screen:
    """Everything one page has been sent so far."""

    def __init__(self, queue: asyncio.Queue) -> None:
        self._queue = queue
        self._events: list[dict] = []

    @property
    def events(self) -> list[dict]:
        while not self._queue.empty():
            self._events.append(self._queue.get_nowait())
        return self._events

    async def until(self, **fields) -> dict:
        """The first event with these fields, waiting for it if it hasn't arrived yet."""
        async with asyncio.timeout(TIMEOUT):
            while True:
                for event in self.events:
                    if fields.items() <= event.items():
                        return event
                self._events.append(await self._queue.get())

    def of_type(self, kind: str) -> list[dict]:
        return [e for e in self.events if e["type"] == kind]

    def statuses(self, kind: str) -> list[str]:
        return [e["status"] for e in self.of_type(kind)]

    def messages(self, role: str | None = None) -> list[str]:
        return [e["text"] for e in self.of_type("message") if role in (None, e["role"])]


async def eventually(condition) -> None:
    async with asyncio.timeout(TIMEOUT):
        while not condition():
            await asyncio.sleep(0.01)


async def leave(room: Room, who: str) -> None:
    """Someone leaves the room; returns once whatever that set off has finished."""
    before = asyncio.all_tasks()
    room.on_left(who)
    async with asyncio.timeout(TIMEOUT):
        await asyncio.gather(*(asyncio.all_tasks() - before))


# --- the fakes -------------------------------------------------------------------------------

class Room:
    """A LiveKit voice transport: what was spoken into the room, and what its microphones pick up."""

    def __init__(self, url, token, room_name, speakers=()):
        self.name = room_name
        self.spoken: list[str] = []
        self.heard_by_agent: list[str] = []
        self.ended = False
        self.sink = None
        self.on_left = None
        self.joined = asyncio.Event()

    def hear(self, speaker: str, text: str) -> None:
        if self.sink is None:
            self.heard_by_agent.append(text)
        else:
            self.sink(speaker, text)

    def set_sink(self, sink):
        self.sink = sink

    async def begin(self):
        pass

    async def send_text(self, text):
        self.spoken.append(text)

    async def receive_text(self):
        await asyncio.Event().wait()  # the doctor types in these tests

    def take_interruption(self):
        return None

    async def end(self):
        self.ended = True

    async def abort(self):
        self.ended = True


class World:
    def __init__(self, mongo, monkeypatch, screens: contextlib.ExitStack):
        self.mongo = mongo
        self._screens = screens
        self.rooms: dict[str, Room] = {}
        self.summaries_asked: list[dict] = []
        self.briefing_heard: list[str] = []  # what the doctor agent has read from the doctor
        self.patient = self._watch(patient_feed(PATIENT))
        self.doctor = self._watch(doctor_feed("doctor-1"))
        self.other_doctor = self._watch(doctor_feed("doctor-2"))
        self.call_page: Screen | None = None

        async def patient_session(patient_id, **kw):
            call = Call(patient_id=patient_id, type=CallType.medicine_reminder)
            await mongo["calls"].insert_one(model_to_doc(call))
            return SimpleNamespace(call=call, patient=SimpleNamespace(name="Sunita"),
                                   context=SimpleNamespace(escalation=None, on_log_entry=None))

        async def patient_agent(session, transport):
            await transport.send_text(HAND_OFF_LINE)
            session.context.escalation = EscalationRequest(reason="chest pain", brief_summary="Unwell.")

        async def doctor_session(escalation, doctor_id):
            return SimpleNamespace(config=None, context=SimpleNamespace(merge_confirmed=False, log_entries=[]))

        async def doctor_agent(transport, config, context):
            """Briefs, then does what the doctor types until told to merge."""
            await transport.start()
            await transport.send_text("BRIEF")
            try:
                while (text := await transport.receive_text()) is not None:
                    context.log_entries.append(CallLogEntry(
                        type=CallLogEntryType.doctor_said, content=text, channel="doctor_briefing"))
                    self.briefing_heard.append(text)
                    if text == "merge":
                        context.merge_confirmed = True
                        return
                await transport.end()
            except asyncio.CancelledError:
                await asyncio.sleep(0.2)  # slow to wind down: whoever cancels has to wait for it
                raise

        async def summarize(**kwargs):
            self.summaries_asked.append({**kwargs, "transcript": list(kwargs["transcript"])})
            return "SUMMARY"

        async def no_push(tokens, data):
            return []

        def room(*args, **kwargs):
            made = Room(*args, **kwargs)
            if made.name.endswith("-brief"):
                made.joined.set()  # the doctor's browser is already in the briefing room
            self.rooms["briefing" if made.name.endswith("-brief") else "patient"] = made
            return made

        monkeypatch.setattr(live_calls, "_live_calls", {})
        monkeypatch.setattr(live_calls, "_voice_calls", {})
        monkeypatch.setattr(escalations, "_live", {})
        monkeypatch.setattr(escalations, "_background", set())
        monkeypatch.setattr(push_fcm, "_sender", no_push)
        monkeypatch.setattr(live_calls, "create_call_session", patient_session)
        monkeypatch.setattr(live_calls, "run_call_session", patient_agent)
        monkeypatch.setattr(live_calls, "run_voice_call", patient_agent)
        monkeypatch.setattr(live_calls, "create_livekit_room", lambda name: SimpleNamespace(
            name=name, url="wss://x", bot_token="b", patient_token="t"))
        monkeypatch.setattr(live_calls, "LiveKitTransport", room)
        monkeypatch.setattr(escalations, "LiveKitTransport", room)
        monkeypatch.setattr(escalations, "create_briefing_room", lambda call_room: SimpleNamespace(
            url="wss://x", name=f"{call_room}-brief", bot_token="b", doctor_token="brief-token"))
        monkeypatch.setattr(escalations, "doctor_token", lambda room_name: "merge-token")
        monkeypatch.setattr(escalations, "create_doctor_session", doctor_session)
        monkeypatch.setattr(escalations, "run_chat_session", doctor_agent)
        monkeypatch.setattr(escalations, "summarize_merged_call", summarize)

    def _watch(self, feed) -> Screen:
        return Screen(self._screens.enter_context(feed))

    async def add_people(self, *, doctors: int = 2) -> None:
        await self.mongo["patients"].insert_one(model_to_doc(
            Patient(id=PATIENT, name="Sunita", age=70, phone_number="+911")))
        for n in range(1, doctors + 1):
            await self.mongo["doctors"].insert_one(model_to_doc(
                Doctor(id=f"doctor-{n}", name=f"Dr {n}", phone_number="+912", patient_ids=[PATIENT])))

    async def hand_off(self, kind: str = "chat") -> tuple[str, str]:
        """Start a call that the agent escalates, and wait for the doctor to be rung.
        Returns (call id, escalation id)."""
        if await self.mongo["patients"].find_one({"_id": PATIENT}) is None:
            await self.add_people()
        start = live_calls.start_call if kind == "chat" else live_calls.start_voice_call
        call = await start(PATIENT)
        await asyncio.wait_for(call.task, TIMEOUT)
        esc_id = (await self.mongo["escalations"].find_one({"call_id": call.call_id}))["_id"]
        await self.doctor.until(type="incoming_call", escalation_id=esc_id)
        return call.call_id, esc_id

    async def pick_up(self, esc_id: str, doctor_id: str = "doctor-1") -> None:
        """The doctor's call page opens its socket and presses Join call."""
        self.call_page = self._watch(call_feed(esc_id))
        await escalations.join(esc_id, doctor_id)
        await self.call_page.until(type="message", text="BRIEF")

    async def merge(self, esc_id: str) -> None:
        await escalations.doctor_message(esc_id, "merge")
        await self.call_page.until(type="status", status="merged")

    async def stored(self, esc_id: str) -> dict:
        return await self.mongo["escalations"].find_one({"_id": esc_id})

    async def call_log(self, call_id: str) -> list[tuple[str, str | None, str | None]]:
        call = await self.mongo["calls"].find_one({"_id": call_id})
        return [(e["type"], e["channel"], e["content"]) for e in call["logs"]]

    async def close(self) -> None:
        tasks = [live.task for live in escalations._live.values() if live.task is not None]
        tasks += [c.task for c in [*live_calls._live_calls.values(), *live_calls._voice_calls.values()]]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, *escalations._background, *push_fcm._tasks, return_exceptions=True)


@pytest.fixture
async def world(mongo, monkeypatch):
    with contextlib.ExitStack() as screens:
        w = World(mongo, monkeypatch, screens)
        yield w
        await w.close()


# --- the whole hand-off -----------------------------------------------------------------------

async def test_chat_hand_off_goes_ringing_briefing_merged_resolved(world):
    call_id, esc_id = await world.hand_off("chat")
    ring = await world.doctor.until(type="incoming_call")
    assert (ring["patient_id"], ring["patient_name"]) == (PATIENT, "Sunita")
    assert (await world.stored(esc_id))["status"] == "ringing"

    await world.pick_up(esc_id)
    assert (await world.stored(esc_id))["status"] == "briefing"
    await world.other_doctor.until(type="call_taken", escalation_id=esc_id)

    await world.merge(esc_id)
    assert (await world.stored(esc_id))["status"] == "merged"
    await escalations.doctor_message(esc_id, "Take it now.")
    await escalations.patient_message(esc_id, "I will.")
    await escalations.end(esc_id, by="doctor")

    statuses_sent_to_patient = world.patient.statuses("escalation")
    assert statuses_sent_to_patient == ["ringing", "briefing", "merged"]
    assert [e["doctor_name"] for e in world.patient.of_type("escalation")] == [None, "Dr 1", "Dr 1"]
    assert world.patient.messages() == [
        HAND_OFF_LINE,
        "Dr 1 has joined the call. Vaidya Sahayak stays on the line to take notes.",
        "Take it now.",
        "I will.",
        escalations.ENDED_LINE,
    ]
    assert world.patient.messages("doctor") == ["Take it now."]
    assert world.patient.events[-1] == {"type": "call_ended", "call_id": call_id}
    assert live_calls.get_live_call(PATIENT).active is False

    assert world.call_page.statuses("status") == ["merged", "summarising", "resolved"]
    assert world.call_page.of_type("status")[-1]["summary"] == "SUMMARY"
    assert world.call_page.messages()[-1] == "The call has ended."
    await world.doctor.until(type="call_ended", escalation_id=esc_id)

    stored = await world.stored(esc_id)
    assert stored["status"] == "resolved" and stored["summary"] == "SUMMARY"
    assert stored["doctor_id"] == "doctor-1"
    assert stored["joined_at"] and stored["merged_at"] and stored["ended_at"]
    assert (await world.mongo["calls"].find_one({"_id": call_id}))["doctor_id"] == "doctor-1"
    assert await world.call_log(call_id) == [
        ("escalation_call_started", None, None),
        ("doctor_said", "doctor_briefing", "merge"),
        ("escalation_call_merged", "merged", None),
        ("doctor_said", "merged", "Take it now."),
        ("patient_said", "merged", "I will."),
        ("escalation_summary", "merged", "SUMMARY"),
    ]
    assert world.summaries_asked == [{
        "patient_name": "Sunita", "doctor_name": "Dr 1", "reason": "chest pain",
        "transcript": [("doctor", "Take it now."), ("patient", "I will.")],
    }]


async def test_voice_hand_off_sends_the_same_states(world):
    call_id, esc_id = await world.hand_off("voice")
    patient_room = world.rooms["patient"]
    patient_room.hear("patient", "hello?")  # on hold

    await world.pick_up(esc_id)
    assert await world.call_page.until(type="brief_join") == {
        "type": "brief_join", "url": "wss://x", "token": "brief-token"}
    briefing_room = world.rooms["briefing"]
    await eventually(lambda: "BRIEF" in briefing_room.spoken)

    await world.merge(esc_id)
    assert await world.call_page.until(type="voice_join") == {
        "type": "voice_join", "url": "wss://x", "token": "merge-token"}
    patient_room.hear("doctor", "Take it now.")
    patient_room.hear("patient", "I will.")
    await eventually(lambda: len(world.call_page.messages()) >= 4)
    await eventually(lambda: not escalations._background)  # the transcript is saved in the background
    await escalations.end(esc_id, by="doctor")

    statuses_sent_to_patient = world.patient.statuses("escalation")
    assert statuses_sent_to_patient == ["ringing", "briefing", "merged"]
    assert patient_room.heard_by_agent == []
    assert patient_room.spoken == [HAND_OFF_LINE, escalations.ENDED_LINE]  # never the briefing
    assert patient_room.ended and briefing_room.ended
    assert [(e["entry"]["type"], e["entry"]["content"]) for e in world.patient.of_type("log_entry")] == [
        ("escalation_call_started", None),
        ("escalation_call_merged", None),
        ("doctor_said", "Take it now."),
        ("patient_said", "I will."),
    ]
    assert world.patient.events[-1] == {"type": "voice_call_ended", "call_id": call_id}
    assert world.call_page.messages("user")[-1] == "Take it now."
    assert world.call_page.messages("patient") == ["I will."]

    stored = await world.stored(esc_id)
    assert stored["status"] == "resolved" and stored["summary"] == "SUMMARY"
    log = await world.call_log(call_id)
    assert ("doctor_said", "merged", "Take it now.") in log
    assert ("patient_said", "merged", "I will.") in log
    assert log[-1] == ("escalation_summary", "merged", "SUMMARY")
    assert world.summaries_asked[0]["transcript"] == [("doctor", "Take it now."), ("patient", "I will.")]


@pytest.mark.parametrize("who, stage, outcome, closing_line", [
    ("doctor", "ringing", "ringing", None),
    ("doctor", "briefing", "briefing", None),
    ("doctor", "merged", "resolved", escalations.ENDED_LINE),
    ("patient", "ringing", "abandoned", None),  # nobody left to tell
    ("patient", "briefing", "abandoned", None),
    ("patient", "merged", "resolved", None),
])
async def test_leaving_the_voice_room(world, who, stage, outcome, closing_line):
    _, esc_id = await world.hand_off("voice")
    if stage != "ringing":
        await world.pick_up(esc_id)
    if stage == "merged":
        await world.merge(esc_id)
    patient_room = world.rooms["patient"]
    over = outcome in ("resolved", "abandoned")

    await leave(patient_room, who)

    assert (await world.stored(esc_id))["status"] == outcome
    assert patient_room.ended is over
    assert (live_calls.get_voice_call(PATIENT) is None) is over
    assert patient_room.spoken == [HAND_OFF_LINE] + ([closing_line] if closing_line else [])


# --- a voice call after an earlier chat call ----------------------------------------------------

async def test_voice_call_takes_priority_over_an_earlier_chat_call(world):
    chat_id, chat_esc = await world.hand_off("chat")
    await live_calls.end_call(PATIENT)
    assert live_calls.get_live_call(PATIENT).call_id == chat_id  # the ended chat call is still on record

    call_id, esc_id = await world.hand_off("voice")
    patient_room = world.rooms["patient"]
    snapshot = live_calls.snapshot_patient(PATIENT)
    assert snapshot["voice"] == {"type": "voice_call", "call_id": call_id, "url": "wss://x", "token": "t"}
    assert snapshot["call_id"] is None and snapshot["messages"] == []
    assert snapshot["escalation"] == {
        "type": "escalation", "call_id": call_id, "status": "ringing", "doctor_name": None}

    await world.pick_up(esc_id)
    await world.merge(esc_id)
    await live_calls.end_call(PATIENT)

    assert [(e["call_id"], e["status"]) for e in world.patient.of_type("escalation")] == [
        (chat_id, "ringing"), (call_id, "ringing"), (call_id, "briefing"), (call_id, "merged")]
    assert patient_room.spoken == [HAND_OFF_LINE, escalations.ENDED_LINE]
    assert patient_room.ended and live_calls.get_voice_call(PATIENT) is None
    assert world.patient.events[-1] == {"type": "voice_call_ended", "call_id": call_id}
    assert (await world.stored(esc_id))["status"] == "resolved"
    assert (await world.stored(chat_esc))["status"] == "abandoned"


# --- ending without a merge --------------------------------------------------------------------

async def test_second_doctor_is_refused(world):
    _, esc_id = await world.hand_off("chat")
    await world.pick_up(esc_id)

    with pytest.raises(escalations.EscalationError) as e:
        await escalations.join(esc_id, "doctor-2")
    assert e.value.status_code == 409

    await escalations.join(esc_id, "doctor-1")  # the first doctor reloading is let back in
    assert (await world.stored(esc_id))["doctor_id"] == "doctor-1"
    assert world.patient.statuses("escalation") == ["ringing", "briefing"]


async def test_two_doctors_pressing_join_at_once_gives_it_to_one(world):
    _, esc_id = await world.hand_off("chat")

    first, second = await asyncio.gather(
        escalations.join(esc_id, "doctor-1"), escalations.join(esc_id, "doctor-2"), return_exceptions=True)

    assert first.doctor_id == "doctor-1"
    assert isinstance(second, escalations.EscalationError) and second.status_code == 409
    assert (await world.stored(esc_id))["doctor_id"] == "doctor-1"


async def test_no_doctor_closes_the_call(world):
    await world.add_people(doctors=0)
    call = await live_calls.start_call(PATIENT)
    await world.patient.until(type="call_ended")
    await asyncio.wait_for(call.task, TIMEOUT)

    last_patient_message = world.patient.messages()[-1]
    assert last_patient_message == escalations.NO_DOCTOR_LINE
    stored = await world.mongo["escalations"].find_one({"call_id": call.call_id})
    assert stored["status"] == "abandoned"
    assert stored["ended_at"]
    assert call.active is False
    logs = (await world.mongo["calls"].find_one({"_id": call.call_id}))["logs"]
    assert [(e["type"], e["note"]) for e in logs] == [
        ("escalation_call_started", "no doctor assigned to this patient")]


@pytest.mark.parametrize("kind, ended", [("chat", "call_ended"), ("voice", "voice_call_ended")])
async def test_a_failed_hand_off_does_not_leave_the_patient_on_the_line(world, monkeypatch, kind, ended):
    async def fails(*args):
        raise RuntimeError("database down")

    monkeypatch.setattr(escalations, "begin", fails)
    await world.add_people()
    start = live_calls.start_call if kind == "chat" else live_calls.start_voice_call

    call = await start(PATIENT)
    await asyncio.wait_for(call.task, TIMEOUT)

    assert live_calls.patient_busy(PATIENT) is False
    assert world.patient.events[-1] == {"type": ended, "call_id": call.call_id}


@pytest.mark.parametrize("kind", ["chat", "voice"])
@pytest.mark.parametrize("picked_up", [False, True], ids=["while ringing", "during the briefing"])
async def test_operator_ending_a_held_call(world, kind, picked_up):
    call_id, esc_id = await world.hand_off(kind)
    if picked_up:
        await world.pick_up(esc_id)
        await escalations.doctor_message(esc_id, "one moment")
        await eventually(lambda: "one moment" in world.briefing_heard)

    await live_calls.end_call(PATIENT)
    log = await world.call_log(call_id)  # already saved by the time the call has ended

    assert (("doctor_said", "doctor_briefing", "one moment") in log) is picked_up
    if kind == "chat":
        assert world.patient.messages()[-1] == escalations.NOT_CONNECTED_LINE
        assert world.patient.events[-1] == {"type": "call_ended", "call_id": call_id}
    else:
        assert world.rooms["patient"].spoken == [HAND_OFF_LINE, escalations.NOT_CONNECTED_LINE]
        assert world.patient.events[-1] == {"type": "voice_call_ended", "call_id": call_id}
    await world.doctor.until(type="call_ended", escalation_id=esc_id)
    if picked_up:
        assert world.call_page.statuses("status") == ["abandoned"]
    stored = await world.stored(esc_id)
    assert stored["status"] == "abandoned" and stored["summary"] is None
    assert world.summaries_asked == []


@pytest.mark.parametrize("kind", ["chat", "voice"])
async def test_operator_ending_a_merged_call(world, kind):
    call_id, esc_id = await world.hand_off(kind)
    await world.pick_up(esc_id)
    await world.merge(esc_id)

    await live_calls.end_call(PATIENT)

    if kind == "chat":
        assert world.patient.messages()[-1] == escalations.ENDED_LINE
        assert world.patient.events[-1] == {"type": "call_ended", "call_id": call_id}
    else:
        assert world.rooms["patient"].spoken == [HAND_OFF_LINE, escalations.ENDED_LINE]
        assert world.patient.events[-1] == {"type": "voice_call_ended", "call_id": call_id}
    assert world.call_page.statuses("status") == ["merged", "summarising", "resolved"]
    stored = await world.stored(esc_id)
    assert stored["status"] == "resolved" and stored["summary"] == "SUMMARY"
    assert (await world.call_log(call_id))[-1] == ("escalation_summary", "merged", "SUMMARY")


# --- pages that reload -------------------------------------------------------------------------

async def test_reload_during_a_chat_call(world):
    call_id, esc_id = await world.hand_off("chat")

    snapshot = live_calls.snapshot_patient(PATIENT)

    assert snapshot["type"] == "snapshot" and snapshot["active"] is True
    assert snapshot["escalation"] == {
        "type": "escalation", "call_id": call_id, "status": "ringing", "doctor_name": None}
    assert snapshot["call_id"] == call_id
    assert [m["text"] for m in snapshot["messages"]] == [HAND_OFF_LINE]
    assert [(r["escalation_id"], r["patient_name"]) for r in escalations.snapshot_doctor("doctor-1")["ringing"]] == [
        (esc_id, "Sunita")]

    await world.pick_up(esc_id)
    assert escalations.snapshot_doctor("doctor-2")["ringing"] == []
    assert live_calls.snapshot_patient(PATIENT)["escalation"]["doctor_name"] == "Dr 1"
    page = escalations.snapshot_call(esc_id)
    assert (page["status"], page["doctor_name"], page["patient_name"]) == ("briefing", "Dr 1", "Sunita")
    assert [m["text"] for m in page["messages"]] == ["BRIEF"]
    assert page["voice_join"] is None and page["brief_join"] is None


async def test_reload_during_a_voice_call(world):
    call_id, esc_id = await world.hand_off("voice")
    voice = live_calls.get_voice_call(PATIENT)

    snapshot = live_calls.snapshot_patient(PATIENT)

    assert snapshot["voice"] == {"type": "voice_call", "call_id": call_id, "url": "wss://x", "token": "t"}
    assert snapshot["log"] == voice.entries and snapshot["call_id"] is None
    assert [e["type"] for e in snapshot["log"]] == ["escalation_call_started"]
    assert snapshot["escalation"]["status"] == "ringing"

    await world.pick_up(esc_id)
    await world.merge(esc_id)
    assert live_calls.snapshot_patient(PATIENT)["escalation"] == {
        "type": "escalation", "call_id": call_id, "status": "merged", "doctor_name": "Dr 1"}
    page = escalations.snapshot_call(esc_id)
    assert page["voice_join"] == {"url": "wss://x", "token": "merge-token"}
    assert page["brief_join"] == {"url": "wss://x", "token": "brief-token"}


# --- the hold ----------------------------------------------------------------------------------

async def test_patient_is_not_relayed_until_merged(world):
    call_id, esc_id = await world.hand_off("chat")
    await escalations.patient_message(esc_id, "anyone there?")  # ringing
    await world.pick_up(esc_id)
    await escalations.patient_message(esc_id, "still waiting")  # briefing
    doctor_messages_before_merge = world.call_page.messages("patient")

    await world.merge(esc_id)
    await escalations.patient_message(esc_id, "hello")
    doctor_messages_after_merge = world.call_page.messages("patient")

    assert doctor_messages_before_merge == [] and doctor_messages_after_merge == ["hello"]
    assert world.patient.messages("user") == ["hello"]
    assert [content for kind, _, content in await world.call_log(call_id) if kind == "patient_said"] == ["hello"]
