# 0001. Adotar dois providers e um gateway self-hosted com teto de gasto

- Status: aceita
- Data: 2026-12-13
- Nível: corporativa

## Contexto

O helpdesk colocou IA em quatro pontos do atendimento sem uma política
corporativa. O resultado foi dependência de um provider por feature, chaves nos
serviços de aplicação, nenhum teto de gasto e uma parada de metade do helpdesk
quando um provider ficou instável. A empresa precisa decidir quais fornecedores
aceita, onde as credenciais podem viver e qual é o limite de gasto mensal.

## Opções consideradas

1. Manter um único provider e aceitar a indisponibilidade como risco de negócio.
2. Contratar um gateway SaaS e delegar a governança a um terceiro.
3. Adotar dois providers com um gateway self-hosted, credenciais fora da
   aplicação e um teto mensal de gasto.

## Decisão

Adotar a opção 3:

- providers aceitos: OpenAI e Anthropic (no desafio, o `provider-fake` simula
  ambos; nenhuma entrega depende de conta paga);
- gateway self-hosted obrigatório entre a aplicação e os providers;
- chaves dos providers vivem apenas no gateway, nunca no serviço `app`;
- teto corporativo de **US$ 50/mês** para IA, com a chave da aplicação limitada a
  **US$ 50 por 30 dias** e **300 requisições/minuto**;
- proibido gateway SaaS no fluxo de produção local, porque o avaliador precisa
  subir tudo na própria máquina.

## Consequências

Fica melhor: há redundância entre providers, o custo tem um teto, as credenciais
têm um único dono e a aplicação deixa de carregar segredos. Fica pior: a empresa
passa a operar gateway, banco de governança e provisionamento de chaves, e
precisa acompanhar o consumo. A política também não resolve sozinha a qualidade
das respostas: isso fica no ADR de fallback.

## Evidência

- `docker compose config` mostra o serviço `app` apenas com
  `GATEWAY_BASE_URL`, `GATEWAY_API_KEY_FILE` e `TICKETS_FILE`.
- `docker compose exec app env` não contém `FAKE_OPENAI_KEY` nem
  `FAKE_ANTHROPIC_KEY`.
- `grep -rE "FAKE_OPENAI_KEY|FAKE_ANTHROPIC_KEY|sk-fake-openai|sk-ant-fake" app/`
  não retorna nada.
- `python gateway/governance_demo.py` demonstra a recusa por orçamento e por RPM
  sem chamada ao provider.
