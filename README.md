# Helpdesk com IA atrás de um AI Gateway

## Visão geral

A aplicação do helpdesk evoluiu de quatro chamadas de SDK espalhadas pelo código
para uma arquitetura em que a aplicação pede **capacidades lógicas** a um AI
Gateway self-hosted. O LiteLLM decide qual modelo físico e qual provider
respondem, concentra credenciais, preços, timeout, retry com backoff, fallback,
orçamento e limite de requisições. O serviço `app` não conhece OpenAI, Anthropic,
`gpt-fake-*`, `claude-fake-*` nem as chaves dos providers; ele usa apenas a chave
virtual do gateway, criada automaticamente no primeiro `docker compose up`.

Cada feature tem o modo de execução que o contrato pede: **F1 síncrona**, **F2
em streaming SSE**, **F3 assíncrona request-reply** e **F4 síncrona**. Se o
provider primário cai, o gateway tenta o equivalente no outro provider. Se os
dois modelos `large` caem mas os `mini` seguem normais, F1, F2 e F3 respondem com
mini (F2 com uma sugestão mais curta), e F4 falha com `502` explícito porque o
mini erra pedido/produto. Se os dois providers inteiros caem, F1/F2/F4 retornam
erro explícito e a F3 chega a `failed` com motivo; nenhuma feature termina em
`504` da borda.

```mermaid
flowchart LR
    C[Cliente] --> E[edge :8000]
    E --> A[app FastAPI :8080]
    A -->|capacidade lógica + chave virtual| G[gateway LiteLLM :4000]
    G -->|primário| O[provider-fake OpenAI]
    G -->|fallback técnico| P[provider-fake Anthropic]
    G -.-> DB[(gateway-db Postgres)]
    I[gateway-init] --> G
    I --> K[(runtime/app.key)]
    A --> K
```

Serviços além dos quatro originais (`provider-fake`, `edge`, `app`, `gateway`):
`gateway-db` e `gateway-init`. Os dois existem por causa da governança exigida no
requisito 5 e estão justificados nos ADRs 0009 e 0010. Não foi criada fila nem
worker.

## Diagnóstico da v1

O diagnóstico completo, com as saídas brutas, está em
[docs/evidence/v1-diagnosis.md](docs/evidence/v1-diagnosis.md). A v1 está na tag
`v1-coupled`; nela `app/` é idêntico ao repositório base.

### Dor 1 — o relatório do mês não termina

Comando:

```bash
curl -s -m 45 -o /tmp/f3.out -w "status=%{http_code} total=%{time_total}s\n" \
  -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

Observado: `504` da borda em **30,03 s**. Depois que o cliente desistiu, o
`/admin/calls` ainda tinha 4 chamadas `topics` (30 s), 7 (60 s) e 13 (120 s).
Cada lote de 150 tickets leva ~9,8 s; são 34 lotes, ~5,5 min de processamento.

Causa: `app/helpdesk/report.py` processava os lotes em um `for` sequencial e
síncrono; `main.py` só respondia ao final; `edge/nginx.conf` tem
`proxy_read_timeout 30s`; e os SDKs usam timeout padrão de 600 s. O 504 não
cancelava o trabalho: “desistir não é cancelar”.

### Dor 2 — a sugestão deixa o atendente 15 s sem ver nada

Comando:

```bash
curl -s -o /tmp/f2.json \
  -w "status=%{http_code} ttfb=%{time_starttransfer}s total=%{time_total}s\n" \
  -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Observado: `status=200 ttfb=15.981196s total=15.981265s`, com 2.424 caracteres
de sugestão. O primeiro byte só chegava no fim; `/admin/calls` registrava
`anthropic claude-fake-large suggest 200 duration_ms=15952`.

Causa: `suggestion.py` chamava `llm.call_anthropic` sem streaming; `llm.py` usava
`messages.create` sem `stream`; `main.py` devolvia o JSON inteiro de uma vez.

### Dor 3 — um provider fora do ar derruba metade do helpdesk

Com `anthropic` inteiro em `error_500`:

