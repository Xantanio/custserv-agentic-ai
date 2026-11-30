"""Executa sistemas de investigação N vezes por cenário e grava os resultados.

Qualquer sistema com `investigate(batch_id) -> InvestigationReport` serve:
o agente e a linha de base são intercambiáveis aqui (mesma interface, D31).
Cada execução é gravada assim que termina (JSONL), para uma rodada longa não
se perder se algo cair no meio.
"""

import json
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Protocol, Sequence

from pydantic import BaseModel

from core.schemas import InvestigationReport
from evals.scenarios import Scenario
from evals.scoring import RunScore, score_run, summarize


class InvestigationSystem(Protocol):
    model_version: str

    async def investigate(self, batch_id: str, thread_id: Optional[str] = None) -> InvestigationReport: ...


# Cria um sistema pronto para uma execução (ex.: abre a sessão MCP) e o fecha depois.
SystemFactory = Callable[[], AbstractAsyncContextManager[InvestigationSystem]]


class EvalResult(BaseModel):
    system: str
    scenario: str
    run: int
    score: RunScore
    report: dict[str, Any]
    # Horário de parede (UTC) para cruzar com logs do sistema e do Ollama: a duração
    # medida inclui suspensão do sistema, se houver (achado da 6b, D35).
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def run_eval(
    systems: dict[str, SystemFactory],
    scenarios: Sequence[Scenario],
    n: int,
    *,
    out_file: Optional[Path] = None,
    on_result: Optional[Callable[[EvalResult], None]] = None,
) -> list[EvalResult]:
    results: list[EvalResult] = []
    for scenario in scenarios:
        for name, factory in systems.items():
            for run in range(1, n + 1):
                started_at = _now()
                async with factory() as system:
                    report = await system.investigate(
                        scenario.batch_id, thread_id=f"eval-{scenario.id}-{name}-{run}"
                    )
                result = EvalResult(
                    system=name, scenario=scenario.id, run=run,
                    score=score_run(scenario, report), report=report.model_dump(mode="json"),
                    started_at=started_at, finished_at=_now(),
                )
                results.append(result)
                if out_file:
                    with open(out_file, "a", encoding="utf-8", newline="\n") as f:  # LF nas duas máquinas
                        f.write(result.model_dump_json() + "\n")
                if on_result:
                    on_result(result)
    return results


def load_results(path: Path) -> list[EvalResult]:
    with open(path, encoding="utf-8") as f:
        return [EvalResult.model_validate_json(line) for line in f if line.strip()]


SUMMARY_COLUMNS = [
    ("top1_correct_rate", "acerto top-1"),
    ("runs_with_unsupported_claims", "c/ afirmação sem evidência"),
    ("runs_with_confident_distractor", "c/ distrator confiante"),
    ("runs_with_unsupported_numbers", "c/ número sem lastro"),
    ("mean_sources_explored", "fontes exploradas (média)"),
    ("mean_steps", "passos (média)"),
    ("mean_tool_calls", "chamadas (média)"),
    ("duration_median_s", "tempo mediano (s)"),
    ("stop_reasons", "motivos de parada"),
]


def summary_markdown(results: Sequence[EvalResult]) -> str:
    """Tabela por cenário × sistema, pronta para o README ou o CLAUDE.md."""
    lines = []
    for scenario in sorted({r.scenario for r in results}):
        lines += [f"### {scenario}", "",
                  "| sistema | n | " + " | ".join(label for _, label in SUMMARY_COLUMNS) + " |",
                  "|---|---|" + "---|" * len(SUMMARY_COLUMNS)]
        for system in sorted({r.system for r in results if r.scenario == scenario}):
            agg = summarize(r.score for r in results if r.scenario == scenario and r.system == system)
            cells = [json.dumps(agg[key], ensure_ascii=False) if isinstance(agg[key], dict) else str(agg[key])
                     for key, _ in SUMMARY_COLUMNS]
            lines.append(f"| {system} | {agg['n']} | " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)
