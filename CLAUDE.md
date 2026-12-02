# CLAUDE.md — OmniOps AI

Fonte única da verdade deste repositório. Leia inteiro antes de qualquer tarefa. Este arquivo **substitui** a antiga `omniops_ai_master_specification.md` (D18): tudo o que era essencial nela está aqui, já atualizado com as decisões posteriores.

## 0. Modo de trabalho (IMPORTANTE)

Projeto **didático e de portfólio**. O dono quer se tornar **engenheiro de IA** e usa o projeto para entender a arquitetura de sistemas de agentes e multiagentes.

- **Antes de começar qualquer alteração**, apresente: (1) a lista de arquivos que serão criados ou alterados; (2) o trade-off escolhido; (3) as alternativas descartadas e por quê. Só então edite.
- **Explique o porquê**, não só o quê. Antes de cada etapa, diga em poucas linhas qual conceito ela ensina e qual alternativa foi descartada. Depois, resuma o que mudou e por que o design é assim.
- **Postura: você é o engenheiro sênior; o dono é o estagiário que você ensina.** Ao **fim de cada etapa** (depois dos testes e da documentação, junto da proposta de commit), entregue sempre: (1) **o que foi feito**, em linguagem simples; (2) **uma aula dos conceitos técnicos** da etapa (o porquê de cada escolha, com exemplos do próprio código); (3) **perguntas de entrevista de nível estágio/júnior** sobre o assunto, cada uma com uma resposta modelo curta. Não pule este passo.
- **Aprendizado ativo do dono** (decidido em 2026-11-30; o dono especifica, Claude implementa):
  1. **Prever antes de medir.** Antes de cada rodada de avaliação ou execução de modelo, pedir ao dono uma previsão curta ("espero X, porque..."); depois do resultado, comparar com ele. Treina intuição calibrada sobre o comportamento de modelos.
  2. **Decidir antes da recomendação.** Em trade-offs reais, apresentar as opções **sem** dizer qual se prefere; o dono escolhe e justifica, e só então Claude comenta (concordando ou não, com o porquê).
  3. **Uma especificação do dono por etapa.** Reservar em cada etapa uma peça de alto valor didático (ex.: uma regra de prompt, um critério de métrica, casos de teste) para o dono especificar o comportamento esperado; Claude implementa fielmente e mostra onde a especificação foi ambígua ou incompleta. O dono não precisa escrever código.
- **Ciclo de cada componente: implementar → fazer funcionar → medir → melhorar.** Nada de pular a medição: todo componente com modelo (classificador, agente, juiz) tem uma avaliação (eval) com casos conhecidos.
- Quando houver trade-off real, apresente as opções e recomende uma, em vez de decidir em silêncio. Decisões de **produto simulado** (valores, formatos, nomes) podem ser tomadas por você, registrando-as aqui.
- Não avance para a etapa seguinte sem os testes da etapa atual passando.
- Nunca faça `git push` sem autorização explícita. Siga as skills em `.agents/skills/`.
- Responda em **português do Brasil**. Identificadores de código em inglês; docstrings e comentários em português.

## 1. O que é o projeto

Microsserviço assíncrono de **atendimento omnichannel e inteligência de operações**. Recebe chamados de **WhatsApp, e-mail e Reclame Aqui**, faz triagem e análise de risco, **detecta defeitos de fabricação por lote** (com contenção e alerta proativo a compradores que ainda não reclamaram), investiga a causa provável e resolve ou escala chamados.

Para validar sem tráfego real, usa uma camada de normalização (adapters) e um simulador de tráfego (test harness) com dados sintéticos.

## 2. Princípios arquiteturais (não violar)

1. **Probabilístico ≠ determinístico.** Modelos e LLMs interpretam linguagem, investigam e redigem. Todo cálculo, regra de negócio, valor financeiro e trava de segurança é **Python + Pydantic v2 + SQL**. LLM nunca executa SQL e nunca decide sozinho estornos ou ações de risco.
2. **Autonomia proporcional à reversibilidade.** Agentes de LLM têm liberdade para **ler e analisar** (reversível). Efeitos irreversíveis (bloquear lote, enviar alerta, estornar) só ocorrem por decisão do código determinístico.
3. **`priority_score` ordena a fila e não autoriza nada.** Autorização vem de regras de decisão próprias.
4. **Fluxo explícito.** Transições do LangGraph e regras operacionais são explícitas, sobretudo antes de efeitos externos.
5. **MCP como fronteira de dados.** Agentes são MCP Clients; acesso ao Postgres e ações de ERP/mensageria ficam no MCP Server, com queries parametrizadas.
6. **Auditabilidade.** Eventos por `thread_id` distinguindo: interpretação do modelo, resultado de ferramenta, regra aplicada, decisão do código e ação executada, com versão do modelo/regra. Sem dados pessoais desnecessários.
7. **Idempotência em efeitos externos.** Repetir uma chamada não pode duplicar alerta, bloqueio ou estorno.
8. **Modularidade de provedores.** Nenhum código de negócio ou agente depende de um provedor de LLM, de classificador ou de tradução específico. Tudo atrás de interfaces, trocável por configuração.

## 3. Stack

Python 3.11+ (Docker usa 3.12) · FastAPI · Pydantic v2 · SQLAlchemy 2.0 async + asyncpg · PostgreSQL 16 · LangGraph · MCP Python SDK **2.x** (`mcp.server.mcpserver.MCPServer`) · LangChain (abstração de chat model) · **Ollama** (LLM local) · Streamlit · Pytest (`asyncio_mode = auto`) · Docker Compose · scikit-learn / sentence-transformers / transformers (classificação local; adicionar quando a etapa chegar).

### Camada de LLM modular (D13)

