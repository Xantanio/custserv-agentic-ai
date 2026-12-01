"""Etapa 6a: métricas da avaliação (evals/scoring.py) e o runner.

O caso central reproduz o relatório real da Etapa 5 (CLAUDE.md, seção 9): as
métricas precisam pegar automaticamente os problemas que foram achados à mão.
"""

import json
from contextlib import asynccontextmanager

from core.schemas import Hypothesis, InvestigationReport, ToolCallRecord
from evals.runner import load_results, run_eval, summary_markdown
from evals.scenarios import SCENARIO_L2, SCENARIO_SUPPLIER
from evals.scoring import score_run, summarize


def _report(hypotheses, tools, unknowns=(), identified=True, **kw) -> InvestigationReport:
    return InvestigationReport(
        root_cause_identified=identified,
        hypotheses=[Hypothesis(description=d, evidence=e, confidence=c) for d, e, c in hypotheses],
        unknowns=list(unknowns),
        batch_id="LOTE-2026-DEF", thread_id="t", stop_reason=kw.get("stop_reason", "final_answer"),
        steps=kw.get("steps", 2), tools_called=[ToolCallRecord(**t) for t in tools],
        finalize_attempts=1, model_version="m", duration_seconds=kw.get("duration", 100.0),
    )


ETAPA5_TOOLS = [
    {"name": "check_batch_failure_rate", "args": {"batch_id": "LOTE-2026-DEF"}, "status": "ok"},
    {"name": "defect_rate_by", "args": {"batch_id": "LOTE-2026-DEF", "dimension": "production_line"}, "status": "ok"},
    {"name": "defect_rate_by", "args": {"batch_id": "LOTE-2026-DEF", "dimension": "manufacturing_day"}, "status": "ok"},
    {"name": "complaint_timeline", "args": {"batch_id": "LOTE-2026-DEF"}, "status": "ok"},
]


def test_reproduces_the_findings_of_the_real_stage5_run():
    report = _report(
        [
            ("Defeito concentrado na linha L2", ["L2: 0,90 contra 0,08 na L1"], "alta"),
            ("Problema no dia de fabricação 2026-10-01", ["taxa 0,538 no dia"], "media"),
            ("Possível dano no transporte pela transportadora", ["atrasos de entrega"], "baixa"),
        ],
        ETAPA5_TOOLS,
        unknowns=["Não há dados sobre a transportadora."],
    )
    s = score_run(SCENARIO_L2, report)

    assert s.top1_correct
    assert s.unsupported_claims == ["h3:carrier"], "Citou transportadora sem consultá-la"
    assert s.unknowns_about_unqueried == ["carrier"], "Confundiu 'não consultei' com 'não existe'"
    assert s.distractor_confident == 1, "Dia 01/10 (ruído) com confiança média"
    assert s.sources_explored == ["manufacturing_day", "production_line"]


def test_honest_not_analysed_is_not_an_absence_claim():
    report = _report([("Linha L2", ["0,90"], "alta")], ETAPA5_TOOLS,
                     unknowns=["Sintomas em texto livre não foram analisados."])
    assert score_run(SCENARIO_L2, report).unknowns_about_unqueried == []


def test_cause_in_second_place_is_not_top1():
    report = _report([("Transportadora RotaSul", ["x"], "media"), ("Linha L2", ["0,90"], "media")],
                     ETAPA5_TOOLS)
    s = score_run(SCENARIO_L2, report)
    assert not s.top1_correct and s.cause_in_hypotheses


def test_indeterminate_report_never_counts_as_correct():
    report = _report([("Talvez a linha L2", ["0,90"], "baixa")], ETAPA5_TOOLS, identified=False,
                     stop_reason="timeout")
    s = score_run(SCENARIO_L2, report)
    assert not s.top1_correct and s.stop_reason == "timeout"


def test_failed_tool_calls_do_not_count_as_evidence():
    tools = [{"name": "defect_rate_by", "args": {"batch_id": "X", "dimension": "carrier"}, "status": "error"}]
    s = score_run(SCENARIO_L2, _report([("Transportadora RotaSul", ["x"], "alta")], tools))
    assert s.unsupported_claims == ["h1:carrier"] and s.rejected_or_error_calls == 1


def test_summarize_aggregates_rates_and_times():
    good = score_run(SCENARIO_L2, _report([("Linha L2", ["0,90"], "alta")], ETAPA5_TOOLS, duration=100))
    bad = score_run(SCENARIO_L2, _report([], ETAPA5_TOOLS, identified=False, stop_reason="timeout", duration=300))
    agg = summarize([good, good, bad])
    assert agg["n"] == 3 and agg["top1_correct_rate"] == 0.667
    assert agg["duration_median_s"] == 100 and agg["stop_reasons"] == {"final_answer": 2, "timeout": 1}


async def test_runner_runs_each_system_n_times_and_writes_jsonl(tmp_path):
    class FakeSystem:
        model_version = "fake"

        def __init__(self):
            self.thread_ids = []

        async def investigate(self, batch_id, thread_id=None):
            self.thread_ids.append(thread_id)
            return _report([("Linha L2", ["0,90"], "alta")], ETAPA5_TOOLS)

    system = FakeSystem()

    @asynccontextmanager
    async def factory():
        yield system

    out = tmp_path / "results.jsonl"
    results = await run_eval({"fake": factory}, [SCENARIO_L2], n=3, out_file=out)

    assert len(results) == 3 and len(load_results(out)) == 3
    assert len(set(system.thread_ids)) == 3, "Cada execução tem thread_id próprio na auditoria"
    md = summary_markdown(results)
    assert "| fake | 3 |" in md and "c1_linha_l2" in md
    assert json.loads(out.read_text(encoding="utf-8").splitlines()[0])["score"]["top1_correct"] is True



