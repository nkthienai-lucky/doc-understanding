import multiprocessing as mp
import time
from pathlib import Path

import pytest

# Real-PDF tests need Docling and its Hugging Face layout models; they run where
# the optional ``parse`` extra is installed (``uv sync --extra parse``).
_needs_docling = pytest.mark.skipif(
    __import__("importlib.util").util.find_spec("docling") is None,
    reason="docling not installed (optional extra: parse)",
)

from docu.parse import (
    IngestError,
    _collect_worker_result,
    parse_pdf,
    pipeline_options,
)


def _put_large_payload(queue) -> None:
    queue.put(("ok", [("text", 1, None)] * 20_000, 1))


def _crash_worker(queue) -> None:
    raise RuntimeError("unexpected parser failure")


def _write_minimal_pdf(path: Path, pages: int = 3) -> None:
    objects = ["1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"]
    kids = " ".join(f"{i + 3} 0 R" for i in range(pages))
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {pages} >>\nendobj\n"
    )
    for i in range(pages):
        objects.append(
            f"{i + 3} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] "
            f"/Contents {pages + 3 + i} 0 R /Resources << /Font << /F1 {2 * pages + 3} 0 R >> >> >>\nendobj\n"
        )
    font_id = 2 * pages + 3
    objects.append(
        f"{font_id} 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    for i in range(pages):
        stream = f"BT /F1 18 Tf 40 200 Td (Page {i + 1}) Tj ET"
        objects.append(
            f"{pages + 3 + i} 0 obj\n<< /Length {len(stream)} >>\nstream\n{stream}\nendstream\nendobj\n"
        )
    body = "%PDF-1.4\n" + "".join(objects) + "%%EOF\n"
    path.write_bytes(body.encode("ascii"))


def test_collect_worker_result_drains_large_payload_before_join() -> None:
    context = mp.get_context("spawn")
    queue = context.Queue()
    process = context.Process(target=_put_large_payload, args=(queue,))
    process.start()

    message = _collect_worker_result(process, queue, timeout_s=10)
    process.join(timeout=2)

    assert message[0] == "ok"
    assert len(message[1]) == 20_000
    assert not process.is_alive()


def test_collect_worker_result_reports_crashed_worker_promptly() -> None:
    context = mp.get_context("spawn")
    queue = context.Queue()
    process = context.Process(target=_crash_worker, args=(queue,))
    process.start()
    started = time.monotonic()

    with pytest.raises(IngestError, match="parser worker exited"):
        _collect_worker_result(process, queue, timeout_s=10)

    assert time.monotonic() - started < 5
    assert not process.is_alive()


@_needs_docling
def test_pipeline_options_use_cuda_when_available() -> None:
    options = pipeline_options()

    import torch

    expected = "cuda" if torch.cuda.is_available() else "cpu"
    assert options.accelerator_options.device == expected
    assert options.do_ocr is False


@_needs_docling
def test_parse_pdf_keeps_page_numbers(tmp_path: Path) -> None:
    pdf = tmp_path / "three-pages.pdf"
    _write_minimal_pdf(pdf, pages=3)

    blocks = parse_pdf(pdf)

    assert {block.page for block in blocks} == {1, 2, 3}
    assert any("Page 1" in block.text for block in blocks)


@_needs_docling
def test_empty_or_image_only_pdf_raises_ingest_error(tmp_path: Path) -> None:
    pdf = tmp_path / "empty.pdf"
    _write_minimal_pdf(pdf, pages=1)

    with pytest.raises(IngestError, match="text"):
        parse_pdf(pdf)


def test_parse_pdf_wraps_read_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "unreadable.pdf"
    _write_minimal_pdf(pdf, pages=1)

    def fail_read_bytes(self):
        raise PermissionError("permission denied")

    monkeypatch.setattr(Path, "read_bytes", fail_read_bytes)
    with pytest.raises(IngestError, match="cannot read PDF.*permission denied"):
        parse_pdf(pdf)


def test_encrypted_pdf_raises_ingest_error(tmp_path: Path) -> None:
    pdf = tmp_path / "encrypted.pdf"
    pdf.write_bytes(b"%PDF-1.4\n/Encrypt fake\n%%EOF")

    with pytest.raises(IngestError):
        parse_pdf(pdf)


@_needs_docling
def test_page_cap_and_timeout_raise_ingest_error(tmp_path: Path) -> None:
    pdf = tmp_path / "too-many-pages.pdf"
    _write_minimal_pdf(pdf, pages=3)

    with pytest.raises(IngestError, match="page"):
        parse_pdf(pdf, max_pages=2)
    with pytest.raises(IngestError, match="timed out"):
        parse_pdf(pdf, timeout_s=0)


def test_encrypt_marker_in_trailer_is_detected(tmp_path: Path) -> None:
    pdf = tmp_path / "trailer-encrypted.pdf"
    pdf.write_bytes(
        b"%PDF-1.4\n" + b"x" * 300_000 + b"\ntrailer\n<< /Encrypt 5 0 R >>\n%%EOF"
    )
    with pytest.raises(IngestError, match="encrypted"):
        parse_pdf(pdf)


def test_parse_worker_lowers_its_priority_and_thread_count(monkeypatch):
    import os

    from docu import parse

    niceness = []
    monkeypatch.setattr(os, "nice", lambda n: niceness.append(n))
    monkeypatch.setenv("DOCU_PARSE_NICE", "7")
    monkeypatch.setenv("DOCU_PARSE_THREADS", "3")
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    parse._lower_priority()
    assert niceness == [7]
    assert os.environ["OMP_NUM_THREADS"] == "3"
    monkeypatch.setattr(os, "nice", lambda n: (_ for _ in ()).throw(OSError()))
    parse._lower_priority()  # best effort: never raises


def test_parse_worker_pins_cpus_when_asked(monkeypatch):
    import os

    from docu import parse

    pinned = []
    monkeypatch.setattr(os, "nice", lambda n: None)
    monkeypatch.setattr(os, "sched_setaffinity", lambda pid, cpus: pinned.append(cpus))
    monkeypatch.setenv("DOCU_PARSE_CPUS", "2,3")
    parse._lower_priority()
    assert pinned == [{2, 3}]
    monkeypatch.setenv("DOCU_PARSE_CPUS", "x")
    parse._lower_priority()  # invalid values are ignored


def test_page_precheck_rejects_oversized_pdf_before_spawning_a_worker(
    tmp_path, monkeypatch
):
    from docu import parse

    pdf = tmp_path / "huge.pdf"
    pdf.write_bytes(b"%PDF-1.4\n" + b"<< /Type /Page >>\n" * 50 + b"%%EOF")
    assert parse.estimate_pages(pdf.read_bytes()) == 50
    # /Type /Pages (the page tree node) must not be counted as a page
    assert parse.estimate_pages(b"<< /Type /Pages /Count 9 >>") == 0
    monkeypatch.setattr(
        parse.mp, "get_context", lambda *_: pytest.fail("worker must not start")
    )
    with pytest.raises(IngestError, match="page limit"):
        parse.parse_pdf(pdf, max_pages=10)


# --- block extraction from Docling items, no Docling needed (fake items) ---------


def _prov(page, start=None, end=None):
    from types import SimpleNamespace

    span = SimpleNamespace(start=start, end=end) if start is not None else None
    return SimpleNamespace(page_no=page, charspan=span)


def _item(label, text=None, prov=(), data=None):
    from types import SimpleNamespace

    return SimpleNamespace(label=label, text=text, prov=list(prov), data=data)


def test_text_and_heading_items_become_blocks_with_page_and_heading():
    from docu.parse import _blocks_from_items

    items = [
        _item("section_header", "Điều 1.   Phạm vi", [_prov(2)]),
        _item("text", "Nội dung điều một.", [_prov(2)]),
        _item("text", "", [_prov(3)]),  # empty text: no block
        _item("text", "không có trang", []),  # no provenance: dropped
    ]
    blocks = _blocks_from_items(items)
    assert blocks == [
        ("Điều 1. Phạm vi", 2, "Điều 1. Phạm vi"),
        ("Nội dung điều một.", 2, None),
    ]


def test_multi_page_item_is_split_by_charspan_per_page():
    from docu.parse import _item_blocks

    text = "Đoạn đầu trang một. Đoạn tiếp trang hai."
    item = _item("text", text, [_prov(1, 0, 19), _prov(2, 20, len(text))])
    assert _item_blocks(item) == [
        ("Đoạn đầu trang một.", 1, None),
        ("Đoạn tiếp trang hai.", 2, None),
    ]


def test_table_cells_are_ordered_and_inherit_the_first_page():
    from types import SimpleNamespace

    from docu.parse import _item_blocks

    def cell(row, col, text, page=None):
        prov = [SimpleNamespace(page_no=page)] if page else []
        return SimpleNamespace(start_row=row, start_col=col, text=text, prov=prov)

    table = _item(
        "table",
        None,
        [_prov(4)],
        data=SimpleNamespace(
            table_cells=[
                cell(1, 0, "ô hàng hai"),
                cell(0, 1, "tiêu đề B"),
                cell(0, 0, "tiêu đề A", page=5),
                cell(2, 0, "   "),  # blank cell is skipped
            ]
        ),
    )
    assert _item_blocks(table) == [
        ("tiêu đề A", 5, None),
        ("tiêu đề B", 4, None),  # no provenance of its own: the table's first page
        ("ô hàng hai", 4, None),
    ]


def test_table_without_any_page_information_yields_nothing():
    from types import SimpleNamespace

    from docu.parse import _item_blocks

    cell = SimpleNamespace(start_row=0, start_col=0, text="x", prov=[])
    table = _item("table", None, [], data=SimpleNamespace(table_cells=[cell]))
    assert _item_blocks(table) == []


def test_stop_worker_terminates_then_kills_a_stubborn_process():
    from docu.parse import _stop_worker

    calls: list[str] = []

    class Stubborn:
        def __init__(self):
            self.alive = True

        def is_alive(self):
            return self.alive

        def terminate(self):
            calls.append("terminate")  # ignores SIGTERM: stays alive

        def kill(self):
            calls.append("kill")
            self.alive = False

        def join(self, timeout=None):
            calls.append("join")

    _stop_worker(Stubborn(), grace_s=0)
    assert calls == ["terminate", "join", "kill", "join"]


def test_collect_result_reports_a_worker_that_died_silently():
    import queue as queue_module

    from docu.parse import _collect_worker_result

    class Dead:
        def is_alive(self):
            return False

        def join(self, timeout=None):
            pass

    with pytest.raises(IngestError, match="exited"):
        _collect_worker_result(Dead(), queue_module.Queue(), timeout_s=5)
