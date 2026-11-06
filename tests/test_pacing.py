from __future__ import annotations

import threading
import time

from product_lookup.pacing import Pacer


def test_pacer_enforces_minimum_interval() -> None:
    pacer = Pacer(0.05)
    pacer.wait()
    start = time.monotonic()
    pacer.wait()
    assert time.monotonic() - start >= 0.04


def test_pacer_serializes_concurrent_callers() -> None:
    # Two threads pacing at 0.05s cannot both return immediately:
    # the second one waits for the first one's slot.
    pacer = Pacer(0.05)
    started = threading.Barrier(2)
    done: list[float] = []

    def call() -> None:
        started.wait()
        pacer.wait()
        done.append(time.monotonic())

    threads = [threading.Thread(target=call) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(done) == 2
    assert max(done) - min(done) >= 0.04
