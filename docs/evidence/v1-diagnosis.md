# Diagnóstico da v1 — evidências brutas

Data: 2026-12-13.
Ambiente de desenvolvimento: WSL Ubuntu + Podman 5.7 + `podman-compose` 5.8.1.
O `edge/` do repositório não foi alterado. Para o Podman local foi usada uma cópia
temporária do nginx com `resolver 10.89.0.1` (o original usa `127.0.0.11`, DNS do
Docker). O timeout de 30 s e o restante da configuração são idênticos. A validação
final será repetida com Docker Compose v2.

Provider simulado sempre resetado antes dos cenários:

```bash
curl -s -X POST localhost:8090/admin/reset
```

## Linha de base

```bash
curl -s -o /dev/null -w "status=%{http_code} total=%{time_total}s\n" \
  -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Resultado: `status=200 total=1.207210s`.

```bash
curl -s -o /dev/null -w "status=%{http_code} total=%{time_total}s\n" \
  -X POST localhost:8000/tickets/extraction \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Nota fiscal 530720, pedido #605065, produto smartwatch veio quebrado"}'
```

Resultado: `status=200 total=1.132601s`.

## Dor 1 — o relatório do mês não termina

Comando:

```bash
curl -s -m 45 -o /tmp/f3.out -w "status=%{http_code} total=%{time_total}s\n" \
  -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start":"2026-08-01","end":"2026-08-31"}'
```

Observado:

```text
status=504 total=30.032312s
<html><head><title>504 Gateway Time-out</title></head>...
```

Chamadas em `/admin/calls` depois que o cliente já tinha desistido:

| Momento | Chamadas `topics` registradas |
|---|---|
| logo após o 504 (30 s) | 4 (3 concluídas + 1 em andamento) |
| 30 s depois | 7 |
| 60 s depois | 13 |

Cada lote leva ~9,7 s. São 34 lotes de 150 tickets (`5000 / 150`), portanto o
processamento completo leva ~5,5 min. O cliente recebeu 504 em 30 s, mas o app
continuou consumindo tokens.

Causa:

- `app/helpdesk/report.py`: o `for` de lotes é sequencial e síncrono; a resposta
  só é montada depois do último lote.
- `app/helpdesk/main.py`: a rota `topics_report` é `def` e devolve o relatório
  completo no corpo.
- `edge/nginx.conf`: `proxy_read_timeout 30s`; o primeiro byte demora minutos.
- `app/helpdesk/llm.py`: os SDKs usam timeout padrão de 600 s; o 504 da borda não
  cancela o processamento.

## Dor 2 — a sugestão deixa o atendente 15 s sem ver nada

Comando:

```bash
curl -s -o /tmp/f2.json \
  -w "status=%{http_code} ttfb=%{time_starttransfer}s total=%{time_total}s\n" \
  -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'
```

Observado:

```text
status=200 ttfb=15.981196s total=15.981265s
suggestion_len=2424
```

`/admin/calls`:

```text
anthropic claude-fake-large suggest False 200 duration_ms=15952
```

O primeiro byte só chega no fim: não há streaming. O modelo large leva 800 ms
até o primeiro token e gera ~600 tokens a 40 tokens/s; o total fica em ~15 s.

Causa:

- `app/helpdesk/suggestion.py`: chama `llm.call_anthropic` sem streaming.
- `app/helpdesk/llm.py`: `call_anthropic` usa `messages.create` sem `stream`.
- `app/helpdesk/main.py`: devolve `ReplySuggestion` como JSON de uma vez.
- O nginx só repassa bytes quando o app começa a responder.

## Dor 3 — um provider fora do ar derruba metade do helpdesk

### Anthropic inteiro em `error_500`

```bash
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"anthropic","mode":"error_500"}'
```

| Feature | Resultado | Chamadas no provider |
|---|---|---|
| F2 (Anthropic) | `500` em 1,239 s | 3 × `claude-fake-large suggest 500` |
| F3 (Anthropic), 1 dia | `500` em 1,434 s | 3 × `claude-fake-large topics 500` |
| F1 (OpenAI) | `200` em 1,139 s | `gpt-fake-large classify 200` |
| F4 (OpenAI) | `200` em 1,132 s | `gpt-fake-large extract 200` |

### OpenAI inteiro em `error_500`

| Feature | Resultado | Chamadas no provider |
|---|---|---|
| F1 (OpenAI) | `500` em 1,243 s | 3 × `gpt-fake-large classify 500` |
| F4 (OpenAI) | `500` em 1,227 s | 3 × `gpt-fake-large extract 500` |
| F2 (Anthropic) | `200` em 15,840 s | `claude-fake-large suggest 200` |

As três chamadas por feature são os **2 retries padrão dos SDKs**. Não há
fallback: cada feature conhece apenas o seu provider.

### OpenAI em `timeout`, F1 pela borda

```bash
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"openai","mode":"timeout"}'

