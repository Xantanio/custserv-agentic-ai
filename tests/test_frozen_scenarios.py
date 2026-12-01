"""Congelamento dos cenários de avaliação da Etapa 6 (D21, D34, D38).

As avaliações do investigador (cenários 1 e 2) dependem dos lotes DEF, SEP,
SPK-AGO e SPK-OUT: unidades, pedidos, tickets ligados a eles e o registro de
produção. Os dados de histórico de cliente (D38) foram acrescentados DEPOIS e
não podem mexer em nada disso, senão as medições da 6a–6c deixam de ser
comparáveis com as próximas.

Técnica: impressão digital (SHA-256) de uma forma canônica desses dados. Se o
teste falhar, alguém mudou um cenário. Se a mudança for intencional, atualize
`EXPECTED_FINGERPRINT` no mesmo commit e registre no CLAUDE.md por quê.
"""

import csv
import hashlib
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
EVAL_BATCHES = {"LOTE-2026-DEF", "LOTE-2026-SEP", "LOTE-2026-SPK-AGO", "LOTE-2026-SPK-OUT"}
EVAL_FACTORIES = {"FAC-SP-01", "FAC-MG-04"}

# Calculado em 2026-12-01 sobre os CSVs da 6c.1 (commit e677e0c), antes dos dados de histórico.
# Em 2026-12-02 os eventos passaram a ser filtrados pelas fábricas avaliadas (o cenário 3 traz
# eventos de outra fábrica); o valor não mudou, porque até então só havia eventos dessas duas.
EXPECTED_FINGERPRINT = "35f6d5f6b8856fbdb6ad5da8b478b4c57cc2db35b1321cf80b751f0efefb83b2"

ORDER_COLS = ["order_id", "customer_id", "product_id", "batch_id", "order_value",
              "carrier_status", "carrier", "purchase_date"]
TICKET_COLS = ["ticket_id", "thread_id", "customer_id", "order_id", "serial_number", "channel",
               "message_text", "intent", "sentiment_score", "sentiment_label", "is_health_risk",
               "batch_flagged", "priority_score", "autonomy_status", "created_at"]


def _read(name: str, data_dir: Path = DATA_DIR) -> list[dict]:
    with open(data_dir / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def scenario_fingerprint(data_dir: Path = DATA_DIR) -> str:
    """Hash dos dados que as avaliações enxergam (só colunas que existiam na 6c.1)."""
    batches = sorted((b for b in _read("batches.csv", data_dir) if b["batch_id"] in EVAL_BATCHES),
                     key=lambda b: b["batch_id"])
    units = sorted((u for u in _read("units.csv", data_dir) if u["batch_id"] in EVAL_BATCHES),
                   key=lambda u: u["serial_number"])
    serials = {u["serial_number"] for u in units}
    orders = sorted(({c: o[c] for c in ORDER_COLS}
                     for o in _read("orders.csv", data_dir) if o["batch_id"] in EVAL_BATCHES),
                    key=lambda o: o["order_id"])
    order_ids = {o["order_id"] for o in orders}
    tickets = sorted(({c: t[c] for c in TICKET_COLS}
                      for t in _read("historic_tickets.csv", data_dir)
                      if t["order_id"] in order_ids or t["serial_number"] in serials),
                     key=lambda t: t["ticket_id"])
    # Só eventos das fábricas avaliadas: `production_log` filtra pela fábrica do lote.
    events = sorted((e for e in _read("production_events.csv", data_dir) if e["factory_code"] in EVAL_FACTORIES),
                    key=lambda e: e["event_id"])
    canonical = json.dumps(
        {"batches": batches, "units": units, "orders": orders, "tickets": tickets, "events": events},
        sort_keys=True, ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_evaluation_scenarios_are_frozen():
    assert scenario_fingerprint() == EXPECTED_FINGERPRINT, (
        "Os dados dos cenários de avaliação mudaram (lotes DEF/SEP/SPK, seus pedidos, unidades, "
        "tickets ou o registro de produção). Isso invalida a comparação com as rodadas anteriores."
    )


def test_no_new_batches_in_evaluation_factories():
    """`compare_factory_batches` e `production_log` olham a fábrica inteira: nada novo nelas."""
    in_eval_factories = {b["batch_id"] for b in _read("batches.csv") if b["factory_code"] in EVAL_FACTORIES}
    assert in_eval_factories == EVAL_BATCHES


def test_new_tickets_never_touch_evaluation_batches():
    """Tickets de histórico de cliente (D38) não podem cair nos lotes avaliados."""
    orders = {o["order_id"]: o for o in _read("orders.csv")}
    units = {u["serial_number"]: u for u in _read("units.csv")}
    for t in _read("historic_tickets.csv"):
        if not t["thread_id"].startswith("cust-"):
            continue
        assert orders[t["order_id"]]["batch_id"] not in EVAL_BATCHES, t["thread_id"]
        if t["serial_number"]:
            assert units[t["serial_number"]]["batch_id"] not in EVAL_BATCHES, t["thread_id"]
