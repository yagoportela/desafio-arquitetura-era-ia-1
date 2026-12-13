# TASKS — Desafio Arquitetura na Era da IA

> Documento de trabalho do fork `yagoportela/desafio-arquitetura-era-ia-1`.
> Marcar `[x]` apenas quando a evidência existir no repositório ou tiver sido medida.
> Última atualização: 2026-12-13.
> Estado atual: reconhecimento inicial concluído; **Fase 1 ainda não iniciada**.

## 1. Regras não negociáveis

- [ ] Não alterar `provider-fake/`, `edge/` e `data/`.
- [ ] Trabalhar na `main`; publicar as tags `v1-coupled` e `v2-decoupled`.
- [ ] Na tag `v1-coupled`, `app/` deve ser idêntico ao commit base.
- [ ] Na `v2-decoupled` e na `main`, toda chamada de modelo passa pelo gateway.
- [ ] Na `v2-decoupled` e na `main`, `FAKE_OPENAI_KEY` e `FAKE_ANTHROPIC_KEY` não aparecem em `app/` nem no ambiente do serviço `app`.
- [ ] Nenhum nome físico (`gpt-fake-*`, `claude-fake-*`) aparece em `app/` na `main`.
- [ ] A régua da métrica é exatamente a do requisito 3, nas três medições.
- [ ] Cada serviço extra no compose (além de `app` e `gateway`) tem ADR que o justifica.
- [ ] **O compose final deve funcionar com Docker Compose v2** (`docker compose up -d --build --wait`), que é o ambiente do avaliador. Podman/WSL é apenas o ambiente de desenvolvimento.
- [ ] Nenhum hack específico do Podman pode entrar em `compose.yaml`, `edge/`, `provider-fake/` ou `data/`. O workaround local do edge fica fora do repositório.
- [ ] Não commitar `.env`, chaves, `__pycache__`, resultados temporários ou arquivos de runtime do gateway.

## 2. Baseline já observado

### Estado do repositório

- [x] Remoto é o fork: `yagoportela/desafio-arquitetura-era-ia-1`.
- [x] Branch de trabalho: `main`.
- [x] Commit base: `a1aedd7 initial commit`.
- [x] Ainda não existem tags `v1-coupled` / `v2-decoupled`.
- [x] `README.md` ainda é o enunciado do repositório base.
- [x] `provider-fake/`, `edge/` e `data/` intactos.

### Medições iniciais (pela borda, quando indicado)

| Item | Resultado observado |
|---|---|
| F1 normal | `200` em 1,21 s |
| F2 normal | `200` em 15,98 s; TTFB = 15,98 s (nenhum byte antes do fim) |
| F4 normal | `200` em 1,13 s |
| F3 mês inteiro | `504` da borda em 30,03 s; 4 chamadas `topics` em 30 s, 7 em 60 s e 13 em 120 s; o app continuou depois que o cliente desistiu |
| F3 por lote | ~9,8 s por lote; 34 lotes ⇒ ~5,5 min |
| SDK OpenAI | timeout 600 s; 2 retries (3 tentativas) |
| SDK Anthropic | timeout 600 s; 2 retries (3 tentativas) |

### Large × mini (provider simulado)

| Tarefa | Large | Mini | Leitura |
|---|---|---|---|
| `classify` | correto | idêntico | mini aceitável |
| `extract` | `#605065`, `smartwatch` | `#530720`, `null` | mini **inaceitável** |
| `suggest` | ~2.402 caracteres | ~1.066 caracteres | mini mais curto, mas coerente |
| `topics` | correto | idêntico | mini aceitável |

### Ambiente local

