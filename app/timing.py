"""Per-request elapsed times. Keep repeated stages in execution order."""
from contextlib import contextmanager
from time import perf_counter


@contextmanager
def measure(timings, stage):
    if timings is None:
        yield
        return

    start = perf_counter()
    try:
        yield
    finally:
        timings.append((stage, perf_counter() - start))
