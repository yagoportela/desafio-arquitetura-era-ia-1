# Plano de refatoração — da v1 acoplada à v2 atrás do gateway

Data: 2026-12-13.
Baseline: tag `v1-coupled` (commit `095ef14`).
Resultado: tag `v2-decoupled`.

## 1. Contexto e linha de base

A medição da v1 (`metrics/results/v1-coupled.csv`) mostrou três componentes na
zona de dor:

| Componente | Ca | Ce | I | A | D | Leitura |
|---|---:|---:|---:|---:|---:|---|
| `config` | 6 | 0 | 0.00 | 0.00 | 1.00 | concentra chaves e nomes físicos; todos dependem dele |
| `llm` | 4 | 1 | 0.20 | 0.00 | 0.80 | SDK concreto importado por todas as features |
| `schemas` | 5 | 0 | 0.00 | 0.00 | 1.00 | tipos de valor do domínio; estável por natureza (exceção declarada) |

As features já estavam fora da zona de dor (`I` entre 0.75 e 0.80), mas
dependiam de `llm` e `config`. O objetivo não era "melhorar a nota" delas, e sim
remover a dependência de detalhes concretos e voláteis de IA.

## 2. Componentes-alvo e estratégias

| Componente | Estratégia | Critério de pronto |
|---|---|---|
| `llm` | Substituir por uma porta abstrata (`ports.Gateway`) e um adaptador concreto (`adapters.gateway`) | features não importam o adaptador; `llm` deixa de existir |
| `config` | Eliminar: nomes lógicos ficam nas features, modelo físico/chave vão para o gateway, caminho de dados vai para o adaptador de tickets | nenhum nome físico ou chave em `app/` |
| `schemas` | Manter como tipos de valor do domínio | declarado como exceção estável no ADR da métrica |
| `tickets` | Implementar `ports.TicketRepository` e ser injetado no composition root | `tickets` não depende de `config`; `I ≥ 0.5` |
| features | Receber `Gateway` por injeção; não conhecer SDK, provider ou modelo | `I ≥ 0.5` e fora da zona de dor |
| `main` | Ser o composition root: cria `GatewayClient`, `JsonlTicketRepository` e injeta nas features | único componente que importa `adapters.gateway` |

A estratégia central é **inversão de dependência**: as features dependem de uma
capacidade (`Gateway`), não de um SDK. A escolha do modelo físico e do provider
sai da aplicação e vai para a configuração do gateway.

## 3. Piloto: um componente antes de escalar

O piloto foi feito apenas na F1 (`classification`), mantendo temporariamente as
outras features no código antigo para isolar o efeito.

### Antes do piloto (v1)

- `llm`: Ca=4, Ce=1, I=0.20, A=0, D=0.80 (zona de dor).
- `config`: Ca=6, Ce=0, I=0, A=0, D=1.00 (zona de dor).
- `classification`: Ca=1, Ce=3, I=0.75, A=0, D=0.25.

### O que foi feito

1. Criei `ports.py` com `Gateway` (Protocol), `TicketRepository` (Protocol) e
   `Ticket` (dataclass).
2. Criei `adapters/gateway.py` com `GatewayClient(Gateway)`, usando `httpx` e
   nomes lógicos (`helpdesk-classify`).
3. `classification.py` passou a receber `Gateway` e a chamar
   `gateway.complete("helpdesk-classify", ...)`.
4. `main.py` passou a montar o `GatewayClient` e injetá-lo na F1.
5. O app ainda usava o `env_file` temporariamente para as features antigas; esse
   acoplamento foi removido na escala.

### Depois do piloto

| Componente | Ca | Ce | I | A | D | Leitura |
|---|---:|---:|---:|---:|---:|---|
| `adapters.gateway` | 1 | 1 | 0.50 | 0.00 | 0.50 | fora da dor; único ponto HTTP |
| `classification` | 1 | 2 | 0.67 | 0.00 | 0.33 | fora da dor; não importa mais `llm`/`config` |
| `ports` | 2 | 0 | 0.00 | 0.67 | 0.33 | fora da dor; A alto |
| `llm` | 3 | 1 | 0.25 | 0.00 | 0.75 | ainda na dor (features antigas) |
| `config` | 5 | 0 | 0.00 | 0.00 | 1.00 | ainda na dor (features antigas) |

Comando:

```bash
python metrics/coupling.py app/helpdesk --name pilot-f1 --out-dir /tmp/pilot-metrics
```

A suíte de caracterização continuou passando (`10 passed`) e a F1 via gateway
devolveu o mesmo corpo, em 1,12 s, com `/admin/calls` mostrando
`openai gpt-fake-large classify 200`.

## 4. Revisão do plano

O plano inicial previa substituir `llm.py` por um módulo `gateway.py` e deixar
as features chamarem esse módulo diretamente. O piloto mostrou dois problemas
nessa versão:

1. As features continuariam dependendo de um componente concreto (o cliente
   HTTP), apenas com outro nome. Isso não é inversão de dependência; é trocar o
   acoplamento de SDK por acoplamento de transporte.