- [x] Windows sem `docker` no PATH.
- [x] **Decisão: usar Podman 5.7 no WSL** (`wsl podman --version`) para o desenvolvimento.
- [x] `wsl docker --version` funciona via wrapper do Podman; `docker compose` usa o provider `podman-compose` v5.8.1.
- [x] `edge/nginx.conf` usa `resolver 127.0.0.11` (DNS do Docker), por isso o edge não funciona diretamente no Podman.
- [x] Para medir localmente foi usada uma cópia temporária do nginx fora do repo, apontando para o DNS do Podman (`10.89.0.1`); `edge/` não foi alterado.
- [x] O compose será mantido **100% compatível com Docker Compose v2**; a validação funcional de desenvolvimento será feita no Podman.
- [x] O workaround do edge (`edge-test` com `resolver 10.89.0.1`) é local e **não entra no repositório**.
- [ ] No fim, validar o compose com **Docker real** (Docker Desktop/WSL2 ou Docker Engine em uma máquina/runner com Docker) antes de considerar a entrega pronta.
- [ ] Se o Docker real não estiver disponível no seu Windows, eu preparo o roteiro de validação e você roda em outra máquina/CI.

## 3. Decisões propostas

| Decisão | Proposta | Status |
|---|---|---|
| Gateway | LiteLLM Proxy self-hosted + Postgres | aguardando confirmação |
| Posição | `app → gateway → providers` | aguardando confirmação |
| Estrutura do app | ports & adapters, um único componente cliente do gateway | aguardando confirmação |
| F1 | síncrono | aguardando confirmação |
| F2 | streaming SSE | aguardando confirmação |
| F3 | assíncrono request-reply | aguardando confirmação |
| F4 | síncrono | aguardando confirmação |
| Fallback fraco | F1 sim, F2 sim, F3 sim, F4 não | aguardando evidência final |
| Timeout/retry | timeout explícito + 1 retry com backoff por destino | aguardando confirmação |
| Governança | chave do app com budget/RPM + chaves de demonstração | aguardando confirmação |
| F3 no main | pool de 4 threads em processo | aguardando confirmação |

## 4. Fases

### Fase 0 — Preparação

- [x] Fazer o reconhecimento inicial do código e do provider.
- [x] Medir F1, F2, F4 e o início do F3.
- [x] Descobrir os padrões de timeout/retry dos SDKs.
- [x] Decidir usar **Podman no WSL** para o desenvolvimento.
- [x] Manter o compose final compatível com **Docker Compose v2**.
- [x] Garantir `.env` local com as variáveis do `.env.example`.
- [x] Adaptar o healthcheck do serviço `app` no `compose.yaml` para `CMD-SHELL`, compatível com Docker Compose e Podman.
- [x] Validar a sintaxe com `docker compose config`.
- [x] Subir o ambiente e confirmar `curl -s localhost:8000/health` → `200`.
- [ ] No fim, repetir a subida com Docker real.
- [ ] Manter `git config core.autocrlf false` neste checkout Windows para evitar diffs falsos de CRLF/LF.

**Critério de pronto:** ambiente sobe com um comando e `/health` responde 200.

### Fase 1 — Diagnóstico da v1

- [x] Exercitar as 4 features pela borda e registrar corpo/status/tempo.
- [x] Dor 1: F3 mês inteiro → 504 em 30 s; chamadas 4 → 7 → 13 depois do cliente desistir.
- [x] Dor 2: F2 → TTFB de 15,98 s; nenhum byte antes do fim.
- [x] Dor 3: provider em `error_500`/`timeout` → metade do helpdesk parando, 3 tentativas dos SDKs e diferença 600 s × 30 s.
- [x] Dor 4: trocar modelo via código, rebuildar o app, ver o novo modelo em `/admin/calls` e reverter.
- [x] Comparar large × mini nas 4 tarefas.
- [x] Registrar a evidência bruta em `docs/evidence/v1-diagnosis.md`.
- [ ] Consolidar a seção **“Diagnóstico da v1”** no README final (Fase 7).
- [x] Garantir `git diff <commit-base> -- app/` vazio ao final da fase.

**Critério de pronto:** as quatro dores estão documentadas com números e causa no código.

### Fase 2 — Testes de caracterização

