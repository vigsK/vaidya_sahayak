"""Who hears what on the in-memory event feeds behind the live pages."""

import pytest

from backend import live_calls, pubsub
from backend.pubsub import Feed


def test_only_listeners_of_that_key_hear_an_event():
    feed = Feed()
    with feed.listen("a") as one, feed.listen("a") as two, feed.listen("b") as other:
        feed.publish("a", {"type": "x"})
        assert one.get_nowait() == two.get_nowait() == {"type": "x"}
        assert other.empty()


def test_a_listener_that_leaves_is_forgotten():
    feed = Feed()
    with pytest.raises(RuntimeError), feed.listen("a"):
        raise RuntimeError
    assert feed._queues == {}
    feed.publish("a", {"type": "x"})  # nobody listening: no error


def test_the_family_feed_hears_only_what_kind_of_thing_happened():
    event = {"type": "call_started", "patient_id": "p1"}
    with pubsub.families.listen("p1") as family, pubsub.operators.listen(pubsub.OPERATORS) as operator:
        live_calls.publish_operator(event)
        assert family.get_nowait() == {"type": "call_started"}
        assert operator.get_nowait() == event