2. O aceite exige que **nenhum componente de feature importe o cliente do
   gateway**; só o ponto de composição pode depender dele. A versão inicial
   violaria esse critério.

Revisão adotada: introduzir `ports.Gateway` e injetar a implementação a partir
de `main.py`. O adaptador passou a importar `ports` (o que também o tira da zona
de dor: `I=0.50`, `D=0.50`) e as features passaram a depender apenas de
`ports` + `schemas`.

Segunda revisão, já na escala: a primeira versão do adaptador usava timeout
padrão de 14 s para todas as chamadas. A F2 síncrona da v2 leva ~16 s e passou a
devolver 500; a suíte de caracterização rejeitou a mudança. Corrigi passando
`timeout=30.0` na F2 e convertendo erros de `httpx` em `RuntimeError` para a
aplicação responder 502 explícito em vez de 500 genérico. A suíte voltou a
passar sem alteração.

## 5. Escala da refatoração

Depois do piloto, repliquei o padrão para as quatro features:

- `suggestion.py`: `gateway.complete("helpdesk-suggest", ...)`; o método
  `text_stream` usa `gateway.stream` para a F2 da `main`.
- `extraction.py`: `gateway.complete("helpdesk-extract", ...)`.
- `report.py`: `gateway.complete("helpdesk-topics", ...)` por lote; recebe
  `TicketRepository` e um callback de progresso.
- `tickets.py`: `JsonlTicketRepository(TicketRepository)`.
- `main.py`: composition root, injeta gateway e repositório.
- `config.py` e `llm.py`: removidos.
- `app/requirements.txt`: removidos `openai` e `anthropic`; ficou `httpx`.

O gateway foi configurado em `gateway/config.yaml` com nomes lógicos, preços por
token, timeout, retry/backoff e fallback. O serviço `gateway-init` provisiona a
chave virtual do app automaticamente em `gateway/runtime/app.key`.

## 6. Handoff para o agente de IA

O trabalho foi conduzido com um agente de IA (OpenCode), usando testes e métrica
como juízes. O pacote entregue ao agente continha:

- o código da v1 e a suíte `tests/characterization/` já passando;
- a régua exata da métrica e o CSV da v1;
- as restrições: não alterar `provider-fake/`, `edge/` ou `data/`; manter o corpo
  das respostas; não colocar nomes físicos/chaves em `app/`; features não podem
  importar o cliente do gateway; só o composition root pode;
- os comandos de aceite:
  `python -m pytest tests/characterization -q` e
  `python metrics/coupling.py app/helpdesk --name v2-decoupled`.

O agente produziu o piloto e depois a escala. A aceitação foi feita por
verificação objetiva, não por confiança no texto do agente:

- **Aceito:** suíte de caracterização passando sem alteração nas tags
  (`10 passed`), corpo da F1/F2/F4/F3 idêntico ao da v1, `grep` sem modelos e
  chaves em `app/`, `docker compose exec app env` sem chaves de provider.
- **Rejeitado:** a primeira versão do adaptador com timeout de 14 s quebrou a F2;
  a suíte falhou e a mudança foi corrigida. Também foi rejeitada qualquer versão
  em que uma feature importasse `adapters.gateway`; o critério da métrica e o
  requisito de composição exigiam a porta `Gateway`.

## 7. Resultado da v2

`metrics/results/v2-decoupled.csv`:

| Componente | Ca | Ce | I | A | D | Leitura |
|---|---:|---:|---:|---:|---:|---|
| `adapters.gateway` | 1 | 1 | 0.50 | 0.00 | 0.50 | único ponto HTTP; fora da dor |
| `classification` | 1 | 2 | 0.67 | 0.00 | 0.33 | fora da dor |
| `extraction` | 1 | 2 | 0.67 | 0.00 | 0.33 | fora da dor |
| `main` | 0 | 8 | 1.00 | 0.00 | 0.00 | composition root |
| `ports` | 7 | 0 | 0.00 | 0.67 | 0.33 | portas abstratas |
| `report` | 1 | 2 | 0.67 | 0.00 | 0.33 | fora da dor |
| `schemas` | 5 | 0 | 0.00 | 0.00 | 1.00 | exceção estável declarada |
| `suggestion` | 1 | 2 | 0.67 | 0.00 | 0.33 | fora da dor |
| `tickets` | 1 | 1 | 0.50 | 0.00 | 0.50 | fora da dor |

A única componente na zona de dor é `schemas`, declarada no ADR da métrica como
estável por natureza. `config` e `llm` deixaram de existir.

## 8. Critério de pronto

- [x] suíte de caracterização passa na v1 e na v2 sem alteração;
- [x] nenhum nome físico/chave de provider em `app/`;
- [x] app só fala com o gateway;
- [x] apenas `main.py` importa `adapters.gateway`;
- [x] features e cliente do gateway fora da zona de dor;
- [x] `schemas` declarado como exceção estável;
- [x] v2 medida e pronta para a tag `v2-decoupled`.