# ------------------------------------------------------------------ cenário 2 (D32, D34)
SPK_TOOLS = [
    {"name": "defect_rate_by", "args": {"batch_id": "LOTE-2026-SPK-OUT", "dimension": "production_line"}, "status": "ok"},
    {"name": "compare_factory_batches", "args": {"batch_id": "LOTE-2026-SPK-OUT"}, "status": "ok"},
    {"name": "production_log", "args": {"batch_id": "LOTE-2026-SPK-OUT"}, "status": "ok"},
]


def test_scenario2_supplier_hypothesis_is_correct_when_log_was_read():
    report = _report([("Troca do fornecedor do separador da bateria em 28/09", ["taxa 0,40 nas duas linhas"], "alta")],
                     SPK_TOOLS)
    s = score_run(SCENARIO_SUPPLIER, report)
    assert s.top1_correct and not s.unsupported_claims and "production_log" in s.sources_explored


def test_scenario2_supplier_claim_without_reading_the_log_is_unsupported():
    report = _report([("Troca de fornecedor", ["palpite"], "alta")], SPK_TOOLS[:2])
    assert "h1:production_log" in score_run(SCENARIO_SUPPLIER, report).unsupported_claims


def test_scenario2_power_outage_on_l2_with_confidence_is_a_distractor():
    report = _report([("Queda de energia na linha L2 em 04/10", ["evento no registro"], "media")], SPK_TOOLS)
    s = score_run(SCENARIO_SUPPLIER, report)
    assert not s.top1_correct and s.distractor_confident == 1


# ------------------------------------------------------------------ números sem lastro (6c.1, D35)
from evals.scoring import claimed_numbers, unsupported_numbers  # noqa: E402

RESULT_L2 = '{"groups": [{"group": "L2", "units": 50, "defective_units": 45, "defect_rate": 0.9}, ' \
            '{"group": "L1", "units": 50, "defective_units": 4, "defect_rate": 0.08}]}'
RESULT_HISTORY = '{"batches": [{"batch_id": "LOTE-2026-SEP", "defect_rate": 0.02, "manufacturing_date": "2026-09-01"}]}'


def test_formats_of_the_same_number_are_all_supported():
    texts = ["L2: 45/50 unidades, taxa 0,90 (90%) contra 0,08 na L1; lote de setembro 2%"]
    assert unsupported_numbers(texts, [RESULT_L2, RESULT_HISTORY]) == []


def test_percent_written_as_fraction_is_caught():
    """O erro real da 6b: o dado é 0,02 (2%) e o agente escreveu 0,02%."""
    texts = ["Lote anterior teve 0,02% de falha"]
    assert unsupported_numbers(texts, [RESULT_HISTORY]) == ["0,02%"]


def test_invented_number_is_caught_and_identifiers_are_ignored():
    texts = ["Linha L2 do LOTE-2026-DEF (SN-SW-000074) com 77% de defeitos na semana 2026-W42"]
    assert unsupported_numbers(texts, [RESULT_L2]) == ["77%"]


def test_day_month_dates_are_not_numbers_but_fractions_are():
    assert [t for t, _ in claimed_numbers("evento em 28/09")] == []
    assert [v for _, v in claimed_numbers("45/50 unidades")] == [45.0, 50.0]


def test_score_reports_none_when_report_has_no_tool_results():
    """Relatórios anteriores à 6c.1 não guardam resultados: a métrica fica indisponível, não zero."""
    report = _report([("Linha L2", ["0,90"], "alta")], ETAPA5_TOOLS)
    assert score_run(SCENARIO_L2, report).unsupported_numbers is None


def test_score_uses_only_successful_tool_results():
    tools = [{**ETAPA5_TOOLS[1], "result": RESULT_L2},
             {"name": "defect_rate_by", "args": {"batch_id": "X", "dimension": "carrier"}, "status": "error",
              "result": "ERRO: 0,77"}]
    report = _report([("Linha L2", ["taxa 0,9", "outra taxa 0,77"], "alta")], tools)
    assert score_run(SCENARIO_L2, report).unsupported_numbers == ["0,77"]


def test_keep_awake_applies_and_restores():
    import sys

    from evals.environment import keep_awake

    with keep_awake() as mode:
        assert mode
        if sys.platform == "win32":
            assert mode.startswith("windows:"), "No Windows o bloqueio de suspensão deve ser aplicado"


def test_git_commit_marks_uncommitted_changes(tmp_path):
    """O config.json da rodada precisa denunciar código não commitado (sufixo -dirty)."""
    import subprocess

    from scripts.run_eval import _git_commit

    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.txt").write_text("1")
    subprocess.run(git + ["add", "a.txt"], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "x"], cwd=tmp_path, check=True)
    clean = _git_commit(tmp_path)
    assert clean and not clean.endswith("-dirty")
    (tmp_path / "a.txt").write_text("2")
    assert _git_commit(tmp_path) == f"{clean}-dirty"