- [x] Criar `tests/characterization/` com pytest + cliente HTTP.
- [x] Testar as 4 features pela API HTTP (`localhost:8000`).
- [x] Fixar o corpo das respostas, não só o status.
- [x] Incluir pelo menos um erro de entrada por feature.
- [x] Resetar o provider antes de cada teste.
- [x] Registrar o comando único da suíte (README final na Fase 7).
- [x] Rodar a suíte contra a v1: **10 passed em 32,10 s**.
- [x] Confirmar `app/` idêntico ao base.
- [x] Criar a tag `v1-coupled` (commit `095ef14`).
- [ ] Garantir que a suíte não muda entre `v1-coupled` e `v2-decoupled`.

**Critério de pronto:** suíte passa na v1; tag `v1-coupled` existe; `git diff` de `app/` contra o base está vazio.

### Fase 3 — Métrica de acoplamento

- [x] Criar `metrics/coupling.py` com a régua exata do requisito 3.
- [x] Ler imports relativos e absolutos; excluir `__init__.py` e bibliotecas externas.
- [x] Calcular Ca, Ce, I, A, D com arredondamento de 2 casas.
- [x] Gravar CSV com cabeçalho `component,ca,ce,i,a,d`.
- [x] Gerar gráfico A × I com a Main Sequence.
- [x] Validar manualmente a v1: `config` (6,0,0,0,1), `llm` (4,1,0.20,0,0.80), `schemas` (5,0,0,0,1).
- [x] Criar worktree da `v1-coupled` e medir.
- [x] Versionar `metrics/results/v1-coupled.csv` e o PNG.
- [ ] Confirmar que rodar o script da `main` sobre o checkout da v1 reproduz o CSV (checagem de hash).

**Critério de pronto:** CSV + gráfico versionados e reproduzíveis para a v1.

### Fase 4 — Plano, piloto, gateway e tag `v2-decoupled`

- [x] Escrever `docs/refactoring-plan.md` com componentes-alvo, estratégias e critério de pronto.
- [x] Fazer o piloto em um único componente (`llm.py`/F1).
- [x] Registrar medição antes/depois do piloto.
- [x] Registrar pelo menos uma revisão do plano com base no piloto/medição.
- [x] Registrar o handoff para o agente de IA.
- [x] Subir o serviço `gateway` (LiteLLM) e o `gateway-db` (Postgres).
- [x] Criar as capacidades lógicas em `gateway/`.
- [x] Refatorar o app para ports & adapters.
- [x] Deixar o cliente do gateway em um único componente; features não o importam.
- [x] Remover SDKs/chaves dos providers de `app/`.
- [x] Rodar a suíte de caracterização sem alteração: `10 passed`.
- [x] Medir a v2 e versionar `metrics/results/v2-decoupled.csv` + PNG.
- [ ] Criar a tag `v2-decoupled`.

**Critério de pronto:** app só chama o gateway; testes passam sem alteração; métrica melhorou; tag publicada.

### Fase 5 — Governança, resiliência e fallback

- [x] Configurar chaves virtuais com budget e RPM.
- [x] Criar provisionamento automático da chave do app (`gateway-init`).
- [x] Garantir que a chave do app não exige passo manual no `docker compose up`.
- [x] Configurar timeout explícito por capacidade.
- [x] Configurar 1 retry com backoff por destino (2 tentativas por destino em `/admin/calls`).
- [x] Configurar fallback técnico entre providers em todas as capacidades.
- [x] Configurar fallback com modelo fraco conforme a decisão por feature.
- [ ] Declarar no README o máximo de tentativas por destino (Fase 7).
- [x] Criar `gateway/governance_demo.py`.
- [x] Demonstrar recusa por orçamento sem chamada ao provider (`429 budget_exceeded`, 0 calls).
- [x] Demonstrar recusa por RPM sem chamada ao provider (`429 throttling_error`, 0 calls).
- [x] Testar primário em `error_500` → sucesso via fallback em `/admin/calls`.
- [x] Testar ambos os large em `error_500` → F1/F2/F3 via mini, F4 502.
- [x] Testar ambos os providers inteiros em `error_500` → F3 `failed` em 14,59 s.
- [x] Testar F1 com primário em `timeout` → 200 via fallback em 7,35 s.
- [x] Testar F2 com primário em `midstream_error` → `event: error` no stream.
- [ ] Escrever o ADR de fallback com a evidência large × mini (Fase 7).

