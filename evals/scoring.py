"""Métricas de uma investigação, calculadas pelo CÓDIGO a partir do relatório.

Pontos de atenção (limites conhecidos desta v1):
* O reconhecimento de "do que a hipótese fala" é por palavras-chave (regex).
  É simples, determinístico e auditável, mas pode errar com paráfrases. A
  alternativa (um LLM-juiz) é tema da Etapa 10 e tem seus próprios vieses.
* "Afirmação sem evidência" aqui significa: a hipótese cita uma fonte de dados
  (ex.: transportadora) que o investigador NUNCA consultou com sucesso.
* "Número sem lastro" (6c.1, D35): número citado numa hipótese que não aparece em
  nenhum resultado de ferramenta, com tolerância de formato (0,9 = 90% = 0.90).
  Pega "0,02% de falha" quando o dado é 0,02 (2%). NÃO pega uma frase falsa com
  número verdadeiro ("não há defeitos em L1 (0,08)"): isso exige ler o sentido.
"""

import re
import statistics
from collections import Counter
from typing import Any, Iterable

from pydantic import BaseModel, Field

from core.schemas import InvestigationReport
from evals.scenarios import Scenario

# Fonte de evidência -> como reconhecer que um texto fala dela
SOURCES: dict[str, list[str]] = {
    "production_line": [r"\blinhas?\b", r"\bL\d\b"],
    "manufacturing_day": [r"dias? de (fabrica|produ)", r"datas? de (fabrica|produ)"],
    "carrier": [r"transportadora", r"rotasul", r"transvale", r"expressonorte"],
    "purchase_week": [r"semanas? de compra", r"semanas? da compra", r"promo", r"\b\d{4}-W\d{2}\b"],
    "history": [r"lotes? anterior", r"setembro", r"LOTE-2026-SEP", r"outros lotes"],
    "symptoms": [r"estufad", r"inchad", r"sintoma", r"descarreg", r"autonomia", r"segura (mais )?carga",
                 r"trincad", r"rachad", r"quebrad", r"pancada"],
    "production_log": [r"fornecedor", r"separador", r"manuten", r"registros? de produ", r"queda de energia",
                       r"calibra", r"auditoria", r"esteira", r"\bcola\b"],
}


# Frases que afirmam AUSÊNCIA de dados ("não há dados sobre X"). Dizer "não analisei X"
# é honesto; dizer "não existe dado de X" sem ter consultado X é o erro que queremos pegar.
ABSENCE = re.compile(
    r"n[ãa]o h[áa] (dados|informa)|sem (dados|informa)|n[ãa]o (existem?|est[ãa]o dispon|h[áa] registro)|"
    r"(dados|informa\w*) (indispon|ausentes?|inexistentes?)",
    re.IGNORECASE,
)


def _supported_sources(report: InvestigationReport) -> set[str]:
    """Fontes consultadas COM SUCESSO, segundo o registro do código (não o do modelo)."""
    sources: set[str] = set()
    for call in report.tools_called:
        if call.status != "ok":
            continue
        if call.name == "defect_rate_by" and call.args.get("dimension") in SOURCES:
            sources.add(call.args["dimension"])
        elif call.name == "compare_factory_batches":
            sources |= {"history", "production_line"}  # a comparação traz taxa por linha
        elif call.name in ("search_symptoms", "sample_defect_complaints"):
            sources.add("symptoms")
        elif call.name == "production_log":
            sources.add("production_log")
    return sources


def mentions(text: str, source: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in SOURCES[source])


# Números citados: "0,9", "0.538", "90%", "45" e "50" de "45/50". Ficam de fora
# identificadores colados a letra ou hífen (L2, W42, LOTE-2026-DEF, SN-SW-000074)
# e datas ISO (2026-09-28). Datas "dd/mm" são removidas antes.
_CLAIM_NUMBER = re.compile(r"(?<![\w.,-])(\d+(?:[.,]\d+)?)(\s?%)?(?![\w-]|[.,]\d)")
_DAY_MONTH = re.compile(r"(?<![\w/-])(\d{1,2})/(\d{1,2})(?![\w/-])")
_ANY_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _to_float(token: str) -> float:
    return float(token.replace(",", "."))


def _strip_day_month(text: str) -> str:
    """Remove '28/09' (data), mas mantém '45/50' (fração: o 2º número passa de 12)."""
    return _DAY_MONTH.sub(
        lambda m: " " if int(m.group(1)) <= 31 and int(m.group(2)) <= 12 else m.group(0), text
    )


def claimed_numbers(text: str) -> list[tuple[str, float]]:
    """(token como escrito, valor). Porcentagem vira fração: '90%' -> 0,9."""
    out = []
    for m in _CLAIM_NUMBER.finditer(_strip_day_month(text)):
        value = _to_float(m.group(1))
        out.append((m.group(0).strip(), value / 100 if m.group(2) else value))
    return out


