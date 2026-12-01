"""Campos derivados do cliente (D38): regras de tier e de devolução.

A função de cálculo é PURA: os testes montam pedidos e compensações à mão, sem
banco. Os casos de borda (exatamente R$ 1.500, exatamente 365 dias, um único
pedido caro) são onde regras de negócio costumam quebrar em silêncio.
"""

import csv
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from core import policy_config as policy
from core.customer_metrics import CompensationFact, OrderFact, compute_customer_metrics, is_return_rate_suspicious
from core.database import CustomerTier

AS_OF = datetime(2026, 11, 20, tzinfo=timezone.utc)
CID = uuid.uuid4()
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def order(oid, value, days_ago, delivered=True):
    return OrderFact(oid, Decimal(value), AS_OF - timedelta(days=days_ago), delivered)


def comp(oid, kind, status="approved", amount="100.00", days_ago=1):
    return CompensationFact(oid, kind, Decimal(amount), status, AS_OF - timedelta(days=days_ago))


def metrics(orders, comps=()):
    return compute_customer_metrics(CID, orders, comps, AS_OF)


# ------------------------------------------------------------------ tier
OLD = 400   # dias: um pedido antigo dá o "1 ano de casa" exigido do VIP


def test_vip_needs_tenure_and_recent_spend():
    m = metrics([order("OLD", "89.90", OLD), order("A", "1499.00", 30), order("B", "599.00", 10)])
    assert m.tier == CustomerTier.VIP and m.tier_rule_id == policy.RULE_TIER_VIP


def test_big_recent_spender_without_one_year_is_not_vip():
    """Gasta R$ 2.998 agora, mas o primeiro pedido tem menos de 1 ano: Regular."""
    m = metrics([order("A", "1499.00", 300), order("B", "1499.00", 30)])
    assert m.tier == CustomerTier.REGULAR and m.spend_last_6m == Decimal("1499.00")


def test_exactly_one_year_of_tenure_counts():
    orders = [order("OLD", "10.00", 365), order("A", "2000.00", 10)]
    assert metrics(orders).tier == CustomerTier.VIP


def test_exactly_the_spend_threshold_is_vip():
    orders = [order("OLD", "10.00", OLD), order("A", "1000.00", 30), order("B", "1000.00", 10)]
    assert metrics(orders).tier == CustomerTier.VIP


def test_just_below_the_spend_threshold_is_regular():
    orders = [order("OLD", "10.00", OLD), order("A", "1999.99", 30)]
    assert metrics(orders).tier == CustomerTier.REGULAR


def test_purchase_exactly_183_days_ago_is_outside_the_window():
    orders = [order("OLD", "10.00", OLD), order("A", "2000.00", 183), order("B", "10.00", 1)]
    assert metrics(orders).tier == CustomerTier.REGULAR


def test_old_spend_counts_for_lifetime_value_not_for_vip():
    """Ex-VIP: gastou muito há mais de 6 meses. Regular, mas com valor histórico alto."""
    m = metrics([order("A", "1499.00", OLD), order("B", "1499.00", 380), order("C", "89.90", 10)])
    assert m.tier == CustomerTier.REGULAR
    assert m.lifetime_value == Decimal("3087.90") and m.spend_last_6m == Decimal("89.90")


def test_single_order_is_new_and_never_vip():
    """Com 1 pedido só, ou falta 1 ano de casa ou o gasto não é recente: VIP e New não se sobrepõem."""
    assert metrics([order("A", "5000.00", 10)]).tier == CustomerTier.NEW
    assert metrics([order("A", "5000.00", OLD)]).tier == CustomerTier.NEW


def test_customer_without_orders_is_new():
    m = metrics([])
    assert m.tier == CustomerTier.NEW and m.return_rate == 0.0 and m.first_order_at is None


def test_approved_refund_reduces_spend_and_can_drop_vip():
    orders = [order("OLD", "10.00", OLD), order("A", "1499.00", 30), order("B", "599.00", 10)]
    assert metrics(orders, [comp("A", "refund", amount="1499.00")]).tier == CustomerTier.REGULAR