**Critério de pronto:** cada mecanismo tem efeito observável via `/admin/calls` ou pela borda.

### Fase 6 — Modos de execução na `main`

- [x] F1: síncrono com timeout explícito (1,38 s no normal).
- [x] F2: streaming SSE com `Content-Type: text/event-stream` e `X-Accel-Buffering: no`.
- [x] F2: primeiro trecho em 1,00 s (antes da metade dos 16,42 s totais).
- [x] F2: erro no meio do stream vira `event: error` no formato sugerido.
- [x] F3: `202 Accepted` com `Location` e `Retry-After` em 0,21 s.
- [x] F3: status `200` com `pending`/`running`/`failed`; `failed` com motivo.
- [x] F3: `303 See Other` quando `done`.
- [x] F3: resultado em `GET /reports/topics/{id}` com `total_tickets=5000`.
- [x] F3: pool de 4 threads (mês inteiro em 88,16 s; 34 chamadas).
- [x] F3: tarefa que não termina chega a `failed` em 14,59 s.
- [x] F4: síncrono com timeout explícito (1,32 s no normal).
- [x] Garantir nenhum 504 da borda em todos os cenários.
- [x] Atualizar/complementar os testes da `main` para F2 e F3: **12 passed**.
- [x] Medir a `main` e versionar `metrics/results/main.csv` + PNG.
- [ ] Escrever o ADR único de execução com uma seção por feature (Fase 7).

**Critério de pronto:** todos os limites de tempo e contratos da `main` comprovados pela borda.

### Fase 7 — ADRs e README final

- [x] ADR corporativo: política de providers, gateway self-hosted e teto de gasto.
- [x] ADR de solução: escolha e posição do gateway.
- [x] ADR de solução: capacidades lógicas e mapa para modelos físicos.
- [x] ADR de solução: modos de execução (F1–F4 no mesmo arquivo).
- [x] ADR de solução: fallback técnico e com modelo fraco, com evidência.
- [x] ADR de solução: governança de chaves, budgets e limites.
- [x] ADR de software: ports & adapters e cliente único do gateway.
- [x] ADR de software: leitura da métrica e exceções.
- [x] ADR de software: Postgres como serviço de apoio.
- [x] ADR de software: `gateway-init` como serviço de apoio.
- [x] README com todas as seções obrigatórias.
- [x] Cada afirmação dos ADRs/README tem comando ou saída de `/admin/calls`.

**Critério de pronto:** documentação completa, coerente com o código e verificável.

### Fase 8 — Verificação final e publicação

- [x] Clonar o fork em diretório limpo (`/tmp/opencode/clean-clone`).
- [x] `cp .env.example .env`.
- [x] `docker compose up -d --build --wait` no clone limpo (Podman/WSL): todos os serviços saudáveis.
- [ ] **Validar com Docker real**, não só Podman: o workflow `.github/workflows/compose-smoke.yml` faz isso no GitHub Actions após o push.
- [ ] Confirmar que o `edge` original (DNS `127.0.0.11`) funciona no Docker; no Podman local foi usada cópia temporária do nginx.
- [x] `curl -s localhost:8000/health` → `200` (com a cópia local do nginx no Podman).
- [x] Suíte de caracterização no clone limpo: **12 passed**.
- [x] Script de métrica e os três CSVs conferidos.
- [x] Roteiro de governança no clone limpo: OK.
- [x] Cenários de falha no clone limpo: F1/F2/F3/F4, timeout, midstream; nenhum 504.
- [x] `provider-fake/`, `edge/` e `data/` intactos.
- [x] `grep` de modelos/chaves em `app/` sem resultados.
- [x] `docker compose config` e `docker compose exec app env` sem chaves de provider.
- [ ] Publicar `main` e as tags `v1-coupled` e `v2-decoupled`.
- [ ] Verificar as tags e o workflow no GitHub.
- [ ] Enviar o link do fork.

**Critério de pronto:** checklist de aceite inteiro verde em um clone limpo.

## 5. Checkpoints de decisão

