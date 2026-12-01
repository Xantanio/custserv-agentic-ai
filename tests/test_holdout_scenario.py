"""Cenário 3, reservado (hold-out da 6c): dano no transporte com armadilha.

Um cenário de teste só vale se o desenho for o que se diz: a causa precisa
aparecer na dimensão certa, as outras dimensões não podem dar sinal, e a
armadilha precisa ser refutável pelos dados. Estes testes verificam o
desenho SEM rodar modelo nenhum, e congelam os dados (impressão digital
própria) para que a única rodada do agente no fim da 6c seja sobre o mesmo
cenário que foi criado antes de qualquer melhoria.
"""

import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from evals.scenarios import ALL_SCENARIOS, SCENARIOS
from workflows.statistical_baseline import compare_groups, holm_adjust

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HOLDOUT_BATCHES = {"LOTE-2026-MON-SET", "LOTE-2026-MON-OUT"}
HOLDOUT_FACTORY = "FAC-RS-06"
BATCH = "LOTE-2026-MON-OUT"

# Calculado em 2026-12-02, na criação do cenário, antes de qualquer rodada de modelo nele.
EXPECTED_FINGERPRINT = "c9a5f1d426fc73b5772fed8794cd7e7d1b73dc8ddbee1a7c8ebc1a2b9a4b1579"


def _read(name: str) -> list[dict]:
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def holdout_fingerprint() -> str:
    batches = sorted((b for b in _read("batches.csv") if b["batch_id"] in HOLDOUT_BATCHES), key=lambda b: b["batch_id"])
    units = sorted((u for u in _read("units.csv") if u["batch_id"] in HOLDOUT_BATCHES), key=lambda u: u["serial_number"])
    serials = {u["serial_number"] for u in units}
    orders = sorted((o for o in _read("orders.csv") if o["batch_id"] in HOLDOUT_BATCHES), key=lambda o: o["order_id"])
    order_ids = {o["order_id"] for o in orders}
    tickets = sorted((t for t in _read("historic_tickets.csv")
                      if t["order_id"] in order_ids or t["serial_number"] in serials), key=lambda t: t["ticket_id"])
    events = sorted((e for e in _read("production_events.csv") if e["factory_code"] == HOLDOUT_FACTORY),
                    key=lambda e: e["event_id"])
    canonical = json.dumps({"batches": batches, "units": units, "orders": orders, "tickets": tickets,
                            "events": events}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_holdout_scenario_is_frozen():
    assert holdout_fingerprint() == EXPECTED_FINGERPRINT, (
        "O cenário reservado mudou depois de criado: a rodada final deixaria de medir generalização."
    )


def test_holdout_is_out_of_development_runs():
    assert ALL_SCENARIOS["c3_transporte_reservado"].holdout
    assert "c3_transporte_reservado" not in SCENARIOS


def test_only_the_planted_cause_is_significant():
    """Fisher + Holm sobre todas as dimensões, como a linha de base: só a transportadora aparece."""
    units = [u for u in _read("units.csv") if u["batch_id"] == BATCH]
    orders = {o["order_id"]: o for o in _read("orders.csv")}
    defective = {t["serial_number"] for t in _read("historic_tickets.csv")
                 if t["intent"] == "defective_item" and t["serial_number"]}

    def groups(key, sold_only):
        acc = defaultdict(lambda: {"units": 0, "defective_units": 0})
        for u in units:
            if sold_only and not u["order_id"]:
                continue
            g = acc[key(u)]
            g["units"] += 1
            g["defective_units"] += u["serial_number"] in defective
        return [{"group": k, **v} for k, v in acc.items()]

    tests = []
    tests += compare_groups("production_line", groups(lambda u: u["production_line"], False))
    tests += compare_groups("manufacturing_day", groups(lambda u: u["manufactured_at"][:10], False))
    tests += compare_groups("carrier", groups(lambda u: orders[u["order_id"]]["carrier"], True))
    tests += compare_groups("purchase_week", groups(
        lambda u: datetime.fromisoformat(orders[u["order_id"]]["purchase_date"]).strftime("%G-W%V"), True))
    adjusted = holm_adjust([t.p_value for t in tests])
    significant = {(t.dimension, t.group) for t, p in zip(tests, adjusted) if p < 0.05}
    assert significant == {("carrier", "TransVale")}


def test_lot_rate_and_carrier_rates():
    units = [u for u in _read("units.csv") if u["batch_id"] == BATCH]
    defective = {t["serial_number"] for t in _read("historic_tickets.csv") if t["intent"] == "defective_item"}
    assert sum(u["serial_number"] in defective for u in units) == 34   # 34% do lote


def test_trap_is_refuted_by_the_previous_batch():
    """A troca de fornecedor é ANTERIOR aos dois lotes, e o lote anterior está saudável."""
    batches = {b["batch_id"]: b for b in _read("batches.csv")}
    change = next(e for e in _read("production_events.csv")
                  if e["factory_code"] == HOLDOUT_FACTORY and e["category"] == "supplier_change")
    for batch_id in HOLDOUT_BATCHES:
        assert change["occurred_at"][:10] < batches[batch_id]["manufacturing_date"]
    old_units = {u["serial_number"] for u in _read("units.csv") if u["batch_id"] == "LOTE-2026-MON-SET"}
    old_defects = {t["serial_number"] for t in _read("historic_tickets.csv") if t["serial_number"] in old_units}
    assert len(old_defects) / int(batches["LOTE-2026-MON-SET"]["total_units_produced"]) <= 0.03