def test_replacement_and_coupon_do_not_reduce_spend():
    orders = [order("OLD", "10.00", OLD), order("A", "1499.00", 30), order("B", "599.00", 10)]
    m = metrics(orders, [comp("A", "replacement", amount="1499.00"), comp("B", "coupon", amount="50.00")])
    assert m.spend_last_6m == Decimal("2098.00") and m.tier == CustomerTier.VIP


def test_compensations_after_as_of_are_ignored():
    orders = [order("OLD", "10.00", OLD), order("A", "1499.00", 30), order("B", "599.00", 10)]
    later = CompensationFact("A", "refund", Decimal("1499.00"), "approved", AS_OF + timedelta(days=1))
    assert metrics(orders, [later]).tier == CustomerTier.VIP


# ------------------------------------------------------------------ devolução e fraude
def test_return_rate_counts_refund_and_replacement_not_coupon():
    orders = [order(o, "89.90", 20) for o in "ABCD"]
    comps = [comp("A", "refund"), comp("B", "replacement"), comp("C", "coupon")]
    m = metrics(orders, comps)
    assert m.returns_count == 2 and m.return_rate == 0.5


def test_rejected_and_pending_do_not_count_as_returns():
    orders = [order(o, "89.90", 20) for o in "AB"]
    m = metrics(orders, [comp("A", "refund", "rejected"), comp("B", "refund", "pending")])
    assert m.returns_count == 0 and m.return_rate == 0.0


def test_return_rate_uses_delivered_orders_as_base():
    orders = [order("A", "89.90", 20), order("B", "89.90", 5, delivered=False)]
    assert metrics(orders, [comp("A", "refund")]).return_rate == 1.0


def test_partial_refund_reduces_spend_but_is_not_a_return():
    """D39: dinheiro de volta conta no gasto líquido; o produto não voltou, então não é devolução."""
    orders = [order("OLD", "10.00", OLD), order("A", "1499.00", 30), order("B", "599.00", 10)]
    m = metrics(orders, [comp("A", "partial_refund", amount="150.00")])
    assert m.spend_last_6m == Decimal("1948.00") and m.tier == CustomerTier.REGULAR
    assert m.returns_count == 0 and m.partial_refunds_count == 1


def test_reshipment_is_counted_apart_and_keeps_spend():
    orders = [order(o, "89.90", 20) for o in "ABCD"]
    m = metrics(orders, [comp(o, "reshipment", amount="89.90") for o in "ABC"])
    assert m.reshipments_count == 3 and m.returns_count == 0 and m.return_rate == 0.0
    assert m.lifetime_value == Decimal("359.60")


def test_fraud_rule_needs_a_minimum_sample():
    """1 pedido e 1 troca por defeito = 100%, mas não é indício: amostra pequena demais."""
    assert not is_return_rate_suspicious(metrics([order("A", "89.90", 20)], [comp("A", "replacement")]))
    three = [order(o, "89.90", 20) for o in "ABC"]
    assert not is_return_rate_suspicious(metrics(three, [comp("A", "refund"), comp("B", "refund")]))


def test_one_return_in_four_orders_is_not_suspicious():
    four = [order(o, "89.90", 20) for o in "ABCD"]
    assert not is_return_rate_suspicious(metrics(four, [comp("A", "replacement")]))   # 25%


def test_thirty_percent_with_enough_orders_is_suspicious():
    """">= 30%" (D38): com 10 entregues, 3 devoluções (exatamente 30%) já dispara."""
    ten = [order(f"O{i}", "89.90", 20) for i in range(10)]
    m = metrics(ten, [comp(f"O{i}", "refund") for i in range(3)])
    assert m.return_rate == 0.3 and is_return_rate_suspicious(m)
    m = metrics(ten, [comp(f"O{i}", "refund") for i in range(2)])
    assert not is_return_rate_suspicious(m)