curl -s -m 40 -o /tmp/c-f1.html -w "status=%{http_code} total=%{time_total}s\n" \
  -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou"}'
```

Observado:

```text
status=504 total=30.033601s
```

`/admin/calls` logo depois:

```text
openai gpt-fake-large classify status=504 duration_ms=None
```

O app continuou esperando o provider (timeout padrão de 600 s), mesmo depois de a
borda ter desistido. O `/admin/reset` não cancela a chamada em andamento; foi
necessário reiniciar o app para encerrá-la.

Padrões confirmados dentro do container:

```text
openai 3.19.0  timeout=600s  max_retries=2
anthropic 1.8.0 timeout=600s  max_retries=2
```

Causa:

- `app/helpdesk/config.py`: F1/F4 fixam OpenAI, F2/F3 fixam Anthropic.
- `app/helpdesk/llm.py`: clientes criados sem timeout/retry explícitos; valem os
  padrões dos SDKs (600 s, 2 retries).
- Não existe fallback entre providers.

## Dor 4 — trocar modelo exige código e deploy

Estado inicial:

```bash
grep -n "CLASSIFICATION_MODEL" app/helpdesk/config.py
# 10:CLASSIFICATION_MODEL = "gpt-fake-large"
```

Alteração temporária:

```bash
sed -i 's/CLASSIFICATION_MODEL = "gpt-fake-large"/CLASSIFICATION_MODEL = "gpt-fake-mini"/' \
  app/helpdesk/config.py
docker compose up -d --build app
```

Resultado:

- rebuild + recreate: 2 s (com cache; o ponto é a necessidade de rebuild).
- F1: `200` em 0,398 s.
- `/admin/calls`: `openai gpt-fake-mini classify 200`.

Reversão:

```bash
git checkout -- app/helpdesk/config.py
docker compose up -d --build app
```

- F1 voltou para `200` em 1,103 s.
- `/admin/calls`: `openai gpt-fake-large classify 200`.
- `git diff -- app/` vazio.

Causa:

- `app/helpdesk/config.py` contém os nomes físicos dos modelos.
- O `Dockerfile` copia `helpdesk` para dentro da imagem; mudar o modelo exige
  alterar código, rebuildar e recriar o container do app.

## Large × mini (evidência para o ADR de fallback)

Chamadas diretas ao provider simulado:

### classify

```text
large: {"category": "delivery", "priority": "high"}
mini:  {"category": "delivery", "priority": "high"}
```

### extract

Texto: `Nota fiscal 530720, pedido #605065, produto smartwatch veio quebrado`

```text
large: {"order_number": "#605065", "product": "smartwatch"}
mini:  {"order_number": "#530720", "product": null}
```

O mini pega o primeiro número de seis dígitos (a nota fiscal) e não identifica o
produto. Inaceitável para a automação de troca e devolução da F4.

### suggest

```text
large: 2402 caracteres
mini:  1066 caracteres
```

O mini mantém a estrutura e o tom, mas entrega uma sugestão mais curta. Para um
atendente que revisa e edita o texto, ainda é utilizável.

### topics

Mesma entrada, mesma saída JSON nos dois tamanhos.

Conclusão preliminar:

- F1: mini aceitável (saída idêntica).
- F2: mini aceitável com ressalva de tamanho (humano revisa).
- F3: mini aceitável (tópicos idênticos).
- F4: mini inaceitável (pedido/produto errados).
