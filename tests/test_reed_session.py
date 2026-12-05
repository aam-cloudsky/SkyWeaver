"""SkyWeaver on Reed 3: waiting for a push, errors, and closing the session.

In Reed 3 `push()` returns at once and the propagation runs on the
session's own thread. `push_and_wait` must return only when that work is
done, raise what a node raised, and give up after its timeout; closing the
runtime must end the threads of Reed.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import pytest
from reed import Flow

import reference_harness as harness
from skyweaver.application.runtime.application_runtime import ApplicationRuntime
from skyweaver.flow import push_and_wait


@dataclass(frozen=True)
class Number:
    value: int


@dataclass(frozen=True)
class Double:
    value: int


def reed_threads() -> set[str]:
    return {t.name for t in threading.enumerate() if t.name.startswith("reed-")}


def test_push_and_wait_returns_with_the_result_committed() -> None:
    def double(number: Number) -> Double:
        time.sleep(0.05)
        return Double(2 * number.value)

    flow = Flow()
    flow.add(double)
    with flow.session(observability="silent") as session:
        for value in (1, 2, 3):
            session.feed(Number(value))
            push_and_wait(session)
            assert session.snapshot()[Double] == Double(2 * value)


def test_push_and_wait_raises_the_error_of_a_node() -> None:
    def double(number: Number) -> Double:
        if number.value < 0:
            raise ValueError("negative")
        return Double(2 * number.value)

    flow = Flow()
    flow.add(double)
    with flow.session(observability="silent") as session:
        session.feed(Number(-1))
        with pytest.raises(ValueError, match="negative"):
            push_and_wait(session)
        session.feed(Number(4))  # the session keeps working after the error
        push_and_wait(session)
        assert session.snapshot()[Double] == Double(8)


def test_push_and_wait_gives_up_after_its_timeout() -> None:
    release = threading.Event()

    def double(number: Number) -> Double:
        release.wait(5)
        return Double(2 * number.value)

    flow = Flow()
    flow.add(double)
    with flow.session(observability="silent") as session:
        session.feed(Number(1))
        with pytest.raises(TimeoutError):
            push_and_wait(session, timeout=0.1)
        release.set()


def test_push_and_wait_raises_when_the_session_is_closed() -> None:
    def double(number: Number) -> Double:
        return Double(2 * number.value)

    flow = Flow()
    flow.add(double)
    session = flow.session(observability="silent")
    session.close()
    session.feed(Number(1))
    with pytest.raises(RuntimeError, match="refused"):
        push_and_wait(session)


def test_closing_the_runtime_ends_the_threads_of_reed() -> None:
    before = reed_threads()
    with ApplicationRuntime(config_path=str(harness.CONFIG_PATH)) as runtime:
        assert reed_threads() - before  # the session runs on threads of its own
    assert reed_threads() == before
    runtime.close()  # idempotent
    with pytest.raises(RuntimeError, match="closed"):
        runtime.transact(lambda snapshot: None)
