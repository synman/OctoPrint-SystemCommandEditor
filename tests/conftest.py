"""A time limit for every test of this suite, with no package beyond pytest.

A test that hangs fails once it has run for TEST_LIMIT_SECONDS, and the run goes on to the next test.
The limit covers the test with its setup and its teardown.
"""
import signal

import pytest

# The longest one test may take.
TEST_LIMIT_SECONDS = 120


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    # Windows has no SIGALRM: there this guard does nothing and the suite still runs.
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def past_the_limit(signum, frame):
        # pytest.fail and never TimeoutError: code that catches Exception cannot swallow it.
        pytest.fail("the test ran past its limit of {} s".format(TEST_LIMIT_SECONDS))

    before = signal.signal(signal.SIGALRM, past_the_limit)
    signal.setitimer(signal.ITIMER_REAL, TEST_LIMIT_SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)