| Feature | Resultado | Chamadas |
|---|---|---|
| F2 | `500` em 1,24 s | 3 × Anthropic `suggest 500` |
| F3 (1 dia) | `500` em 1,43 s | 3 × Anthropic `topics 500` |
| F1 | `200` em 1,14 s | OpenAI `classify 200` |
| F4 | `200` em 1,13 s | OpenAI `extract 200` |

Com `openai` inteiro em `error_500`, o espelho acontece: F1/F4 retornam `500` em
~1,2 s e F2 continua `200` em 15,84 s. As três chamadas por feature são os **2
retries padrão dos SDKs** — OpenAI e Anthropic com timeout de **600 s** e
`max_retries=2`, contra os 30 s da borda.

Com OpenAI em `timeout`, a F1 pela borda terminou em **504 em 30,03 s**, enquanto
o app continuava esperando o provider. O `/admin/calls` mostrou uma chamada com
`status=504` e `duration_ms=null`; foi preciso reiniciar o app para encerrar a
chamada pendente.

Comandos do cenário:

```bash
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"anthropic","mode":"error_500"}'
# em seguida, os curls de F2/F3 e F1/F4 da seção Fluxos
curl -s "localhost:8090/admin/calls?last=10"

curl -s -X POST localhost:8090/admin/reset
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"openai","mode":"timeout"}'
# curl de F1 da seção Fluxos, com -m 40
```

Causa: `config.py` fixava OpenAI em F1/F4 e Anthropic em F2/F3; `llm.py` criava os
clientes sem timeout/retry explícitos; não havia fallback entre providers.

### Dor 4 — trocar modelo exige código e deploy

`grep -n "CLASSIFICATION_MODEL" app/helpdesk/config.py` apontava para
`gpt-fake-large` dentro do código. A troca temporária para `gpt-fake-mini`
exigiu rebuildar e recriar o app; a F1 seguinte apareceu no `/admin/calls` como
`openai gpt-fake-mini classify 200` (0,40 s de resposta). Depois de reverter o
arquivo e rebuildar, voltou a `gpt-fake-large` (1,10 s).

Comandos do cenário:

```bash
grep -n "CLASSIFICATION_MODEL" app/helpdesk/config.py
sed -i 's/CLASSIFICATION_MODEL = "gpt-fake-large"/CLASSIFICATION_MODEL = "gpt-fake-mini"/' \
  app/helpdesk/config.py
docker compose up -d --build app
# curl de F1 da seção Fluxos
curl -s "localhost:8090/admin/calls?last=1"

git checkout -- app/helpdesk/config.py
docker compose up -d --build app
```

Causa: `config.py` continha os nomes físicos; o `Dockerfile` copiava o código
para a imagem. Não havia configuração de modelo em runtime.

## Como rodar

Requisitos: Docker com Docker Compose v2.

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

O `--wait` só retorna quando `provider-fake`, `gateway-db`, `gateway`,
`gateway-init`, `app` e `edge` estão saudáveis. A chave virtual do app é criada
pelo `gateway-init` em `gateway/runtime/app.key`; não há passo manual de chave.
A borda oficial é `http://localhost:8000`. O gateway também expõe
`http://localhost:4000` para inspeção e para o roteiro de governança;
`provider-fake` expõe `http://localhost:8090`.

### Testes de caracterização

```bash
python -m pip install -r tests/requirements.txt
python -m pytest tests/characterization -q
```

Na `main`, a suíte tem 12 testes (contrato novo de F2/F3). Nas tags
`v1-coupled` e `v2-decoupled`, ela tem os 10 testes do contrato antigo e passa
sem alteração. A suíte usa `localhost:8000` e os endpoints `/admin` do
`provider-fake` para resetar o cenário antes de cada teste.

### Métrica de acoplamento

```bash
python -m pip install -r metrics/requirements.txt
python metrics/coupling.py app/helpdesk --name main
```

O comando grava `metrics/results/main.csv` e `main.png`. Para reproduzir a v1:

