# AGENTS.md — doc-understanding

## Local Verification
Run `./ops/verify.sh` before every commit/PR. At `M0` it runs the docs gate (`python3 ops/check_docs.py --self-test` then `python3 ops/check_docs.py`: relative links/anchors, secret patterns, merge-conflict markers). From `M1` it also runs `ruff format --check .`, `ruff check .`, `mypy --strict`, `pytest tests/unit -q`. CI runs exactly this script.

## Repository Layout
- `docs/01..03`: PRD & scope, architecture, evaluation protocol. `docs/adr/`: decision records (`Proposed` until the owner accepts or delegates the decision (`Accepted`/`Rejected`/`Deferred` with the reason and reopening condition)). `docs/research/`: pre-code research (R01–R03), never a source for `STATUS.md` numbers.
- `ops/`: `verify.sh` and the stdlib docs checker.
- Planned from `M1` (not created yet): `src/doc_understanding/`, `tests/unit/`, `eval/` (question sets, split file, benchmark scripts).

## Non-Mechanizable Rules
- `STATUS.md` is a real-only ledger: never enter estimated metrics; update only from verified script outputs with Git SHA, Hardware Profile and artifact path.
- Record execution incidents in `LESSONS.md` §2 (`YYYY-MM-DD [SUCCESS|WARNING|FAILURE]`: What happened / Why / Next time).
- Tune on `dev` only (at most three rounds per protocol version); run `held-out` exactly once per protocol version (v1 was run on 2026-12-23, see `docs/benchmarks/2026-12-23-held-out.md`; a new run needs a new protocol version and a fresh question set), at the end of M5, with configurations registered beforehand (see `docs/03-EVALUATION-AND-BENCHMARKS.md`). Synthetic questions never enter `dev` or `held-out`.
- Never commit corpus documents, question/answer text derived from private documents, model weights, indexes, `.env` files or secrets. Never send corpus excerpts outside the machine except permission-filtered excerpts to the configured internal LLM gateway when `PRIVACY_MODE=gateway` (ADR-004); never call a provider API directly, and always send `Cache-Control: no-store` to the gateway.
- Branch from `origin/main` (`feat/`, `fix/`, `docs/`, `refactor/`, `chore/`, `eval/`); do not push to `main` directly; stop for the owner's approval before merging.
- Docs are written in Vietnamese with technical terms in backticks, matching the sibling repos.
