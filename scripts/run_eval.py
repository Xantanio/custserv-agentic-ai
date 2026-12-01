"""Avalia o investigador (agente) e a linha de base estatística (D31) nos cenários conhecidos.

Raiz de composição da avaliação: monta os sistemas reais (Ollama + MCP) e roda
cada um N vezes por cenário. Grava em evals/results/<data>_<rótulo>/:
  config.json   modelo, num_ctx, N, commit do git, hardware (rastreabilidade)
  results.jsonl uma linha por execução (métricas + relatório completo)
  summary.md    tabela por cenário × sistema

Pré-requisitos: Postgres + seed + MCP no ar e o Ollama com o modelo do .env.

Uso:
    python scripts/run_eval.py --n 5 --hardware "RTX 3050 4GB (modo B)"
    python scripts/run_eval.py --systems baseline --n 1
"""

import argparse
import asyncio
import json
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from agents.investigator import PROMPT_VERSION, Investigator
from core.config import Settings
from evals.environment import keep_awake
from evals.runner import EvalResult, run_eval, summary_markdown
from evals.scenarios import ALL_SCENARIOS, SCENARIOS
from integrations.mcp_tools import open_mcp_tools
from llm.factory import build_chat_model, resolve_llm_spec
from mcp_server.investigation_tools import INVESTIGATOR_TOOLS, TOOLSET_VERSION
from workflows.statistical_baseline import BASELINE_VERSION, StatisticalBaseline

RESULTS_DIR = Path(__file__).resolve().parent.parent / "evals" / "results"


def _git_commit(cwd: Path | None = None) -> str:
    """Commit do código que produziu a rodada; sufixo `-dirty` se havia mudanças não commitadas.

    Sem o sufixo, uma rodada feita com código não commitado ficaria registrada com o hash do
    commit anterior e pareceria irreprodutível (D33: cada resultado aponta para o que o produziu).
    """
    try:
        return subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=7"], capture_output=True,
                              text=True, check=True, cwd=cwd).stdout.strip()
    except Exception:
        return "desconhecido"


def _progress(result: EvalResult) -> None:
    s = result.score
    print(f"[{result.scenario}] {result.system} #{result.run}: top1={'✔' if s.top1_correct else '✘'} "
          f"parada={s.stop_reason} passos={s.steps} chamadas={s.tool_calls} "
          f"sem_evidência={s.unsupported_claims or '-'} {s.duration_seconds:.0f}s", flush=True)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Avaliação do investigador contra a linha de base.")
    parser.add_argument("--systems", default="baseline,agent", help="lista: baseline,agent")
    parser.add_argument("--scenarios", default=",".join(SCENARIOS), help=f"lista: {','.join(SCENARIOS)}")
    parser.add_argument("--n", type=int, default=5, help="execuções por sistema e cenário")
    parser.add_argument("--timeout", type=float, default=300.0, help="segundos por investigação do agente")
    parser.add_argument("--hardware", default="não informado", help="onde roda o modelo (vai para config.json)")
    parser.add_argument("--label", default="", help="sufixo do diretório de resultados")
    parser.add_argument("--include-holdout", action="store_true",
                        help="permite rodar cenários reservados (só no fim da fatia; ver evals/scenarios.py)")
    args = parser.parse_args()

    settings = Settings()
    spec = resolve_llm_spec(settings, "investigator")
    mcp_url = settings.MCP_SERVER_URL

    @asynccontextmanager
    async def agent_factory():
        async with open_mcp_tools(mcp_url, INVESTIGATOR_TOOLS) as tools:
            yield Investigator(build_chat_model(spec), tools, model_version=spec.model_version,
                               timeout_seconds=args.timeout, context_tokens=spec.num_ctx)

    @asynccontextmanager
    async def baseline_factory():
        async with open_mcp_tools(mcp_url, INVESTIGATOR_TOOLS) as tools:
            yield StatisticalBaseline(tools)

    factories = {"baseline": baseline_factory, "agent": agent_factory}
    systems = {name: factories[name] for name in args.systems.split(",")}
    scenarios = [ALL_SCENARIOS[s] for s in args.scenarios.split(",")]
    reserved = [s.id for s in scenarios if s.holdout]
    if reserved and not args.include_holdout:
        parser.error(f"cenário reservado {reserved}: só roda uma vez, no fim da fatia, com --include-holdout")

    with keep_awake() as sleep_prevention:  # sem suspensão por inatividade durante a rodada (D35)
        await _run(args, spec, systems, scenarios, sleep_prevention)


async def _run(args, spec, systems, scenarios, sleep_prevention: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    out_dir = RESULTS_DIR / (f"{stamp}_{args.label}" if args.label else stamp)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.json").write_text(json.dumps({
        "started_at_utc": stamp,
        "git_commit": _git_commit(),
        "systems": list(systems), "scenarios": [s.id for s in scenarios], "n": args.n,
        "agent": {"model_version": spec.model_version, "num_ctx": spec.num_ctx,
                  "temperature": spec.temperature, "reasoning": spec.reasoning,
                  "prompt_version": PROMPT_VERSION, "toolset_version": TOOLSET_VERSION,
                  "tools": list(INVESTIGATOR_TOOLS), "timeout_seconds": args.timeout},
        "baseline": BASELINE_VERSION,
        "hardware": args.hardware,
        "sleep_prevention": sleep_prevention,
    }, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(f"Resultados em {out_dir}", flush=True)

    results = await run_eval(systems, scenarios, args.n, out_file=out_dir / "results.jsonl", on_result=_progress)
    summary = summary_markdown(results)
    (out_dir / "summary.md").write_text(summary, encoding="utf-8", newline="\n")
    print("\n" + summary)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