```bash
git worktree add /tmp/v1-coupled v1-coupled
python metrics/coupling.py /tmp/v1-coupled/app/helpdesk --name v1-coupled
```

### Governança

```bash
python gateway/governance_demo.py
```

O script lê a master key do ambiente ou do `.env`, cria chaves temporárias e
mostra a recusa por orçamento e por RPM sem chamada ao provider.

### CI com Docker Compose

O workflow [.github/workflows/compose-smoke.yml](.github/workflows/compose-smoke.yml)
roda em um runner Ubuntu com Docker Compose v2 o mesmo
`docker compose up -d --build --wait`, verifica o `/health` pela borda, confere
que o serviço `app` não recebe chaves de provider, executa a suíte de
caracterização e o roteiro de governança.

> Desenvolvimento local: o compose usa apenas recursos do Docker Compose v2.
> Durante o desenvolvimento no WSL/Podman foi usada uma cópia temporária do
> nginx com o DNS do Podman; `edge/` não foi alterado.

## Métrica

A régua é a do requisito 3: cada `.py` de `app/helpdesk/` exceto `__init__.py`,
imports internos, Ca, Ce, I = Ce/(Ce+Ca), A = classes abstratas/total, D =
|A+I-1|. A zona de dor é A < 0,5, I < 0,5 e D ≥ 0,5.

### v1-coupled

![Métrica v1](metrics/results/v1-coupled.png)

| Componente | Ca | Ce | I | A | D | Leitura |
|---|---:|---:|---:|---:|---:|---|
| `config` | 6 | 0 | 0.00 | 0.00 | 1.00 | dor real: configuração volátil concentrada |
| `llm` | 4 | 1 | 0.20 | 0.00 | 0.80 | dor real: SDK concreto importado por todas as features |
| `schemas` | 5 | 0 | 0.00 | 0.00 | 1.00 | exceção estável: tipos de valor do domínio |
| `classification` | 1 | 3 | 0.75 | 0.00 | 0.25 | fora da dor |
| `suggestion` | 1 | 3 | 0.75 | 0.00 | 0.25 | fora da dor |
| `extraction` | 1 | 3 | 0.75 | 0.00 | 0.25 | fora da dor |
| `report` | 1 | 4 | 0.80 | 0.00 | 0.20 | fora da dor |
| `tickets` | 1 | 1 | 0.50 | 0.00 | 0.50 | fora da dor |
| `main` | 0 | 5 | 1.00 | 0.00 | 0.00 | composition root |

CSV: [metrics/results/v1-coupled.csv](metrics/results/v1-coupled.csv).

### v2-decoupled

![Métrica v2](metrics/results/v2-decoupled.png)

`llm` e `config` deixaram de existir. As features passaram a depender de
`ports.Gateway`; o único cliente do gateway é `adapters.gateway`, importado
apenas por `main.py`. O ponto `adapters.gateway` fica em `I=0.50`, fora da dor, e
as features em `I=0.67`.

| Componente | Ca | Ce | I | A | D |
|---|---:|---:|---:|---:|---:|
| `adapters.gateway` | 1 | 1 | 0.50 | 0.00 | 0.50 |
| `classification` | 1 | 2 | 0.67 | 0.00 | 0.33 |
| `extraction` | 1 | 2 | 0.67 | 0.00 | 0.33 |
| `main` | 0 | 8 | 1.00 | 0.00 | 0.00 |
| `ports` | 7 | 0 | 0.00 | 0.67 | 0.33 |
| `report` | 1 | 2 | 0.67 | 0.00 | 0.33 |
| `schemas` | 5 | 0 | 0.00 | 0.00 | 1.00 |
| `suggestion` | 1 | 2 | 0.67 | 0.00 | 0.33 |
| `tickets` | 1 | 1 | 0.50 | 0.00 | 0.50 |

CSV: [metrics/results/v2-decoupled.csv](metrics/results/v2-decoupled.csv).

### main

![Métrica main](metrics/results/main.png)

A `main` mantém exatamente a mesma estrutura de componentes da v2; o que mudou
foi o modo de execução de F2/F3. A única componente na zona de dor continua sendo
`schemas`.

