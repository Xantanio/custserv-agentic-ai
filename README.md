# OmniOps AI

Sistema de **atendimento ao cliente e inteligência de operações** para e-commerce, construído com LLM local, agentes e regras determinísticas.

Ele recebe reclamações de **WhatsApp, e-mail e Reclame Aqui**, faz a triagem e a análise de risco e **detecta defeitos de fabricação por lote**. Quando um lote passa do limite de falhas, o sistema bloqueia as vendas, avisa os compradores que ainda não reclamaram e aciona um agente que **investiga a causa provável** para o especialista humano validar.

> 🚧 **Projeto em desenvolvimento**, didático e de portfólio. **Etapa 5 de 12 concluída.** A tabela abaixo mostra o que já funciona e o que ainda não existe. A especificação completa, com todas as decisões de engenharia, está em [CLAUDE.md](CLAUDE.md).

---

## Status

| Capacidade | Estado |
|---|---|
| Modelo de dados (clientes, pedidos, lotes, unidades com número de série, alertas, auditoria) | ✅ pronto |
| Dados sintéticos reprodutíveis, com uma causa de defeito plantada para avaliar o agente | ✅ pronto |
| Histórico de clientes: vários pedidos, compensações, rastreio de entrega, conversas e 80 mensagens rotuladas em 6 intenções | ✅ pronto |
| Taxa de falha do lote por **unidades distintas** e compradores silenciosos **por pedido** | ✅ pronto |
| Servidor MCP (HTTP) com ferramentas de consulta e de investigação, só leitura | ✅ pronto |
| Camada de LLM trocável por configuração (Ollama local ou API compatível com OpenAI) | ✅ pronto |
| **Agente investigador** de causa raiz (só leitura, com limites de passos, tempo e contexto) | ✅ pronto |
| Avaliação do investigador contra uma **linha de base estatística**, em dois cenários | ✅ pronto |
| Melhorias do investigador a partir da avaliação e comparação entre modelos | 🚧 em andamento |
| Triagem (classificador) e política de decisão com guardrails | ⏳ planejado |
| Compensação ao cliente (regras como linha de base; LLM só extrai fatos do histórico) | ⏳ planejado |
| Orquestrador em duas trilhas (cliente e lote), com pausa para humano (HITL) e copiloto do especialista | ⏳ planejado |
| Agente atendente e juiz da resposta | ⏳ planejado |
| API de webhooks, simulador de tráfego e interface Streamlit | ⏳ planejado |

---

## Como vai funcionar (quando concluído)

```mermaid
flowchart TD
    A["WhatsApp · E-mail · Reclame Aqui"] --> B["Adaptadores → ticket padronizado"]
    B --> C["Classificador<br/>(intenção, sentimento, risco)"]

    C --> D{"Trilha do cliente<br/>política: HARD_STOP · HITL · AUTO"}
    D -- "risco à saúde" --> H["Humano<br/>(Qualidade/Jurídico)"]
    D -- "defeito, reembolso" --> R["Compensação<br/>(regras decidem; LLM só extrai fatos)"]
    D -- "rastreio, dúvidas" --> I["Agente atendente"]
    R --> I
    I --> J["Juiz da resposta"]
    J --> K["Envio ao cliente<br/>(se juiz e política aprovarem)"]

    C -- "todo defeito,<br/>mesmo com risco à saúde" --> E{"Trilha do lote<br/>contenção (workflow)"}
    E -- "taxa < 50%" --> L["Só registra a taxa"]
    E -- "taxa ≥ 50%" --> P(["em paralelo"])
    P --> F["Bloqueio + alertas por template"]
    P --> S["Dossiê ao especialista"]
    P --> G["Agente investigador<br/>(só leitura)"]
    G -. "anexa hipóteses depois" .-> S
    S <--> CP["Copiloto do especialista<br/>(responde perguntas; humano decide)"]
```

**Duas trilhas independentes.** Cada ticket responde a duas perguntas separadas: *o que responder a este cliente* (onde a saúde tem precedência) e *o que este ticket diz sobre o lote* (todo defeito conta). Com um roteamento único, uma reclamação de "bateria estufada" iria só para o humano e nunca dispararia a contenção, ou seja, os casos mais graves não bloqueariam o lote. O dossiê sai na hora da contenção, e as hipóteses do investigador, que levam de 50 a 130 s, são anexadas depois.

### Modelo, workflow ou agente?

Nem tudo que usa IA é um agente. Cada peça é descrita pelo que é:

| Peça | Natureza | Decide o próprio caminho? |
|---|---|---|
| Classificador de triagem | modelo de ML | não |
| Política de decisão | regras determinísticas (Python + SQL) | não |
| Orquestrador e contenção de lote | workflow | não, o caminho é fixo no código |
| Juiz da resposta | passo avaliador com LLM | não |
| **Investigador de causa raiz** | **agente de LLM** | **sim**, escolhe quais análises fazer e quando parar |
| **Atendente** | **agente de LLM** (ReAct) | **sim** |
| Extrator de fatos do histórico (compensação) | passo de LLM no workflow | não, uma chamada sem ferramentas |
| **Copiloto do especialista** | **agente de LLM** (modo de conversa do investigador) | **sim**, a cada pergunta |

