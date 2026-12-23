"""CPU count the process may actually use (affinity and cgroup quota aware)."""

from __future__ import annotations

import math
import os
from pathlib import Path


def usable_cpus(cgroup_cpu_max: Path = Path("/sys/fs/cgroup/cpu.max")) -> int:
    """``os.cpu_count()`` ignores ``docker run --cpus`` and ``taskset``: a 4-CPU
    container on a 32-core host would otherwise start 32 torch threads and be
    throttled. Take the smaller of the affinity mask and the cgroup v2 quota."""
    try:
        count = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        count = os.cpu_count() or 4
    try:
        quota, period = cgroup_cpu_max.read_text(encoding="utf-8").split()[:2]
        if quota != "max":
            count = min(count, max(1, math.ceil(int(quota) / int(period))))
    except (OSError, ValueError):
        pass
    return max(1, count)
