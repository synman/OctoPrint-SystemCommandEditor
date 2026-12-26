"""The time limit in conftest.py: a test that hangs fails at the limit, and nothing of it is left behind."""
import importlib.util
import os
import signal
import threading
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))

needs_alarm = pytest.mark.skipif(not hasattr(signal, "SIGALRM"), reason="this system has no SIGALRM")


@pytest.fixture
def guard():
    """A private copy of conftest.py, so a test can shorten the limit and swap the copy's own signal module."""
    spec = importlib.util.spec_from_file_location("time_limit_guard", os.path.join(HERE, "conftest.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def started(guard):
    """The guard as pytest runs it around one test, stopped at the point where the test would run."""
    running = guard.pytest_runtest_protocol(item=None, nextitem=None)
    next(running)
    return running


@needs_alarm
def test_every_test_of_this_suite_runs_under_the_limit():
    # Only that a timer runs: where pytest-timeout is installed with a limit of its own, it sets that one over the guard's.
    assert signal.getitimer(signal.ITIMER_REAL)[0] > 0


def test_the_limit_is_two_minutes(guard):
    assert guard.TEST_LIMIT_SECONDS == 120


@needs_alarm
def test_a_wait_that_never_ends_is_failed_at_the_limit(guard):
    guard.TEST_LIMIT_SECONDS = 0.05
    running = started(guard)
    try:
        with pytest.raises(pytest.fail.Exception, match="ran past its limit of 0.05 s"):
            threading.Event().wait(5)
    finally:
        running.close()


@needs_alarm
def test_code_that_catches_every_exception_cannot_swallow_the_limit(guard):
    guard.TEST_LIMIT_SECONDS = 0.05
    running = started(guard)
    try:
        with pytest.raises(pytest.fail.Exception):
            try:
                threading.Event().wait(5)
            except Exception:  # what plugin code does around a call that may fail
                pass
    finally:
        running.close()


@needs_alarm
def test_when_the_test_is_over_the_timer_is_off_and_the_old_handler_is_back(guard):
    before = signal.getsignal(signal.SIGALRM)
    guard.TEST_LIMIT_SECONDS = 30
    running = started(guard)
    try:
        assert 0 < signal.getitimer(signal.ITIMER_REAL)[0] <= 30
        assert signal.getsignal(signal.SIGALRM) is not before
    finally:
        running.close()
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0
    assert signal.getsignal(signal.SIGALRM) is before


def test_on_a_system_with_no_alarm_signal_the_guard_does_nothing_and_the_test_still_runs(guard):
    guard.signal = types.SimpleNamespace()  # the copy's own name: a signal module with no SIGALRM
    running = started(guard)
    with pytest.raises(StopIteration):
        next(running)
