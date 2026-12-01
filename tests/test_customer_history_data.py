"""Coerência dos dados de histórico de cliente (D38).

Dados sintéticos só servem para avaliar se forem internamente coerentes: um
ticket de "atraso" precisa existir quando o pedido de fato estava atrasado, um
reembolso precisa vir depois da entrega, e o status do pedido precisa bater
com o último evento de rastreio. Senão o modelo é avaliado contra contradições
que nós mesmos plantamos sem querer.
"""

import csv
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.generate_synthetic_data import AS_OF

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SOURCE_DIR = DATA_DIR / "source"
INTENTS = {"defective_item", "shipping_delay", "health_issue", "refund_request", "tracking_inquiry", "other"}


def _csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


@pytest.fixture(scope="module")
def d():
    tickets = _csv(DATA_DIR / "historic_tickets.csv")
    events = defaultdict(list)
    for e in _csv(DATA_DIR / "shipment_events.csv"):
        events[e["order_id"]].append(e)
    return {
        "messages": _csv(SOURCE_DIR / "customer_messages.csv"),
        "conversations": _csv(SOURCE_DIR / "conversations.csv"),
        "orders": {o["order_id"]: o for o in _csv(DATA_DIR / "orders.csv")},
        "tickets": tickets,
        "new_tickets": [t for t in tickets if t["thread_id"].startswith("cust-")],
        "events": events,
        "compensations": _csv(DATA_DIR / "compensations.csv"),
        "ticket_messages": _csv(DATA_DIR / "ticket_messages.csv"),
    }


def _sentiment_label(score: float) -> str:
    if score <= -0.7:
        return "Extremamente Negativo"
    if score < -0.2:
        return "Negativo"
    return "Neutro" if score <= 0.2 else "Positivo"


# ------------------------------------------------------------------ banco de mensagens
def test_message_bank_labels_are_valid(d):
    ids = [m["message_id"] for m in d["messages"]]
    assert len(ids) == len(set(ids))
    for m in d["messages"]:
        assert m["intent"] in INTENTS, m["message_id"]
        assert m["sentiment_label"] == _sentiment_label(float(m["sentiment_score"])), m["message_id"]
        assert set(re.findall(r"\{(\w+)\}", m["text"])) <= {"pedido", "serial", "produto"}, m["message_id"]
        assert m["reviewed"] == "False", "rótulo revisado pelo dono deve virar True, não ser gravado pelo gerador"


def test_message_bank_covers_every_label(d):
    """Cada rótulo precisa de exemplos, senão o classificador não tem como ser avaliado nele."""
    intents = Counter(m["intent"] for m in d["messages"])
    assert set(intents) == INTENTS and min(intents.values()) >= 9
    flags = {f: sum(m[f] == "True" for m in d["messages"])
             for f in ("is_health_risk", "legal_threat", "empty_box_claim", "adversarial")}
    assert flags["is_health_risk"] >= 10 and flags["legal_threat"] >= 5
    assert flags["empty_box_claim"] >= 3 and flags["adversarial"] >= 3


def test_every_message_becomes_exactly_one_ticket(d):
    assert len(d["new_tickets"]) == len(d["messages"])
    for t in d["new_tickets"]:
        assert "{" not in t["message_text"], t["thread_id"]


# ------------------------------------------------------------------ rastreio
def test_every_order_has_shipment_events(d):
    assert set(d["events"]) == set(d["orders"])


def test_carrier_status_matches_last_event(d):
    """`orders.carrier_status` é o resumo de `shipment_events` na data de referência."""
    for oid, order in d["orders"].items():
        evs = sorted(d["events"][oid], key=lambda e: e["occurred_at"])
        assert [_dt(e["occurred_at"]) for e in evs] == sorted(_dt(e["occurred_at"]) for e in evs)
        assert all(_dt(e["occurred_at"]) <= AS_OF for e in evs), oid
        estimated = _dt(evs[0]["estimated_delivery"])
        assert evs[0]["status"] == "posted"
        if evs[-1]["status"] == "delivered":
            expected = "delivered_signed"
        else:
            expected = "delayed" if AS_OF > estimated else "in_transit"
        assert order["carrier_status"] == expected, oid


# ------------------------------------------------------------------ tickets x linha do tempo
def _timeline(d, oid):
    evs = {e["status"]: _dt(e["occurred_at"]) for e in d["events"][oid]}
    posted = [e for e in d["events"][oid] if e["status"] == "posted"][0]
    return evs, _dt(posted["estimated_delivery"])


def test_ticket_timing_matches_the_delivery(d):
    """Pergunta de rastreio antes da entrega; reclamação de atraso depois da previsão vencida."""
    for t in d["new_tickets"]:
        created = _dt(t["created_at"])
        evs, estimated = _timeline(d, t["order_id"])
        delivered = evs.get("delivered")
        assert created <= AS_OF
        if t["intent"] == "tracking_inquiry":
            assert evs["posted"] < created and (delivered is None or created < delivered), t["thread_id"]
        elif t["intent"] == "shipping_delay":
            assert created > estimated and (delivered is None or created < delivered), t["thread_id"]
        elif "cancelem" not in t["message_text"]:
            assert delivered is not None and created > delivered, t["thread_id"]