CSV: [metrics/results/main.csv](metrics/results/main.csv).

### Exceção declarada

`schemas.py` é a única exceção: são tipos de valor do domínio (Pydantic),
concretos e estáveis por natureza. A fórmula o coloca na dor porque ele não tem
imports internos nem classes abstratas, mas forçá-lo a uma interface seria
acoplamento artificial. O componente que chama o gateway (`adapters.gateway`) e
as features **não** são exceção; todos estão fora da zona de dor por mérito.
O ADR 0008 registra a leitura crítica.

## Tabela de capacidades

Os nomes físicos aparecem apenas em `gateway/config.yaml`. A aplicação conhece
somente as capacidades lógicas.

| Capacidade lógica | Feature | Modelo primário | Fallback técnico | Modelo fraco | Máx. tentativas por destino | Timeout |
|---|---|---|---|---|---|---|
| `helpdesk-classify` | F1 | OpenAI `gpt-fake-large` | Anthropic `claude-fake-large` | OpenAI `gpt-fake-mini` | 2 | 2 s |
| `helpdesk-suggest` | F2 | Anthropic `claude-fake-large` | OpenAI `gpt-fake-large` | Anthropic `claude-fake-mini` | 2 | 2 s no 1º chunk; 30 s total |
| `helpdesk-topics` | F3 | Anthropic `claude-fake-large` | OpenAI `gpt-fake-large` | Anthropic `claude-fake-mini` | 2 | 12 s por lote |
| `helpdesk-extract` | F4 | OpenAI `gpt-fake-large` | Anthropic `claude-fake-large` | **não** | 2 | 2 s |

“Máx. tentativas por destino” = chamada inicial + 1 retry com backoff
exponencial. Assim, uma capacidade com fallback técnico e mini pode chegar a 6
tentativas no pior caso; F4 chega a 4. O gateway é o único ponto de retry; o app
não repete chamadas.

## Tabela de fallback

### Com os dois modelos `large` em `error_500` (mini normal)

| Feature | Comportamento | Status/resposta |
|---|---|---|
| F1 | usa `gpt-fake-mini` | `200` com classificação (saída idêntica ao large) |
| F2 | usa `claude-fake-mini` | `200` SSE com sugestão mais curta (~1.066 caracteres); o atendente revisa |
| F3 | usa `claude-fake-mini` | job termina `done`; tópicos idênticos ao large |
| F4 | não aceita mini | `502` explícito; uma extração errada custaria troca/frete/estoque |

Evidência: F1 `200` em 5,22 s; F2 `200` em 6,98 s; F3 `200` em 6,96 s; F4 `502`
em 4,57 s. `/admin/calls` mostra 2 tentativas em cada large e a tentativa no mini
quando aplicável.

### Com os dois providers inteiros em `error_500`

| Feature | Comportamento |
|---|---|
| F1 | `502` explícito |
| F2 | `502` explícito antes do stream |
| F3 | job `failed` com motivo (14,59 s, dentro dos 60 s) |
| F4 | `502` explícito |

### Falha no meio do stream da F2

Com `midstream_error` no primário, o cliente recebe chunks e depois:

```text
event: error
data: {"ticket_id": "TK-00042", "message": "A geração foi interrompida"}
```

O gateway não faz fallback transparente depois que o primeiro chunk chegou; o
erro é propagado e a aplicação o converte no evento acima.

## Fluxos

### F1 — classificação (síncrono)

```bash
curl -s -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Resposta: `200` com `{"ticket_id","category","priority"}`. Medido em 1,38 s no
modo normal.

### F2 — sugestão (streaming SSE)

```bash
curl -N -s -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Resposta: `200`, `Content-Type: text/event-stream`, sequência de
`data: {"chunk": "..."}` e no fim:

```text
event: end
data: {"ticket_id": "TK-00042"}
```

O primeiro trecho chegou em 1,00 s; o texto completo em 16,42 s. Não use
`curl -s` sem `-N`: sem `--no-buffer` o terminal pode acumular a saída.