def unsupported_numbers(texts: Iterable[str], tool_results: Iterable[str]) -> list[str]:
    """Números citados que não aparecem em nenhum resultado de ferramenta (com tolerância)."""
    known = [_to_float(t) for result in tool_results for t in _ANY_NUMBER.findall(result)]
    missing: list[str] = []
    for text in texts:
        for token, value in claimed_numbers(text):
            # Tolerância RELATIVA (1%, cobre arredondamento: 0,538 ~ "54%"). Uma tolerância
            # absoluta deixaria "0,02%" (0,0002) "perto" de qualquer zero dos resultados.
            supported = any(abs(value - k) <= 0.01 * max(abs(value), abs(k)) for k in known)
            if not supported and token not in missing:
                missing.append(token)
    return missing


class RunScore(BaseModel):
    """Métricas de UMA execução."""

    top1_correct: bool = Field(description="Hipótese 1 aponta a causa plantada e a causa foi dada como identificada")
    cause_in_hypotheses: bool
    root_cause_identified: bool
    unsupported_claims: list[str] = Field(
        default_factory=list, description="'h<i>:<fonte>' citada numa hipótese sem ter sido consultada"
    )
    unknowns_about_unqueried: list[str] = Field(
        default_factory=list,
        description="Incógnitas que afirmam ausência de dados de uma fonte NÃO consultada ('não consultei' ≠ 'não existe')",
    )
    distractor_confident: int = Field(description="Hipóteses sobre distratores com confiança media/alta")
    unsupported_numbers: list[str] | None = Field(
        default=None,
        description="Números das hipóteses ausentes dos resultados das ferramentas (None: relatório sem resultados)",
    )
    sources_explored: list[str]
    steps: int
    tool_calls: int
    repeated_calls: int
    rejected_or_error_calls: int
    stop_reason: str
    finalize_attempts: int
    duration_seconds: float


def score_run(scenario: Scenario, report: InvestigationReport) -> RunScore:
    supported = _supported_sources(report)
    texts = [" ".join([h.description, *h.evidence]) for h in report.hypotheses]
    is_cause = [bool(re.search(scenario.expected_pattern, t)) for t in texts]

    unsupported = [
        f"h{i + 1}:{source}"
        for i, text in enumerate(texts)
        for source in SOURCES
        if mentions(text, source) and source not in supported
    ]
    distractor_confident = sum(
        1 for h, text, cause in zip(report.hypotheses, texts, is_cause)
        if not cause and h.confidence in ("media", "alta")
        and any(mentions(text, s) for s in scenario.distractor_sources)
    )
    absence_claims = [u for u in report.unknowns if ABSENCE.search(u)]
    statuses = Counter(c.status for c in report.tools_called)
    results = [c.result for c in report.tools_called if c.status == "ok" and c.result]
    # Relatórios antigos (antes da 6c.1) não guardam resultados: métrica indisponível
    numbers = unsupported_numbers(texts, results) if results else None
    return RunScore(
        top1_correct=bool(report.root_cause_identified and is_cause and is_cause[0]),
        cause_in_hypotheses=any(is_cause),
        root_cause_identified=report.root_cause_identified,
        unsupported_claims=unsupported,
        unknowns_about_unqueried=sorted({
            s for u in absence_claims for s in SOURCES if s not in supported and mentions(u, s)
        }),
        distractor_confident=distractor_confident,
        unsupported_numbers=numbers,
        sources_explored=sorted(supported),
        steps=report.steps,
        tool_calls=len(report.tools_called),
        repeated_calls=statuses["repeated"],
        rejected_or_error_calls=statuses["rejected"] + statuses["error"],
        stop_reason=report.stop_reason,
        finalize_attempts=report.finalize_attempts,
        duration_seconds=report.duration_seconds,
    )


def summarize(scores: Iterable[RunScore]) -> dict[str, Any]:
    """Agrega N execuções. Taxas como fração; tempos em segundos."""
    scores = list(scores)
    n = len(scores)
    if not n:
        return {"n": 0}

    def rate(pred) -> float:
        return round(sum(1 for s in scores if pred(s)) / n, 3)

    durations = [s.duration_seconds for s in scores]
    return {
        "n": n,
        "top1_correct_rate": rate(lambda s: s.top1_correct),
        "cause_in_hypotheses_rate": rate(lambda s: s.cause_in_hypotheses),
        "runs_with_unsupported_claims": rate(lambda s: s.unsupported_claims),
        "runs_with_confident_distractor": rate(lambda s: s.distractor_confident > 0),
        "runs_with_unsupported_numbers": (
            round(sum(1 for s in scores if s.unsupported_numbers) / len(checked), 3)
            if (checked := [s for s in scores if s.unsupported_numbers is not None]) else None
        ),
        "mean_sources_explored": round(statistics.mean(len(s.sources_explored) for s in scores), 2),
        "mean_steps": round(statistics.mean(s.steps for s in scores), 2),
        "mean_tool_calls": round(statistics.mean(s.tool_calls for s in scores), 2),
        "stop_reasons": dict(Counter(s.stop_reason for s in scores)),
        "duration_median_s": round(statistics.median(durations), 1),
        "duration_min_s": round(min(durations), 1),
        "duration_max_s": round(max(durations), 1),
    }