Os agentes têm **autonomia proporcional à reversibilidade**: podem ler e analisar livremente, mas ações irreversíveis (bloquear lote, alertar clientes, estornar) só acontecem por decisão do código determinístico.

**Por que reembolso não é decidido por um agente.** Quem decide o remédio (reembolso, troca, cupom) e o valor é sempre a política em código, com limites por ação, por cliente e por dia. O LLM entra só onde a regra não alcança: ler o histórico em texto do cliente e devolver **fatos com a evidência citada** ("já recebeu compensação por este defeito: sim, conversa de 12/03"). Ele nunca escreve um valor em dinheiro, e uma evidência que não aparece no texto de origem manda o caso para um humano. Um agente de caso só entra se essa abordagem falhar por o histórico não caber no contexto do modelo, e isso será medido contra a regra sozinha.

**Por que o agente do especialista é um copiloto.** O especialista de qualidade pode fazer perguntas sobre o dossiê, e o agente responde com as mesmas ferramentas de leitura do investigador. Confirmar a causa raiz e autorizar o recall continuam com o humano: recall é irreversível e tem implicação legal.

---

## Decisões de engenharia em destaque

- **Probabilístico ≠ determinístico.** O LLM interpreta e investiga; cálculos, regras de negócio e travas de segurança são código testado. O LLM nunca executa SQL.
- **A taxa conta unidades, não reclamações.** Contar tickets fazia um lote parecer crítico (51%) quando só 49 unidades tinham defeito. Os testes cobrem a duplicata, a reclamação sem número de série e o serial de outro lote.
- **Ferramentas desenhadas para um modelo pequeno.** Poucas ferramentas, argumentos enumerados, respostas de até ~400 tokens com taxas já normalizadas, dados pessoais mascarados e garantia testada de que nada é escrito no banco.
- **Uma fonte da verdade para o cliente.** Tier (VIP, Regular, New), valor gasto e taxa de devolução não são gravados: são calculados a partir de pedidos e compensações, numa data de referência explícita. Antes, um cliente tinha "12 pedidos" gravados e 1 pedido no banco.
- **Agente avaliável por construção.** Os dados sintéticos plantam uma causa conhecida (linha de produção L2) e distratores (transportadora, semana de compra), para medir se o agente acerta em vez de opinar.
- **Autonomia limitada pelo código, não pelo prompt.** O investigador escolhe as próprias análises, mas a lista de ferramentas, o número de passos, o tempo e o contexto são travas do código. O relatório registra o que ele de fato chamou (dado do código, não declaração do modelo), e qualquer falha vira "causa indeterminada".
- **LLM local, provedor trocável.** Ollama com `qwen3:4b-instruct` numa GPU de 4 GB. A escolha do modelo foi medida: a variante com raciocínio era ~6× mais lenta na mesma tarefa.

Todas as decisões, com o motivo e as alternativas descartadas, estão na seção 5 do [CLAUDE.md](CLAUDE.md).

---

## Stack

Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy 2.0 (async) · PostgreSQL 16 · LangGraph · LangChain · MCP Python SDK 2.x · Ollama · Pytest · Docker Compose · Streamlit (planejado) · scikit-learn / sentence-transformers (planejado)

---

## O que dá para rodar hoje

