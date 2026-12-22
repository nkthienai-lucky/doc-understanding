import pytest

from docu.models import cpu_has_fast_bf16

AMX = "processor : 0\nflags : fpu vme avx2 avx512f avx512_bf16 amx_bf16 amx_tile\n"
AVX512_ONLY = "processor : 0\nflags : fpu vme avx2 avx512f avx512bw\n"
BF16_ONLY = "flags : fpu avx2 avx512f avx512_bf16\n"


def test_native_bf16_is_detected_from_cpu_flags() -> None:
    assert cpu_has_fast_bf16(AMX)
    assert cpu_has_fast_bf16(BF16_ONLY)
    assert not cpu_has_fast_bf16(AVX512_ONLY)  # emulated bf16: 25x slower than float32
    assert not cpu_has_fast_bf16("")
    assert not cpu_has_fast_bf16("model name : x\n")  # no flags line at all


def test_compute_dtype_follows_the_override_then_the_cpu(monkeypatch) -> None:
    torch = pytest.importorskip("torch")
    from docu.models import compute_dtype

    monkeypatch.delenv("DOCU_DTYPE", raising=False)
    assert compute_dtype(cpuinfo=AMX) == torch.bfloat16
    assert compute_dtype(cpuinfo=AVX512_ONLY) == torch.float32
    assert compute_dtype("bfloat16", cpuinfo=AVX512_ONLY) == torch.bfloat16
    assert compute_dtype("float32", cpuinfo=AMX) == torch.float32
    monkeypatch.setenv("DOCU_DTYPE", "float32")
    assert compute_dtype(cpuinfo=AMX) == torch.float32
    with pytest.raises(ValueError):
        compute_dtype("int4")
