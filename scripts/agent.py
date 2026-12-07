"""Ask the day 13 agent one question and read the whole trace.

    make agent Q="Rodri ne tür bir orta saha?"
    make agent Q="..." TRACE=--show-results

Prints the tool calls before the answer, on purpose: the project rule is that
every number comes from a tool, and the only way to check that by eye is to
see what the tools returned first.

Two connections, two privilege levels - the same split the API makes. The
generated SQL runs as `football_ro`; the owner connection is used only to
describe the schema for the prompt.
"""

from __future__ import annotations

import argparse
import sys

from football_ai.agents.config import load as load_agent_config
from football_ai.agents.graph import run_agent, trace_lines
from football_ai.agents.llm import LiteLLMToolClient, ToolCallingUnsupported
from football_ai.agents.tools import ToolContext
from football_ai.console import force_utf8
from football_ai.data.db import connect, etl_dsn, readonly_dsn
from football_ai.naming import normalize_season
from football_ai.rag.config import load as load_rag_config
from football_ai.sql_agent.generate import QuotaExhausted


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="+", help="the question, quoted")
    parser.add_argument("--season", default="2025/26")
    parser.add_argument("--model", default=None, help="overrides AGENT_MODEL / LLM_MODEL")
    parser.add_argument(
        "--show-results",
        action="store_true",
        help="print each tool's full result, not just the call",
    )
    return parser.parse_args()


class _LazyModels:
    """Builds bge-m3 and the reranker on first use, not on startup.

    A question answered by `sql_query` alone must not pay for ~600 MB of
    retrieval models, which is the difference between a 3-second CLI call and
    a 40-second one.
    """

    def __init__(self) -> None:
        self.rag_config = load_rag_config()
        self._embedder = None
        self._reranker = None

    def embed(self, texts: list[str]):
        if self._embedder is None:
            from football_ai.rag.embeddings import Embedder

            self._embedder = Embedder()
        return self._embedder.embed(texts)

    def rerank(self, query: str, passages: list[str]):
        if self._reranker is None:
            from football_ai.rag.rerank import Reranker

            self._reranker = Reranker(model_name=self.rag_config.rerank_model)
        return self._reranker.score(query, passages)


def main() -> int:
    force_utf8()
    args = _parse_args()
    question = " ".join(args.question)
    season = normalize_season(args.season)

    models = _LazyModels()
    config = load_agent_config()
    read_conn = connect(readonly_dsn(), autocommit=True)
    catalog_conn = connect(etl_dsn(), autocommit=True)
    try:
        ctx = ToolContext(
            read_conn=read_conn,
            catalog_conn=catalog_conn,
            season=season,
            config=config,
            embed_fn=models.embed,
            rerank_fn=models.rerank,
            rag_config=models.rag_config,
        )
        client = LiteLLMToolClient(model=args.model)
        print(f"question: {question}")
        print(f"model:    {client.model}  (budget: {config.max_steps} tool rounds)\n")
        try:
            run = run_agent(question, ctx=ctx, client=client, config=config)
        except QuotaExhausted as exc:
            print(f"daily quota exhausted: {exc}")
            return 2
        except ToolCallingUnsupported as exc:
            print(f"{exc}\nPick a model that supports function calling (`make llm-models`).")
            return 2
    finally:
        read_conn.close()
        catalog_conn.close()

    for line in trace_lines(run):
        print(line)
    if args.show_results:
        for record in run.tool_calls:
            print(f"\n--- {record.name} (step {record.step}) ---")
            print(record.result if record.ok else f"ERROR: {record.error}")

    print(
        f"\nstatus: {run.status}  steps: {run.steps_used}/{run.max_steps}  "
        f"tools: {len(run.tool_calls)}  {run.elapsed_s:.1f}s  "
        f"tokens: {run.prompt_tokens}+{run.completion_tokens}"
    )
    if run.dropped_parameters:
        print(f"dropped parameters: {', '.join(run.dropped_parameters)}")

    if run.answer:
        print(f"\n{run.answer}")
        return 0
    # A step limit or a provider failure is not an answer, and exiting 0 would
    # let a script treat the empty output as one.
    print(f"\nno answer: {run.error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
