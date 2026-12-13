# 0008. Ler a métrica de acoplamento com exceção declarada

- Status: aceita
- Data: 2026-12-13
- Nível: software

## Contexto

A régua do requisito 3 é fixa: componente é cada `.py` de `app/helpdesk/` exceto
`__init__.py`; dependência é import interno; Ca = quantos importam; Ce = quantos
importa; I = Ce/(Ce+Ca); A = classes abstratas / total de classes; D = |A+I-1|.
A zona de dor é A < 0.5, I < 0.5 e D ≥ 0.5. A métrica é uma bússola, não um
objetivo em si; é preciso ler o que cada ponto significa.

## Opções consideradas

1. Considerar qualquer ponto na zona de dor como problema e forçar todos para
   fora dela, inclusive tipos de valor.
2. Ignorar a métrica e refatorar por intuição.
3. Usar a métrica como critério de pronto e declarar explicitamente as exceções
   que a fórmula distorce.

## Decisão

Adotar a opção 3:

- `config` (6,0,0,0,1) e `llm` (4,1,0.20,0,0.80) eram dor real na v1: um
  concentrava configuração volátil; o outro era o SDK concreto importado por
  todas as features.
- `schemas` (5,0,0,0,1) é a única exceção declarada: são tipos de valor do
  domínio (Pydantic), concretos e estáveis por natureza. Mudam quando o contrato
  muda, não por causa de provider/modelo. A fórmula o coloca na dor porque ele
  não tem imports internos nem abstrações, mas forçá-lo a uma interface seria
  acoplamento artificial.
- Na `main`, nenhum outro componente pode estar na zona de dor. O componente que
  chama o gateway (`adapters.gateway`) e as features **não** podem ser
  exceção.
- O critério de pronto da refatoração é: suíte de caracterização passando,
  nenhum nome físico/chave em `app/`, e somente `schemas` na zona de dor.

## Consequências

Fica melhor: a discussão deixa de ser opinião; o piloto e a escala têm um juiz
objetivo. Fica pior: a métrica não mede qualidade de design, e uma classe
abstrata criada só para "tirar da zona" não melhora nada. O ADR documenta a
leitura para que a exceção não vire brecha.

## Evidência

- `metrics/results/v1-coupled.csv`: `config`, `llm` e `schemas` na dor.
- `metrics/results/v2-decoupled.csv` e `main.csv`: apenas `schemas` na dor.
- Reprodução da v1:

```bash
git worktree add /tmp/v1-coupled v1-coupled
python metrics/coupling.py /tmp/v1-coupled/app/helpdesk --name v1-coupled
```

- O script usa AST, resolve imports relativos/absolutos, ignora bibliotecas
  externas e gera CSV + gráfico A × I com a Main Sequence.
- Verificação manual: `llm` tem Ca=4, Ce=1, I=0.20, A=0, D=0.80; `config` tem
  Ca=6, Ce=0, I=0, A=0, D=1.00.
