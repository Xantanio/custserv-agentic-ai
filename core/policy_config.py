"""Limiares e parâmetros da política determinística (CLAUDE.md 7.2).

Ficam aqui, e não espalhados pelo código, para que sejam revisáveis, testáveis
e auditáveis (o `rule_id` de cada regra aponta para cá). Valores iniciais, a calibrar.
A Etapa 7 acrescenta os limiares de classificação e as listas de palavras-chave.
"""

from decimal import Decimal

# Taxa de falha do lote a partir da qual há contenção (bloqueio, alertas, especialista).
# Decimal: limiar exato, sem depender de arredondamento de ponto flutuante.
BATCH_FAILURE_RATE_CRITICAL = Decimal("0.50")
RULE_BATCH_CRITICAL = "batch.failure_rate.critical_v1"

# ----------------------------------------------------------------- cliente (D38)
# Campos do cliente são CALCULADOS a partir de pedidos e compensações, nunca gravados
# (uma fonte da verdade só). Ver `core/customer_metrics.py`.

# VIP (D38, revisado pelo dono): primeiro pedido há pelo menos 1 ano (cliente estabelecido)
# E gasto LÍQUIDO (pedidos menos reembolsos aprovados) nos últimos 6 meses >= R$ 2.000.
VIP_MIN_TENURE_DAYS = 365
VIP_MIN_SPEND_RECENT = Decimal("2000.00")
VIP_SPEND_WINDOW_DAYS = 183   # "6 meses" como metade de um ano, sem depender de meses de 28–31 dias
RULE_TIER_VIP = "customer.tier.vip_tenure_1y_spend_6m_v2"

# New: cliente com no máximo 1 pedido. Não se sobrepõe ao VIP: com 1 pedido só, ou ele tem
# mais de 1 ano (e não está nos últimos 6 meses) ou é recente (e não tem 1 ano de casa).
NEW_CUSTOMER_MAX_ORDERS = 1
RULE_TIER_NEW = "customer.tier.new_single_order_v1"
RULE_TIER_REGULAR = "customer.tier.regular_v1"

# Taxa de devolução = compensações aprovadas COM devolução do produto (reembolso ou troca;
# cupom não conta) / pedidos entregues.
RETURN_COMPENSATION_KINDS = frozenset({"refund", "replacement"})

# Compensações que NÃO são devolução (D39): o produto não volta. Ficam FORA da taxa de
# devolução e ganham contagem própria, porque são vetores conhecidos de fraude:
#   partial_refund: dinheiro de volta e o cliente fica com o produto ("me dá desconto que eu fico")
#   reshipment:     reenvio por extravio ("não recebi")
# As regras de risco (limiares, janelas) são da Etapa 7, decididas pelo dono.
PARTIAL_REFUND_KIND = "partial_refund"
RESHIPMENT_KIND = "reshipment"
COMPENSATION_KINDS = frozenset({"refund", "replacement", "coupon", PARTIAL_REFUND_KIND, RESHIPMENT_KIND})
# Devolvem dinheiro do pedido: descontam do gasto líquido (valor e VIP).
MONEY_BACK_KINDS = frozenset({"refund", PARTIAL_REFUND_KIND})

# Suspeita de fraude (D38, revisado): taxa de devolução >= 30%, em qualquer tier, MAS só com
# amostra mínima. 4 pedidos entregues é o menor número em que UMA devolução não dispara
# (1/4 = 25%); com 3, uma troca por defeito já daria 33%.
FRAUD_RETURN_RATE_MIN = 0.30
FRAUD_MIN_DELIVERED_ORDERS = 4
RULE_FRAUD_RETURN_RATE = "fraud.return_rate_30pct_min4_v2"

# Bônus de valor histórico no priority_score (6.2): sobre o valor de TODA a vida do cliente,
# enquanto o VIP olha os últimos 6 meses (premia quem é fiel agora).
PRIORITY_LTV_BONUS_MIN = Decimal("1500.00")
