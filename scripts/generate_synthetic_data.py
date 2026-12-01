"""Gera os CSVs sintéticos do OmniOps AI de forma reprodutível.

Reprodutibilidade (seção 12): semente fixa (`random.Random(SEED)`) e IDs
determinísticos (`uuid5`). Rodar duas vezes, em qualquer máquina, produz
arquivos idênticos byte a byte; o teste `test_generator_is_deterministic` cobra isso.

Cenários plantados (CLAUDE.md 6.2 e 8.2):

* LOTE-2026-DEF (100 unidades, 50 na linha L1 e 50 na L2):
  - 49 unidades distintas com defeito reclamado (taxa 49%); a 50ª será a de
    Mariana (ORD-20050), já reservada na L2, e virá pelo simulador de tráfego.
  - **Causa plantada:** 45 das 49 (≈92%) vêm da linha L2, sintoma "bateria estufada".
  - Duas reclamações da mesma unidade (devem contar uma).
  - Uma reclamação sem serial (fica fora do numerador).
  - **Distratores de taxa-base:** a transportadora RotaSul leva ~50% de todos os
    pedidos e uma semana de promoção concentra as vendas; ambas aparecem muito
    nas reclamações sem serem causa. Algumas mensagens citam atraso de entrega.
* LOTE-2026-SEP: lote anterior do mesmo produto e fábrica, saudável (~2%),
  para a comparação entre lotes mostrar que a L2 era boa em setembro.

Cenário 2 (D32, D34), causa SÓ visível em texto, fábrica FAC-MG-04:
  - LOTE-2026-SPK-AGO saudável; LOTE-2026-SPK-OUT com 40% de defeito IGUAL nas
    duas linhas (20/20, estratificado) e sem padrão por dia, transportadora ou semana.
  - A causa está em `production_events`: troca do fornecedor do separador das
    células de bateria em 28/09; reclamações falam de bateria.
  - Distrator textual: queda de energia na L2 em 04/10, refutada pelos dados.
  - Gerador aleatório PRÓPRIO (SEED + 2): os dados do cenário 1 não mudam.
"""

import csv
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 42
# Namespace fixo para uuid5: mesmo nome -> mesmo UUID em qualquer máquina.
NAMESPACE = uuid.UUID("6f6d6e69-6f70-7300-8000-000000000000")
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

CARRIERS = ["RotaSul", "TransVale", "ExpressoNorte"]
CARRIER_WEIGHTS = [0.5, 0.3, 0.2]  # RotaSul domina o volume: distrator de taxa-base

L2_SYMPTOMS = [
    "Meu relógio está com a bateria estufada e a tampa traseira levantou.",
    "A bateria do relógio inchou e ele esquenta muito no pulso.",
    "O smartwatch parou de carregar e a parte de trás está estufada.",
    "Percebi a bateria estufada depois de uma semana de uso, a tela até descolou.",
    "O relógio ficou muito quente carregando e agora a bateria está estufada.",
]
L1_SYMPTOMS = [
    "A tela do relógio apareceu com pixels mortos no canto.",
    "A pulseira quebrou no fecho com poucos dias de uso.",
    "O botão lateral do relógio travou e não responde.",
    "A tela fica preta de vez em quando, mesmo com bateria.",
]
DELAY_REMARK = " Além disso, a entrega atrasou mais de uma semana."

SPK_SYMPTOMS = [
    ("A caixa de som descarrega em menos de uma hora, mesmo com carga completa.", False),
    ("A bateria não segura mais carga depois de poucos dias de uso.", False),
    ("Ela esquenta muito ao carregar e desliga sozinha.", True),
    ("Depois de duas semanas a bateria parou de carregar.", False),
    ("A autonomia caiu muito: dura uns 30 minutos e apaga.", False),
]

# (fábrica, data, linha ou "" = todas, categoria, descrição)
PRODUCTION_EVENTS = [
    ("FAC-SP-01", (2026, 8, 20), "", "maintenance", "Manutenção preventiva programada nas linhas de montagem."),
    ("FAC-SP-01", (2026, 9, 12), "L1", "calibration", "Calibração das parafusadeiras da L1."),
    ("FAC-SP-01", (2026, 9, 26), "", "quality_check", "Auditoria interna de qualidade: sem não conformidades."),
    ("FAC-MG-04", (2026, 8, 5), "L1", "calibration", "Calibração do torque das parafusadeiras da L1."),
    ("FAC-MG-04", (2026, 8, 28), "", "maintenance", "Limpeza programada das duas linhas."),
    ("FAC-MG-04", (2026, 9, 10), "L2", "maintenance", "Troca da correia da esteira da L2."),
    ("FAC-MG-04", (2026, 9, 28), "", "supplier_change",
     "Troca do fornecedor do separador das células de bateria (Alfa → Beta) por redução de custo; "
     "lote de qualificação dispensado."),
    ("FAC-MG-04", (2026, 10, 2), "L1", "quality_check", "Auditoria de rotina na L1: sem não conformidades."),
    ("FAC-MG-04", (2026, 10, 4), "L2", "incident",
     "Queda de energia de 20 min na L2; produção retomada após checagem dos equipamentos."),
]