### F3 — relatório (assíncrono request-reply)

```bash
curl -i -s -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

Resposta `202 Accepted` com:

```text
Location: /reports/topics/status/<id>
Retry-After: 2
```

Enquanto não termina, `GET /reports/topics/status/<id>` responde `200` com
`{"state":"pending|running","progress":"x/5000"}`; em falha, `200` com
`{"state":"failed","reason":"..."}`. Quando termina, responde `303 See Other`
com `Location: /reports/topics/<id>`. O resultado:

```bash
curl -s -L localhost:8000/reports/topics/status/<id>
```

`curl -L` segue o 303 até `GET /reports/topics/<id>`, que devolve `200` com
`start`, `end`, `total_tickets` e `topics`. O mês inteiro medido: `202` em
0,21 s, `done` em 88,16 s, `total_tickets=5000`, 34 chamadas `topics`.

Para capturar o `Location` em shell:

```bash
LOC=$(curl -s -D - -o /dev/null -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start":"2026-08-01","end":"2026-08-31"}' \
  | tr -d '\r' | awk -F': ' 'tolower($1)=="location"{print $2}')
curl -s -L "localhost:8000$LOC"
```

### F4 — extração (síncrono)

```bash
curl -s -X POST localhost:8000/tickets/extraction \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Nota fiscal 530720, pedido #605065, produto smartwatch veio quebrado"}'
```

Resposta: `200` com `{"ticket_id","order_number","product"}`. Medido em 1,32 s
no modo normal.

## Troca de modelo

O arquivo é `gateway/config.yaml`. Para trocar o modelo físico da classificação:

1. Em `model_list`, na entrada `model_name: helpdesk-classify`, altere
   `litellm_params.model` de `openai/gpt-fake-large` para
   `openai/gpt-fake-mini` (ou qualquer modelo suportado).
2. Reinicie **somente** o gateway e aguarde o health:

```bash
docker compose restart gateway
until curl -fsS localhost:4000/health/liveliness >/dev/null; do sleep 1; done
```

3. Faça a chamada e confira o modelo físico registrado:

```bash
curl -s -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou"}'
curl -s "localhost:8090/admin/calls?last=1"
```

O `/admin/calls` passa a mostrar `gpt-fake-mini`; o `StartedAt` do container
`app` não muda. O app não é reconstruído nem reiniciado. Para reverter, desfaça
a alteração e repita o restart do gateway.

## Roteiro de governança

O script abaixo é o roteiro reproduzível:

```bash
python gateway/governance_demo.py
```

Saída observada:

```text
== governança: orçamento ==
  primeira chamada: 200
  chamada seguinte: 429 budget_exceeded
  chamadas no provider depois da recusa: 0
== governança: limite de requisições ==
  primeira chamada: 200
  chamada seguinte: 429 throttling_error
  chamadas no provider depois da recusa: 0
OK: orçamento e RPM recusaram antes do provider.
```

O script cria chaves temporárias via `/key/generate` com a master key local,
faz uma chamada para consumir o orçamento/abrir a janela de RPM, reseta o
`/admin/calls` e tenta a chamada seguinte. O número de chamadas no provider
continua zero porque a recusa acontece no gateway. A chave do app tem
`max_budget=50`, `budget_duration=30d` e `rpm_limit=300`; a chave de teste de
orçamento usa um budget mínimo e a de RPM usa `rpm_limit=1`.

Para inspecionar a chave do app a partir do host:

```bash
KEY=$(cat gateway/runtime/app.key)
MASTER=$(grep '^LITELLM_MASTER_KEY=' .env | cut -d= -f2-)
curl -s "localhost:4000/key/info?key=$KEY" \
  -H "Authorization: Bearer $MASTER"
```

## Evidências dos cenários de falha

Os comandos abaixo usam o `/admin` do provider simulado e medem pela borda.

```bash
# reset
curl -s -X POST localhost:8090/admin/reset

# um provider primário fora
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"openai","model":"gpt-fake-large","mode":"error_500"}'

