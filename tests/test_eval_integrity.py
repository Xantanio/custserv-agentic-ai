"""Etapa 6c.1: integridade da avaliação (D35).

Vazamento (leakage): se um prompt, uma descrição de ferramenta, um esquema ou
uma mensagem de erro contiver um termo-resposta de um cenário, o agente "acerta"
porque foi soprado, e a avaliação mede a dica, não a investigação. Na 6b isso
aconteceu: a docstring de `search_symptoms` dava "estufada" como exemplo e o
agente buscou exatamente esse termo em 9/10 execuções.

Este teste junta TUDO o que o modelo recebe e falha se algum termo aparecer.
"""

import json
import re

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from agents.investigator import FINALIZE_PROMPT, RETRY_PROMPT, SYSTEM_PROMPT
from core.schemas import InvestigationDraft
from evals.scenarios import ALL_SCENARIOS, SCENARIOS
from integrations.mcp_tools import open_mcp_tools
from mcp_server import investigation_tools as it


async def _model_visible_texts(mcp_base_url: str) -> dict[str, str]:
    texts = {
        "system_prompt": SYSTEM_PROMPT.format(batch_id="LOTE-X", max_steps=8),
        "finalize_prompt": FINALIZE_PROMPT,
        "retry_prompt": RETRY_PROMPT,
        # with_structured_output envia o esquema (com as descrições dos campos) ao modelo
        "report_schema": json.dumps(InvestigationDraft.model_json_schema(), ensure_ascii=False),
    }
    # Descrições e esquemas exatamente como chegam pelo protocolo MCP
    async with open_mcp_tools(mcp_base_url, it.INVESTIGATOR_TOOLS) as tools:
        for tool in tools:
            texts[f"tool:{tool.name}"] = json.dumps(convert_to_openai_tool(tool), ensure_ascii=False)
    # Mensagens de erro também voltam ao modelo como texto (resolvidas antes do banco)
    texts["error:search_symptoms"] = (await it.search_symptoms("LOTE-X", "a"))["error"]
    texts["error:defect_rate_by"] = (await it.defect_rate_by("LOTE-X", "invalida"))["error"]
    return texts


@pytest.mark.parametrize("scenario_id", sorted(ALL_SCENARIOS))
async def test_nothing_the_model_sees_leaks_scenario_answers(mcp_base_url, scenario_id):
    scenario = ALL_SCENARIOS[scenario_id]
    assert scenario.leak_terms, "Todo cenário precisa declarar seus termos-resposta"
    leaks = [
        f"{where}: '{term}'"
        for where, text in (await _model_visible_texts(mcp_base_url)).items()
        for term in scenario.leak_terms
        if re.search(term, text, re.IGNORECASE)
    ]
    assert not leaks, "Vazamento de resposta para o modelo:\n" + "\n".join(leaks)


def test_leak_guard_would_catch_the_6b_docstring():
    """O teste acima pegaria o vazamento real da 6b (prova de que ele funciona)."""
    old_docstring = "Conta reclamações cujo texto cita um termo (ex.: 'estufada', 'tela', 'pulseira')"
    terms = SCENARIOS["c1_linha_l2"].leak_terms
    assert any(re.search(t, old_docstring, re.IGNORECASE) for t in terms)