| Checkpoint | Quando | O que precisa ser aprovado |
|---|---|---|
| CP1 | Depois da Fase 1 | Evidência das 4 dores e política de fallback fraco |
| CP2 | Depois da Fase 2/3 | Testes de caracterização e métrica da v1 |
| CP3 | Depois da Fase 4 | Refatoração, gateway e métrica da v2 |
| CP4 | Depois da Fase 6 | Tempos, streaming, async e cenários de falha da main |
| CP5 | Fase 8 | Clone limpo e publicação das tags |

## 6. Comandos de referência

### Subida

```bash
cp .env.example .env
docker compose up -d --build --wait
curl -s localhost:8000/health
```

### Testes de caracterização

```bash
python -m pip install -r tests/requirements.txt
python -m pytest tests/characterization -q
```

### Métrica

```bash
python -m pip install -r metrics/requirements.txt
python metrics/coupling.py app/helpdesk --name main
```

### Medir a v1

```bash
git worktree add ../v1-coupled v1-coupled
python metrics/coupling.py ../v1-coupled/app/helpdesk --name v1-coupled
```

### Diagnóstico e cenários de falha

```bash
# reset do provider
curl -s -X POST localhost:8090/admin/reset

# F1
curl -s -o /dev/null -w "status=%{http_code} total=%{time_total}s\n" \
  -X POST localhost:8000/tickets/classification \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'

# F2 com streaming
curl -N -s -X POST localhost:8000/tickets/reply-suggestion \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"TK-00042","text":"Meu pedido #481516 não chegou e já passou do prazo, urgente"}'

# F3
curl -i -s -X POST localhost:8000/reports/topics \
  -H "Content-Type: application/json" \
  -d '{"start":"2026-08-01","end":"2026-08-31"}'

# falha de provider
curl -s -X POST localhost:8090/admin/failures \
  -H "Content-Type: application/json" \
  -d '{"provider":"openai","model":"gpt-fake-large","mode":"error_500"}'

# chamadas observadas
curl -s "localhost:8090/admin/calls?last=50"
```

### Governança

```bash
python gateway/governance_demo.py
```

### Verificações de segurança da entrega

```bash
grep -rE "gpt-fake|claude-fake" app/
grep -rE "FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY|sk-fake-openai|sk-ant-fake" app/
docker compose config
docker compose exec app env
git diff --stat <commit-base> v1-coupled -- app/
git diff v1-coupled v2-decoupled -- tests/characterization/
```

## 7. Definition of Done

- [ ] Diagnóstico da v1 com as 4 dores e causa no código.
- [ ] Tag `v1-coupled` com `app/` idêntico ao base.
- [ ] Suíte de caracterização passa na v1 e na v2 sem mudança.
- [ ] CSVs e gráficos de `v1-coupled`, `v2-decoupled` e `main`.
- [ ] Métrica da main sem zona de dor, exceto `schemas.py` justificado.
- [ ] Cliente do gateway em um único componente; features não o importam.
- [ ] Gateway com capacidades lógicas, chaves virtuais, budget, RPM, timeout, retry/backoff e fallback.
- [ ] Troca de modelo só no gateway, sem reiniciar o app.
- [ ] Governança demonstrável com `/admin/calls` estável nas recusas.
- [ ] F1, F2, F3 e F4 nos modos decididos e dentro dos limites.
- [ ] Nenhum 504 da borda nos cenários exigidos.
- [ ] ADRs com níveis corporativo, solução e software.
- [ ] README completo.
- [ ] Clone limpo sobe com um comando e passa no checklist.
- [ ] Tags publicadas no fork público.

---

## 8. Próxima tarefa imediata

**Fase 1 — Diagnóstico completo.**

Ambiente resolvido: **Podman 5.7 no WSL** (desenvolvimento) e compose compatível com Docker Compose v2 (avaliador).

Ainda precisam ser validados no checkpoint CP1:

1. A política preliminar de fallback fraco (F1/F2/F3 com mini, F4 sem mini), com base na evidência large × mini.
2. O teto de gasto corporativo proposto é US$ 50/mês, com a chave do app em US$ 50/30 dias e RPM 300.