**Pré-requisitos:** Python 3.11+, Docker e, para a parte de LLM, [Ollama](https://ollama.com) com o modelo `qwen3:4b-instruct`.

```bash
# 1. Ambiente
cp .env.example .env
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 2. Banco, carga dos dados e servidor MCP
#    (api e ui ainda não existem: suba só estes serviços)
docker compose up -d --build postgres seed_db mcp_server
curl http://localhost:8001/health      # {"status": "ok", ...}

# 3. Testes (os de integração usam um banco de teste separado;
#    sem Postgres, eles são pulados)
pytest

# 4. Opcional: teste contra o Ollama real (texto + chamada de ferramenta)
ollama pull qwen3:4b-instruct
pytest -m ollama -s

# 5. O agente investigador, de ponta a ponta (Ollama + MCP + Postgres)
python scripts/run_investigation.py LOTE-2026-DEF

# 6. Avaliação: agente × linha de base estatística, N execuções cada
python scripts/run_eval.py --n 5 --hardware "descrição da máquina"
```

**Exemplo:** a ferramenta de investigação aponta a causa plantada.

```bash
python -c "import asyncio, json; from mcp_server.investigation_tools import defect_rate_by; print(json.dumps(asyncio.run(defect_rate_by('LOTE-2026-DEF', 'production_line')), ensure_ascii=False, indent=2))"
```

```json
"groups": [
  {"group": "L2", "units": 50, "defective_units": 45, "defect_rate": 0.9},
  {"group": "L1", "units": 50, "defective_units": 4,  "defect_rate": 0.08}
]
```

**Exemplo:** o agente decide sozinho o que consultar e aponta a causa (execução real, `qwen3:4b-instruct` em CPU, resumida).

```text
modelo: ollama:qwen3:4b-instruct | passos: 2 | parada: final_answer | 214.1 s
Ferramentas chamadas (registro do código, não do modelo):
  1. check_batch_failure_rate(batch_id=LOTE-2026-DEF)
  2. defect_rate_by(batch_id=LOTE-2026-DEF, dimension=production_line)
  3. defect_rate_by(batch_id=LOTE-2026-DEF, dimension=manufacturing_day)
  4. complaint_timeline(batch_id=LOTE-2026-DEF)
Conclusão: causa identificada
  Hipótese 1 (confiança alta): Defeito na linha de produção L2, com taxa de defeito
  de 90% (45 defeitos em 50 unidades), superior ao padrão das demais linhas (L1: 8%).
```

O resultado ainda não é perfeito, e isso é o ponto de partida da próxima etapa. Na mesma execução, o modelo deu confiança média a uma variação por dia que é ruído e citou a transportadora sem consultá-la. Com 300 s de orçamento, outra execução parou por tempo e devolveu "causa indeterminada" em vez de inventar. A Etapa 6 mede isso com repetições, em vez de ajustar o prompt com base em uma execução.

### O agente vale o custo? Avaliação contra uma linha de base

Um agente só se justifica se fizer melhor que a solução mais simples. A linha de base é um **workflow sem LLM**: roda todas as quebras, compara cada grupo com o resto do lote por teste exato de Fisher e corrige para comparações múltiplas (Holm). Os dois usam as mesmas ferramentas e produzem o mesmo relatório; as métricas são calculadas por código. Dois cenários com causa plantada, 5 execuções cada, `qwen3:4b-instruct` numa RTX 3050 de 4 GB:

| cenário | sistema | acerto da hipótese principal | distrator com confiança média/alta | tempo mediano |
|---|---|---|---|---|
| **1. causa em dados estruturados** (linha L2) | linha de base estatística | **5/5** | 0/5 | **0,1 s** |
| | agente | 4/5 ¹ | 4/5 | 112 s |
| **2. causa só em texto** (troca de fornecedor no registro de produção) | linha de base estatística | 0/5 | 0/5 | 0,1 s |
| | agente | **5/5** | 5/5 | 129 s |

¹ A quinta execução foi invalidada: o notebook entrou em suspensão no meio da chamada ao modelo (confirmado no log de eventos do Windows), e o agente devolveu "causa indeterminada" ao acordar, sem inventar.

**Cada abordagem vence no seu terreno.** Com a causa em dados estruturados, a estatística acerta sempre, sem dar peso a ruído e mil vezes mais rápido; sem a correção de Holm ela também teria errado (a semana de compra W42 tem p = 0,008 isoladamente, um falso achado entre 14 testes). Com a causa só em texto, a estatística não tem como achar, e o agente acerta em 5/5 ligando três fontes: o salto de 2% para 40% contra o lote anterior, a troca de fornecedor registrada antes da fabricação e taxas iguais entre as linhas. O ponto fraco do agente é o mesmo nos dois cenários: ele dá confiança média a explicações que a própria evidência dele refuta. Esse é o alvo da próxima rodada de melhorias. Resultados completos em [`evals/results/`](evals/results/).

---

## Estrutura

```text
agents/          🚧 agentes de LLM: investigador ✅, atendente ⏳
workflows/       🚧 linha de base estatística ✅; orquestrador, contenção de lote e juiz ⏳
evals/           ✅ cenários com causa conhecida, métricas, execução repetida e resultados
integrations/    🚧 adaptador MCP → LangChain (pronto) e notificação ao especialista (planejado)
classifiers/     ⏳ classificador de triagem
api/  ui/        ⏳ webhooks e interface
llm/             ✅ fábrica de modelos por papel e dublê para testes
mcp_server/      ✅ servidor MCP e ferramentas (consulta, contenção, investigação)
core/            ✅ configuração, modelo de dados, contratos, política, privacidade, auditoria
data/            ✅ dados sintéticos reprodutíveis; data/source/ guarda as mensagens rotuladas
scripts/         ✅ geração de dados, carga do banco, execução do investigador e avaliação
tests/           ✅ testes unitários, de integração e smoke test do LLM
```

## Roteiro

0 Preparação ✅ · 1 Modelo de dados ✅ · 2 Regras do lote ✅ · 3 Camada de LLM ✅ · 4 Ferramentas de investigação ✅ · 5 Agente investigador ✅ · **6 Avaliação do agente** · 7 Triagem e política · 8 Orquestrador e HITL · 9 Agente atendente · 10 Juiz da resposta · 11 API, simulador e interface · 12 Migrações e operação

Detalhes de cada etapa na seção 10 do [CLAUDE.md](CLAUDE.md).
