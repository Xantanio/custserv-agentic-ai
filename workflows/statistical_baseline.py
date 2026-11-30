"""Linha de base determinística para a investigação de causa raiz (D31).

É um WORKFLOW, não um agente: o caminho é fixo no código. Roda TODAS as
dimensões de `defect_rate_by`, compara cada grupo com o resto do lote por teste
exato de Fisher (unilateral: "o grupo é pior que o resto?"), corrige para
comparações múltiplas (Holm) e ordena as hipóteses pelo p-valor ajustado.

Usa as MESMAS ferramentas MCP do agente e devolve o MESMO `InvestigationReport`,
para que a avaliação compare os dois em condições iguais. Se o agente não
superar isto, a autonomia dele não se paga (D31).

Por que corrigir: com ~14 grupos testados, a chance de algum ruído passar de
p < 0,05 por acaso é alta. Nos dados do cenário 1, a semana de compra W42 tem
p = 0,008 sem correção; com Holm, deixa de ser significativa.
"""

import json
import time
import uuid
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from langchain_core.tools import BaseTool
from scipy.stats import fisher_exact

from core.audit import AuditSink, InMemoryAuditSink
from core.database import AuditKind
from core.schemas import AuditEventCreate, Hypothesis, InvestigationReport, ToolCallRecord
from mcp_server.investigation_tools import DIMENSIONS

BASELINE_VERSION = "baseline:fisher-holm-v1"
ALPHA = 0.05

DIMENSION_LABELS = {
    "production_line": "linha de produção",
    "manufacturing_day": "dia de fabricação",
    "carrier": "transportadora",
    "purchase_week": "semana de compra",
}


@dataclass(frozen=True)
class GroupTest:
    """Um grupo de uma dimensão comparado com o resto do lote."""

    dimension: str
    group: str
    units: int
    defective: int
    rest_units: int
    rest_defective: int
    p_value: float
    p_adjusted: float = 1.0

    @property
    def rate(self) -> float:
        return self.defective / self.units if self.units else 0.0

    @property
    def rest_rate(self) -> float:
        return self.rest_defective / self.rest_units if self.rest_units else 0.0


def holm_adjust(p_values: Sequence[float]) -> list[float]:
    """Correção de Holm-Bonferroni: p-valores ajustados, na ordem de entrada.

    Ordena do menor para o maior, multiplica o k-ésimo por (m - k), impõe
    monotonicidade (um ajustado nunca é menor que o anterior) e limita a 1.
    Controla a taxa de erro do tipo I da família inteira de testes.
    """
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def compare_groups(dimension: str, groups: list[dict[str, Any]]) -> list[GroupTest]:
    """Fisher unilateral de cada grupo contra a soma dos demais grupos da mesma dimensão."""
    total_units = sum(g["units"] for g in groups)
    total_def = sum(g["defective_units"] for g in groups)
    tests = []
    for g in groups:
        rest_units, rest_def = total_units - g["units"], total_def - g["defective_units"]
        if g["units"] == 0 or rest_units == 0:
            continue  # grupo único na dimensão: não há "resto" para comparar
        table = [[g["defective_units"], g["units"] - g["defective_units"]],
                 [rest_def, rest_units - rest_def]]
        p = float(fisher_exact(table, alternative="greater").pvalue)
        tests.append(GroupTest(dimension, str(g["group"]), g["units"], g["defective_units"],
                               rest_units, rest_def, p))
    return tests


def _confidence(p_adjusted: float) -> str:
    if p_adjusted < 0.001:
        return "alta"
    return "media" if p_adjusted < 0.01 else "baixa"


