
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent)
)

from server_async import AsyncRequestLimiter
from metrics import METRICS


@pytest.mark.asyncio
async def test_async_request_queue():

    limiter = AsyncRequestLimiter(
        maximum=1,
        maximum_waiting=1,
        timeout=0.2
    )

    # Test 1: First request gets the available slot.
    first = await limiter.acquire()
    assert first is True

    print("PASS: First request acquired processing slot")

    # Test 2: Second request waits in the queue.
    second_task = asyncio.create_task(
        limiter.acquire()
    )

    await asyncio.sleep(0.05)

    assert limiter.waiting_requests == 1
    assert METRICS.snapshot()["queue_length"] == 1

    print("PASS: Second request entered waiting queue")

    # Test 3: Third request is rejected because queue is full.
    third = await limiter.acquire()
    assert third is False

    print("PASS: Request rejected when waiting queue is full")

    # Test 4: Release first slot; second request proceeds.
    limiter.release()

    second = await second_task
    assert second is True
    assert limiter.waiting_requests == 0

    print("PASS: Waiting request acquired released slot")
    print("PASS: Queue length returned to zero")

    limiter.release()

    # Test 5: Waiting request times out.
    await limiter.acquire()

    timeout_task = asyncio.create_task(
        limiter.acquire()
    )

    await asyncio.sleep(0.05)

    assert limiter.waiting_requests == 1

    timeout_result = await timeout_task

    assert timeout_result is False
    assert limiter.waiting_requests == 0

    print("PASS: Waiting request timed out correctly")
    print("PASS: Queue count cleaned up after timeout")

    limiter.release()


if __name__ == "__main__":
    asyncio.run(test_async_request_queue())
