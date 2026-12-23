from pathlib import Path

from docu.cpu import usable_cpus


def test_cgroup_quota_caps_the_cpu_count(tmp_path: Path) -> None:
    quota = tmp_path / "cpu.max"
    quota.write_text("150000 100000\n")  # 1.5 CPUs
    assert usable_cpus(quota) <= 2
    quota.write_text("max 100000\n")
    assert usable_cpus(quota) >= 1
    quota.write_text("garbage")
    assert usable_cpus(quota) >= 1
    assert usable_cpus(tmp_path / "missing") >= 1