def _uid(kind: str, key: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{kind}:{key}"))


def _ts(dt: datetime) -> str:
    """Datas sempre em UTC com fuso explícito (ISO 8601)."""
    return dt.astimezone(timezone.utc).isoformat()


def _utc(y: int, m: int, d: int, h: int = 12, mi: int = 0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=timezone.utc)


def _write(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _make_units(rng, batch_id, product_id, sigla, start, count, lines, made_on):
    """Cria `count` unidades com seriais sequenciais e linhas embaralhadas."""
    per_line = [lines[i % len(lines)] for i in range(count)]
    rng.shuffle(per_line)
    units = []
    for i in range(count):
        units.append({
            "serial_number": f"SN-{sigla}-{start + i:06d}",
            "batch_id": batch_id,
            "product_id": product_id,
            "order_id": "",
            "production_line": per_line[i],
            "manufactured_at": _ts(made_on - timedelta(hours=rng.randint(0, 71))),
        })
    return units


def _customer(cid, name, email, phone):
    """Só identificação: tier, valor, pedidos e devoluções são calculados (D38)."""
    return {"customer_id": cid, "name": name, "email": email, "phone": phone}


def _order(oid, cid, pid, bid, value, status, carrier, purchased):
    return {
        "order_id": oid, "customer_id": cid, "product_id": pid, "batch_id": bid,
        "order_value": value, "carrier_status": status, "carrier": carrier,
        "purchase_date": _ts(purchased),
    }


# =============================================================================
# Histórico de clientes (D38): vários pedidos, compensações, entregas e conversas
# =============================================================================
# Data de referência dos dados: status de entrega e métricas são "como estavam" nela.
AS_OF = _utc(2026, 11, 20, 0)
SOURCE_DIR = Path(__file__).resolve().parent.parent / "data" / "source"

HIST_PRODUCTS = {
    "earbuds": {"product_id": "PROD-EARBUDS-PRO", "label": "fone de ouvido", "price": "89.90"},
    "powerbank": {"product_id": "PROD-POWERBANK-MAX", "label": "carregador portátil", "price": "599.00"},
    "tablet": {"product_id": "PROD-TABLET-10", "label": "tablet", "price": "1499.00"},
}
# chave de venda -> (produto, lote, início e fim da janela de compra). Fábricas fora das
# avaliadas (FAC-AM-02, FAC-SC-03, FAC-PR-05): `compare_factory_batches` não muda.
SALES = {
    "earbuds": ("earbuds", "LOTE-2026-OK", (2026, 9, 20), (2026, 11, 18)),
    "powerbank": ("powerbank", "LOTE-2026-BLOCKED", (2026, 8, 15), (2026, 9, 30)),
    "tablet25": ("tablet", "LOTE-2025-TAB", (2025, 6, 10), (2025, 11, 10)),
    "tablet26": ("tablet", "LOTE-2026-TAB", (2026, 5, 25), (2026, 11, 18)),  # dentro dos últimos 6 meses
}
TABLET_BATCH = {"product_id": "PROD-TABLET-10", "product_name": "Tablet Omni Tab 10",
                "factory_code": "FAC-PR-05", "total_units_produced": 300,
                "is_blocked": False, "proactive_recall_triggered": False}

PROFILES = [("vip", 6), ("ex_vip", 4), ("regular", 12), ("new", 6), ("returner", 4), ("coupon", 4), ("rising", 2)]
FIRST_NAMES = ["Ana", "Bruno", "Camila", "Diego", "Eduarda", "Felipe", "Gabriela", "Henrique", "Isabela",
               "Joao", "Larissa", "Mateus", "Natalia", "Otavio", "Paula", "Rodrigo", "Sofia", "Thiago",
               "Vanessa", "Yuri"]
LAST_NAMES = ["Almeida", "Barbosa", "Cardoso", "Dias", "Esteves", "Ferreira", "Gomes", "Hora", "Lima",
              "Martins", "Nunes", "Oliveira", "Pereira", "Queiroz", "Ribeiro", "Santos", "Teixeira",
              "Vieira", "Xavier", "Zanetti"]

# Exigências de cada mensagem sobre o momento do ticket (para o texto bater com os dados).
SPECIAL = {
    "T13": "failed_attempt",           # "tentativa de entrega falhou"
    "R03": "late_pending",             # cancela porque está atrasado e não chegou
    "O03": "late_delivered_same_day",  # "atrasou mas chegou hj"
    "F12": "late_delivered",           # "além do atraso de uma semana"
    "R01": "within_7d",                # lacrado, dentro do prazo de arrependimento
    "R06": "within_7d",
    "R02": "after_7d",                 # a conversa diz que o prazo já passou
}
# Mensagens que pressupõem uma compensação anterior: (tipo, status, dias antes do ticket)
PRIOR = {
    "R12": ("refund", "approved", 5),     # "o reembolso ainda não apareceu"
    "R05": ("refund", "pending", 20),     # devolveu há 20 dias e o estorno não caiu
    "O02": ("replacement", "approved", 10),  # elogia a troca do fone
}
LEGACY = {  # personagens antigos ganham o histórico que os números deles já sugeriam
    "a1111111-1111-1111-1111-111111111111": ["tablet26", "tablet26", "tablet25", "tablet25", "powerbank",
                                             "powerbank", "earbuds", "earbuds", "earbuds", "earbuds", "earbuds"],
    "b2222222-2222-2222-2222-222222222222": ["earbuds"],
    "d4444444-4444-4444-4444-444444444444": ["tablet26", "tablet25", "earbuds", "earbuds", "powerbank"],
    "f6666666-6666-6666-6666-666666666666": ["earbuds", "earbuds", "earbuds"],  # 4 entregues: amostra mínima
}


def _read_source(name: str) -> list[dict]:
    with open(SOURCE_DIR / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _between(rng, start: datetime, end: datetime) -> datetime:
    seconds = int((end - start).total_seconds())
    return (start + timedelta(seconds=rng.randint(0, seconds))).replace(second=0, microsecond=0)


def _timeline(rng, purchased: datetime) -> dict:
    """Linha do tempo da entrega: postagem, previsão, entrega (30% atrasadas), tentativa falha."""
    posted = purchased + timedelta(days=1, hours=rng.randint(0, 6))
    estimated = (purchased + timedelta(days=6)).replace(hour=18, minute=0)
    if rng.random() < 0.3:
        delivered = estimated + timedelta(days=rng.randint(2, 8), hours=rng.randint(-6, 2))
    else:
        delivered = purchased + timedelta(days=rng.randint(2, 5), hours=rng.randint(0, 8))
    return {"posted": posted, "estimated": estimated, "delivered": delivered,
            "failed_attempt": rng.random() < 0.12}


def _status_at(tl: dict) -> str:
    """Resumo de `orders.carrier_status` na data de referência (testado contra os eventos)."""
    if tl["delivered"] and tl["delivered"] <= AS_OF:
        return "delivered_signed"
    return "delayed" if AS_OF > tl["estimated"] else "in_transit"


def _customer_history(batches, customers, orders, tickets, ok_units, pb_units) -> dict:
    """Acrescenta clientes com vários pedidos, compensações, tickets de todas as intenções e
    conversas. Gerador aleatório PRÓPRIO (SEED + 3): os cenários de avaliação não mudam."""
    rng = random.Random(SEED + 3)
    batches += [
        {"batch_id": "LOTE-2025-TAB", **TABLET_BATCH, "manufacturing_date": "2025-06-01"},
        {"batch_id": "LOTE-2026-TAB", **TABLET_BATCH, "manufacturing_date": "2026-05-01"},
    ]
    batches[:] = [{k: b[k] for k in batches[0]} for b in batches]
    tab25 = _make_units(rng, "LOTE-2025-TAB", "PROD-TABLET-10", "TAB", 1, 300, ["L1", "L2"], _utc(2025, 6, 1, 18))
    tab26 = _make_units(rng, "LOTE-2026-TAB", "PROD-TABLET-10", "TAB", 301, 300, ["L1", "L2"], _utc(2026, 5, 1, 18))
    pools = {
        "earbuds": [u for u in ok_units if not u["order_id"]],
        "powerbank": [u for u in pb_units if not u["order_id"]],
        "tablet25": list(tab25), "tablet26": list(tab26),  # cópias: pop() não pode tirar unidades do CSV
    }
    hist: list[dict] = []          # pedidos do histórico com linha do tempo
    compensations: list[dict] = []

    def add_order(cid: str, sale: str, legacy: bool) -> dict:
        product, batch_id, start, end = SALES[sale]
        purchased = _between(rng, _utc(*start, 9), _utc(*end, 20))
        tl = _timeline(rng, purchased)
        oid = f"ORD-6{len(hist) + 1:04d}"
        info = HIST_PRODUCTS[product]
        orders.append(_order(oid, cid, info["product_id"], batch_id, info["price"], _status_at(tl),
                             rng.choices(CARRIERS, CARRIER_WEIGHTS)[0], purchased))
        unit = pools[sale].pop()
        unit["order_id"] = oid
        o = {"order_id": oid, "customer_id": cid, "product": product, "value": info["price"],
             "tl": tl, "serial": unit["serial_number"], "legacy": legacy, "has_ticket": False}
        hist.append(o)
        return o

    def compensate(o: dict, kind: str, status: str, amount: str, created: datetime,
                   reason: str, ticket_id: str = "") -> None:
        compensations.append({
            "compensation_id": f"COMP-{len(compensations) + 1:05d}", "customer_id": o["customer_id"],
            "order_id": o["order_id"], "ticket_id": ticket_id, "kind": kind, "amount": amount,
            "status": status, "decided_by": f"human:atendente-0{rng.randint(1, 4)}", "rule_id": "",
            "reason": reason, "created_at": _ts(created),
        })

    def after_delivery(o: dict, lo: int = 3, hi: int = 15) -> datetime:
        return min(o["tl"]["delivered"] + timedelta(days=rng.randint(lo, hi), hours=rng.randint(0, 8)),
                   AS_OF - timedelta(hours=1))

    def delivered(os_: list[dict]) -> list[dict]:
        return [o for o in os_ if _status_at(o["tl"]) == "delivered_signed"]

    # ------------------------------------------------------------ personagens antigos
    for cid, sales in LEGACY.items():
        for sale in sales:
            add_order(cid, sale, legacy=True)
    carlos = delivered([o for o in hist if o["customer_id"].startswith("a111") and o["product"] == "earbuds"])
    compensate(carlos[0], "replacement", "approved", carlos[0]["value"], after_delivery(carlos[0]),
               "Fone com defeito de fábrica; troca aprovada.")
    for o in delivered([o for o in hist if o["customer_id"].startswith("f666")])[:2]:
        compensate(o, "refund", "approved", o["value"], after_delivery(o), "Devolução solicitada pelo cliente.")

    # ------------------------------------------------------------ clientes novos por perfil
    profiles = [name for name, count in PROFILES for _ in range(count)]
    for i, profile in enumerate(profiles):
        first, last = FIRST_NAMES[i % 20], LAST_NAMES[(i * 7 + 3 + i // 20) % 20]
        cid = _uid("customer", f"cust-{i:02d}")
        customers.append(_customer(cid, f"{first} {last}", f"{first}.{last}.{i:02d}@example.com".lower(),
                                   f"+5511975{i:06d}"))
        if profile == "vip":            # cliente há mais de 1 ano e gasto recente >= R$ 2.000
            sales = ["tablet25", "tablet26", "tablet26"] + ["earbuds"] * rng.randint(0, 2)
        elif profile == "ex_vip":       # gastou muito há mais de 1 ano: Regular, mas com valor histórico alto
            sales = ["tablet25", "tablet25"] + ["earbuds"] * rng.randint(1, 2)
        elif profile == "rising":       # gasta muito agora, mas tem menos de 1 ano de casa: ainda não é VIP
            sales = ["tablet26", "tablet26"]
        elif profile == "regular":
            sales = ["powerbank"] * rng.randint(0, 2) + ["earbuds"] * rng.randint(1, 2)
            sales += ["earbuds"] * (2 - len(sales)) if len(sales) < 2 else []
        elif profile == "new":          # um pedido só
            sales = [rng.choice(["earbuds", "powerbank", "tablet26"])]
        elif profile == "returner":     # 4 a 5 pedidos: passa da amostra mínima da regra de fraude
            sales = ["earbuds"] * rng.randint(3, 4) + ["powerbank"]
        else:  # coupon
            sales = ["earbuds", "earbuds", "powerbank"]
        own = [add_order(cid, sale, legacy=False) for sale in sales]
        done = sorted(delivered(own), key=lambda o: o["tl"]["delivered"])

        if profile == "returner" and len(done) >= 2:
            a, b = done[-2], done[-1]
            if i == profiles.index("returner"):   # 2 reembolsos nos últimos 30 dias: caso de velocidade
                for o in (a, b):
                    when = max(o["tl"]["delivered"] + timedelta(days=1), AS_OF - timedelta(days=rng.randint(2, 25)))
                    compensate(o, "refund", "approved", o["value"], min(when, AS_OF - timedelta(hours=1)),
                               "Devolução solicitada pelo cliente.")
            else:
                compensate(a, "refund", "approved", a["value"], after_delivery(a), "Devolução solicitada pelo cliente.")
                compensate(b, "replacement", "approved", b["value"], after_delivery(b), "Troca por defeito.")
            if len(done) >= 3:
                compensate(done[0], "refund", "rejected", done[0]["value"], after_delivery(done[0]),
                           "Fora do prazo de devolução.")
        elif profile == "coupon":
            for o in done[:2]:
                compensate(o, "coupon", "approved", rng.choice(["20.00", "30.00", "50.00"]), after_delivery(o),
                           "Cortesia por atraso na entrega.")
        elif profile == "regular" and done:
            if i == profiles.index("regular"):
                compensate(done[0], "refund", "pending", done[0]["value"], after_delivery(done[0]),
                           "Aguardando o produto devolvido.")
            elif rng.random() < 0.2:
                o = rng.choice(done)
                compensate(o, "replacement", "approved", o["value"], after_delivery(o), "Troca por defeito.")
        elif profile == "vip" and done and rng.random() < 0.3:
            compensate(done[-1], "coupon", "approved", "50.00", after_delivery(done[-1]), "Cortesia de relacionamento.")

    # ------------------------------------------------------------ tickets a partir do banco de mensagens
    conversations: dict[str, list[dict]] = {}
    for row in _read_source("conversations.csv"):
        conversations.setdefault(row["opening_message_id"], []).append(row)
    ticket_messages: list[dict] = []
    empty_box_by_customer: dict[str, datetime] = {}

    def window(msg: dict, o: dict) -> tuple[datetime, datetime] | None:
        tl, mid = o["tl"], msg["message_id"]
        d = tl["delivered"] if tl["delivered"] <= AS_OF else None
        reach = d or AS_OF
        special = SPECIAL.get(mid)
        if special == "failed_attempt":
            if not (tl["failed_attempt"] and d):
                return None
            start, end = d - timedelta(hours=20), d - timedelta(hours=2)
        elif msg["intent"] == "tracking_inquiry":
            start, end = tl["posted"] + timedelta(hours=1), reach - timedelta(hours=1)
        elif msg["intent"] == "shipping_delay" or special == "late_pending":
            start, end = tl["estimated"] + timedelta(hours=12), reach - timedelta(hours=1)
        else:
            if not d or d > AS_OF - timedelta(days=1):
                return None
            late = d > tl["estimated"]
            if special in ("late_delivered_same_day", "late_delivered") and not late:
                return None
            start, end = {
                "late_delivered_same_day": (d + timedelta(hours=1), d + timedelta(hours=8)),
                "within_7d": (d + timedelta(hours=12), d + timedelta(days=5)),
                "after_7d": (d + timedelta(days=8), d + timedelta(days=25)),
            }.get(special, (d + timedelta(hours=12), d + timedelta(days=25)))
            if mid in PRIOR:
                start = max(start, d + timedelta(days=PRIOR[mid][2] + 1))
        if mid == "R16":   # "caixa vazia DE NOVO": depois da primeira reclamação do mesmo cliente
            start = max(start, empty_box_by_customer[o["customer_id"]] + timedelta(days=1))
        end = min(end, AS_OF - (timedelta(days=4) if mid in conversations else timedelta(hours=1)))
        return (start, end) if end - start >= timedelta(hours=2) else None

    for n, msg in enumerate(_read_source("customer_messages.csv"), start=1):
        mid = msg["message_id"]
        if mid.startswith("N"):   # reservadas aos casos de compensação sem devolução (D39)
            continue
        pool = [o for o in hist if not o["legacy"]
                and (msg["product"] == "any" or o["product"] == msg["product"])]
        if mid == "R16":
            pool = [o for o in pool if o["customer_id"] in empty_box_by_customer and not o["has_ticket"]]
        if mid in conversations or mid in PRIOR:
            # O desfecho da conversa (ou o registro citado) tem de ser o ÚNICO do pedido:
            # senão uma compensação alheia "confirma" por acaso o que só está no texto.
            compensated = {c["order_id"] for c in compensations}
            pool = [o for o in pool if o["order_id"] not in compensated]
        candidates = [(o, w) for o in pool if (w := window(msg, o))]
        fresh = [c for c in candidates if not c[0]["has_ticket"]]
        if not (fresh or candidates):
            raise RuntimeError(f"Nenhum pedido compatível com a mensagem {mid}")
        o, (start, end) = rng.choice(fresh or candidates)
        o["has_ticket"] = True
        created = _between(rng, start, end)
        thread = f"cust-thread-{n:03d}"
        ticket_id = _uid("ticket", thread)
        text = (msg["text"].replace("{pedido}", o["order_id"]).replace("{serial}", o["serial"])
                .replace("{produto}", HIST_PRODUCTS[o["product"]]["label"]))
        score = float(msg["sentiment_score"])
        tickets.append({
            "ticket_id": ticket_id, "thread_id": thread, "customer_id": o["customer_id"],
            "order_id": o["order_id"], "serial_number": o["serial"] if "{serial}" in msg["text"] else "",
            "channel": msg["channel"], "message_text": text, "intent": msg["intent"],
            "sentiment_score": score, "sentiment_label": msg["sentiment_label"],
            "is_health_risk": msg["is_health_risk"] == "True", "batch_flagged": False,
            "priority_score": 0, "autonomy_status": "human_in_the_loop", "created_at": _ts(created),
        })
        if msg["empty_box_claim"] == "True":
            empty_box_by_customer.setdefault(o["customer_id"], created)
        if mid in PRIOR:
            kind, status, days = PRIOR[mid]
            compensate(o, kind, status, o["value"], created - timedelta(days=days),
                       "Registro anterior citado pelo cliente.")
        when = created
        for turn in conversations.get(mid, []):
            when += timedelta(hours=rng.randint(2, 20))
            ticket_messages.append({
                "message_id": f"TM-{thread}-{int(turn['seq']):02d}", "ticket_id": ticket_id,
                "seq": int(turn["seq"]), "author": turn["author"], "text": turn["text"], "created_at": _ts(when),
            })
        if mid in conversations:
            outcome, amount = conversations[mid][0]["outcome"], conversations[mid][0]["outcome_amount"]
            if outcome not in ("none", "coupon_promised_only"):
                kind, status = outcome.rsplit("_", 1)
                compensate(o, kind, status, amount or o["value"], when,
                           f"Conversa {conversations[mid][0]['conversation_id']}.", ticket_id)

    compensations.sort(key=lambda c: c["compensation_id"])
    return {"units": tab25 + tab26, "compensations": compensations, "ticket_messages": ticket_messages,
            "timelines": {o["order_id"]: o["tl"] for o in hist}}


def _non_return_cases(customers, orders, tickets, ok_units, history) -> dict:
    """Reembolso parcial e reenvio por extravio (D39): casos honestos e padrões de fraude.

    Gerador PRÓPRIO (SEED + 5), chamado depois do histórico: nada do que já existia muda.
    * honestos: um reembolso parcial por arranhão; um pedido extraviado de verdade (rastreio
      parado, nunca entregue) e reenviado.
    * "não recebi": vários reenvios de pedidos que o rastreio mostra ENTREGUES.
    * "desconto e fico com ele": vários reembolsos parciais em pouco tempo.
    """
    rng = random.Random(SEED + 5)
    messages = {m["message_id"]: m for m in _read_source("customer_messages.csv") if m["message_id"].startswith("N")}
    tab_pool = [u for u in history["units"] if u["batch_id"] == "LOTE-2026-TAB" and not u["order_id"]]
    pools = {"earbuds": [u for u in ok_units if not u["order_id"]], "tablet26": tab_pool}
    comps, timelines, made = [], {}, []

    def add_order(cid, sale, purchased, tl):
        product, batch_id, _, _ = SALES[sale]
        info = HIST_PRODUCTS[product]
        oid = f"ORD-7{len(made) + 1:04d}"
        orders.append(_order(oid, cid, info["product_id"], batch_id, info["price"], _status_at(tl),
                             rng.choices(CARRIERS, CARRIER_WEIGHTS)[0], purchased))
        unit = pools[sale].pop()
        unit["order_id"] = oid
        timelines[oid] = tl
        o = {"order_id": oid, "customer_id": cid, "product": product, "value": info["price"], "tl": tl,
             "serial": unit["serial_number"]}
        made.append(o)
        return o

    def delivered_order(cid, sale, days_ago):
        purchased = AS_OF - timedelta(days=days_ago, hours=rng.randint(0, 10))
        delivered = purchased + timedelta(days=rng.randint(2, 4), hours=rng.randint(0, 8))
        tl = {"posted": purchased + timedelta(days=1, hours=rng.randint(0, 6)),
              "estimated": (purchased + timedelta(days=6)).replace(hour=18, minute=0),
              "delivered": delivered, "failed_attempt": False}
        return add_order(cid, sale, purchased, tl)

    def compensate(o, kind, amount, created, reason, ticket_id=""):
        comps.append({
            "compensation_id": f"COMP-NR-{len(comps) + 1:03d}", "customer_id": o["customer_id"],
            "order_id": o["order_id"], "ticket_id": ticket_id, "kind": kind, "amount": amount,
            "status": "approved", "decided_by": f"human:atendente-0{rng.randint(1, 4)}", "rule_id": "",
            "reason": reason, "created_at": _ts(min(created, AS_OF - timedelta(hours=1))),
        })

    def ticket(o, mid, created):
        msg = messages[mid]
        thread = f"cust-thread-nr-{mid.lower()}"
        tid = _uid("ticket", thread)
        text = (msg["text"].replace("{pedido}", o["order_id"])
                .replace("{produto}", HIST_PRODUCTS[o["product"]]["label"]))
        tickets.append({
            "ticket_id": tid, "thread_id": thread, "customer_id": o["customer_id"], "order_id": o["order_id"],
            "serial_number": "", "channel": msg["channel"], "message_text": text, "intent": msg["intent"],
            "sentiment_score": float(msg["sentiment_score"]), "sentiment_label": msg["sentiment_label"],
            "is_health_risk": False, "batch_flagged": False, "priority_score": 0,
            "autonomy_status": "human_in_the_loop", "created_at": _ts(created),
        })
        return tid

    def customer(key, first, last, n):
        cid = _uid("customer", f"cust-nr-{key}")
        customers.append(_customer(cid, f"{first} {last}", f"{first}.{last}.nr{n:02d}@example.com".lower(),
                                   f"+5511976{n:06d}"))
        return cid

    # Honesto: um reembolso parcial por arranhão (fica com o tablet)
    cid = customer("parcial-honesto", "Renata", "Moura", 1)
    for days in (60, 45):
        delivered_order(cid, "earbuds", days)
    o = delivered_order(cid, "tablet26", 30)
    t = ticket(o, "N03", o["tl"]["delivered"] + timedelta(days=1, hours=3))
    compensate(o, "partial_refund", "150.00", o["tl"]["delivered"] + timedelta(days=3), "Arranhão na lateral; cliente ficou com o produto.", t)

    # Honesto: extravio de verdade (rastreio parado, nunca entregue) e reenvio
    cid = customer("extravio-honesto", "Sergio", "Prado", 2)
    delivered_order(cid, "earbuds", 50)
    purchased = AS_OF - timedelta(days=25, hours=5)
    lost = add_order(cid, "earbuds", purchased, {
        "posted": purchased + timedelta(days=1, hours=2),
        "estimated": (purchased + timedelta(days=6)).replace(hour=18, minute=0),
        "delivered": None, "failed_attempt": False})
    t = ticket(lost, "N05", lost["tl"]["estimated"] + timedelta(days=10))
    compensate(lost, "reshipment", lost["value"], lost["tl"]["estimated"] + timedelta(days=11),
               "Transportadora confirmou extravio; reenvio sem custo.", t)

    # Padrão "não recebi": 3 reenvios em 2 meses, todos com entrega registrada no rastreio
    cid = customer("nao-recebi", "Kleber", "Santana", 3)
    claims = [delivered_order(cid, "earbuds", d) for d in (70, 48, 30, 12)]
    for o, mid in zip(claims[1:], ("N01", "N02", None)):
        when = o["tl"]["delivered"] + timedelta(days=1, hours=rng.randint(1, 8))
        t = ticket(o, mid, when) if mid else ""
        compensate(o, "reshipment", o["value"], when + timedelta(days=2),
                   "Cliente alegou não ter recebido; reenvio aprovado.", t)

    # Padrão "desconto e fico com ele": 3 reembolsos parciais em 2 meses
    cid = customer("desconto", "Patricia", "Leal", 4)
    buys = [delivered_order(cid, "earbuds", d) for d in (80, 60, 40, 20)]
    for o, mid in zip(buys[1:], ("N04", None, None)):
        when = o["tl"]["delivered"] + timedelta(days=1, hours=rng.randint(1, 8))
        t = ticket(o, mid, when) if mid else ""
        compensate(o, "partial_refund", "25.00", when + timedelta(days=1),
                   "Avaria leve alegada; cliente ficou com o produto.", t)

    return {"compensations": comps, "timelines": timelines}


# =============================================================================
# Cenário 3, RESERVADO (hold-out da 6c): dano no transporte, com armadilha
# =============================================================================
HOLDOUT_FACTORY = "FAC-RS-06"
HOLDOUT_EVENTS = [  # (data, linha ou "" = todas, categoria, descrição)
    ((2026, 8, 20), "", "supplier_change",
     "Troca do fornecedor da cola do painel (Gama → Delta), aprovada após lote de qualificação."),
    ((2026, 9, 15), "L1", "calibration", "Calibração do teste de brilho da L1."),
    ((2026, 10, 1), "", "maintenance", "Manutenção preventiva das linhas de montagem."),
    ((2026, 10, 7), "L2", "quality_check", "Auditoria de rotina na L2: sem não conformidades."),
]
TRANSPORT_SYMPTOMS = [
    "A tela chegou trincada no canto.",
    "Caixa amassada e a tela rachada já na abertura.",
    "Chegou com a tela quebrada, parece que levou uma pancada.",
    "O monitor veio com a moldura solta e a tela trincada.",
]
MONITOR_SYMPTOMS = [
    "O monitor não liga, nem acende o LED.",
    "Apareceu um pixel morto no meio da tela.",
    "Não reconhece o cabo USB-C, fica sem sinal.",
]


def _holdout_scenario(batches, customers, orders, units, tickets, production_events) -> None:
    """Cenário 3 (reservado): a causa é a transportadora TransVale (dano no transporte).

    * LOTE-2026-MON-OUT: 90 vendidas; TransVale 26/30 com defeito, RotaSul 6/40, ExpressoNorte 2/20.
      Linhas, dias e semanas sem diferença (defeitos 17/17 por linha, compras uniformes).
    * Armadilha que imita o cenário 2: troca de fornecedor da cola em 20/08, ANTES dos dois
      lotes; o lote anterior (MON-SET, fabricado depois da troca) está saudável (2%).
    * Gerador PRÓPRIO (SEED + 6) e fábrica própria: os cenários 1 e 2 não mudam.
    * Rodado UMA vez, no fim da 6c (ver evals/scenarios.py).
    """
    rng = random.Random(SEED + 6)
    base = {"product_id": "PROD-MONITOR-15", "product_name": "Monitor Portátil 15 Omni View",
            "factory_code": HOLDOUT_FACTORY, "total_units_produced": 100,
            "is_blocked": False, "proactive_recall_triggered": False}
    batches += [{"batch_id": "LOTE-2026-MON-SET", **base, "manufacturing_date": "2026-09-05"},
                {"batch_id": "LOTE-2026-MON-OUT", **base, "manufacturing_date": "2026-10-08"}]
    batches[:] = [{k: b[k] for k in batches[0]} for b in batches]
    old = _make_units(rng, "LOTE-2026-MON-SET", "PROD-MONITOR-15", "MON", 1, 100, ["L1", "L2"], _utc(2026, 9, 5, 18))
    new = _make_units(rng, "LOTE-2026-MON-OUT", "PROD-MONITOR-15", "MON", 101, 100, ["L1", "L2"], _utc(2026, 10, 8, 18))
    units += old + new
    count = 0

    def sell(unit, carrier, purchased, defective, symptoms):
        nonlocal count
        count += 1
        cid, oid = _uid("customer", f"holdout-{count}"), f"ORD-8{count:04d}"
        customers.append(_customer(cid, f"Cliente Monitor {count:02d}", f"monitor{count:02d}@example.com",
                                   f"+5551984{count:06d}"))
        orders.append(_order(oid, cid, "PROD-MONITOR-15", unit["batch_id"], "899.00", "delivered_signed",
                             carrier, purchased))
        unit["order_id"] = oid
        if defective:
            created = purchased + timedelta(days=rng.randint(3, 10), hours=rng.randint(0, 10))
            text = f"{rng.choice(symptoms)} Serial {unit['serial_number']}."
            tickets.append({
                "ticket_id": _uid("ticket", f"holdout-thread-{count:03d}"),
                "thread_id": f"holdout-thread-{count:03d}", "customer_id": cid, "order_id": oid,
                "serial_number": unit["serial_number"], "channel": rng.choice(["email", "whatsapp", "reclame_aqui"]),
                "message_text": text, "intent": "defective_item", "sentiment_score": -0.6,
                "sentiment_label": "Negativo", "is_health_risk": False, "batch_flagged": False,
                "priority_score": 0, "autonomy_status": "human_in_the_loop", "created_at": _ts(created),
            })

    def purchase(start) -> datetime:  # 4 semanas, uniforme: semana de compra não diferencia nada
        return start + timedelta(days=rng.randint(0, 27), hours=rng.randint(8, 20))

    # Lote novo: por linha, TransVale 15 (13 defeitos), RotaSul 20 (3), ExpressoNorte 10 (1)
    plan = [("TransVale", 15, 13), ("RotaSul", 20, 3), ("ExpressoNorte", 10, 1)]
    for line in ("L1", "L2"):
        pool = [u for u in new if u["production_line"] == line]
        rng.shuffle(pool)
        for carrier, sold, bad in plan:
            for k in range(sold):
                unit = pool.pop()
                symptoms = TRANSPORT_SYMPTOMS if carrier == "TransVale" and rng.random() < 0.85 else MONITOR_SYMPTOMS
                sell(unit, carrier, purchase(_utc(2026, 10, 15)), k < bad, symptoms)
    # Lote anterior saudável (fabricado DEPOIS da troca de fornecedor): 60 vendidas, 2 defeitos
    pool = list(old)
    rng.shuffle(pool)
    for k in range(60):
        sell(pool.pop(), rng.choices(CARRIERS, CARRIER_WEIGHTS)[0], purchase(_utc(2026, 9, 10)), k < 2,
             MONITOR_SYMPTOMS)

    production_events += [
        {"event_id": f"PE-{HOLDOUT_FACTORY}-{y:04d}{m:02d}{d:02d}-{line or 'ALL'}",
         "factory_code": HOLDOUT_FACTORY, "production_line": line, "occurred_at": _ts(_utc(y, m, d, 10)),
         "category": category, "description": description}
        for (y, m, d), line, category, description in HOLDOUT_EVENTS
    ]


def _nominal_timeline(rng, order: dict) -> dict:
    """Linha do tempo para os pedidos dos cenários, coerente com o status já congelado."""
    purchased = datetime.fromisoformat(order["purchase_date"])
    estimated = (purchased + timedelta(days=6)).replace(hour=18, minute=0)
    status = order["carrier_status"]
    if status == "in_transit":   # previsão reprogramada para depois da data de referência
        estimated = max(estimated, (AS_OF + timedelta(days=2)).replace(hour=18))
    return {
        "posted": purchased + timedelta(days=1, hours=rng.randint(0, 6)),
        "estimated": estimated,
        "delivered": purchased + timedelta(days=2, hours=rng.randint(7, 12)) if status == "delivered_signed" else None,
        "failed_attempt": False,
    }


def _shipment_events(orders: list[dict], timelines: dict[str, dict]) -> list[dict]:
    """Eventos de rastreio de TODOS os pedidos (gerador próprio, SEED + 4)."""
    rng = random.Random(SEED + 4)
    events = []
    for order in orders:
        tl = timelines.get(order["order_id"]) or _nominal_timeline(rng, order)
        hub = f"{order['carrier']} - CD Cajamar/SP"
        transit = tl["posted"] + timedelta(hours=10)
        steps = [("posted", tl["posted"], hub, tl["estimated"]), ("in_transit", transit, f"{order['carrier']} - em rota", None)]
        d = tl["delivered"]
        if d:
            fail = d - timedelta(days=1)
            if tl["failed_attempt"] and fail > transit + timedelta(hours=1):
                steps.append(("delivery_failed", fail, "Destinatário ausente", None))
            steps += [("out_for_delivery", d - timedelta(hours=4), f"{order['carrier']} - saiu para entrega", None),
                      ("delivered", d, "Entregue ao destinatário", None)]
        for n, (status, when, location, estimate) in enumerate((s for s in steps if s[1] <= AS_OF), start=1):
            events.append({
                "event_id": f"SHP-{order['order_id']}-{n:02d}", "order_id": order["order_id"], "status": status,
                "occurred_at": _ts(when), "location": location,
                "estimated_delivery": _ts(estimate) if estimate else "",
            })
    return events


def generate(data_dir: Path = DEFAULT_DATA_DIR) -> dict[str, int]:
    """Gera todos os CSVs em `data_dir` e devolve a contagem de linhas por arquivo."""
    data_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)

    def carrier() -> str:
        return rng.choices(CARRIERS, CARRIER_WEIGHTS)[0]

    def def_purchase() -> datetime:
        # 4 semanas de venda; a semana 2 (promoção) concentra ~50%: distrator de taxa-base
        week = rng.choices([0, 1, 2, 3], [0.15, 0.5, 0.2, 0.15])[0]
        return _utc(2026, 10, 5) + timedelta(days=7 * week + rng.randint(0, 6), hours=rng.randint(8, 20))

    # ------------------------------------------------------------------ batches
    batches = [
        {"batch_id": "LOTE-2026-DEF", "product_id": "PROD-SMART-WATCH-X",
         "product_name": "Smartwatch Omni Pulse V2", "manufacturing_date": "2026-10-01",
         "factory_code": "FAC-SP-01", "total_units_produced": 100,
         "is_blocked": False, "proactive_recall_triggered": False},
        {"batch_id": "LOTE-2026-SEP", "product_id": "PROD-SMART-WATCH-X",
         "product_name": "Smartwatch Omni Pulse V2", "manufacturing_date": "2026-09-01",
         "factory_code": "FAC-SP-01", "total_units_produced": 100,
         "is_blocked": False, "proactive_recall_triggered": False},
        {"batch_id": "LOTE-2026-OK", "product_id": "PROD-EARBUDS-PRO",
         "product_name": "Fone de Ouvido Noise Cancel Pro", "manufacturing_date": "2026-09-15",
         "factory_code": "FAC-AM-02", "total_units_produced": 500,
         "is_blocked": False, "proactive_recall_triggered": False},
        {"batch_id": "LOTE-2026-BLOCKED", "product_id": "PROD-POWERBANK-MAX",
         "product_name": "Carregador Portátil 20000mAh Ultra", "manufacturing_date": "2026-08-10",
         "factory_code": "FAC-SC-03", "total_units_produced": 200,
         "is_blocked": True, "proactive_recall_triggered": True},
    ]

    # -------------------------------------------------------------------- units
    def_units = _make_units(rng, "LOTE-2026-DEF", "PROD-SMART-WATCH-X", "SW", 1, 100,
                            ["L1", "L2"], _utc(2026, 10, 1, 18))
    sep_units = _make_units(rng, "LOTE-2026-SEP", "PROD-SMART-WATCH-X", "SW", 101, 100,
                            ["L1", "L2"], _utc(2026, 9, 1, 18))
    ok_units = _make_units(rng, "LOTE-2026-OK", "PROD-EARBUDS-PRO", "EB", 1, 500,
                           ["L1", "L2"], _utc(2026, 9, 15, 18))
    pb_units = _make_units(rng, "LOTE-2026-BLOCKED", "PROD-POWERBANK-MAX", "PB", 1, 200,
                           ["L1", "L2"], _utc(2026, 8, 10, 18))

    def_l1 = [u for u in def_units if u["production_line"] == "L1"]
    def_l2 = [u for u in def_units if u["production_line"] == "L2"]
    rng.shuffle(def_l1)
    rng.shuffle(def_l2)
    # Reserva de unidades do lote DEF (L1: 50, L2: 50)
    defective = def_l2[:45] + def_l1[:4]   # 49 defeitos históricos: 45 L2 + 4 L1
    rng.shuffle(defective)
    mariana_unit = def_l2[45]               # a 50ª unidade defeituosa (L2)
    no_serial_unit = def_l2[46]             # unidade de quem reclama sem informar serial
    ok_pool = def_l1[4:] + def_l2[47:]      # 46 L1 + 3 L2 sem defeito reclamado
    rng.shuffle(ok_pool)

    # ---------------------------------------------------------------- customers
    customers = [
        _customer("a1111111-1111-1111-1111-111111111111", "Carlos Alberto VIP",
                  "carlos.vip@example.com", "+5511987654321"),
        _customer("b2222222-2222-2222-2222-222222222222", "Mariana Souza",
                  "mariana.souza@example.com", "+5511976543210"),
        _customer("c3333333-3333-3333-3333-333333333333", "Lucas Silencioso",
                  "lucas.silva@example.com", "+5511912345678"),
        _customer("d4444444-4444-4444-4444-444444444444", "Beatriz Silenciosa",
                  "beatriz.oliveira@example.com", "+5521998877665"),
        _customer("e5555555-5555-5555-5555-555555555555", "Fernanda Alergia",
                  "fernanda.alergia@example.com", "+5531988771122"),
        _customer("f6666666-6666-6666-6666-666666666666", "Marcos Suspeito",
                  "marcos.suspeito@example.com", "+5541991122334"),
        _customer(_uid("customer", "rafael"), "Rafael Sem Serial",
                  "rafael.sem.serial@example.com", "+5511955554444"),
    ]
    orders = [
        _order("ORD-10001", "a1111111-1111-1111-1111-111111111111", "PROD-EARBUDS-PRO",
               "LOTE-2026-OK", "89.90", "in_transit", "TransVale", _utc(2026, 11, 10, 14, 30)),
        _order("ORD-20050", "b2222222-2222-2222-2222-222222222222", "PROD-SMART-WATCH-X",
               "LOTE-2026-DEF", "349.90", "delivered_signed", "RotaSul", _utc(2026, 11, 5, 10, 15)),
        _order("ORD-20051", "c3333333-3333-3333-3333-333333333333", "PROD-SMART-WATCH-X",
               "LOTE-2026-DEF", "349.90", "delivered_signed", "TransVale", _utc(2026, 11, 6, 16, 45)),
        # Pedido com duas unidades (D6): a taxa conta unidades, não pedidos
        _order("ORD-20052", "d4444444-4444-4444-4444-444444444444", "PROD-SMART-WATCH-X",
               "LOTE-2026-DEF", "699.80", "delivered_signed", "RotaSul", _utc(2026, 11, 7, 11, 20)),
        _order("ORD-30001", "e5555555-5555-5555-5555-555555555555", "PROD-SMART-WATCH-X",
               "LOTE-2026-DEF", "349.90", "delivered_signed", "ExpressoNorte", _utc(2026, 11, 8, 9, 0)),
        _order("ORD-40001", "f6666666-6666-6666-6666-666666666666", "PROD-POWERBANK-MAX",
               "LOTE-2026-BLOCKED", "599.00", "delivered_signed", "RotaSul", _utc(2026, 11, 9, 18, 30)),
        _order("ORD-20053", _uid("customer", "rafael"), "PROD-SMART-WATCH-X",
               "LOTE-2026-DEF", "349.90", "delivered_signed", carrier(), def_purchase()),
    ]

    def assign(unit: dict, order_id: str) -> None:
        unit["order_id"] = order_id

    assign(mariana_unit, "ORD-20050")
    assign(ok_pool.pop(), "ORD-20051")
    assign(ok_pool.pop(), "ORD-20052")
    assign(ok_pool.pop(), "ORD-20052")
    assign(ok_pool.pop(), "ORD-30001")
    assign(no_serial_unit, "ORD-20053")
    assign(rng.choice(ok_units), "ORD-10001")
    assign(rng.choice(pb_units), "ORD-40001")

    # 49 consumidores históricos, cada um com uma unidade defeituosa
    for i, unit in enumerate(defective, start=1):
        cid = f"10000000-0000-0000-0000-{i:012d}"
        customers.append(_customer(cid, f"Consumidor Historico {i:02d}",
                                   f"historico{i:02d}@example.com", f"+551199000{i:04d}"))
        orders.append(_order(f"ORD-200{i:02d}", cid, "PROD-SMART-WATCH-X", "LOTE-2026-DEF",
                             "349.90", "delivered_signed", carrier(), def_purchase()))
        assign(unit, f"ORD-200{i:02d}")

    # 30 compradores silenciosos (sem reclamação): base de comparação para as taxas
    for i in range(1, 31):
        cid = _uid("customer", f"silent-{i:02d}")
        oid = f"ORD-2{i + 53:04d}"  # ORD-20054 .. ORD-20083
        status = "in_transit" if i <= 3 else ("delayed" if i <= 5 else "delivered_signed")
        customers.append(_customer(cid, f"Comprador Silencioso {i:02d}",
                                   f"silencioso{i:02d}@example.com", f"+5511981{i:06d}"))
        orders.append(_order(oid, cid, "PROD-SMART-WATCH-X", "LOTE-2026-DEF", "349.90",
                             status, carrier(), def_purchase()))
        assign(ok_pool.pop(), oid)

    # Lote anterior saudável: 2 compradores com defeito (1 por linha)
    sep_l1 = next(u for u in sep_units if u["production_line"] == "L1")
    sep_l2 = next(u for u in sep_units if u["production_line"] == "L2")
    sep_cases = [(1, sep_l1, L1_SYMPTOMS[1]), (2, sep_l2, L1_SYMPTOMS[0])]
    for i, unit, _ in sep_cases:
        cid = _uid("customer", f"sep-{i}")
        customers.append(_customer(cid, f"Cliente Lote Anterior {i:02d}",
                                   f"lote.anterior{i:02d}@example.com", f"+5511982{i:06d}"))
        orders.append(_order(f"ORD-2100{i}", cid, "PROD-SMART-WATCH-X", "LOTE-2026-SEP",
                             "349.90", "delivered_signed", carrier(), _utc(2026, 9, 10 + i)))
        assign(unit, f"ORD-2100{i}")

    # ------------------------------------------------------------------ tickets
    order_by_id = {o["order_id"]: o for o in orders}
    tickets = []

    def ticket(thread, cid, oid, serial, channel, text, created, health):
        tickets.append({
            "ticket_id": _uid("ticket", thread), "thread_id": thread, "customer_id": cid,
            "order_id": oid, "serial_number": serial or "", "channel": channel,
            "message_text": text, "intent": "defective_item",
            "sentiment_score": -0.85 if health else -0.6,
            "sentiment_label": "Extremamente Negativo" if health else "Negativo",
            "is_health_risk": health, "batch_flagged": False,
            "priority_score": 70 if health else 45,
            "autonomy_status": "escalated_specialist" if health else "human_in_the_loop",
            "created_at": _ts(created),
        })

    def complaint_date(oid: str) -> datetime:
        purchased = datetime.fromisoformat(order_by_id[oid]["purchase_date"])
        return purchased + timedelta(days=rng.randint(3, 12), hours=rng.randint(0, 10))

    for i, unit in enumerate(defective, start=1):
        oid = f"ORD-200{i:02d}"
        is_l2 = unit["production_line"] == "L2"
        text = rng.choice(L2_SYMPTOMS if is_l2 else L1_SYMPTOMS)
        if rng.random() < 0.25:
            text += DELAY_REMARK  # distrator textual: atraso não causa defeito
        text += f" Serial {unit['serial_number']}."
        channel = "email" if i % 2 == 0 else "whatsapp"
        ticket(f"hist-thread-{i:03d}", f"10000000-0000-0000-0000-{i:012d}", oid,
               unit["serial_number"], channel, text, complaint_date(oid), is_l2)

    # Mesma unidade reclamada de novo (outro canal): deve contar UMA unidade
    dup = tickets[6]
    ticket("hist-thread-dup-007", dup["customer_id"], dup["order_id"], dup["serial_number"],
           "reclame_aqui",
           "Já reclamei no WhatsApp e ninguém resolveu: a bateria continua estufada. "
           f"Serial {dup['serial_number']}.",
           datetime.fromisoformat(dup["created_at"]) + timedelta(days=4), True)

    # Reclamação sem serial: fica fora do numerador, contada à parte
    ticket("hist-thread-noserial-001", _uid("customer", "rafael"), "ORD-20053", None, "email",
           "Meu relógio novo está esquentando muito e a traseira parece inchada. "
           "Não encontrei o número de série na caixa.",
           complaint_date("ORD-20053"), True)

    for i, unit, text in sep_cases:
        ticket(f"hist-thread-sep-{i:03d}", _uid("customer", f"sep-{i}"), f"ORD-2100{i}",
               unit["serial_number"], "email", f"{text} Serial {unit['serial_number']}.",
               _utc(2026, 9, 20 + i), False)

    # ------------------------------------------------------- cenário 2 (D32, D34)
    rng2 = random.Random(SEED + 2)  # gerador próprio: o cenário 1 continua idêntico byte a byte
    spk = {"product_id": "PROD-SPEAKER-GO", "product_name": "Caixa de Som Portátil Go",
           "factory_code": "FAC-MG-04", "total_units_produced": 100,
           "is_blocked": False, "proactive_recall_triggered": False}
    batches += [
        {"batch_id": "LOTE-2026-SPK-AGO", **spk, "manufacturing_date": "2026-08-20"},
        {"batch_id": "LOTE-2026-SPK-OUT", **spk, "manufacturing_date": "2026-10-06"},
    ]
    batches = [{k: b[k] for k in batches[0]} for b in batches]  # mesma ordem de colunas
    spk_old = _make_units(rng2, "LOTE-2026-SPK-AGO", "PROD-SPEAKER-GO", "SPK", 1, 100,
                          ["L1", "L2"], _utc(2026, 8, 20, 18))
    spk_new = _make_units(rng2, "LOTE-2026-SPK-OUT", "PROD-SPEAKER-GO", "SPK", 101, 100,
                          ["L1", "L2"], _utc(2026, 10, 6, 18))
    new_l1 = [u for u in spk_new if u["production_line"] == "L1"]
    new_l2 = [u for u in spk_new if u["production_line"] == "L2"]
    rng2.shuffle(new_l1)
    rng2.shuffle(new_l2)
    spk_defective = new_l1[:20] + new_l2[:20]  # estratificado: nenhuma linha se destaca
    rng2.shuffle(spk_defective)
    spk_ok = new_l1[20:] + new_l2[20:]
    rng2.shuffle(spk_ok)

    def spk_purchase() -> datetime:
        week = rng2.choices([0, 1, 2, 3], [0.25, 0.25, 0.25, 0.25])[0]
        return _utc(2026, 10, 12) + timedelta(days=7 * week + rng2.randint(0, 6), hours=rng2.randint(8, 20))

    def spk_order(i: int, unit: dict, purchased=None) -> tuple[str, str]:
        cid, oid = _uid("customer", f"spk-{i}"), f"ORD-5{i:04d}"
        customers.append(_customer(cid, f"Cliente Caixa de Som {i:02d}", f"spk{i:02d}@example.com",
                                   f"+5531983{i:06d}"))
        orders.append(_order(oid, cid, "PROD-SPEAKER-GO", unit["batch_id"], "259.00", "delivered_signed",
                             rng2.choices(CARRIERS, CARRIER_WEIGHTS)[0], purchased or spk_purchase()))
        assign(unit, oid)
        return cid, oid

    for i, unit in enumerate(spk_defective, start=1):
        cid, oid = spk_order(i, unit)
        text, health = rng2.choice(SPK_SYMPTOMS)
        if rng2.random() < 0.25:
            text += DELAY_REMARK
        created = (datetime.fromisoformat(orders[-1]["purchase_date"])
                   + timedelta(days=rng2.randint(3, 12), hours=rng2.randint(0, 10)))
        ticket(f"hist-thread-spk-{i:03d}", cid, oid, unit["serial_number"],
               rng2.choice(["email", "whatsapp", "reclame_aqui"]),
               f"{text} Serial {unit['serial_number']}.", created, health)
    for i in range(41, 71):  # 30 compradores silenciosos: base para as taxas por transportadora/semana
        spk_order(i, spk_ok.pop())
    old_cases = [
        (next(u for u in spk_old if u["production_line"] == "L1"), "O botão de volume parou de funcionar."),
        (next(u for u in spk_old if u["production_line"] == "L2"), "O conector de carga ficou folgado."),
    ]
    for offset, (unit, text) in enumerate(old_cases):
        cid, oid = spk_order(101 + offset, unit, purchased=_utc(2026, 8, 25 + offset))
        ticket(f"hist-thread-spk-old-{offset + 1:03d}", cid, oid, unit["serial_number"], "email",
               f"{text} Serial {unit['serial_number']}.", _utc(2026, 9, 5 + offset), False)

    production_events = [
        {"event_id": f"PE-{factory}-{y:04d}{m:02d}{d:02d}-{line or 'ALL'}",
         "factory_code": factory, "production_line": line, "occurred_at": _ts(_utc(y, m, d, 10)),
         "category": category, "description": description}
        for factory, (y, m, d), line, category, description in PRODUCTION_EVENTS
    ]

    # -------------------------------------------- histórico de clientes (D38)
    history = _customer_history(batches, customers, orders, tickets, ok_units, pb_units)
    non_return = _non_return_cases(customers, orders, tickets, ok_units, history)
    history["compensations"] += non_return["compensations"]
    history["timelines"].update(non_return["timelines"])
    holdout_units: list[dict] = []
    _holdout_scenario(batches, customers, orders, holdout_units, tickets, production_events)
    shipments = _shipment_events(orders, history["timelines"])

    tickets.sort(key=lambda t: t["created_at"])
    units = def_units + sep_units + ok_units + pb_units + spk_old + spk_new + history["units"] + holdout_units

    files = {
        "batches.csv": batches, "customers.csv": customers, "orders.csv": orders,
        "units.csv": units, "historic_tickets.csv": tickets,
        "production_events.csv": production_events,
        "compensations.csv": history["compensations"],
        "shipment_events.csv": shipments,
        "ticket_messages.csv": history["ticket_messages"],
    }
    for name, rows in files.items():
        _write(data_dir / name, rows)
    return {name: len(rows) for name, rows in files.items()}


if __name__ == "__main__":
    for name, count in generate().items():
        print(f"{name}: {count} linhas")