# os dois large fora (mini continua normal)
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"anthropic","model":"claude-fake-large","mode":"error_500"}'

# os dois providers inteiros fora
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"openai","mode":"error_500"}'
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"anthropic","mode":"error_500"}'

# ver o que chegou de fato
curl -s "localhost:8090/admin/calls?last=50"
```

Resultados medidos:

| Cenário | Resultado |
|---|---|
| F1 com OpenAI large `error_500` | `200` em 2,77 s; 2 × OpenAI 500 + 1 × Anthropic 200 |
| F2 com Anthropic large `error_500` | `200` em 17,90 s; 2 × Anthropic 500 + 1 × OpenAI 200 |
| F1 com OpenAI large `timeout` | `200` em 7,92 s; 2 × OpenAI 504 + 1 × Anthropic 200 |
| F2 com Anthropic large `midstream_error` | `200`; chunks e depois `event: error` |
| Ambos os large `error_500` | F1/F2/F3 via mini; F4 `502` |
| Ambos os providers inteiros `error_500` | F3 `failed` em 14,59 s; F1/F2/F4 `502` |

Nenhum desses cenários terminou em `504` da borda.

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-politica-corporativa-de-ia.md) | corporativa | Dois providers, gateway self-hosted, chaves fora do app, teto de US$ 50/mês |
| [0002](docs/adr/0002-gateway-litellm-self-hosted.md) | solução | LiteLLM como gateway entre app e providers, com Postgres |
| [0003](docs/adr/0003-capacidades-logicas-e-mapa.md) | solução | Quatro capacidades lógicas; nomes físicos só no gateway |
| [0004](docs/adr/0004-modos-de-execucao.md) | solução | F1 sync, F2 SSE, F3 async request-reply, F4 sync |
| [0005](docs/adr/0005-politica-de-fallback.md) | solução | Fallback técnico em todas; mini em F1/F2/F3, não em F4 |
| [0006](docs/adr/0006-governanca-de-chaves-orcamentos-e-limites.md) | solução | Chaves virtuais, budget, RPM e recusa antes do provider |
| [0007](docs/adr/0007-ports-adapters-e-composition-root.md) | software | Ports & adapters; um único cliente do gateway no composition root |
| [0008](docs/adr/0008-leitura-da-metrica.md) | software | Leitura da Main Sequence e exceção de `schemas` |
| [0009](docs/adr/0009-postgres-para-governanca.md) | software | `gateway-db` justificado pela governança |
| [0010](docs/adr/0010-gateway-init-provisionamento.md) | software | `gateway-init` cria a chave do app sem passo manual |

## Estrutura do repositório

```text
app/helpdesk/              aplicação refatorada (ports & adapters)
app/helpdesk/adapters/     GatewayClient (único ponto HTTP do gateway)
gateway/config.yaml        capacidades, modelos físicos, preços, timeout, fallback
gateway/init_keys.py       provisionamento automático da chave do app
gateway/governance_demo.py roteiro de orçamento/RPM
gateway/runtime/           chaves geradas em runtime (ignoradas pelo Git)
tests/characterization/    suíte presa ao comportamento da v1 (tags) e ao novo contrato (main)
metrics/coupling.py        script Ca/Ce/I/A/D + CSV + gráfico
metrics/results/           v1-coupled, v2-decoupled, main
docs/adr/                  um ADR por decisão
docs/evidence/             evidências brutas do diagnóstico
docs/refactoring-plan.md   plano, piloto, revisão e handoff
```

`provider-fake/`, `edge/` e `data/` não foram alterados.

## Escopo e limitações

- O estado dos jobs da F3 é em memória; reiniciar o app perde um relatório em
  andamento. O escopo não exige persistência nem deduplicação.
- Não há cache, RAG, avaliação de qualidade, guardrails ou observabilidade além
  de logs; esses temas estão fora do escopo.
- O fluxo do avaliador usa apenas o `provider-fake`; nenhuma chave paga ou
  serviço externo é necessário.
- A qualidade do texto gerado não é avaliada; o provider é determinístico.