class StatisticalBaseline:
    """Mesma interface do agente: `await investigate(batch_id) -> InvestigationReport`."""

    def __init__(self, tools: Sequence[BaseTool], *, audit: Optional[AuditSink] = None, alpha: float = ALPHA):
        self._tools = {t.name: t for t in tools}
        needed = {"check_batch_failure_rate", "defect_rate_by", "compare_factory_batches"}
        missing = needed - set(self._tools)
        if missing:
            raise ValueError(f"A linha de base precisa das ferramentas: {', '.join(sorted(missing))}")
        self._audit = audit or InMemoryAuditSink()
        self.alpha = alpha
        self.model_version = BASELINE_VERSION

    async def _call(self, thread_id: str, records: list[ToolCallRecord], name: str, args: dict) -> dict:
        try:
            raw = await self._tools[name].ainvoke(args)
            data, status = (json.loads(raw) if isinstance(raw, str) else raw), "ok"
        except Exception as exc:
            data, status = {"found": False, "error": str(exc)}, "error"
        text = json.dumps(data, ensure_ascii=False, default=str)
        records.append(ToolCallRecord(name=name, args=args, status=status, result=text[:2000]))
        await self._audit.record(AuditEventCreate(
            thread_id=thread_id, kind=AuditKind.TOOL_RESULT, model_version=self.model_version,
            payload={"tool": name, "args": args, "status": status},
        ))
        return data

    async def investigate(self, batch_id: str, thread_id: Optional[str] = None) -> InvestigationReport:
        thread_id = thread_id or f"baseline-{batch_id}-{uuid.uuid4().hex[:8]}"
        started = time.perf_counter()
        records: list[ToolCallRecord] = []

        rate = await self._call(thread_id, records, "check_batch_failure_rate", {"batch_id": batch_id})
        tests: list[GroupTest] = []
        unattributed = 0
        for dimension in DIMENSIONS:
            out = await self._call(thread_id, records, "defect_rate_by", {"batch_id": batch_id, "dimension": dimension})
            if out.get("found"):
                tests.extend(compare_groups(dimension, out["groups"]))
                unattributed = out.get("unattributed_complaints", unattributed)
        history = await self._call(thread_id, records, "compare_factory_batches", {"batch_id": batch_id})

        adjusted = holm_adjust([t.p_value for t in tests])
        tests = [GroupTest(**{**t.__dict__, "p_adjusted": p}) for t, p in zip(tests, adjusted)]
        significant = sorted((t for t in tests if t.p_adjusted < self.alpha),
                             key=lambda t: (t.p_adjusted, -(t.rate - t.rest_rate)))
        quiet = sorted({DIMENSION_LABELS[t.dimension] for t in tests}
                       - {DIMENSION_LABELS[t.dimension] for t in significant})

        hypotheses = [self._hypothesis(t, history) for t in significant[:3]]
        unknowns = []
        if quiet:
            unknowns.append(f"Sem diferença significativa (Holm, α={self.alpha}) em: {', '.join(quiet)}.")
        if unattributed:
            unknowns.append(f"{unattributed} reclamação(ões) sem serial válido ficaram fora das quebras.")
        unknowns.append("Sintomas em texto livre não foram analisados (fora do escopo desta linha de base).")
        if not rate.get("found", True):
            unknowns.append(f"Lote não encontrado: {rate.get('error', '')}")

        report = InvestigationReport(
            root_cause_identified=bool(hypotheses),
            hypotheses=hypotheses,
            unknowns=unknowns[:5],
            recommended_checks=[
                f"Inspecionar {DIMENSION_LABELS[t.dimension]} {t.group} no período de fabricação do lote."
                for t in significant[:3]
            ] or ["Ampliar a coleta: nenhuma dimensão estruturada explica os defeitos."],
            batch_id=batch_id,
            thread_id=thread_id,
            stop_reason="final_answer",
            steps=0,  # nenhuma chamada a modelo
            tools_called=records,
            finalize_attempts=0,
            model_version=self.model_version,
            duration_seconds=round(time.perf_counter() - started, 2),
        )
        await self._audit.record(AuditEventCreate(
            thread_id=thread_id, kind=AuditKind.DECISION, model_version=self.model_version,
            rule_id=BASELINE_VERSION,
            payload=report.model_dump(mode="json", exclude={"thread_id": True, "tools_called": {"__all__": {"result"}}}),
        ))
        return report

    def _hypothesis(self, t: GroupTest, history: dict) -> Hypothesis:
        label = DIMENSION_LABELS[t.dimension]
        evidence = [
            f"{label} {t.group}: {t.defective}/{t.units} unidades com defeito ({t.rate:.2f}) "
            f"contra {t.rest_defective}/{t.rest_units} ({t.rest_rate:.2f}) no restante do lote",
            f"Fisher unilateral p={t.p_value:.1e}; ajustado por Holm p={t.p_adjusted:.1e}",
        ]
        if t.dimension == "production_line":
            past = [b for b in history.get("batches", []) if not b.get("is_target")]
            rates = [f"{b['batch_id']}: {b['defect_rate_by_line'].get(t.group, 0):.2f}"
                     for b in past if t.group in b.get("defect_rate_by_line", {})]
            if rates:
                evidence.append(f"Mesma linha em lotes anteriores da fábrica: {'; '.join(rates)}")
        return Hypothesis(
            description=f"Taxa de defeito elevada em {label} {t.group} ({t.rate:.2f} contra {t.rest_rate:.2f} no restante)",
            evidence=evidence,
            confidence=_confidence(t.p_adjusted),
        )
