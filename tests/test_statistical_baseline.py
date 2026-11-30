"""Etapa 6a: linha de base estatística determinística (D31), sem banco nem MCP.

As ferramentas falsas devolvem os mesmos números das ferramentas reais sobre o
seed (cenário 1), para testar a estatística isoladamente.
"""

import json

import pytest
from langchain_core.tools import StructuredTool

from evals.scenarios import SCENARIO_L2
from evals.scoring import score_run
from workflows.statistical_baseline import BASELINE_VERSION, StatisticalBaseline, compare_groups, holm_adjust


def _groups(pairs):
    return [{"group": g, "units": u, "defective_units": d, "defect_rate": round(d / u, 3)} for g, u, d in pairs]


SEED_GROUPS = {
    "production_line": _groups([("L2", 50, 45), ("L1", 50, 4)]),
    "manufacturing_day": _groups([("2026-10-01", 26, 14), ("2026-09-28", 12, 6), ("2026-09-29", 30, 15), ("2026-09-30", 32, 14)]),
    "carrier": _groups([("ExpressoNorte", 20, 14), ("TransVale", 23, 13), ("RotaSul", 42, 22)]),
    "purchase_week": _groups([("2026-W42", 30, 23), ("2026-W44", 14, 8), ("2026-W41", 16, 8), ("2026-W43", 18, 9), ("2026-W45", 7, 1)]),
}
HISTORY = {"batches": [
    {"batch_id": "LOTE-2026-SEP", "is_target": False, "defect_rate_by_line": {"L1": 0.02, "L2": 0.02}},
    {"batch_id": "LOTE-2026-DEF", "is_target": True, "defect_rate_by_line": {"L1": 0.08, "L2": 0.9}},
]}


def _tools(groups=SEED_GROUPS, fail_dimension=None):
    async def rate(batch_id):
        return json.dumps({"found": True, "failure_rate": 0.49})

    async def by(batch_id, dimension):
        if dimension == fail_dimension:
            raise RuntimeError("servidor indisponível")
        return json.dumps({"found": True, "groups": groups[dimension], "unattributed_complaints": 1})

    async def history(batch_id):
        return json.dumps(HISTORY)

    return [
        StructuredTool.from_function(coroutine=rate, name="check_batch_failure_rate", description="t"),
        StructuredTool.from_function(coroutine=by, name="defect_rate_by", description="t"),
        StructuredTool.from_function(coroutine=history, name="compare_factory_batches", description="t"),
    ]


# ------------------------------------------------------------------ estatística
def test_holm_adjustment_known_example():
    # ordenados: 0,005×4=0,02 · 0,01×3=0,03 · 0,03×2=0,06 · 0,04×1=0,04 -> monotonia: 0,06
    assert holm_adjust([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert holm_adjust([0.5, 0.6]) == [1.0, 1.0], "Limitado a 1"
    assert holm_adjust([]) == []


def test_one_sided_test_only_flags_the_worse_group():
    tests = {t.group: t for t in compare_groups("production_line", SEED_GROUPS["production_line"])}
    assert tests["L2"].p_value < 1e-10
    assert tests["L1"].p_value > 0.99, "L1 é MELHOR que o resto: não é suspeita"


def test_multiple_comparisons_correction_removes_the_noise():
    """W42 tem p < 0,05 isoladamente; com 14 testes e Holm, deixa de ser significativa."""
    raw = {t.group: t.p_value for d, g in SEED_GROUPS.items() for t in compare_groups(d, g)}
    assert raw["2026-W42"] < 0.05, "Sem correção, o ruído pareceria um achado"


# ------------------------------------------------------------------ relatório
async def test_baseline_finds_l2_and_only_l2():
    report = await StatisticalBaseline(_tools()).investigate("LOTE-2026-DEF")

    assert report.root_cause_identified and len(report.hypotheses) == 1
    h = report.hypotheses[0]
    assert "L2" in h.description and h.confidence == "alta"
    assert any("LOTE-2026-SEP: 0.02" in e for e in h.evidence), "Traz a comparação com o lote anterior"
    assert report.model_version == BASELINE_VERSION and report.steps == 0
    assert len(report.tools_called) == 6, "Taxa + 4 dimensões + histórico: sempre o mesmo caminho"
    assert "transportadora" in report.unknowns[0] and "semana de compra" in report.unknowns[0]


async def test_baseline_scores_perfectly_on_scenario_1():
    s = score_run(SCENARIO_L2, await StatisticalBaseline(_tools()).investigate("LOTE-2026-DEF"))
    assert s.top1_correct and not s.unsupported_claims and s.distractor_confident == 0
    assert s.unknowns_about_unqueried == []


async def test_no_signal_means_no_invented_cause():
    flat = {d: _groups([(f"G{i}", 20, 10) for i in range(3)]) for d in SEED_GROUPS}
    report = await StatisticalBaseline(_tools(flat)).investigate("LOTE-X")
    assert not report.root_cause_identified and report.hypotheses == []
    assert "Ampliar a coleta" in report.recommended_checks[0]


async def test_tool_failure_is_recorded_and_the_rest_still_runs():
    report = await StatisticalBaseline(_tools(fail_dimension="carrier")).investigate("LOTE-2026-DEF")
    statuses = {(c.args.get("dimension"), c.status) for c in report.tools_called if c.name == "defect_rate_by"}
    assert ("carrier", "error") in statuses
    assert "L2" in report.hypotheses[0].description


def test_baseline_requires_its_tools():
    with pytest.raises(ValueError, match="compare_factory_batches"):
        StatisticalBaseline(_tools()[:2])
