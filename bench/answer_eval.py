"""Answer-quality harness: retrieve, generate with citations, record, summarise.

Measures what needs no judge: abstention rate per category (an out-of-scope question
should abstain, an in-scope one should not), citation validity of the answers that were
given, and latency. Correctness itself still needs a judge: ``--out`` gets one JSONL
row per question (question, reference answer, model answer) to hand to a human or to
an approved judge model (see docs/benchmarks/2026-12-21-generation-ttft.md, rounds 25).

Generation goes only through the configured internal gateway (``PRIVACY_MODE=gateway``,
``LLM_GATEWAY_URL``, ``LLM_GATEWAY_KEY``, ``LLM_MODEL``; ADR-004) or a local Ollama
(``--ollama-host``). Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from bench.heldout_guard import HeldOutError, guard_for_cli
from docu.chunking import Chunk
from docu.generation import (
    GeneratorError,
    build_messages,
    parse_answer,
    strip_citation_markers,
)
from docu.pipeline import Reranker
from docu.types import Hit


@dataclass
class AnswerRow:
    question_id: str
    category: str
    abstained: bool
    cited: int  # distinct valid [N] markers
    invalid_cited: int  # markers outside 1..n_contexts
    seconds: float
    question: str
    reference: str
    answer: str
    contexts: list[
        str
    ]  # the passages given to the model (faithfulness is judged against them)


def answer_questions(
    questions: Sequence[Any],
    retrieve: Callable[[str], list[Hit]],
    generate: Callable[[list[dict[str, str]]], str],
    n_contexts: int = 5,
    clock: Callable[[], float] = time.perf_counter,
    on_row: Callable[[AnswerRow], None] | None = None,
    retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
    prompt_version: str = "v1",
) -> list[AnswerRow]:
    """Answer every question; ``on_row`` sees each row as soon as it exists, so a long
    run (a slow local model takes minutes per answer) can persist progress and a crash
    or out-of-memory kill keeps what was done. A transient provider failure is retried
    ``retries`` times with a growing pause before it is allowed to stop the run."""
    rows = []
    for question in questions:
        hits = retrieve(question.text)[:n_contexts]
        messages = build_messages(question.text, hits, prompt_version)
        for attempt in range(retries + 1):
            started = clock()  # only the successful attempt counts, not the pauses
            try:
                raw = generate(messages)
                elapsed = clock() - started
                break
            except GeneratorError:
                if attempt == retries:
                    raise
                sleep(5.0 * (attempt + 1))
        parsed = parse_answer(raw, len(hits))
        row = AnswerRow(
            question.id,
            question.category,
            parsed.abstained,
            len(parsed.cited),
            len(parsed.invalid_cited),
            elapsed,
            question.text,
            question.ground_truth,
            strip_citation_markers(parsed.text),
            [hit.chunk.text for hit in hits],
        )
        rows.append(row)
        if on_row is not None:
            on_row(row)
    return rows


def summarize_answers(rows: Sequence[AnswerRow]) -> dict[str, Any]:
    by_category: dict[str, list[AnswerRow]] = defaultdict(list)
    for row in rows:
        by_category[row.category].append(row)
    categories = {
        name: {
            "n": len(group),
            "abstain_rate": sum(r.abstained for r in group) / len(group),
            "mean_seconds": statistics.mean(r.seconds for r in group),
        }
        for name, group in sorted(by_category.items())
    }
    in_scope = [r for r in rows if r.category != "out_of_scope"]
    out_of_scope = by_category.get("out_of_scope", [])
    answered = [r for r in in_scope if not r.abstained]
    return {
        "n": len(rows),
        "categories": categories,
        # the two abstention errors the product cares about
        "false_abstain_rate": (
            sum(r.abstained for r in in_scope) / len(in_scope) if in_scope else None
        ),
        "correct_abstain_rate": (
            sum(r.abstained for r in out_of_scope) / len(out_of_scope)
            if out_of_scope
            else None
        ),
        "answers_with_citation": (
            sum(r.cited > 0 for r in answered) / len(answered) if answered else None
        ),
        "answers_with_invalid_citation": sum(r.invalid_cited > 0 for r in answered),
    }


def load_rows(path: Path) -> list[AnswerRow]:
    """Read back an ``answers.jsonl`` written by ``--out``/``write_rows``."""
    if not path.exists():
        return []
    return [
        AnswerRow(**json.loads(line))
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def write_rows(rows: Sequence[AnswerRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    import os

    from bench.pipeline_eval import PRINCIPAL, build_index
    from docu.eval.dataset import load_questions
    from docu.generation import OllamaGenerator, OpenAICompatibleGenerator
    from docu.models import SentenceEmbedder
    from docu.pipeline import RetrievalConfig, Retriever

    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path, default=None)
    parser.add_argument(
        "--ollama-host", default=None, help="e.g. http://127.0.0.1:11434"
    )
    parser.add_argument("--ollama-model", default="qwen3:4b-instruct")
    parser.add_argument("--contexts", type=int, default=5)
    parser.add_argument("--prompt-version", choices=["v1", "v2"], default="v1")
    parser.add_argument(
        "--contexts-from",
        type=Path,
        help="answers.jsonl of an earlier run: reuse its stored contexts (no retrieval), "
        "so generators are compared on identical evidence",
    )
    parser.add_argument("--adapter", type=Path, help="query adapter matrix (.npy)")
    parser.add_argument("--rerank-model", default=None)
    parser.add_argument("--rerank-window", type=int, default=0)
    parser.add_argument("--rerank-n", type=int, default=6)
    parser.add_argument("--split", choices=["dev", "held_out"], default="dev")
    parser.add_argument("--confirm-held-out-once", action="store_true")
    parser.add_argument(
        "--skip-done",
        type=Path,
        action="append",
        default=[],
        help="answers.jsonl of an earlier (interrupted) run: its questions are not asked again",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=256,
        help="completion budget of the gateway model (a reasoning model needs far more)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="retries per question on a provider error (pauses of 5 s, 10 s, ... between them)",
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="first N questions per category"
    )
    args = parser.parse_args(argv)
    try:
        guard_for_cli(args.split, args.confirm_held_out_once, "answer_eval")
    except HeldOutError as error:
        parser.error(str(error))
    if args.out.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("--out must be outside the repository")

    if args.ollama_host and args.max_tokens != parser.get_default("max_tokens"):
        parser.error(
            "--max-tokens only applies to the gateway; it is ignored by --ollama-host"
        )
    if args.ollama_host:
        generator: Any = OllamaGenerator(
            args.ollama_host, args.ollama_model, num_ctx=4096, timeout=900
        )
    elif os.environ.get("PRIVACY_MODE") == "gateway":
        generator = OpenAICompatibleGenerator(
            os.environ["LLM_GATEWAY_URL"],
            os.environ["LLM_MODEL"],
            os.environ["LLM_GATEWAY_KEY"],
            max_tokens=args.max_tokens,
        )
    else:
        parser.error(
            "set PRIVACY_MODE=gateway (internal gateway) or pass --ollama-host"
        )

    stored: dict[str, list[str]] | None = None
    if args.contexts_from:
        stored = {
            row["question_id"]: row["contexts"]
            for row in (
                json.loads(line)
                for line in args.contexts_from.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        }
    embedder = SentenceEmbedder() if stored is None else None
    index, _ = (
        build_index(args.pdf_dir, embedder, args.blocks_cache)
        if embedder is not None
        else (None, None)
    )
    retrieve: Callable[[str], list[Hit]]
    if stored is not None:
        by_text = {q.text: q.id for q in load_questions(args.questions)}

        def retrieve(text: str) -> list[Hit]:
            contexts = stored[by_text[text]]
            return [
                Hit(Chunk(f"stored:{i}", "stored", ctx, 0, 0, None, i), 1.0)
                for i, ctx in enumerate(contexts)
            ]

    else:
        reranker: Reranker | None = None
        if args.rerank_model:
            from docu.models import CrossEncoderReranker, WindowedReranker

            reranker = CrossEncoderReranker(args.rerank_model)
            if args.rerank_window > 0:
                reranker = WindowedReranker(reranker, args.rerank_window)
        from docu.adapter import QueryAdapter

        assert index is not None and embedder is not None
        retriever = Retriever(
            index,
            embedder,
            reranker,
            # top_k must reach --contexts: the retriever returns at most top_k hits
            RetrievalConfig(
                cache_size=0, top_k=max(args.contexts, 5), rerank_n=args.rerank_n
            ),
            query_transform=QueryAdapter.load(args.adapter) if args.adapter else None,
        )

        def retrieve(text: str) -> list[Hit]:
            return retriever.retrieve(text, PRINCIPAL).hits

    questions = [q for q in load_questions(args.questions) if q.split == args.split]
    if args.limit:
        seen: dict[str, int] = defaultdict(int)
        kept = []
        for q in questions:
            seen[q.category] += 1
            if seen[q.category] <= args.limit:
                kept.append(q)
        questions = kept
    done = {
        json.loads(line)["question_id"]
        for path in args.skip_done
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    questions = [q for q in questions if q.id not in done]
    args.out.mkdir(parents=True, exist_ok=True)
    answers_path = args.out / "answers.jsonl"
    # --skip-done resumes: never truncate rows from an earlier run in the same --out
    progress = answers_path.open("a" if args.skip_done else "w", encoding="utf-8")

    def keep(row: AnswerRow) -> None:
        progress.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")
        progress.flush()
        print(
            f"{row.question_id} {row.category} abstained={row.abstained} {row.seconds:.0f}s",
            flush=True,
        )

    rows = answer_questions(
        questions,
        retrieve,
        generator.generate,
        args.contexts,
        on_row=keep,
        retries=args.retries,
        prompt_version=args.prompt_version,
    )
    progress.close()
    # the summary covers every row in answers.jsonl (earlier + new), not just this run
    all_rows = load_rows(answers_path) if args.skip_done else rows
    summary = summarize_answers(all_rows)
    summary["rows_this_run"] = len(rows)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