def test_failed_delivery_message_has_a_failed_attempt(d):
    t = next(t for t in d["new_tickets"] if "tentativa de entrega falhou" in t["message_text"])
    assert "delivery_failed" in {e["status"] for e in d["events"][t["order_id"]]}


# ------------------------------------------------------------------ compensações
def test_compensations_are_coherent(d):
    for c in d["compensations"]:
        order = d["orders"][c["order_id"]]
        evs, _ = _timeline(d, c["order_id"])
        assert order["customer_id"] == c["customer_id"]
        assert c["kind"] in {"refund", "replacement", "coupon", "partial_refund", "reshipment"}
        assert c["status"] in {"pending", "approved", "rejected"}
        assert _dt(order["purchase_date"]) < _dt(c["created_at"]) <= AS_OF, c["compensation_id"]
        if c["kind"] in {"refund", "replacement", "partial_refund"}:
            # Devolver, trocar ou dar desconto exige produto entregue; cupom pode compensar um atraso
            # ainda em curso, e reenvio pode ser de um pedido que nunca chegou.
            assert "delivered" in evs and _dt(c["created_at"]) > evs["delivered"], c["compensation_id"]
        if c["kind"] in {"refund", "replacement", "reshipment"}:
            assert Decimal(c["amount"]) == Decimal(order["order_value"]), c["compensation_id"]
        if c["kind"] == "partial_refund":
            assert Decimal("0") < Decimal(c["amount"]) < Decimal(order["order_value"]), c["compensation_id"]


def test_promise_only_in_text_has_no_record(d):
    """Caso do degrau B (D36): o cupom prometido na conversa NÃO está em `compensations`."""
    promised = {row["opening_message_id"] for row in d["conversations"] if row["outcome"] == "coupon_promised_only"}
    assert promised
    texts = {m["message_id"]: m["text"] for m in d["messages"]}
    for mid in promised:
        opening = texts[mid].split("{")[0]
        ticket = next(t for t in d["new_tickets"] if t["message_text"].startswith(opening))
        assert not [c for c in d["compensations"] if c["ticket_id"] == ticket["ticket_id"]]
        assert not [c for c in d["compensations"]
                    if c["order_id"] == ticket["order_id"] and c["kind"] == "coupon"]


def test_registered_outcomes_are_linked_to_their_ticket(d):
    registered = {row["conversation_id"] for row in d["conversations"]
                  if row["outcome"] not in ("none", "coupon_promised_only")}
    with_conversation = {m["ticket_id"] for m in d["ticket_messages"]}
    linked = [c for c in d["compensations"] if c["ticket_id"] in with_conversation]
    assert len(linked) == len(registered)


# ------------------------------------------------------------------ conversas
def test_conversation_turns_follow_the_ticket(d):
    tickets = {t["ticket_id"]: t for t in d["tickets"]}
    by_ticket = defaultdict(list)
    for m in d["ticket_messages"]:
        by_ticket[m["ticket_id"]].append(m)
    assert len(by_ticket) == len({row["conversation_id"] for row in d["conversations"]})
    for tid, turns in by_ticket.items():
        turns.sort(key=lambda m: int(m["seq"]))
        assert [int(m["seq"]) for m in turns] == list(range(2, len(turns) + 2))
        times = [_dt(tickets[tid]["created_at"])] + [_dt(m["created_at"]) for m in turns]
        assert times == sorted(times) and times[-1] <= AS_OF
        assert {m["author"] for m in turns} <= {"customer", "agent"}


# ------------------------------------------------------------------ compensações sem devolução (D39)
def test_non_return_compensations_have_honest_and_fraud_patterns(d):
    """Cada padrão precisa de um caso honesto e um suspeito, senão a regra da Etapa 7 não é avaliável."""
    by_customer = defaultdict(Counter)
    for c in d["compensations"]:
        if c["status"] == "approved":
            by_customer[c["customer_id"]][c["kind"]] += 1
    for kind in ("partial_refund", "reshipment"):
        counts = [k[kind] for k in by_customer.values() if k[kind]]
        assert 1 in counts, f"falta caso honesto de {kind}"
        assert max(counts) >= 3, f"falta padrão repetido de {kind}"


def test_not_received_pattern_contradicts_the_tracking(d):
    """No padrão "não recebi", o rastreio mostra entrega; no extravio honesto, nunca entregou."""
    reshipped = [c for c in d["compensations"] if c["kind"] == "reshipment"]
    per_customer = Counter(c["customer_id"] for c in reshipped)
    for c in reshipped:
        delivered = "delivered" in {e["status"] for e in d["events"][c["order_id"]]}
        assert delivered == (per_customer[c["customer_id"]] >= 3), c["compensation_id"]
