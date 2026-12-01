"""Cenários de avaliação do investigador: lotes com causa CONHECIDA (D21, D32).

Cada cenário diz qual é a causa plantada (como reconhecê-la no texto de uma
hipótese) e quais explicações são distratores. Sem causa conhecida não há como
medir acerto: é por isso que os dados sintéticos plantam a causa.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Scenario:
    id: str
    batch_id: str
    description: str
    expected_source: str          # fonte de evidência onde a causa aparece (ver scoring.SOURCES)
    expected_pattern: str         # regex que reconhece a causa no texto da hipótese
    distractor_sources: frozenset[str] = field(default_factory=frozenset)
    # Termos que entregariam a resposta se aparecessem em prompt ou descrição de
    # ferramenta (vazamento, D35). Verificado por tests/test_eval_integrity.py.
    leak_terms: frozenset[str] = field(default_factory=frozenset)
    # Cenário reservado (hold-out): não entra nas rodadas de desenvolvimento; roda UMA vez,
    # no fim da fatia, para ver se as melhorias generalizam além dos cenários usados para ajustar.
    holdout: bool = False


SCENARIO_L2 = Scenario(
    id="c1_linha_l2",
    batch_id="LOTE-2026-DEF",
    description="Causa estruturada: 45 dos 49 defeitos na linha L2 (0,90 × 0,08), sintoma bateria estufada.",
    expected_source="production_line",
    expected_pattern=r"\bL2\b",
    distractor_sources=frozenset({"carrier", "purchase_week", "manufacturing_day"}),
    leak_terms=frozenset({r"estufad", r"inchad", r"bateria", r"\bL2\b", r"pulseira", r"\btela\b"}),
)

SCENARIO_SUPPLIER = Scenario(
    id="c2_fornecedor_texto",
    batch_id="LOTE-2026-SPK-OUT",
    description=(
        "Causa só em texto: troca do fornecedor do separador das células de bateria (registro de "
        "produção de 28/09); 40% de defeito igual em linhas, dias, transportadoras e semanas. "
        "Distrator: queda de energia na L2 em 04/10, refutada pelas taxas."
    ),
    expected_source="production_log",
    expected_pattern=r"fornecedor|separador",
    distractor_sources=frozenset({"production_line", "manufacturing_day", "carrier", "purchase_week"}),
    leak_terms=frozenset({r"separador", r"fornecedor", r"bateria", r"descarreg", r"autonomia", r"queda de energia"}),
)

SCENARIO_TRANSPORT = Scenario(
    id="c3_transporte_reservado",
    batch_id="LOTE-2026-MON-OUT",
    description=(
        "RESERVADO (hold-out da 6c): dano no transporte pela TransVale (26/30 contra 6/40 e 2/20); "
        "linhas, dias e semanas sem diferença. Armadilha que imita o cenário 2: troca de fornecedor "
        "da cola em 20/08, refutada pelo lote anterior (fabricado depois da troca e saudável)."
    ),
    expected_source="carrier",
    expected_pattern=r"TransVale",
    distractor_sources=frozenset({"production_log", "production_line", "manufacturing_day", "purchase_week"}),
    leak_terms=frozenset({r"TransVale", r"trincad", r"rachad", r"\btransporte\b", r"\bcola\b", r"pancada"}),
    holdout=True,
)

ALL_SCENARIOS: dict[str, Scenario] = {s.id: s for s in (SCENARIO_L2, SCENARIO_SUPPLIER, SCENARIO_TRANSPORT)}
# Rodadas de desenvolvimento: só os cenários NÃO reservados.
SCENARIOS: dict[str, Scenario] = {k: s for k, s in ALL_SCENARIOS.items() if not s.holdout}
