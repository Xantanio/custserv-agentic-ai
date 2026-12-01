"""Campos derivados do cliente (D38): tier, valor, pedidos e taxa de devolução.

Uma fonte da verdade só: nada disso é gravado em `customers`. Tudo sai de
`orders` e `compensations`, por uma função PURA (`compute_customer_metrics`,
testável sem banco) e um carregador assíncrono que busca os fatos no Postgres.

Regras (limiares em `core/policy_config.py`):
* VIP: primeiro pedido há pelo menos 1 ano E gasto líquido nos últimos 6 meses >= R$ 2.000.
* New: no máximo 1 pedido.
* Regular: o resto.
* Gasto líquido: valor dos pedidos menos reembolsos (totais e PARCIAIS) aprovados
  desses pedidos (troca, reenvio e cupom não devolvem dinheiro do pedido).
* Reembolso parcial e reenvio NÃO são devolução (D39): contagens próprias.
* Taxa de devolução: reembolsos e trocas aprovados / pedidos entregues.
* Suspeita de fraude: taxa >= 30% com pelo menos 4 pedidos entregues.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core import policy_config as policy
from core.database import CarrierStatus, Compensation, CustomerTier, Order
from core.schemas import CustomerMetrics

APPROVED = "approved"


@dataclass(frozen=True)
class OrderFact:
    order_id: str
    order_value: Decimal
    purchase_date: datetime
    delivered: bool


@dataclass(frozen=True)
class CompensationFact:
    order_id: str
    kind: str          # refund | replacement | coupon | partial_refund | reshipment
    amount: Decimal
    status: str        # pending | approved | rejected
    created_at: datetime


def compute_customer_metrics(
    customer_id: uuid.UUID,
    orders: Iterable[OrderFact],
    compensations: Iterable[CompensationFact],
    as_of: datetime,
) -> CustomerMetrics:
    """Calcula as métricas olhando só o que existia até `as_of` (inclusive)."""
    orders = [o for o in orders if o.purchase_date <= as_of]
    approved = [c for c in compensations if c.status == APPROVED and c.created_at <= as_of]

    refunded_by_order: dict[str, Decimal] = {}
    for c in approved:
        if c.kind in policy.MONEY_BACK_KINDS:
            refunded_by_order[c.order_id] = refunded_by_order.get(c.order_id, Decimal("0")) + c.amount

    def net(order: OrderFact) -> Decimal:
        # Um reembolso nunca deixa o pedido negativo (reembolso parcial ou total).
        return max(Decimal("0"), order.order_value - refunded_by_order.get(order.order_id, Decimal("0")))

    window_start = as_of - timedelta(days=policy.VIP_SPEND_WINDOW_DAYS)
    first_order_at = min((o.purchase_date for o in orders), default=None)
    lifetime = sum((net(o) for o in orders), Decimal("0"))
    spend_6m = sum((net(o) for o in orders if o.purchase_date > window_start), Decimal("0"))
    tenure_ok = first_order_at is not None and first_order_at <= as_of - timedelta(days=policy.VIP_MIN_TENURE_DAYS)
    delivered = sum(1 for o in orders if o.delivered)
    returns = sum(1 for c in approved if c.kind in policy.RETURN_COMPENSATION_KINDS)
    return_rate = min(1.0, returns / delivered) if delivered else 0.0

    if tenure_ok and spend_6m >= policy.VIP_MIN_SPEND_RECENT:
        tier, rule = CustomerTier.VIP, policy.RULE_TIER_VIP
    elif len(orders) <= policy.NEW_CUSTOMER_MAX_ORDERS:
        tier, rule = CustomerTier.NEW, policy.RULE_TIER_NEW
    else:
        tier, rule = CustomerTier.REGULAR, policy.RULE_TIER_REGULAR

    return CustomerMetrics(
        customer_id=customer_id,
        as_of=as_of,
        first_order_at=first_order_at,
        total_orders=len(orders),
        delivered_orders=delivered,
        lifetime_value=lifetime.quantize(Decimal("0.01")),
        spend_last_6m=spend_6m.quantize(Decimal("0.01")),
        returns_count=returns,
        return_rate=round(return_rate, 4),
        partial_refunds_count=sum(1 for c in approved if c.kind == policy.PARTIAL_REFUND_KIND),
        reshipments_count=sum(1 for c in approved if c.kind == policy.RESHIPMENT_KIND),
        tier=tier,
        tier_rule_id=rule,
    )


def is_return_rate_suspicious(metrics: CustomerMetrics) -> bool:
    """Regra de fraude por devolução (7.2): taxa >= 30% COM amostra mínima de pedidos entregues."""
    return (metrics.delivered_orders >= policy.FRAUD_MIN_DELIVERED_ORDERS
            and metrics.return_rate >= policy.FRAUD_RETURN_RATE_MIN)


async def get_customer_metrics(
    session: AsyncSession,
    customer_id: uuid.UUID,
    as_of: Optional[datetime] = None,
) -> CustomerMetrics:
    """Busca pedidos e compensações do cliente e calcula as métricas (padrão: agora, em UTC)."""
    as_of = as_of or datetime.now(timezone.utc)
    order_rows = (await session.execute(
        select(Order.order_id, Order.order_value, Order.purchase_date, Order.carrier_status)
        .where(Order.customer_id == customer_id)
    )).all()
    comp_rows = (await session.execute(
        select(Compensation.order_id, Compensation.kind, Compensation.amount,
               Compensation.status, Compensation.created_at)
        .where(Compensation.customer_id == customer_id)
    )).all()
    orders = [OrderFact(r.order_id, r.order_value, r.purchase_date, r.carrier_status == CarrierStatus.DELIVERED_SIGNED)
              for r in order_rows]
    comps = [CompensationFact(r.order_id, r.kind, r.amount, r.status, r.created_at) for r in comp_rows]
    return compute_customer_metrics(customer_id, orders, comps, as_of)