- O código depende apenas da interface `BaseChatModel` do LangChain. Uma **fábrica** (`llm/factory.py`: `get_chat_model(settings, role=...)`) devolve o modelo conforme a configuração.
- Hoje: **Ollama local**. Depois: API externa compatível com OpenAI. A troca é só configuração: `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. O Ollama também expõe endpoint compatível com OpenAI, o que facilita testar o mesmo código nos dois.
- É possível ter **papéis** com modelos diferentes (ex.: `investigator`, `generalist`, `judge`, `translator`), cada um configurável.
- Testes usam um chat model falso e determinístico; só um *smoke test* separado e opcional fala com o Ollama real.
- Agentes que chamam ferramentas exigem um modelo com **suporte a tool calling**. Confirmar com `ollama show <modelo>` (campo `capabilities`) antes de adotar.
- **Ambiente de desenvolvimento (D19):** o Ollama roda em um **PC Windows separado** do dono (GPU RTX com **4 GB de VRAM** e **8 GB de RAM DDR4**), acessado por VPN (seção 12). O notebook de desenvolvimento não precisa de GPU. Isso limita a modelos de ~3–4B parâmetros em quantização de 4 bits. Padrão: **`qwen3:4b-instruct`** (D20; aprox. 2,5 GB de pesos, mas não cabe inteiro na VRAM útil). Configurar também `LLM_NUM_CTX` (janela de contexto; consome VRAM; padrão 4096), `LLM_TEMPERATURE=0` para agentes e o modo de raciocínio (*thinking*) por papel. Ver 8.2 para o desenho voltado a modelos pequenos.

## 4. Estrutura do repositório (alvo)

Legenda: `[ok]` existe · `[novo]` a criar.

```text
omniops-ai/
├── CLAUDE.md                      [ok]  este arquivo
├── .agents/skills/                [ok]  git-commit-formatter, secrets-guard, pytest-debug-agent, docker-health-check, pydantic-contract-validator
├── api/                           [novo]
│   ├── main.py                          FastAPI e ciclo de vida
│   ├── routes/{webhooks,slack_callback}.py
│   └── adapters/omnichannel.py          payload externo -> StandardTicket
├── agents/                        [ok]    SÓ agentes de LLM: decidem o próprio caminho, em laço (D25)
│   ├── investigator.py            [ok]    investigador de causa raiz, autônomo e somente leitura (Etapa 5, D26)
│   └── generalist.py              [novo]  atendente ReAct de contatos simples (Etapa 9)
├── workflows/                     [ok]    caminho definido no código (LangGraph ou funções)
│   ├── statistical_baseline.py    [ok]    linha de base da investigação: Fisher unilateral + Holm (D31, D33)
│   ├── state.py                         estado tipado do grafo
│   ├── graph.py                         orquestrador (StateGraph, roteamento determinístico)
│   ├── batch_containment.py             detecção e contenção do lote (determinístico)
│   ├── history_facts.py                 extrator de fatos do histórico do cliente (D36, degrau B; nome provisório)
│   └── response_judge.py                juiz da resposta: passo avaliador (LLM-as-judge), sem laço
├── integrations/                  [ok]    adaptadores para sistemas externos
│   ├── mcp_tools.py               [ok]    adaptador MCP -> ferramentas LangChain, com lista de permitidas (D27)
│   └── specialist_liaison.py      [novo]           enlace HITL com o especialista (Slack/Teams): publica dossiê e recebe a resposta
├── evals/                         [ok]    avaliação dos componentes com modelo (D33)
│   ├── scenarios.py, scoring.py, runner.py     cenários de causa conhecida, métricas, execução N vezes
│   └── results/<data>_<rótulo>/                config.json, results.jsonl, summary.md (versionados)
├── classifiers/                   [novo]  modelo de classificação, não agente
│   ├── triage.py                        interface TriageClassifier, TriageResult e implementações
│   └── translation.py                   interface Translator e TranslatingClassifier (decorator)
├── llm/                           [ok]
│   ├── factory.py                       get_chat_model(settings, role), resolve_llm_spec -> LLMSpec
│   └── testing.py                       ScriptedChatModel (falso com bind_tools) para testes
├── mcp_server/                    [ok]
│   ├── server.py, database_tools.py, inventory_tools.py
│   └── investigation_tools.py     [ok]    ferramentas de leitura/agregação + INVESTIGATOR_TOOLS
├── core/                          [ok]
│   ├── config.py, database.py, schemas.py, privacy.py (mask_pii)
│   ├── audit.py                   [ok]    AuditSink: InMemoryAuditSink (testes) e SqlAuditSink (audit_events) (D28)
│   ├── customer_metrics.py        [ok]    tier, valor, pedidos e devolução CALCULADOS em uma data de referência (D38)
│   ├── policy_config.py           [ok]    limiares (lote: Etapa 2) · [novo] palavras-chave (Etapa 7)
│   └── decision_engine.py         [novo]  política determinística (PolicyDecision; Etapa 7)
├── data/                          [ok]  customers, batches, orders, units, historic_tickets, production_events,
│                                        compensations, shipment_events, ticket_messages (.csv; gerados)
│   └── source/                    [ok]  customer_messages.csv e conversations.csv: mensagens rotuladas, escritas
│                                        uma vez e versionadas; o gerador lê, não gera (D38)
├── scripts/                       [ok]  generate_synthetic_data.py, seed_db.py, run_investigation.py, run_eval.py · [novo] simulate_traffic.py
├── ui/app.py                      [novo]  Streamlit
├── tests/                         [ok]  testes unitários e de integração · [novo] mocks/*.json, test_flows.py
├── docker-compose.yml, Dockerfile, pyproject.toml, README.md, .env.example   [ok]
```

## 5. Decisões já tomadas

| # | Decisão | Motivo |
|---|---|---|
| D1 | **MCP Server via HTTP (streamable HTTP) na porta 8001**, não stdio | O compose, o `.env.example` e o README tratam o MCP como serviço de rede; `MCPServer` 2.x oferece `run_streamable_http_async`. |
| D2 | **Fixar `mcp>=2,<3`** | O código importa `mcp.server.mcpserver`, que só existe na 2.x. |
| D3 | **Recriar o banco** (`docker compose down -v`) ao mudar o modelo; **Alembic depois** | Protótipo; `create_all` não migra colunas. Alembic entra como etapa didática própria. |
| D4 | **Corrigir o modelo de dados antes de construir agentes** | Construir fluxo sobre a taxa de falha errada obrigaria refazer tudo. |
| D5 | **Determinístico antes do LLM** | Regras testáveis sem modelo; o LLM entra depois como componente plugado num sistema que já funciona. |
| D6 | **"Unidade" afetada = número de série**, em tabela `units` própria | A taxa conta unidades físicas distintas; um pedido pode ter várias unidades. |
| D7 | **Guardrails em camadas, fail-closed, incerteza como gatilho de HITL** | Erros de modelo são esperados; o desenho deve contê-los (seção 7). |
| D8 | **Componentes:** classificador (modelo, não agente), detecção e contenção de lote (workflow), investigador e generalista (agentes de LLM), juiz (passo avaliador com LLM; D25), orquestrador (workflow), `decision_engine` (regras) e liaison (adaptador) | Responsabilidades distintas; ver seções 8 e 8.6. |
| D9 | **Classificação atrás da interface `TriageClassifier`** | Trocar de modelo sem reescrever o sistema. |
| D10 | **Serial:** `SN-<SIGLA>-<6 dígitos>` (ex.: `SN-SW-000123`; regex `SN-[A-Z]{2,4}-\d{6}`), extraído por regex | Classificador escolhe rótulos, não extrai trechos; regex é determinística e testável. |
| D11 | **Alerta proativo de recall usa template aprovado**, sem geração livre | Comunicação de risco ao consumidor não pode ser improvisada. |
| D12 | **Classificação: caminho gratuito e didático.** Regras lexicais + `FakeTriageClassifier` → zero-shot NLI como ponte → classificador treinado localmente; **Jev (pago, TypeSafe) vira adaptador opcional** | Custo zero e ensina o ciclo de ML (dados, treino, avaliação, calibração). |
| D13 | **LLM local com Ollama, arquitetura modular** para trocar por API externa por configuração | Ver seção 3. |
| D14 | **Três componentes de LLM, nesta ordem de implementação:** investigador (agente) → generalista ReAct (agente) → juiz da resposta (passo avaliador; D25) | Cada um é uma fatia que se implementa, mede e melhora. |
| D15 | **O especialista de lotes é dividido:** detecção e contenção determinísticas (workflow) + **investigador autônomo somente leitura** | Quem age (bloqueia, avisa) é código previsível; quem investiga é o LLM. |
| D16 | **Tradução para inglês é uma estratégia opcional e avaliada por dados** (decorator sobre um classificador em inglês) | Permite usar modelos só em inglês; adotada apenas se superar o multilíngue no conjunto dourado. Ver 8.1. |
| D17 | **Ordem: o agente investigador primeiro**, como fatia vertical | Mostra um agente autônomo funcionando e avaliável cedo; o orquestrador completo vem depois. |
| D18 | **Este arquivo substitui `omniops_ai_master_specification.md`** | Uma única fonte da verdade, mantida atualizada ao fim de cada etapa. |
| D19 | **Ollama em um PC Windows dedicado (RTX 4 GB VRAM, 8 GB RAM), acessado por VPN a partir do notebook de desenvolvimento, ou usado localmente quando o código roda no próprio Windows; modelo inicial `qwen3:4b`**; `qwen3:8b` como referência com offload parcial; API externa só para comparação | Hardware restrito: modelos pequenos erram de forma instrutiva e exigem controles (orçamentos, validação, retentativas, evals). A arquitetura modular permite comparar com modelo maior sem mudar o código. |
| D20 | **Modelo padrão `qwen3:4b-instruct` e `LLM_NUM_CTX=4096`**; `qwen3:4b` (variante *Thinking-2507*) fica só como comparação na Etapa 6 | Medido em 2026-11-23 (Ollama 0.40.17, RTX 3050 Laptop): VRAM útil ~3,2 GB (o Windows usa ~730 MB). A tag `qwen3:4b` é *thinking-only*: ignora `think:false` e `/no_think` e gerou 600–1000 tokens para uma frase (86–275 s). O instruct gerou ~40 tokens em 5,2 s com o modelo carregado. Com `num_ctx` 8192 o modelo vai 45% para a CPU; com 4096, 34%; ~8,6 tok/s nos dois casos. Temperatura 0 **não** garantiu saída idêntica entre execuções: as evals devem repetir cada caso |
| D21 | **Cenário sintético da Etapa 1:** lote DEF com 50 unidades em `L1` e 50 em `L2`; 49 defeitos históricos (45 `L2` ≈ 92%); a unidade de Mariana (`ORD-20050`) reservada na `L2`; 1 unidade reclamada 2× e 1 reclamação sem serial (51 tickets, 49 unidades); 30 compradores silenciosos (`ORD-20054..20083`); `ORD-20052` com 2 unidades; `LOTE-2026-SEP` (mesma fábrica, ~2%) para comparação; coluna `orders.carrier`; **distratores de taxa-base** (RotaSul ≈ 50% do volume; semana de promoção); "bateria estufada" com `is_health_risk=True` (risco de incêndio) | Torna o investigador avaliável (causa conhecida) e exige raciocínio com taxa-base, não contagem bruta. Gerado com `SEED=42` e `uuid5`; `test_generator_is_deterministic` garante que os CSVs versionados batem com o gerador |
| D23 | **Fábrica de LLM em duas fases** (`resolve_llm_spec` pura → `LLMSpec` com `model_version` para auditoria; `get_chat_model` constrói). Provedores `ollama` (nativo, `langchain-ollama`) e `openai_compatible` (extra opcional `.[openai]`, import tardio). **Sobrescrita por papel** via `LLM_ROLES__<PAPEL>__<CAMPO>` (papel inválido falha na inicialização; `env_ignore_empty=True`). **Agentes recebem o modelo por injeção**; testes usam `llm.testing.ScriptedChatModel` (roteiro de `AIMessage`, implementa `bind_tools` e registra chamadas/ferramentas). Smoke test opt-in: `pytest -m ollama -s` | Os falsos do LangChain não implementam `bind_tools`. Medido em 2026-11-23: `qwen3:4b-instruct` acertou ferramenta e argumento nos dois caminhos (nativo 5,9 s, `/v1` 5,5 s, modelo carregado); com `qwen3:4b` (thinking) a mesma chamada levou 35 s. No caminho `/v1` **não há `num_ctx`**: o Ollama usa o padrão do servidor (`OLLAMA_CONTEXT_LENGTH`) |
| D24 | **Ferramentas do investigador:** lista fechada `INVESTIGATOR_TOOLS` (6): `check_batch_failure_rate`, `defect_rate_by(batch_id, dimension)` (uma ferramenta com `dimension` enumerada em vez de quatro), `compare_factory_batches`, `complaint_timeline`, `search_symptoms`, `sample_defect_complaints` (máx. 8). Devolvem **taxas já normalizadas** pela base do grupo (produzidas para linha/dia; vendidas para transportadora/semana), texto livre via `mask_pii`, orçamento de **≤ 1.500 caracteres por resposta** (testado) e erros com as opções válidas. Todas as ferramentas MCP têm `ToolAnnotations` (dica ao cliente, não proteção). `get_batch_defect_symptoms` (texto sem máscara, para o dossiê humano) e `find_silent_customers` (contatos) **ficam fora** | Para modelos pequenos, poucas ferramentas e respostas curtas importam mais que o prompt; cálculo é determinístico (princípio 1). Achado: nos dados, as taxas por transportadora variam por **ruído de amostra pequena** (ExpressoNorte 0,70 com 20 unidades × RotaSul 0,52 com 42), o que vira um distrator realista, muito mais fraco que L2 0,90 × L1 0,08. O servidor MCP também valida o `enum` e devolve as opções ao modelo |
| D25 | **Nomes e pastas pela natureza da peça** (seção 8.6): `agents/` só contém agentes de LLM (`investigator.py`, `generalist.py`); `workflows/` tem `state.py`, `graph.py`, `batch_containment.py` (ex-`quality_agent`) e `response_judge.py` (ex-`judge_agent`); `integrations/specialist_liaison.py` (ex-`liaison_agent`); `core/decision_engine.py`. Sem sufixo `_agent` em arquivos. **Pendência da Etapa 10:** se o juiz ganhar ferramentas para verificar fatos por conta própria (laço), ele passa a ser agente e muda para `agents/` | Decidido em 2026-11-24, antes de qualquer arquivo existir (custo zero). Chamar workflow, adaptador ou regra de "agente" esconde a arquitetura e soa como exagero em entrevista. Descartados: manter `agents/` e só renomear arquivos (a pasta continuaria imprecisa); pasta genérica `components/` (perde a informação); `policy/` para um arquivo só |
| D22 | **Ticket com serial válido do lote e sem pedido informado conta no numerador**; serial que não corresponde ao pedido citado (outro lote, outro pedido ou unidade em estoque) não conta em lote nenhum e vai para HITL | O serial identifica a unidade física; subcontar atrasaria a contenção de um risco de segurança (bateria estufada). A posse da unidade é verificada depois, no HITL. Inconsistência nunca infla nenhum lote |
| D26 | **Agente investigador como grafo LangGraph explícito** `agent ↔ tools → finalize` (não o `create_react_agent` pronto), **em duas fases**: no laço o modelo só escolhe a próxima ferramenta; no `finalize` só converte o que achou em `InvestigationDraft` (`with_structured_output`, 1 nova tentativa). O modelo escreve o **conteúdo** (hipóteses, evidências, confiança); os **metadados** (`tools_called`, `steps`, `stop_reason`, `model_version`, duração) vêm do código. Limites: 8 passos, 2 repetições, 85% de `num_ctx`, tempo total (300 s); lista fechada verificada **no construtor** (fail-closed). Sempre devolve relatório: falha ou orçamento estourado viram `causa indeterminada`. Modelo, ferramentas e auditoria por **injeção**; `scripts/run_investigation.py` é a raiz de composição | Pedir a um modelo de 4B que decida e formate JSON ao mesmo tempo multiplica erros. Um LLM não deve declarar o que fez (pode alucinar). Os nós explícitos tornam cada limite visível e testável com o `ScriptedChatModel`. Descartados: `create_react_agent` (esconde onde entram os limites); resposta estruturada direto no laço. Medido em 2026-11-27 (seção 9) |
| D27 | **Adaptador MCP → LangChain próprio** (`integrations/mcp_tools.py`): abre sessão streamable HTTP, lista as ferramentas, mantém só as permitidas e falha (`MissingToolsError`) se faltar alguma exigida; o esquema JSON (inclusive `enum`) vem do servidor | O `langchain-mcp-adapters` exige `mcp<2`, e o projeto fixa `mcp>=2,<3` (D2). São ~100 linhas testadas em `tests/test_mcp_tools.py`; reavaliar se o oficial passar a suportar a 2.x |
| D28 | **Auditoria por interface** (`core/audit.py`, `AuditSink`): o agente grava eventos por injeção; `InMemoryAuditSink` nos testes, `SqlAuditSink` (uma transação curta por evento) em execução real. Cada chamada de ferramenta vira `tool_result` (prévia de 300 caracteres) e o relatório vira `model_interpretation` com `prompt_version` | O agente não recebe ferramenta de escrita, nem para auditoria (menor privilégio). Testes não precisam de banco. Descartado: gravar auditoria via ferramenta MCP (daria ao agente um caminho de escrita) |
| D29 | **O protocolo A2A (Agent2Agent) fica fora do núcleo**; vira extensão opcional após a Etapa 11 (Etapa 13, seção 8.7). Terminologia: o enlace com o especialista humano é **HITL**, não A2A | Todos os agentes rodam no mesmo processo e domínio de confiança; o A2A resolve delegação entre agentes **independentes e opacos** e acrescentaria rede, falhas e estado distribuído sem ganho, além de ir contra o roteamento determinístico (princípio 4). Decidido em 2026-11-26. Numeração: D26–D28 registradas ao fechar a Etapa 5 |
| D30 | **Modo C: Ollama em contêiner Docker no próprio notebook, só CPU**, em `127.0.0.1:11434` (`docker run -d --name ollama -p 127.0.0.1:11434:11434 -v ollama:/root/.ollama ollama/ollama`), para desenvolver quando o PC Windows ou a VPN não estão disponíveis. `LLM_TIMEOUT_SECONDS=300` no `.env` do notebook. **Números de latência para a Etapa 6 só valem no hardware alvo** (PC Windows) | Decidido em 2026-11-27, com o PC Windows desligado e a VPN ainda não configurada. Contêiner em vez do instalador oficial: não roda script de root, não deixa serviço residente e sai com `docker rm -f ollama`; o `127.0.0.1` evita expor um serviço sem autenticação na rede. Medido (i5-1145G7, 16 GB, Ollama 0.40.18, `qwen3:4b-instruct` Q4_K_M, `num_ctx` 4096): geração **8,8 tok/s** (igual à GPU com 34% de offload, D20); leitura de prompt **~24 tok/s**, o gargalo: ~1.500 tokens custam ~60 s |
| D31 | **O investigador só continua como agente se superar uma linha de base determinística** na eval da Etapa 6. Linha de base: workflow que roda **todas** as dimensões de `defect_rate_by` (e `compare_factory_batches`), compara cada grupo com o resto por teste estatístico (ex.: Fisher exato, com correção para comparações múltiplas) e ordena as hipóteses. Mesmo relatório (`InvestigationReport`), mesmas métricas. Desfechos: agente supera → mantém; empate → fica a opção mais simples; agente perde → **arquitetura híbrida** (o workflow faz a triagem estatística e o LLM vira um passo que interpreta, explora sintomas em texto livre com `search_symptoms` e redige) | Com 6 ferramentas baratas e dados agregados, "rodar tudo" tende a vencer "escolher com inteligência": a escolha adaptativa só compensa quando executar tudo é caro ou o espaço de ações é aberto (texto livre, muitas fontes). Recomendação do "Building effective agents": a solução mais simples que resolve; autonomia só quando melhora o resultado. As ferramentas também cercam o agente: ele só acha causas nas dimensões que elas expõem. Decidido em 2026-11-28. Descartados: criar a linha de base só se o agente for mal (sem ela não há como saber); mudar para híbrido já (decidir antes de medir) |
| D32 | **Segundo cenário de avaliação na Etapa 6: causa só visível em texto.** Um lote sintético novo cuja causa **não** aparece em nenhuma dimensão agregada (taxas por linha, dia, transportadora e semana sem diferença significativa), mas está em texto não estruturado: ex.: um registro de manutenção ("troca do fornecedor do separador em 28/09") e/ou um sintoma específico nas reclamações. Exige estender o gerador (D21, mantendo `SEED` e `uuid5`) e expor a fonte nova por **ferramenta de leitura** (ex.: busca em registros de manutenção, com `mask_pii` e orçamento de resposta). A linha de base (D31) falha **por construção**; mede-se se o agente encontra a causa. **Planejado, não desenhado:** detalhes (fonte, tabela, ferramenta) decididos no início da Etapa 6 | Com só o cenário 1 (causa estruturada), a eval só mostra onde a estatística vence. O cenário 2 testa a hipótese que justificaria o agente: ligar evidências heterogêneas e textuais que nenhuma regra antecipa. Resultado esperado e honesto: "no estruturado, a estatística vence; no não estruturado, o agente justifica o custo". Trade-off: a ferramenta nova leva o investigador a 7 ferramentas (o desenho para modelos pequenos pede ~6); avaliar fundir ou trocar ferramentas. Lembrete para dados reais: sem causa plantada, a eval exige incidentes históricos com causa confirmada. Decidido em 2026-11-28 |
| D34 | **Cenário 2 da avaliação (Etapa 6b):** fábrica `FAC-MG-04`, caixas de som; `LOTE-2026-SPK-AGO` saudável (2%) e `LOTE-2026-SPK-OUT` com 40% de defeito **igual** nas duas linhas (20/20, estratificado) e sem padrão por dia, transportadora ou semana (nenhum teste significativo após Holm, testado). A causa está só em texto: tabela `production_events` (fábrica, linha ou todas, data, categoria em `String`, descrição) com a troca do fornecedor do separador das células de bateria em 28/09 (qualificação dispensada); distrator textual: queda de energia na L2 em 04/10, refutada pelas taxas. Gerador com `Random(SEED + 2)`: cenário 1 idêntico byte a byte. Nova ferramenta `production_log(batch_id)` (60 dias até a fabricação, ≤ 8 eventos, `mask_pii`, ~970 caracteres). **Conjunto de ferramentas v2** (`TOOLSET_VERSION`): `production_log` entra e `complaint_timeline` sai de `INVESTIGATOR_TOOLS` (continua no servidor), mantendo 6. **Prompt v2**: cita registros de produção e "coincidência no tempo não prova causa" | Fonte realista para "o que mudou na fábrica" e curta o bastante para o orçamento; esconder a causa só nas reclamações não exigiria juntar fontes. A troca de ferramenta veio de dado: na 6a, `complaint_timeline` foi chamada em 5/5 execuções e nunca virou evidência. Descartados: 7 ferramentas; fundir o registro em `compare_factory_batches` (estoura o orçamento); laudo ou e-mail de fornecedor (texto longo). Decidido em 2026-11-29 |
| D35 | **Integridade da avaliação (Etapa 6c.1):** (1) **anti-vazamento**: cada cenário declara `leak_terms` e `tests/test_eval_integrity.py` varre tudo o que o modelo recebe (prompts, esquema do `InvestigationDraft`, descrições e esquemas das ferramentas como chegam pelo MCP, mensagens de erro); falha se aparecer termo-resposta. Removidos 3 vazamentos: docstrings de `search_symptoms` ("estufada", "tela", "pulseira") e de `production_log` ("troca de fornecedor") e a mensagem de erro de `search_symptoms`. Ferramentas v3. (2) `ToolCallRecord.result` guarda o que a ferramenta devolveu (≤ 2.000 caracteres; fora do payload de auditoria do relatório). (3) Métrica **número sem lastro**: números das hipóteses ausentes dos resultados, com tolerância **relativa** de 1% (uma absoluta deixava "0,02%" casar com zeros). (4) `evals/environment.keep_awake()` impede a suspensão do Windows durante `run_eval.py`; cada execução grava início e fim (UTC) | A 6b mostrou que a descrição de uma ferramenta pode soprar a resposta e que suspensão do sistema invalida medições. A métrica de números foi validada nas hipóteses reais da 6b (pega "0,02%" em 2 execuções, 0 falsos positivos em ~74 números). Limite: não pega frase falsa com número verdadeiro. Decidido em 2026-11-30 |
| D33 | **Infraestrutura de avaliação (Etapa 6a):** pacote `evals/` na raiz (cenários, métricas, runner), com testes em `tests/`; `scripts/run_eval.py` grava cada rodada em `evals/results/<data>_<rótulo>/` (`config.json` com modelo, `num_ctx`, `prompt_version`, commit e hardware; `results.jsonl` gravado a cada execução; `summary.md`), **versionado**. **N = 5** execuções por sistema e cenário. Linha de base em `workflows/statistical_baseline.py` com **`scipy.stats.fisher_exact`** (unilateral, grupo × resto da dimensão) e **Holm** implementado à mão (testado). Métricas por código, a partir do registro de ferramentas: acerto top-1 (regex da causa na hipótese 1 + `root_cause_identified`), afirmação sem evidência (hipótese cita fonte nunca consultada com sucesso), afirmação de ausência sobre fonte não consultada (só frases como "não há dados"), distrator com confiança média/alta, fontes exploradas, passos, chamadas, motivo de parada, tempo | Código de avaliação é código do projeto (importado pelo script e testado), não teste; por isso saiu de `tests/evals/`. scipy em vez de Fisher à mão: estatística própria é onde nascem bugs silenciosos, e ele entra de qualquer forma com o scikit-learn (Etapa 7). Resultados versionados porque são a evidência das decisões (D31). **Limites conhecidos das métricas:** reconhecem o assunto por palavra-chave (paráfrases escapam) e **não** verificam números contra os resultados das ferramentas nem generalização a partir de amostra (ver seção 9). Decidido em 2026-11-29 |
| D36 | **Compensação ao cliente (reembolso, troca, cupom) em três degraus, medidos nesta ordem** (seção 8.8): **A** regras do `decision_engine` sobre um registro de compensações (**linha de base obrigatória**, mesma lógica da D31) → **B** passo de LLM que **só extrai fatos** do histórico em texto (ex.: "já recebeu compensação por este defeito: sim, evidência: conversa de 12/03"), com a política calculando o remédio e o valor → **C** agente de caso, somente leitura, **só se B falhar por não caber o histórico no contexto** (`num_ctx` 4096), medido com um cenário de histórico longo. Nenhum degrau recebe ferramenta de escrita; dinheiro só sai por decisão do código (princípios 1 e 2) | Escolha do dono em 2026-11-30. A sozinho não lida com histórico em texto (conversas, promessas, trocas anteriores); D (agente que decide e executa) contraria os princípios 1 e 2 e arrisca efeitos irreversíveis. Extrair fatos é mais seguro que propor o remédio: o modelo nunca escreve um valor em dinheiro e a saída é verificável contra o texto. B é uma chamada única (workflow), mais barata que C; C só ganha o lugar quando o modelo precisa escolher o que ler. **Pré-requisito:** o dataset atual não tem histórico (1 pedido por cliente, só tickets `defective_item`, nenhuma compensação registrada; `total_orders` não bate com `orders`); o desenho dos dados fica para a discussão de dados. Descartados: A como solução final; D; propor o remédio pelo LLM |
| D37 | **Copiloto do especialista de lote, não substituto** (Etapa 8, seção 8.5): o investigador ganha um modo de conversa em que o especialista faz perguntas sobre o dossiê e o agente responde com as **mesmas ferramentas de leitura**. Confirmar a causa raiz e autorizar o recall continuam sendo do humano | Escolha do dono em 2026-11-30. Recall é irreversível e tem implicação legal (CDC art. 10); substituir o especialista contraria o princípio 2. Reaproveita ferramentas, limites e auditoria do investigador; a peça nova é o diálogo em várias rodadas. Descartado: agente com autoridade de decisão sobre causa raiz e recall |
| D38 | **Dados de histórico de cliente (2026-12-01).** (1) **Campos derivados calculados, nunca gravados:** `customers` só guarda identificação; `tier`, `first_order_at`, `lifetime_value`, `spend_last_6m`, `total_orders` e `return_rate` vêm de `core/customer_metrics.py` (função pura + carregador SQL) numa **data de referência explícita** (`as_of`). (2) **Regras (escolha do dono, revisadas em 2026-12-01):** **VIP = primeiro pedido há pelo menos 1 ano E gasto líquido nos últimos 6 meses (183 dias) ≥ R$ 2.000**; New = no máximo 1 pedido (não se sobrepõe ao VIP); Regular = o resto. `return_rate` = reembolsos e trocas **aprovados** / pedidos entregues (cupom não conta). **Fraude = `return_rate` ≥ 0,30 em qualquer tier, só com pelo menos 4 pedidos entregues** (`is_return_rate_suspicious`; antes: só `New`, sem amostra mínima). O bônus `W_ltv` (+15) continua sobre o valor de toda a vida. (3) **Decisões de produto tomadas por Claude** (revisáveis): "6 meses" = 183 dias; mínimo de **4** pedidos entregues (o menor número em que uma única devolução não dispara: 1/4 = 25%); "R$ 2.000 mil" lido como R$ 2.000,00; "líquido" desconta só reembolsos aprovados; `orders.carrier_status` **continua gravado** como resumo, testado contra `shipment_events`. (4) **Tabelas novas:** `compensations`, `shipment_events`, `ticket_messages`. (5) **Mensagens escritas por Claude** (opção do dono), 80 rotuladas em `data/source/customer_messages.csv` (6 intenções; saúde, ameaça judicial, caixa vazia, tentativas de manipulação, ironia, negação, gíria) e 9 conversas em `conversations.csv`, uma com **promessa de cupom só no texto** (caso do degrau B). `author=llm:claude`, `reviewed=false`, `split=dev`: as mensagens do dono serão o conjunto de teste. (6) **Isolamento da Etapa 6:** geradores próprios (`SEED+3` histórico, `SEED+4` entregas), lotes novos só em fábricas não avaliadas (`FAC-PR-05`) e `tests/test_frozen_scenarios.py` com a impressão digital (SHA-256) dos cenários 1 e 2 | Uma fonte da verdade só: o Carlos tinha `total_orders=12` com 1 pedido no banco. Data de referência explícita porque "últimos 6 meses" e "1 ano de casa" mudam sozinhos com o tempo. Mensagens por Claude: mais variadas e rápidas que o modelo local, geradas uma vez; o risco é o "sotaque" de LLM inflar métricas, por isso o teste final usa mensagens do dono. **Achado que mudou a regra:** sem amostra mínima, a fraude marcava 11 clientes, 6 deles com 1–2 pedidos e uma troca por defeito; com o mínimo de 4, marca os 5 planejados. Descartados: Olist (complexidade agora); gravar os campos e testar a coerência |
| D39 | **Compensações que não são devolução ganham tipos próprios** (escolha do dono, opção b): `partial_refund` (dinheiro de volta, cliente fica com o produto) e `reshipment` (reenvio por extravio). Ficam **fora** do `return_rate` e entram em contagens próprias (`partial_refunds_count`, `reshipments_count` em `CustomerMetrics`). O reembolso parcial **desconta do gasto líquido** (é dinheiro devolvido); o reenvio não. Dados: um caso honesto de cada (arranhão; extravio com rastreio parado, nunca entregue) e um padrão repetido de cada (3 reenvios de pedidos que o rastreio mostra **entregues**; 3 reembolsos parciais em 2 meses), com gerador próprio (`SEED+5`) e 5 mensagens reservadas (`N01`–`N05`). **As regras de risco (limiares e janelas) ficam para a Etapa 7**, decididas pelo dono | São vetores conhecidos de fraude ("me dá desconto que eu fico", "não recebi") com sinais diferentes; numa taxa única, um cliente azarado com a transportadora pareceria devolvedor e não haveria como escrever uma regra específica. Cada indicador mede um comportamento só, e o `rule_id` diz qual disparou. Custo aceito: até a Etapa 7, esses casos não pesam em nenhuma regra. Decidido em 2026-12-02. Descartados: (a) registrar como `refund`/`replacement` na taxa; (c) tipos próprios também contados na taxa (mistura comportamentos e conta duas vezes) |
| D40 | **Cenário 3 reservado (hold-out da 6c) e rastreio do código das rodadas.** `c3_transporte_reservado` (`LOTE-2026-MON-OUT`, fábrica `FAC-RS-06`, `SEED+6`): TransVale 26/30 com defeito contra 6/40 e 2/20; linhas, dias e semanas sem sinal (Fisher + Holm: só TransVale significativo, testado); armadilha que imita o cenário 2 (troca do fornecedor da cola em 20/08, anterior aos dois lotes, refutada pelo lote anterior saudável). `holdout=True`: fora de `SCENARIOS`, e `run_eval.py` só o aceita com `--include-holdout`; impressão digital própria em `tests/test_holdout_scenario.py`; a dos cenários 1 e 2 passou a filtrar eventos pelas fábricas avaliadas (valor inalterado). `config.json` grava `git describe --dirty`: código não commitado vira `<hash>-dirty` | Ajustar prompt e ferramentas olhando os mesmos 2 cenários é ajustar no conjunto de teste; um cenário nunca usado no desenvolvimento mede se a melhoria generaliza. A armadilha pega um agente que decorou "troca de fornecedor = causa". Sem `-dirty`, uma rodada com código não commitado ficaria registrada com o hash anterior e pareceria irreprodutível. Descartados: causa por dia de fabricação (parecida com o cenário 1); causa só em sintoma (parecida com o cenário 2). Decidido em 2026-12-02 |

## 6. Modelo de dados e fórmulas

### 6.1 Tabelas (PostgreSQL 16, SQLAlchemy 2.0 async)

- **`customers`**: `customer_id` UUID PK · `name` · `email` único · `phone` único. **Só identificação (D38):** `tier` ∈ {`VIP`,`Regular`,`New`}, `first_order_at`, `lifetime_value`, `spend_last_6m`, `total_orders` e `return_rate` são calculados por `core/customer_metrics.py` numa data de referência.
- **`batches`**: `batch_id` PK (ex.: `LOTE-2026-11-A`) · `product_id` · `product_name` · `manufacturing_date` · `factory_code` · `total_units_produced` · `is_blocked` (default false) · `proactive_recall_triggered` (default false).
- **`orders`**: `order_id` PK · `customer_id` FK · `product_id` · `batch_id` FK · `order_value` · `carrier_status` ∈ {`in_transit`,`delivered_signed`,`delayed`} · `carrier` (transportadora: `RotaSul`, `TransVale`, `ExpressoNorte`; D21) · `purchase_date`. O booleano `proactive_alert_sent` foi **removido** (Etapa 1) em favor de `proactive_alert_events`.
- **`units`** *(novo, D6)*: `serial_number` PK · `batch_id` FK · `product_id` · `order_id` FK anulável · `production_line` · `manufactured_at`. As colunas de produção existem para a investigação de causa raiz.
- **`tickets`**: `ticket_id` UUID PK · `thread_id` (sessão LangGraph) · `customer_id` FK · `order_id` FK anulável · **`serial_number` FK anulável para `units`** · `channel` ∈ {`whatsapp`,`email`,`reclame_aqui`} · `message_text` · `intent` (`defective_item`, `shipping_delay`, `health_issue`, `refund_request`, `tracking_inquiry`, `other`) · `sentiment_score` −1.0..1.0 · `sentiment_label` ∈ {`Positivo`,`Neutro`,`Negativo`,`Extremamente Negativo`} · `is_health_risk` · `batch_flagged` · `priority_score` 0..100 · `autonomy_status` ∈ {`auto_resolved`,`human_in_the_loop`,`escalated_specialist`} · `created_at`. `serial_number NULL` significa "unidade não identificada".
- **`proactive_alert_events`**: `event_id` · `order_id` FK, **`UNIQUE(order_id)`** (`uq_alert_per_order`: um alerta por pedido; novas tentativas atualizam a linha) · `status` ∈ {`pending`,`attempted`,`failed`,`delivered`} · `template_id` (D11; hoje `recall_alert_v1`) · `attempts` · `provider_message_id` · `last_error` · `created_at`/`updated_at`/`delivered_at`. **Só conta como alerta enviado após `delivered`** (confirmação do provedor). Enfileirar usa `INSERT ... ON CONFLICT DO NOTHING` (idempotente).
- **`production_events`** *(Etapa 6b, D34)*: `event_id` PK · `factory_code` · `production_line` anulável (NULL = todas) · `occurred_at` · `category` (`maintenance`, `calibration`, `quality_check`, `supplier_change`, `incident`; texto, não enum) · `description`. Fonte de texto para a investigação.
- **`compensations`** *(D38)*: `compensation_id` · `customer_id` FK · `order_id` FK · `ticket_id` FK anulável · `kind` ∈ {`refund`,`replacement`,`coupon`,`partial_refund`,`reshipment`} (os dois últimos não são devolução, D39) · `amount` · `status` ∈ {`pending`,`approved`,`rejected`} · `decided_by` (`human:<id>` ou `auto`) · `rule_id` · `reason` · `created_at`. Fonte da verdade da taxa de devolução e das regras de velocidade e teto diário (7.2).
- **`shipment_events`** *(D38)*: `event_id` · `order_id` FK · `status` ∈ {`posted`,`in_transit`,`out_for_delivery`,`delivery_failed`,`delivered`} · `occurred_at` · `location` · `estimated_delivery` (no `posted`). `orders.carrier_status` é o resumo na data de referência (testado).
- **`ticket_messages`** *(D38)*: `message_id` · `ticket_id` FK · `seq` (2.., a abertura fica em `tickets.message_text`) · `author` ∈ {`customer`,`agent`} · `text` · `created_at`. `UNIQUE(ticket_id, seq)`.
- **`audit_events`**: `event_id` · `thread_id` · `kind` ∈ {`model_interpretation`,`tool_result`,`rule_applied`,`decision`,`action`} · `payload` JSON (sem dados pessoais desnecessários) · `model_version` / `rule_id` · timestamp. **Atenção (divergência 10 da seção 9):** todas as colunas enum gravam o **nome** do membro (`TOOL_RESULT`, `DELIVERED_SIGNED`, `REGULAR`), não o valor listado aqui; em SQL cru, filtrar por nome.

### 6.2 Fórmulas determinísticas

**Taxa de falha do lote** (disparada quando `intent == 'defective_item'`):

```
taxa = unidades distintas identificadas com defeito no lote / total_units_produced
```

- Numerador: `COUNT(DISTINCT tickets.serial_number)` dos tickets `defective_item` do lote com serial não nulo. Várias reclamações da mesma unidade contam **uma**.
- Reclamações sem serial identificável são contadas **à parte**, fora do numerador, e exibidas junto da taxa (a taxa pode estar abaixo da incidência real).
- Serial informado que não existe em `units` ou pertence a outro lote **não entra** no numerador e vai para HITL.
- **Regra exata implementada (Etapa 2, D22):** um ticket `defective_item` entra no numerador se `units.batch_id = lote` **e** (`tickets.order_id IS NULL` **ou** `tickets.order_id IS NOT DISTINCT FROM units.order_id`). Tickets ligados ao lote (pelo pedido ou pelo serial) que têm serial mas falham nessa condição são `inconsistent_serial_complaints_count` (HITL). Serial inexistente não pode ser gravado (FK): o ticket fica com `serial_number NULL` e cai em `unidentified_complaints_count`. Limiar `>= 0.50` em `core/policy_config.py` (`Decimal`, `rule_id = batch.failure_rate.critical_v1`). Saída validada por `BatchFailureMetrics`.
- **Taxa ≥ 0.50:** (1) marca `batch_flagged` no ticket e bloqueia o lote (`is_blocked = true`); (2) alerta proativo aos "clientes silenciosos"; (3) aciona o especialista humano (HITL) com dossiê e dispara o investigador.

**Clientes silenciosos:** a elegibilidade é **por pedido**. Um pedido do lote é elegível se não há reclamação de defeito referente ao produto/lote daquele pedido e não há alerta com status `delivered`. Implementado como: não existe ticket `defective_item` com `order_id` = pedido **ou** com serial de uma unidade do pedido; e não existe `proactive_alert_events` `delivered` do pedido. Outros pedidos do mesmo cliente não interferem. A ferramenta devolve `silent_orders` (com contato do cliente: **nunca** entregá-la ao investigador; menor privilégio/LGPD).

**Priority score** (ordena a fila, não autoriza ações):

```
priority_score = min(100, W_tier + W_ltv + W_sentimento + W_canal)
W_tier:        VIP +35 · Regular +15 · New +5
W_ltv:         +15 se lifetime_value >= 1500.00
W_sentimento:  +25 se sentiment_score <= -0.7 · +10 se sentiment_score < 0
W_canal:       reclame_aqui +25 · whatsapp +10 · email +5
```

`W_tier` usa o tier **calculado** (VIP = 1 ano de casa e gasto líquido de 6 meses ≥ R$ 2.000) e `W_ltv` usa o `lifetime_value` líquido de toda a vida (D38): um ex-VIP perde o +35, mas mantém o +15.

## 7. Fluxo, autonomia e guardrails

### 7.1 Fluxo

```text
[WhatsApp | E-mail | Reclame Aqui] -> [Adapter -> StandardTicket]
        -> [Classificador (modelo): intenção, sentimento, risco de saúde, ameaça judicial, caixa vazia]
           + regex (serial, pedido) + regras lexicais (segundo sinal)
        -> [decision_engine: PolicyDecision AUTO | HITL | HARD_STOP]
              |-- saúde ........ HARD_STOP: texto padrão prudente + equipe de Qualidade/Médica/Jurídica
              |-- ameaça judicial  HITL prioritário: acuse neutro + atendimento humano
              |-- defective_item . [batch_containment (workflow): taxa do lote]
              |        taxa >= 0.50: bloqueio + alertas por template + dossiê ao especialista
              |                      (specialist_liaison, HITL)
              |                      + [investigator (AGENTE, somente leitura)] anexa hipóteses ao dossiê
              |-- demais ........ [generalist (AGENTE ReAct, ferramentas de leitura)]
                                        -> [response_judge (passo avaliador)] -> envio
                                           (se o juiz e a política aprovarem)
        HITL: o grafo pausa por thread_id e retoma quando o especialista responde (webhook).
```

**Pendências de fluxo encontradas em 2026-11-30 (resolver na Etapa 8, divergência 12 da seção 9):**
1. **Saúde esconde o lote.** Com roteamento exclusivo e `HARD_STOP` em primeiro, um ticket `defective_item` com `is_health_risk=True` (o sintoma plantado no lote DEF, "bateria estufada") vai só para o humano e **nunca dispara a contenção**: os casos mais graves não acionam o bloqueio. Proposta: duas trilhas independentes, (a) **o que responder a este cliente** (aqui a precedência `HARD_STOP` > `HITL` > `AUTO` vale) e (b) **o que este ticket diz sobre o lote** (todo `defective_item` alimenta `batch_containment`, qualquer que seja a trilha a).
2. **O cliente que reclamou de defeito não recebe resposta nem remédio.** O ramo `defective_item` só cuida do lote. Falta o caminho de compensação (D36, seção 8.8) e a resposta pelo generalista.
3. **Taxa < 0,50** não tem caminho no diagrama: só registra a taxa (e o ticket segue a trilha a).
4. **O dossiê não espera o investigador** (50–130 s, pode estourar o tempo): sai na contenção e recebe as hipóteses depois.

### 7.2 Arquitetura de guardrails (D7)

Não existem valores universais de mercado (dependem do custo do erro); o padrão é o **desenho**:

1. **Fail-closed.** Na dúvida, não executa: encaminha a humano.
2. **Modelo propõe, política decide.** Modelos devolvem campos estruturados com probabilidade/confiança. O `decision_engine` devolve `PolicyDecision` (Pydantic): `outcome` ∈ {`AUTO`,`HITL`,`HARD_STOP`}, `reasons` (lista de `rule_id`), `required_approver`.
3. **Precedência fixa:** `HARD_STOP` > `HITL` > `AUTO`. A primeira regra que dispara vence; o `rule_id` vai para a auditoria.
4. **Risco assimétrico.** Saúde/segurança é de alta revocação: aceita falso positivo, nunca falso negativo.
5. **Incerteza é gatilho de HITL:** (a) confiança da intenção abaixo do limiar; (b) saída do modelo inválida no schema após 1 nova tentativa; (c) **discordância entre sinais** (ex.: modelo diz neutro, texto contém "procon"); (d) identificação ambígua de cliente, pedido ou serial; (e) dado essencial ausente; (f) falha de API ou timeout.
6. **Entrada não confiável.** Mensagem do cliente e saídas de ferramentas são dados, nunca instruções (prompt injection). Ferramentas de escrita só executam com decisão do motor determinístico; cada nó/agente tem lista explícita de ferramentas (menor privilégio).
7. **Dinheiro em camadas:** limite por ação, limite de velocidade por cliente e teto diário com *circuit breaker*.
8. **HITL bem projetado:** aprovação vinculada à ação específica, com evidências; SLA e *timeout* seguro (não executa, escala); registra quem aprovou.
9. **Kill switch:** flag `FORCE_HITL` desliga toda a autonomia.
10. **Avaliação contínua:** conjunto dourado (incluindo adversariais) no `pytest`; amostragem de casos auto-resolvidos para revisão humana.
11. **Privacidade (LGPD):** mascarar dados pessoais em logs, auditoria e antes de enviar texto a qualquer serviço externo.

**Valores iniciais** (configuráveis em `core/policy_config.py`; a calibrar):

| Regra | Valor inicial | Resultado |
|---|---|---|
| Confiança da intenção | < 0.75 | `HITL` |
| Risco de saúde/segurança | P ≥ 0.30 **ou** palavra-chave | `HARD_STOP`, **sempre humano, sem exceção**. Resposta ao cliente: só o texto padrão prudente, sem assumir culpa |
| Ameaça judicial (Procon, processo, advogado) | modelo **ou** regra lexical | `HITL` prioritário, **sempre humano, sem exceção**. Resposta automática: só acuse neutro, sem mérito |
| Sentimento | ≤ −0.8 | `HITL` prioritário |
| Sentimento | entre −0.8 e −0.5 com baixa confiança | `HITL` |
| Suspeita de fraude | `return_rate` ≥ 0.30 em qualquer tier **com pelo menos 4 pedidos entregues** (D38), **ou** "caixa vazia" com `delivered_signed` | `HITL` |
| Reembolsos parciais e reenvios repetidos (D39) | limiares e janela **a decidir pelo dono na Etapa 7**; o reenvio de pedido com entrega registrada no rastreio é o padrão "não recebi" | `HITL` (proposto) |
| Valor da ação | ≤ R$ 100 | `AUTO` se VIP de baixo risco (`return_rate` < 0.10) |
| Valor da ação | R$ 100 a R$ 500 | `AUTO` só com todos os checks e alta certeza; senão `HITL` |
| Valor da ação | > R$ 500 | supervisor (`HITL`) |
| Velocidade | até **2 reembolsos automáticos por cliente em 30 dias**, só com **alta certeza** (confiança ≥ 0.90 nos campos relevantes e todos os checks) | a partir do 3º, ou sem alta certeza → `HITL` |
| Teto diário de reembolsos automáticos | R$ 3.000,00 (simulação) | *circuit breaker* → `HITL` |

Autonomia total permitida: rastreio e dúvidas de entrega; contenção e alerta proativo de lote ≥ 50% (a ordem formal de **recall** e o encerramento da causa raiz exigem o especialista humano); fast-track VIP de baixo risco dentro dos limites acima.

## 8. Componentes

### 8.1 Classificador de mensagens (modelo, não agente) — D9, D12, D16

Recebe texto e devolve rótulos com probabilidades. Não gera linguagem, não chama ferramentas, não decide.

**Interface:** `TriageClassifier` (Protocol) com `async classify(ticket) -> TriageResult` (Pydantic: valor e probabilidade/confiança por campo, mais `model_version` e `provider`). Campos: `intent`, `sentiment_score`, `is_health_risk`, `legal_threat`, `empty_box_claim`. **Serial e pedido não são classificação:** vêm de regex (D10).

**Implementações, na ordem didática:**

| Ordem | Implementação | Custo | Observações |
|---|---|---|---|
| 1 | `FakeTriageClassifier` + regras lexicais | grátis | Determinística, para testes e demo offline. As regras lexicais ficam como **segundo sinal independente** em todas as configurações |
| 2 | Zero-shot NLI (ponte) | grátis | Multilíngue: `MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7` (MIT; o card não reporta acurácia em português; dados traduzidos por máquina). Só inglês: `facebook/bart-large-mnli` |
| 3 | **Classificador treinado localmente** | grátis | Embeddings multilíngues + regressão logística sobre nosso conjunto rotulado; sentimento como outra "cabeça" sobre os mesmos vetores. Probabilidades calibráveis, milissegundos em CPU |
| 4 | `LLMTriageClassifier` | grátis (Ollama) | Saída estruturada; mais lento; probabilidades não calibradas |
| opcional | `JevTriageClassifier` | **pago** | TypeSafe Jev via `typesafe-sdk` (`AsyncTypeSafeClient`). Inglês é o idioma principal; português não documentado. Fixar versão (`jev-1.14.0`, não `jev-latest`) e registrar o campo `model`. `Noul` devolve só probabilidade, sem `confidence`. Mapeamento: `intent`→`Choice`, `sentiment`→`Score`, `is_health_risk`/`legal_threat`/`empty_box_claim`→`Noul` |

**Estratégia de tradução (D16):** `TranslatingClassifier` é um *decorator* que traduz a mensagem para inglês e delega a um classificador em inglês. Regras:
1. Regex (serial, pedido) e regras lexicais rodam **sempre no texto original em português**.
2. A tradução alimenta somente o classificador; guardar original e tradução na auditoria (com PII mascarada).
3. Tradutor atrás da interface `Translator`. Candidatos gratuitos e locais: `Helsinki-NLP/opus-mt-ROMANCE-en` (existe no Hugging Face; verificar qualidade em português) ou o LLM local via Ollama. NLLB é outra alternativa a verificar.
4. Riscos: **erros se compõem** (tradução + classificação), perda de negação, ironia e gíria, nomes próprios ("Procon", "Reclame Aqui"), latência de mais um modelo.
5. **Decisão por dados:** comparar no mesmo conjunto dourado o multilíngue nativo contra traduzir+inglês, por campo, priorizando **revocação de saúde e ameaça judicial**. Adotar só se vencer.

**Calibração e avaliação:** conjunto dourado em português (mensagens sintéticas revisadas à mão, incluindo adversariais), com matriz de confusão e curva de calibração por campo. É o critério para escolher a implementação ativa.

### 8.2 Agente investigador de causa raiz — D14, D15, D17 (primeiro a implementar)

Agente de LLM **autônomo e somente leitura**, acionado quando a taxa do lote atinge 0.50 (e por script, durante o desenvolvimento). Recebe só o objetivo ("investigar a causa provável do defeito no lote X") e decide quais ferramentas chamar e em que ordem.

- **Ferramentas (MCP, só leitura, dados agregados e sem PII)**, em `mcp_server/investigation_tools.py` (implementadas na Etapa 4, D24): `check_batch_failure_rate`; `defect_rate_by(batch_id, dimension ∈ {production_line, manufacturing_day, carrier, purchase_week})`; `compare_factory_batches`; `production_log(batch_id)` (desde a 6b, no lugar de `complaint_timeline`, D34); `search_symptoms(batch_id, term)`; `sample_defect_complaints(batch_id, limit≤8)`. O agente recebe **só** `INVESTIGATOR_TOOLS` (v2).
- **Saída** (`InvestigationReport`, Pydantic): `hypotheses[]` (descrição, evidências, testes executados, confiança), `unknowns[]`, `recommended_checks[]`, `tools_called[]`, `stop_reason`. O agente pode concluir "causa indeterminada". Tudo é **hipótese para o especialista validar**, nunca recall.
- **Implementação (Etapa 5, D26–D28):** `agents/investigator.py`, grafo LangGraph `agent ↔ tools → finalize`; o modelo vem de `get_chat_model(role="investigator")` e as ferramentas do servidor MCP via `integrations/mcp_tools.py`, ambos injetados por `scripts/run_investigation.py`. O laço e o `finalize` são fases separadas; os metadados do relatório são preenchidos pelo código. Prompt versionado (`PROMPT_VERSION = investigator.prompt.v1`) e gravado na auditoria.
- **Desenho para modelos pequenos (D19):** poucas ferramentas (até ~6), com nomes claros, argumentos simples e **respostas compactas** (agregados curtos, nunca tabelas grandes, para não estourar o contexto); instruções de sistema curtas e explícitas; temperatura 0; saída final validada pelo schema com **uma nova tentativa** em caso de erro; se falhar de novo, devolver relatório `causa indeterminada` em vez de inventar. Modelos pequenos tendem a escolher a ferramenta errada ou repetir chamadas: o limite de passos e a detecção de chamadas repetidas protegem contra laços inúteis.
- **Controles:** lista fixa de ferramentas de leitura (verificada no construtor); limite de passos (8), de chamadas repetidas (2), de contexto (85% de `num_ctx`, porque acima disso o Ollama cortaria o prompt de sistema em silêncio) e de tempo (300 s); saída estruturada; cada chamada de ferramenta vai para `audit_events`; dados de ferramentas tratados como dados, não instruções.
- **Avaliação (eval):** os dados sintéticos **plantam uma causa conhecida**: ≥ 90% das unidades defeituosas vêm da linha `L2`, com sintoma "bateria estufada", além de **distratores** (atrasos de transportadora, semana de compra). Critério de sucesso: a hipótese principal aponta `L2`; métricas secundárias: passos usados, ferramentas irrelevantes chamadas, alucinações (afirmação sem evidência). Comparar modelos locais entre si e, depois, com uma API externa. **Linha de base determinística obrigatória (D31):** a mesma eval roda um workflow que testa todas as dimensões e ordena por teste estatístico; o agente precisa superá-lo (acerto, afirmações sem evidência, uso de texto livre) para justificar a autonomia, considerando também o custo em tempo. **Dois cenários (D32):** (1) causa estruturada (`L2`, atual), onde a linha de base deve empatar ou vencer; (2) causa só visível em texto (ex.: registro de manutenção), onde a linha de base falha por construção e se mede se o agente encontra a causa. **Medido no cenário 1 (6a, 2026-11-29, GPU):** linha de base 5/5 em 0,1 s sem distratores; agente 5/5 em 109 s (mediana), mas com distrator confiante em 5/5 (seção 9). **Medido no cenário 2 (6b, 2026-11-30):** linha de base 0/5 (falha por construção); agente **5/5** em 129 s, ligando registro de produção, comparação entre lotes e taxas (seção 9).

### 8.3 Generalista ReAct — D14

Atende rastreio, dúvidas de entrega e faz o atendimento inicial (acuse, perguntas de esclarecimento). Agente ReAct com **ferramentas MCP de leitura** (`lookup_order`, `lookup_customer`, histórico). É o único que redige texto livre ao cliente, e só dentro do que a política autorizou. Nunca recebe ferramentas de escrita.

### 8.4 Juiz da resposta — D14, D25

Passo avaliador do workflow (`workflows/response_judge.py`; LLM-as-judge, padrão *avaliador-otimizador*), sem laço nem ferramentas, que confere o rascunho do generalista **antes do envio**: aderência à política, ausência de promessa não autorizada, ausência de admissão de culpa, coerência com os dados consultados, tom. Devolve veredito estruturado (`aprovar` | `reescrever` | `escalar`). Não substitui a política: o `decision_engine` continua tendo a palavra final. Avaliar o próprio juiz com casos conhecidos (respostas boas e ruins). Se na Etapa 10 ele receber ferramentas para conferir fatos por conta própria, vira agente e muda para `agents/` (D25).

### 8.5 Orquestrador, política e enlace

- **Orquestrador** (`workflows/graph.py`, estado em `workflows/state.py`): `StateGraph` com **roteamento determinístico** (não um LLM supervisor), checkpoint por `thread_id`, pausa para HITL e retomada.
- **`core/decision_engine.py`**: política determinística; não é agente.
- **`workflows/batch_containment.py`**: detecção e contenção do lote (workflow determinístico com ferramentas MCP).
- **`integrations/specialist_liaison.py`**: adaptador de enlace HITL com o especialista via Slack/Teams (não raciocina; **não** é o protocolo A2A, ver 8.7). Publica o **dossiê técnico** (canal de origem, sintomas, `batch_id`, `factory_code`, `manufacturing_date`, `product_id`, volume produzido vs. taxa, contenção já executada e contagem de clientes silenciosos alertados, hipóteses do investigador) e botões de retorno (ex.: "Registrar causa raiz e confirmar recall do lote X"). O webhook de resposta valida o token, registra o diagnóstico e retoma o grafo (`graph.ainvoke(None, config={"configurable": {"thread_id": ...}})`).
- **Copiloto do especialista (D37):** modo de conversa do investigador. O especialista pergunta sobre o dossiê ("as unidades defeituosas da L1 têm o mesmo sintoma?") e o agente responde com as ferramentas de `INVESTIGATOR_TOOLS`, com os mesmos limites e a mesma auditoria. Mensagens do especialista são confiáveis quanto à origem, mas o agente continua sem ferramenta de escrita: registrar causa raiz e confirmar recall são botões do humano no `specialist_liaison`. Mesmo formato do `INPUT_REQUIRED` do A2A (8.7), sem usar o protocolo.
- **Ingestão omnichannel** (`api/adapters/omnichannel.py`): WhatsApp (estilo Evolution API/Meta Cloud API: `data.key.remoteJid`, `data.message.conversation`), e-mail (estilo SendGrid Inbound Parse: `from`, `subject`, `text`), Reclame Aqui (`consumer_username`, `title`, `complaint_body`) → `StandardTicket`.

### 8.6 Modelo, workflow ou agente? (nota didática)

Distinção do texto "Building effective agents" (Anthropic): *modelo de classificação* (entrada → rótulos, sem ferramentas nem laço); *workflow* (caminho definido em código, o LLM pode ser um passo); *agente* (o LLM decide dinamicamente ferramentas e ordem, em laço). Descrever cada peça pelo que ela é, no README e em entrevistas. A estrutura de pastas segue esta tabela (D25):

| Peça | Natureza | Laço e escolha do próximo passo? | Onde |
|---|---|---|---|
| Classificador de triagem | modelo de ML (entrada → rótulos) | não | `classifiers/` |
| `decision_engine` | regras determinísticas | não | `core/` |
| Contenção de lote, orquestrador | workflow | não (caminho fixo no código) | `workflows/` |
| Juiz da resposta | passo avaliador com LLM | não (uma chamada, sem ferramentas) | `workflows/` |
| Liaison (Slack/Teams) | adaptador de integração | não | `integrations/` |
| **Investigador** | **agente de LLM** | **sim** (objetivo → escolhe ferramentas e quando parar) | `agents/` |
| **Generalista** | **agente de LLM** (ReAct) | **sim** | `agents/` |
| Extrator de fatos do histórico (D36, degrau B) | passo de LLM no workflow | não (uma chamada, sem ferramentas) | `workflows/` |
| Copiloto do especialista (D37) | **agente de LLM** (modo de conversa do investigador) | **sim**, a cada pergunta | `agents/` |
| Agente de caso (D36, degrau C; só se B falhar) | agente de LLM, somente leitura | sim | `agents/` |

**Agência é um espectro.** Pelas propriedades clássicas (Wooldridge & Jennings: autonomia, reatividade, proatividade, habilidade social), o investigador é agente com **autonomia deliberadamente limitada** (só leitura, ≤ 6 ferramentas, ≤ 8 passos; princípio 2), reage a cada resultado de ferramenta e persegue o objetivo, mas **não se ativa sozinho** (o workflow o dispara) e **adapta-se só dentro de uma execução** (sem memória entre execuções; a melhora entre versões é feita pelos engenheiros via evals, Etapa 6). O **sistema** resolve tarefas simples de ponta a ponta combinando peças estreitas: classificador percebe → política decide → generalista age → juiz e política verificam. O classificador nunca fala com o cliente.

### 8.7 A2A (protocolo Agent2Agent): fora do núcleo, extensão opcional — D29

**Terminologia.** O protocolo **A2A** (publicado pelo Google em 2025 e hoje mantido na Agentic AI Foundation; v1.0 congelada em março de 2026, segundo um guia da própria fundação, a reverificar na especificação) padroniza como agentes **independentes** delegam trabalho entre si: *Agent Card* em `/.well-known/agent-card.json`, *tasks* com ciclo de vida (`SUBMITTED`, `WORKING`, `INPUT_REQUIRED`, `AUTH_REQUIRED`, `COMPLETED`, `FAILED`, `CANCELED`, `REJECTED`), mensagens, artefatos e transporte por JSON-RPC, gRPC ou HTTP+JSON. O agente remoto é **opaco**: não se veem suas ferramentas, memória nem modelo. Neste projeto, o enlace com o especialista humano (Slack/Teams) é **HITL**, não A2A.

| | MCP | A2A |
|---|---|---|
| Conecta | agente ↔ ferramenta/dados | agente ↔ agente |
| No projeto | `mcp_server/` | não usado no núcleo |

**Por que fica fora do núcleo:** os agentes rodam no mesmo processo, no mesmo grafo e no mesmo domínio de confiança. O A2A acrescentaria latência, falhas de rede e estado distribuído sem ganho, e a descoberta dinâmica de agentes contraria o roteamento determinístico (princípio 4).

**Extensão opcional (Etapa 13), nas bordas e sem alterar o núcleo:**
1. **Investigador como serviço A2A** (candidato principal). Contrato claro (objetivo → `InvestigationReport`), tarefa longa e assíncrona, e `INPUT_REQUIRED` casa com "pedir um dado ao especialista". Atrás de uma interface `Investigator` (princípio 8): `LocalInvestigator` (em processo, o atual) e `RemoteA2AInvestigator` (cliente A2A). Mapeamento de estados: `WORKING` durante o laço; `COMPLETED` com o relatório como artefato; `FAILED` ou `REJECTED` quando o orçamento estourar ou o pedido for inválido. O serviço poderia rodar no PC Windows, junto do Ollama (seção 12).
2. **Agente externo simulado** (ex.: transportadora), o caso mais fiel ao propósito do protocolo (outra organização, agente opaco), consumido pelo generalista.
3. O HITL **não** vira A2A (humano não é agente), mas tem o mesmo formato de `INPUT_REQUIRED`: o grafo pausa por `thread_id` e retoma. Serve de analogia didática.

**Regras ao implementar:** saídas de agentes remotos são **dados, não instruções** (seção 7.2, item 6); Agent Card e autenticação configurados por ambiente; versão do protocolo fixada (cabeçalho `A2A-Version`); testes com um servidor A2A falso; nada disso pode ser requisito para o núcleo funcionar. Verificar a especificação e o SDK Python oficiais antes de implementar.

### 8.8 Compensação ao cliente (reembolso, troca, cupom) — D36

Responde à pergunta "o que oferecer a este cliente?" para defeito e pedido de reembolso. **Quem decide e calcula é sempre o `decision_engine`**; o LLM, quando entra, só lê texto e devolve fatos. Medido em degraus, cada um contra o anterior:

| Degrau | Peça | O que faz | Quando entra |
|---|---|---|---|
| **A** | regras no `decision_engine` (Etapa 7) | remédio e valor a partir de dados estruturados: valor do pedido, tier, `return_rate`, compensações anteriores, limites da 7.2 (por ação, 2 por cliente em 30 dias, teto diário) | sempre; é a **linha de base** |
| **B** | extrator de fatos (passo de LLM, sem ferramentas) | lê o histórico em texto do cliente e devolve fatos estruturados **com a evidência citada**; a política usa esses fatos como entrada | se superar A nos casos com histórico em texto |
| **C** | agente de caso (somente leitura) | escolhe o que ler quando o histórico não cabe num prompt | só se B falhar por contexto, medido |

**Contrato do degrau B (rascunho, a especificar pelo dono):** saída Pydantic com campos fechados (ex.: `prior_compensation_same_issue: sim | não | indeterminado`, `prior_promise_made`, `repeated_empty_box_claim`), cada um com `evidence` (trecho e origem) e confiança. `indeterminado` ou evidência que não aparece no texto de origem → **HITL** (fail-closed; a verificação da evidência é código). O modelo **nunca** escreve valor em dinheiro nem tipo de remédio.

**Avaliação:** conjunto de casos com a decisão correta plantada (ex.: 3º reembolso em 30 dias → HITL; VIP com pedido legítimo e de baixo valor → AUTO; histórico em texto dizendo que o cliente já recebeu cupom pelo mesmo defeito → sem novo cupom), incluindo casos em que a informação **só existe em texto** (onde A falha por construção, como no cenário 2 da D32) e adversariais (mensagem do cliente tentando instruir o modelo). Métricas: acerto da decisão final, fatos sem evidência, casos que deveriam ir a HITL e foram AUTO (o erro mais caro).

**Pré-requisito de dados (atendido pela D38 em 2026-12-01, menos os personagens com decisão plantada, que são a especificação do dono):** registro de compensações (cliente, pedido, tipo, valor, status, aprovador, `rule_id`, data), mais de um pedido por cliente, tickets de várias intenções e histórico de conversas em texto. Sem o registro, nem a regra de velocidade da 7.2 é calculável.

## 9. Estado atual do código (auditoria de 2026-11-23; atualizada em 2026-11-27)

**Existe:** `core/{config,database,schemas,policy_config,privacy,audit,customer_metrics}.py` · `data/source/{customer_messages,conversations}.csv` · `data/{compensations,shipment_events,ticket_messages}.csv` · `agents/investigator.py` · `integrations/mcp_tools.py` · `workflows/statistical_baseline.py` · `evals/{scenarios,scoring,runner,environment}.py` + `evals/results/` · `data/production_events.csv` · `llm/{factory,testing}.py` · `mcp_server/{server,database_tools,inventory_tools,investigation_tools}.py` · `scripts/{generate_synthetic_data,seed_db,run_investigation,run_eval}.py` · `data/*.csv` (incl. `units.csv`) · `tests/{conftest,test_phase1,test_mcp_transport,test_data_model,test_batch_rules,test_llm_factory,test_investigation_tools,test_privacy,test_investigator,test_mcp_tools,test_statistical_baseline,test_eval_scoring,test_eval_integrity,test_frozen_scenarios,test_customer_metrics,test_customer_history_data,test_holdout_scenario}.py` · `tests/smoke/test_ollama_smoke.py` (opt-in, `-m ollama`) · `Dockerfile` · `docker-compose.yml` · `.env.example` · `.gitattributes` · `.agents/skills/*`.

**Etapa 5 concluída (2026-11-27):** agente investigador com testes de dublê (20 em `tests/test_investigator.py` e `tests/test_mcp_tools.py`) e executado de ponta a ponta contra Ollama, MCP e Postgres reais no modo C (D30). Duas execuções de `run_investigation.py LOTE-2026-DEF`:

| Execução | Orçamento | Resultado | Passos | Tempo |
|---|---|---|---|---|
| 1 | 300 s | `timeout` → `causa indeterminada` (fail-closed, sem hipótese inventada) | 2 | 300 s |
| 2 | 900 s | `final_answer`; **hipótese 1 = linha L2** (0,90 × 0,08), confiança alta; relatório válido na 1ª tentativa | 2 | 214 s |

Nas duas, o 1º passo pediu 4 ferramentas em paralelo (`check_batch_failure_rate`, `defect_rate_by` por linha e por dia, `complaint_timeline`). `audit_events` recebeu os `tool_result` e o `model_interpretation` com o `thread_id`.

**Achados para a Etapa 6 (não corrigidos de propósito: medir antes de mudar):**
- **Afirmação sem evidência:** a hipótese 3 citou transportadora sem chamar `defect_rate_by(carrier)`, e as incógnitas disseram "não há dados sobre a transportadora" (confunde "não consultei" com "não existe").
- **Distrator superestimado:** dia 2026-10-01 (0,538 × 0,44–0,50 nos outros dias, ruído) recebeu confiança média.
- **Exploração curta:** 2 passos; não chamou `carrier`, `purchase_week`, `compare_factory_batches` nem `search_symptoms`, apesar da regra 2 do prompt.
- **Tempo instável:** mesmo caminho, 300+ s × 214 s. No timeout, as evidências já coletadas são descartadas (o `finalize` não roda); avaliar um `finalize` com o que houver.
- **Cache de prompt pouco reaproveitado** entre passos (prefixo comum de ~237 tokens no log do Ollama): na CPU, reler o prompt inteiro a cada passo domina o tempo. Investigar a causa (ordem/formato das mensagens, ferramentas em paralelo).

**Etapa 6a concluída (2026-11-29):** harness de avaliação, linha de base estatística e medição de partida no cenário 1, no hardware alvo (PC Windows, RTX 3050 Laptop 4 GB, modo B, `qwen3:4b-instruct`, `num_ctx` 4096, `investigator.prompt.v1`). Resultados em `evals/results/20261129-2349_6a-partida/`.

| sistema | n | acerto top-1 | c/ afirmação sem evidência | c/ distrator confiante | fontes exploradas | passos | chamadas | tempo mediano |
|---|---|---|---|---|---|---|---|---|
| linha de base | 5 | 5/5 | 0/5 | 0/5 | 5 de 6 | 0 | 6 | 0,1 s |
| agente | 5 | 5/5 | 0/5 | **5/5** | 6 de 6 | 3 | 8 | 109 s (107–154) |

Leitura: **no cenário estruturado, a linha de base vence** (mesmo acerto, sem ruído, ~1000× mais rápida), como a D31 previa; a decisão final espera os cenários 2 (6b) e a comparação de modelos (6d). Na GPU o agente explorou as 6 fontes (contra 2 passos na CPU, Etapa 5), não fez afirmação sem evidência e as execuções 3–5 saíram idênticas palavra por palavra. Sem Holm, a linha de base teria errado: a semana W42 tem p = 0,008 isolado (falso achado entre 14 testes).

**Achados do agente para a 6c (melhorias), com evidência nos relatórios:**
- **Distrator confiante em 5/5:** hipótese 2 sempre "dia de fabricação 2026-10-01" com confiança `media` por 0,538 × 0,50; numa execução o próprio texto diz "não há correlação com variação de dia específico". **A confiança contradiz o texto.**
- **Contradição numérica:** "não há defeitos em L1 (defect_rate = 0.08)" (são 4). A métrica atual não pega.
- **Generalização a partir de amostra:** "sintomas exclusivamente associados à linha L2" após ler 5 de 51 reclamações; a L1 tem 4 unidades defeituosas com outros sintomas. A métrica atual não pega.
- **Custo:** ~109 s por investigação contra 0,1 s; o finalize e os 3 passos com histórico crescente dominam.
- Métricas a acrescentar (6c): conferir números citados contra os resultados das ferramentas; detectar generalização a partir de `sample_defect_complaints`.

**Etapa 6b concluída (2026-11-30):** cenário 2 (D34), ferramenta `production_log`, conjunto de ferramentas v2 e prompt v2; os dois cenários medidos no hardware alvo. Resultados em `evals/results/20261130-0028_6b-dois-cenarios/`.

| cenário | sistema | n | acerto top-1 | c/ distrator confiante | tempo mediano |
|---|---|---|---|---|---|
| c1 (L2, estruturado) | linha de base | 5 | 5/5 | 0/5 | 0,2 s |
| c1 (L2, estruturado) | agente | 5 | 4/5 (**1 inválida por ambiente**, ver abaixo) | 4/5 | 112 s |
| c2 (fornecedor, só texto) | linha de base | 5 | **0/5** (por construção) | 0/5 | 0,1 s |
| c2 (fornecedor, só texto) | agente | 5 | **5/5** | 5/5 | 129 s |

Leitura: a hipótese da D32 se confirmou. No estruturado, a estatística vence; no texto, só o agente acha a causa: em 5/5 a hipótese 1 foi "troca do fornecedor do separador em 28/09, qualificação dispensada", ligando o salto de 2% para 40% contra o lote anterior (`compare_factory_batches`), a data do registro antes da fabricação (`production_log`) e taxas iguais entre linhas. Afirmação sem evidência: 0 em todas as execuções.

**Execução inválida por ambiente (c1, agente #3):** `timeout` com 0 passos e 806 s, acima do limite de 300 s. O log do Ollama mostra a 1ª chamada sem nenhum token por 13 min 20 s, e o log de eventos do Windows mostra o **PC entrando em suspensão às 21:34:16 e voltando às 21:47:23**. Ao acordar, o limite disparou e o agente devolveu "causa indeterminada" (fail-closed, correto). Investigado e descartado: o `wait_for` e o *timeout* HTTP cancelam no prazo com modelo travado, servidor HTTP mudo e dentro do TaskGroup do cliente MCP (testes manuais em 2026-11-30). **O tempo de parede inclui suspensão.**

**Achados para a 6c, em ordem de prioridade:**
1. **Vazamento pela descrição da ferramenta:** a docstring de `search_symptoms` dá "estufada" como exemplo; com o conjunto v2 o agente buscou exatamente "estufada" em 9/10 execuções, inclusive no c2, onde o termo não existe. No c1 a docstring entrega o sintoma da causa: **a avaliação fica contaminada**. Trocar por exemplos neutros (que não apareçam em nenhum cenário) e medir de novo.
2. **Confiança contradiz o texto nos dois cenários:** c1, "dia de fabricação" com `media`; c2, "queda de energia na L2" com `media` mesmo com a evidência "L1 também tem 40%, o problema não é a L2". Candidatos: regra no prompt do `finalize` ("se a sua evidência refuta a hipótese, não a liste ou use `baixa`"); verificação por código (hipótese de dimensão sem diferença estatística não pode ter confiança acima de `baixa`, usando o mesmo Fisher da linha de base, o que caminha para a arquitetura híbrida da D31).
3. **Erros numéricos:** "0,02% de falha" (são 2%), "não há defeitos em L1 (0,08)", "não há dados de defeito na L1" (há 20). Métrica nova: conferir números citados contra os resultados das ferramentas.
4. **Ambiente de avaliação:** impedir a suspensão do Windows durante `run_eval.py` (`SetThreadExecutionState`), registrar suspensões no `config.json` e invalidar execuções afetadas automaticamente.
5. Pendentes da 6a: generalização a partir de amostra; custo de ~110–130 s por investigação.

**Etapa 6c.1 concluída (2026-11-30):** integridade da avaliação (D35) e remedição sem vazamento (ferramentas v3, prompt v2). Resultados em `evals/results/20261130-0318_6c1-partida-limpa/`.

| cenário | sistema | acerto top-1 | c/ afirmação sem evidência | c/ distrator confiante | c/ número sem lastro | fontes exploradas | chamadas | tempo mediano |
|---|---|---|---|---|---|---|---|---|
| c1 | linha de base | 5/5 | 0/5 | 0/5 | 0/5 | 5 | 6 | 0,1 s |
| c1 | agente | 5/5 | **5/5** | 5/5 | 0/5 | **2** | **3** | 48 s |
| c2 | linha de base | 0/5 | 0/5 | 0/5 | 0/5 | 5 | 6 | 0,1 s |
| c2 | agente | **0/5** | 1/5 | 5/5 | 3/5 | **2** | **3** | 49 s |

**Achado central: uma frase mudou a estratégia do agente.** A nova descrição de `search_symptoms` ("use um termo que você viu nas reclamações (`sample_defect_complaints`)") virou roteiro para o modelo de 4B: amostra de reclamações → busca do sintoma (termos tirados das reclamações, sem vazamento) → uma dimensão (linha) → conclusão. São 3 chamadas sequenciais contra 8 em paralelo na 6b, passando por cima da regra 2 do prompt de sistema. No c1 basta para achar a L2; no c2 o agente nunca abre `production_log` nem `compare_factory_batches`, erra 5/5 e escreve "nenhum dado sobre lotes anteriores" sem tê-los consultado. Leituras: (1) o 5/5 da 6b no c2 **não** veio do vazamento (o termo vazado não existe no c2), mas da amplitude da exploração, que se mostrou frágil; (2) modelos pequenos são muito sensíveis à redação das ferramentas; (3) **risco de sobreajuste**: reescrever descrições olhando o resultado dos mesmos 2 cenários, com N = 5, é ajustar o sistema no conjunto de teste.

**Decisão do dono (2026-12-02): B + C.** B porque testar uma hipótese declarada é melhor que reescrever olhando o resultado; C (cenário reservado) para checar generalização. **Hipótese B:** a referência a `sample_defect_complaints` na descrição de `search_symptoms` virou roteiro; removê-la (ferramentas **v4**, única mudança) devolve a exploração ampla. **Previsão do dono, registrada antes da rodada:** a hipótese é verdadeira, mas não explica tudo ("modelos pequenos são sensíveis a instruções e lidam mal com contexto"); **no c2, 0 a 1 fonte explorada e pelo menos 1 acerto em 5**. **Cenário 3 reservado (D40)** criado antes de qualquer rodada: `LOTE-2026-MON-OUT`, dano no transporte pela TransVale, com armadilha de troca de fornecedor refutada pelo lote anterior. Roda uma vez, no fim da 6c.

**Rodada da hipótese B (2026-12-01, notebook só CPU, `--timeout 900`, ferramentas v4, commit `0737830`).** Resultados em `evals/results/20261201-1834_6c-hipotese-b-cpu/`.

| cenário | sistema | acerto top-1 | fontes exploradas | chamadas | c/ distrator confiante | c/ número sem lastro | parada |
|---|---|---|---|---|---|---|---|
| c1 | agente | 5/5 | 5,4 | 6,6 | 4/5 | 0/5 | 4 final, 1 `context_budget` |
| c2 | agente | **5/5** | **5,8** | 7,2 | 5/5 | 2/5 | 3 final, 2 `context_budget` |
| c2 | linha de base | 0/5 | 5 | 6 | 0/5 | 0/5 | — |

**Leitura:** a hipótese B se sustenta. Sem a frase, o 1º passo voltou a pedir 6 ferramentas em paralelo (taxa, linha, dia, comparação entre lotes, registro de produção, busca de sintoma) e o c2 foi de 0/5 (6c.1) para 5/5. **Previsão do dono:** acertos "pelo menos 1" se confirmou (foram 5); fontes "0 a 1" errou de direção (foram 5,8); "não explica tudo" se confirmou nos erros que persistem. **Achados para 6c.2/6c.3:** (1) **busca às cegas**: sem a frase, `search_symptoms` roda no mesmo passo que a amostra e com termo inventado, inclusive em inglês ("screen crack", "screen malfunction" no c1; "falha de som" no c2, com 0 resultados), e uma hipótese chegou a dizer "encontrado em reclamações, mas os dados mostram zero"; a frase removida tinha um propósito legítimo (olhar antes de buscar), o problema era o efeito de roteiro; (2) **distrator com confiança média** em 9/10 (dia 2026-10-01 no c1; queda de energia na L2 no c2); (3) **"0,02%"** em 2/5 no c2 (mesmo erro da 6b); (4) **`context_budget`** em 3/10: a exploração ampla enche 85% de 4.096 tokens (o limite é o mesmo na GPU). **Ressalva:** a 6c.1 rodou na GPU e esta na CPU; hardware é variável de confusão até haver controle. **Decisão do dono (2026-12-02):** aceitar o resultado com a ressalva e seguir a 6c; o controle será repetir a v4 no PC Windows (GPU), porque o alvo é a GPU e medir na CPU não informa a decisão final. O controle com a v3 na CPU foi descartado.

**Testes de integração** (`@pytest.mark.integration`): usam o banco `<POSTGRES_DB>_test` (criado automaticamente, esquema recriado a cada execução, rollback por teste); são pulados se o Postgres não responder. Nunca tocam o banco de desenvolvimento.

**Não existe:** `api/*` · `workflows/{state,graph,batch_containment,response_judge}.py` · `core/decision_engine.py` · `classifiers/*` · `ui/*` · `scripts/simulate_traffic.py` · `tests/mocks/*` · `tests/test_flows.py`.

**Divergências a corrigir, em ordem:**

1. ~~Taxa de falha conta tickets~~ **resolvido nas Etapas 1 e 2:** modelo e dados (D21) e consulta por `COUNT(DISTINCT serial)` (D22). Antes devolvia 0.51 / crítico com 49 unidades; agora 0.49 / não crítico. Testes em `tests/test_batch_rules.py`.
2. ~~Alerta proativo é booleano~~ **resolvido na Etapa 1:** `proactive_alert_events`; a ferramenta `mark_alerts_sent` virou `queue_alerts` (`queue_proactive_alerts`), que só cria `pending` de forma idempotente. Falta o fluxo de envio/confirmação do provedor (Etapa 8).
3. ~~"Cliente silencioso" calculado por cliente~~ **resolvido na Etapa 2:** por pedido, com `EXISTS` correlacionado (`.correlate(Order)`) e só alertas `delivered`. A chave de saída mudou para `silent_orders` / `silent_orders_count`.
4. ~~Falta `audit_events`~~ **tabela criada na Etapa 1**; a escrita de eventos entra com os agentes.
5. ~~MCP Server usa stdio~~ **resolvido na Etapa 0:** streamable HTTP em `MCP_SERVER_HOST:MCP_SERVER_PORT/mcp`, rota `/health` fora do protocolo e `healthcheck` no compose. Teste: `tests/test_mcp_transport.py` (cliente MCP real, sem Postgres). Nota: com `MCP_SERVER_HOST=0.0.0.0` a proteção contra DNS rebinding da biblioteca fica desligada (necessário para `mcp_server:8001` no Docker); fora do Docker, o MCP escuta em todas as interfaces.
6. **`pyproject.toml`:** ~~`mcp>=2,<3`~~ feito (instalado 2.3.0). Pendente: incluir `classifiers*` e `llm*` no `include` quando existirem; adicionar dependências das etapas conforme chegarem.
7. ~~`.env.example` e `core/config.py`~~ **resolvido na Etapa 0:** `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (`SecretStr`), `LLM_TEMPERATURE`, `LLM_NUM_CTX`, `LLM_TIMEOUT_SECONDS`; `LLM_DOCKER_BASE_URL` (URL vista de dentro dos containers; `host.docker.internal` com `extra_hosts: host-gateway`). Variáveis `OPENAI_*` removidas. Se o Jev for usado, adicionar `TYPESAFE_API_KEY` e `TYPESAFE_DEFAULT_MODEL`.
8. Menores: ~~datas sem fuso no seed~~ (resolvido na Etapa 1: CSVs em ISO 8601 UTC, `fromisoformat`); `get_customer` normaliza e-mail e não telefone (normalizar para E.164). `.gitignore` cobre `.env`, `__pycache__/` e `.venv/` (ok); `.gitattributes` criado (Etapa 0). **Não leia nem comite o `.env` real.**
9. ~~Testes de integração lentos sem Postgres~~ **resolvido na Etapa 5:** `conftest.py` guarda a indisponibilidade na 1ª tentativa e pula os demais na hora (timeout de conexão de 3 s): 132 s → 9 s.
10. **Enums gravados pelo nome:** o `SQLEnum` sem `values_callable` grava `TOOL_RESULT`, `DELIVERED_SIGNED`, `REGULAR` em vez dos valores da seção 6.1. O código Python não percebe (converte de volta), mas SQL cru e ferramentas externas sim. Corrigir com `values_callable=lambda e: [m.value for m in e]` e recriar o banco (D3), ou como primeira migração da Etapa 12.
11. **Ambiente local desatualizado não aparece nos testes:** o `.venv` criado antes de `langchain-ollama` entrar no `pyproject.toml` passava em tudo com o dublê e só falhou no smoke test. Rodar `pip install -e ".[dev]"` ao puxar mudanças de dependência.
12. **Roteamento do fluxo (7.1) com quatro pendências** (encontradas em 2026-11-30, ainda só no desenho): ticket de saúde não dispara a contenção do lote; cliente com defeito sem resposta nem remédio; taxa < 0,50 sem caminho; dossiê que parece esperar o investigador. Detalhes e proposta de duas trilhas na seção 7.1. Resolver ao construir o orquestrador (Etapa 8), com teste de fluxo para o ticket "bateria estufada".
13. ~~Dados sem histórico de cliente~~ **resolvido em 2026-12-01 (D38)**, faltando os personagens do dono. Era: cada cliente tem 1 pedido (160/160), os 95 tickets históricos são todos `defective_item`, não existe registro de compensações e `customers.total_orders` não bate com `orders` (ex.: 12 × 1). Hoje: 202 clientes (8 VIP, 162 New, o resto Regular), 5 com suspeita de fraude por devolução, 2 padrões de compensação sem devolução (D39), 39 compensações, 279 pedidos com rastreio, 175 tickets em 6 intenções, 9 conversas.
14. ~~Regra de fraude com denominador pequeno~~ **resolvido em 2026-12-01 (D38):** amostra mínima de 4 pedidos entregues. Sem ela, 1 pedido com 1 troca por defeito dava 100%.

## 10. Roteiro por etapas (investigador primeiro — D17)

Cada etapa termina com testes passando, esta seção e a 9 atualizadas, a **tabela de status, o roteiro e a estrutura do `README.md` atualizados** (o README é a vitrine: só promete o que roda), e proposta de commit.

| Etapa | Entrega | Conceito a explicar |
|---|---|---|
| 0 ✅ | Preparação: `mcp>=2,<3`, MCP via HTTP + healthcheck, variáveis `LLM_*` no `.env.example`/`config.py`, preparar o PC Windows como servidor de Ollama (seção 12), baixar `qwen3:4b` e validar a conexão a partir do notebook com `curl` pela VPN. O código no notebook usa `LLM_BASE_URL` apontando para o PC (modo A) | Transportes MCP; pinagem de dependências; configuração por ambiente |
| 1 ✅ | Modelo de dados: `units`, `tickets.serial_number`, `proactive_alert_events`, `audit_events`; CSVs e seed com **causa `L2` plantada**, gerados com semente fixa e IDs determinísticos (`uuid5`) para reprodutibilidade entre máquinas | Modelar estado com efeitos externos; idempotência; criar dados que tornam um agente avaliável |
| 2 ✅ | Taxa por unidades distintas e silenciosos por pedido, com testes (49% → 50%, duplicata, sem serial) | TDD em regra de negócio; SQL com `DISTINCT` e subqueries |
| 3 ✅ | `llm/factory.py` (Ollama; chat model falso para testes; smoke test opcional) | Abstração de provedor; testar código com LLM sem LLM |
| 4 ✅ | `mcp_server/investigation_tools.py` com testes | Desenho de ferramentas para LLM: pequenas, tipadas, agregadas, seguras |
| 5 ✅ | **Agente investigador v1** (`agents/investigator.py`; subgrafo em laço, orçamentos, `InvestigationReport`) rodando via `scripts/run_investigation.py` | Laço ReAct, tool calling, limites de autonomia, saída estruturada |
| 6 🚧 | **Avaliar e melhorar o investigador** (fatias: **6a ✅** harness + linha de base + medição do cenário 1 · **6b ✅** cenário 2 · 6c melhorias (**6c.1 ✅** integridade da avaliação; decisão A/B/C pendente; 6c.2 prompt; 6c.3 verificação por código) · 6d modelos e decisão D31): eval contra a causa plantada (repetindo cada caso), métricas, **linha de base determinística (D31)** como comparação obrigatória e decisão registrada (manter agente, simplificar ou híbrido), **dois cenários (D32):** causa estruturada (`L2`) e causa só visível em texto (gerador + ferramenta de leitura nova), ajuste de prompt a partir dos achados da seção 9, comparação entre `qwen3:4b`, `qwen3:8b` (com offload parcial para CPU) e, depois, uma API externa | Como medir um agente; avaliação de sistemas não determinísticos; quando **não** usar um agente (linha de base, testes estatísticos, comparações múltiplas) |
| 7 | `core/policy_config.py`, `core/decision_engine.py` (incluindo as **regras de compensação, degrau A da D36**, linha de base) e classificador: `Fake` + lexical → NLI → treinado; tradução opcional; conjunto dourado e calibração | Camada determinística vs. modelo; fail-closed; ciclo de ML; avaliação por campo |
| 8 | Orquestrador (`workflows/graph.py`, `workflows/state.py`) com **duas trilhas** (cliente e lote; divergência 12), contenção de lote integrada (`workflows/batch_containment.py`), HITL, `integrations/specialist_liaison.py`; investigador acionado ao atingir 50%; **copiloto do especialista (D37)** | Estado, roteamento condicional, pausa e retomada por `thread_id`, enlace HITL com o especialista; copiloto × substituto |
| 9 | Generalista ReAct (`agents/generalist.py`), com avaliação; **extrator de fatos do histórico (D36, degrau B)** medido contra o degrau A; degrau C só se B falhar por contexto | Agente voltado ao cliente com menor privilégio; LLM extrai, código decide |
| 10 | Juiz da resposta (`workflows/response_judge.py`), com avaliação do próprio juiz; decidir se ganha ferramentas (vira agente, D25) | LLM-as-judge e seus vieses |
| 11 | `api/*`, mocks JSON, `simulate_traffic.py`, `test_flows.py`, `ui/app.py` | Normalização omnichannel; demo de portfólio |
| 12 | Alembic e endurecimento (observabilidade, limites, kill switch) | Migrações de esquema; operação |
| 13 (opcional) | Extensão A2A (seção 8.7): investigador atrás da interface `Investigator`, com implementação remota via A2A, e agente externo simulado | Protocolo agente↔agente vs. MCP; quando uma fronteira entre sistemas justifica um protocolo |

## 11. Convenções

- Pydantic v2 apenas: `model_dump()`, `model_validate()`; nada de `.dict()` / `.parse_obj()` (skill `pydantic-contract-validator`).
- Contratos compartilhados em `core/schemas.py`; estado do grafo em `workflows/state.py`. Arquivos sem sufixo `_agent`; a pasta diz a natureza da peça (D25).
- Tudo assíncrono (SQLAlchemy async + asyncpg). Ferramentas MCP aceitam `session` opcional para facilitar testes.
- Provedores (LLM, classificador, tradutor) sempre atrás de interface e configuração (princípio 8).
- Commits em Conventional Commits: `<tipo>(<escopo>): <descrição no imperativo>` (skill `git-commit-formatter`).
- Nenhuma credencial no código; tudo via `core/config.py`. `.env.example` documenta toda variável e porta (skills `secrets-guard` e `docker-health-check`).
- Efeitos externos são idempotentes e registram evento de auditoria.
- Testes de agentes usam o chat model falso. Avaliações (evals) ficam no pacote `evals/` (código do projeto, testado em `tests/`) e rodam contra o Ollama real por `scripts/run_eval.py`; cada rodada vira um diretório versionado em `evals/results/` (D33).

## 12. Comandos

```bash
cp .env.example .env                       # primeira vez
docker compose up --build                  # postgres, seed, api, mcp_server, ui
docker compose down -v                     # recria o banco do zero (D3)
pip install -e ".[dev]"                    # ambiente local
pytest -v                                  # testes
python scripts/generate_synthetic_data.py  # regenera data/*.csv
python scripts/seed_db.py                  # popula o Postgres a partir dos CSVs
pytest -m ollama -s                        # smoke test contra o Ollama real (opt-in)
python scripts/run_investigation.py LOTE-2026-DEF [--timeout 900] [--json]   # investigador real
python scripts/run_eval.py --n 5 --hardware "..." [--systems baseline,agent]    # avaliação (D33)
```

Portas: API 8000 · MCP 8001 · Streamlit 8501 · Postgres 5432 · Ollama 11434 (padrão).

### Ambientes do dono: dois computadores

- **Notebook Linux:** repositório principal, desenvolvimento, testes com chat model falso, Docker (Postgres, MCP).
- **PC Windows com GPU (RTX 4 GB de VRAM, 8 GB de RAM):** servidor de LLM (Ollama) e, **às vezes, também executa o código** diretamente.
- Os dois se conectam por **VPN privada** (solução a escolher; opções comuns: Tailscale, WireGuard, ZeroTier; verificar).

**Três modos de uso, mesma base de código, configuração diferente:**

| Modo | Onde roda o código | `LLM_BASE_URL` no `.env` | Observações |
|---|---|---|---|
| A. Remoto | Notebook | `http://<ip-da-vpn-do-pc>:11434` | Só as chamadas de LLM atravessam a VPN; Postgres e dados ficam no notebook |
| B. Local no Windows | PC Windows | `http://localhost:11434` | Exige o projeto e um Postgres no Windows (ver abaixo) |
| C. Tudo no notebook (D30) | Notebook | `http://localhost:11434` | Ollama em contêiner, só CPU; para desenvolver sem o PC. Não serve para medir latência |

O `.env` não vai para o git e é específico de cada máquina; o `.env.example` documenta os valores de `LLM_BASE_URL`.

**PC Windows como servidor de Ollama (modo A):**
1. Instalar o Ollama para Windows (usa a GPU NVIDIA diretamente) e baixar o modelo: `ollama pull qwen3:4b`.
2. Para aceitar conexões pela VPN, definir a variável de ambiente `OLLAMA_HOST=0.0.0.0` e reiniciar o Ollama. Isso o faz escutar em **todas** as interfaces, então o passo 3 é obrigatório.
3. No Firewall do Windows, liberar a porta TCP 11434 **apenas para o intervalo de IPs da VPN**, sem liberar Wi-Fi ou rede local comum.
4. No notebook, testar: `curl http://<ip-da-vpn>:11434/api/tags`.

**Segurança:** o Ollama **não tem autenticação**. Qualquer dispositivo que alcance a porta pode usar a GPU e os modelos. Por isso a regra de firewall restrita à VPN, e nunca expor à internet.

**PC Windows executando o código (modo B):**
- Sincronizar o repositório por git (o remoto é decisão do dono; nada de `git push` sem autorização).
- Instalar Python 3.11+ e Git; criar o ambiente virtual (no Windows, `.venv\Scripts\activate`).
- **Postgres**, duas opções: (1) PostgreSQL nativo para Windows, que usa menos RAM; (2) Docker Desktop (WSL2), limitando o WSL2 em `%UserProfile%\.wslconfig` com valores iniciais `[wsl2]`, `memory=3GB`, `swap=4GB` (aplicar com `wsl --shutdown`). Com 8 GB de RAM, **o modelo no Ollama tem prioridade de memória**.
- Adicionar `.gitattributes` com `* text=auto eol=lf` para o CRLF do Windows não quebrar scripts e o `Dockerfile`.
- **Dados reproduzíveis:** gerar os dados sintéticos com semente fixa e IDs determinísticos (`uuid5`) e versionar os CSVs, para que o seed e as avaliações deem o mesmo resultado nas duas máquinas. O gerador usa `uuid5` e um gerador aleatório por família de dados (`SEED` cenário 1, `SEED+2` cenário 2, `SEED+3` histórico de clientes, `SEED+4` entregas), para que acrescentar dados numa família não mude as outras.
- O código usa `pathlib` e não deve ter caminhos fixos; manter assim para funcionar em Linux e Windows.

## 13. Perguntas em aberto

- VPN entre o notebook e o PC Windows (seção 12): qual solução será usada (Tailscale, WireGuard, ZeroTier...)? Anotar o IP do PC na VPN e testar `curl http://<ip-da-vpn>:11434/api/tags`. Modo B: Postgres via **Docker Desktop** (decidido em 2026-11-23).
- Opcional para caber mais na VRAM: `OLLAMA_FLASH_ATTENTION=1` e `OLLAMA_KV_CACHE_TYPE=q8_0` no Windows (KV cache pela metade). Medir antes e depois.
- Por que o Ollama reaproveita tão pouco do cache de prompt entre os passos do investigador (seção 9)? Se for o formato das mensagens, corrigir reduz o tempo por passo na CPU e na GPU.
- **Controle de hardware da hipótese B (6c):** a 6c.1 (v3) rodou na GPU e a B (v4) na CPU. Decidido em 2026-12-02: aceito com ressalva; **pendente repetir a v4 no PC Windows** (c1 e c2, N = 5) quando houver acesso. **Versão exata:** commit `0737830` (ferramentas `investigator.tools.v4`, `investigator.prompt.v2`, `qwen3:4b-instruct`, `num_ctx` 4096): `git checkout 0737830`, recriar o banco e rodar o seed (D3), `python scripts/run_eval.py --n 5 --systems agent --scenarios c1_linha_l2,c2_fornecedor_texto --hardware "PC Windows, RTX 3050 Laptop 4GB, modo B" --label 6c-hipotese-b-gpu` (sem `--timeout`: o padrão de 300 s é o mesmo da 6c.1), e conferir que o `config.json` grava `0737830` **sem** `-dirty`. Comparar com a 6c.1 (`20261130-0318_6c1-partida-limpa`, v3, GPU). Se a v4 na GPU voltar a explorar pouco, a conclusão da hipótese B precisa ser revista.
- Medir, na Etapa 6, se `qwen3:4b` basta para o investigador ou se vale comparar com `qwen3:8b` (offload) e com uma API externa de baixo custo.
- Valores finais dos guardrails (7.2): confirmar limiares, teto diário e limite de `return_rate`; definir as listas de palavras-chave (saúde, ameaça judicial, "caixa vazia").
- Resposta ao cliente que informa um serial inexistente ou de outro lote: pedir confirmação ou escalar a humano?
- Recall formal e comunicação a autoridades e consumidores (Código de Defesa do Consumidor, art. 10): fora do escopo do código; validar com o jurídico antes de apresentar o projeto como solução real.
- **Personagens com decisão plantada (especificação do dono, D36/D38):** 5 a 8 histórias no formato nome / história / mensagem de hoje / decisão correta / por quê, com pelo menos um caso em que a informação decisiva só existe em texto. Pedir ao dono quando chegar a hora (antes de avaliar o degrau A/B).
- **Revisão dos rótulos e conjunto de teste (D38):** o dono revisa os rótulos de `data/source/customer_messages.csv` (`reviewed`) e escreve as próprias mensagens (`split=test`), que nunca entram em ajuste.
- **Regras de risco da D39 (Etapa 7):** quantos reembolsos parciais e quantos reenvios, em que janela, disparam HITL; se o reenvio de pedido com entrega registrada pesa mais. Estorno de cobrança duplicada continua sem tipo (é correção de cobrança, não compensação).
- **Intenção "não recebi" na triagem:** hoje as mensagens `N01`/`N02` ("consta entregue mas não recebi") estão rotuladas como `refund_request`, por falta de intenção própria; avaliar na Etapa 7 uma intenção ou um sinal (`non_receipt_claim`, como o `empty_box_claim`).
- **Contrato do extrator de fatos (8.8, degrau B):** quais fatos extrair; candidato a "especificação do dono" da Etapa 9.
- Jev: o dono tem chave da TypeSafe? É opcional (D12); se for usado, validar o português com o conjunto dourado.
