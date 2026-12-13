# 0007. Inverter a dependência com ports & adapters

- Status: aceita
- Data: 2026-12-13
- Nível: software

## Contexto

Na v1, `llm.py` criava os clientes dos SDKs e era importado por todas as
features. `config.py` era importado por seis componentes e concentrava nomes
físicos e chaves. A métrica mostrou `llm` com D=0.80 e `config` com D=1.00 na
zona de dor. O requisito da `main` também exige que o código que chama o gateway
fique em um único componente, que nenhuma feature o importe e que só o ponto de
composição possa depender dele.

## Opções consideradas

1. Manter um módulo `llm.py`, agora chamando o gateway, e deixar as features
   importarem esse módulo.
2. Colocar a chamada HTTP em cada feature.
3. Criar uma porta abstrata e um adaptador concreto, injetados pelo composition
   root.

## Decisão

Adotar a opção 3:

- `ports.py`: `Gateway` (Protocol), `TicketRepository` (Protocol) e `Ticket`
  (dataclass de valor);
- `adapters/gateway.py`: `GatewayClient(Gateway)`, único componente de `app/`
  que fala HTTP com o gateway;
- as features recebem `Gateway` por parâmetro e não importam o adaptador;
- `main.py` é o composition root: cria `GatewayClient`, `JsonlTicketRepository`
  e injeta;
- `tickets.py` implementa `TicketRepository`;
- `config.py` e `llm.py` foram removidos;
- `main.py` é o único que importa `adapters.gateway`.

O adaptador importa `ports` de propósito: além de implementar a porta, isso o
coloca em `I=0.50` (fora da zona de dor) sem esconder a dependência.

## Consequências

Fica melhor: features dependem de capacidade, não de SDK/HTTP; o cliente do
gateway é único e testável; a métrica sai da zona de dor. Fica pior: há uma
camada de indireção e a assinatura das funções de feature passa a receber o
gateway explicitamente. O composition root concentra a montagem.

## Evidência

Métrica v1:

```text
config,6,0,0.00,0.00,1.00
llm,4,1,0.20,0.00,0.80
```

Métrica v2/main:

```text
adapters.gateway,1,1,0.50,0.00,0.50
classification,1,2,0.67,0.00,0.33
ports,7,0,0.00,0.67,0.33
schemas,5,0,0.00,0.00,1.00
```

- `grep -R "GatewayClient" app/helpdesk` encontra apenas o próprio adaptador e
  `main.py`.
- `grep -rE "openai|anthropic|gpt-fake|claude-fake" app/` não retorna nada.
- A suíte de caracterização passou sem alteração nas tags e com 12 testes na
  `main`.