# ------------------------------------------------------------------ dados gerados
def _csv(name):
    with open(DATA_DIR / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def data_metrics():
    from scripts.generate_synthetic_data import AS_OF as DATA_AS_OF
    orders, comps = {}, {}
    for o in _csv("orders.csv"):
        orders.setdefault(o["customer_id"], []).append(OrderFact(
            o["order_id"], Decimal(o["order_value"]), datetime.fromisoformat(o["purchase_date"]),
            o["carrier_status"] == "delivered_signed"))
    for c in _csv("compensations.csv"):
        comps.setdefault(c["customer_id"], []).append(CompensationFact(
            c["order_id"], c["kind"], Decimal(c["amount"]), c["status"], datetime.fromisoformat(c["created_at"])))
    return {
        c["name"]: compute_customer_metrics(uuid.UUID(c["customer_id"]), orders.get(c["customer_id"], []),
                                            comps.get(c["customer_id"], []), DATA_AS_OF)
        for c in _csv("customers.csv")
    }


def test_legacy_personas_now_match_their_story(data_metrics):
    """Antes, os números gravados contradiziam os pedidos (Carlos: 12 × 1)."""
    carlos, beatriz = data_metrics["Carlos Alberto VIP"], data_metrics["Beatriz Silenciosa"]
    assert carlos.total_orders == 12 and carlos.tier == CustomerTier.VIP
    assert beatriz.total_orders == 6 and beatriz.tier == CustomerTier.VIP
    assert data_metrics["Mariana Souza"].tier == CustomerTier.REGULAR
    assert data_metrics["Fernanda Alergia"].tier == CustomerTier.NEW
    assert is_return_rate_suspicious(data_metrics["Marcos Suspeito"])


def test_generated_data_covers_every_rule(data_metrics):
    """Cada regra tem pelo menos um cliente que a exercita (senão não há o que avaliar)."""
    ms = list(data_metrics.values())
    assert sum(m.tier == CustomerTier.VIP for m in ms) >= 5
    assert any(m.tier == CustomerTier.REGULAR and m.lifetime_value >= policy.PRIORITY_LTV_BONUS_MIN
               and m.spend_last_6m < policy.VIP_MIN_SPEND_RECENT for m in ms), \
        "falta ex-VIP (valor histórico alto, pouco gasto recente)"
    assert any(m.tier == CustomerTier.REGULAR and m.spend_last_6m >= policy.VIP_MIN_SPEND_RECENT for m in ms), \
        "falta quem gasta muito agora, mas tem menos de 1 ano de casa"
    assert sum(is_return_rate_suspicious(m) for m in ms) >= 3
    assert any(m.return_rate >= policy.FRAUD_RETURN_RATE_MIN and not is_return_rate_suspicious(m) for m in ms), \
        "falta cliente com taxa alta, mas amostra pequena demais para a regra"
    assert sum(m.total_orders >= 2 for m in ms) >= 30


def test_some_customer_has_two_refunds_in_30_days():
    """Caso da regra de velocidade (7.2): 2 reembolsos aprovados nos últimos 30 dias."""
    from scripts.generate_synthetic_data import AS_OF as DATA_AS_OF
    recent: dict[str, int] = {}
    for c in _csv("compensations.csv"):
        if c["kind"] == "refund" and c["status"] == "approved" and \
                datetime.fromisoformat(c["created_at"]) > DATA_AS_OF - timedelta(days=30):
            recent[c["customer_id"]] = recent.get(c["customer_id"], 0) + 1
    assert max(recent.values()) >= 2


@pytest.mark.integration
async def test_metrics_from_database_match_pure_function(db_session, data_metrics):
    from core.customer_metrics import get_customer_metrics
    from scripts.generate_synthetic_data import AS_OF as DATA_AS_OF
    from scripts.seed_db import seed

    await seed(db_session)
    carlos = uuid.UUID("a1111111-1111-1111-1111-111111111111")
    from_db = await get_customer_metrics(db_session, carlos, DATA_AS_OF)
    assert from_db == data_metrics["Carlos Alberto VIP"]
