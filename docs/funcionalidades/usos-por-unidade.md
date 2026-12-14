# Usos por unidade do material (rendimento)

- **Slug:** usos-por-unidade · **Branch:** feat/usos-material-e-ajustes · **Status:** aprovada
- **Área:** painel da loja (Materiais, Serviços, Agendamentos) e histórico do SUPERADMIN
- **Pedido original:** "Na parte de Materiais temos que ter como cadastrar quantos usos um material tem. Por exemplo, uma Espuma de barbear tem 50 usos: para usar 1 unidade de Espuma de barbear tem que ter 50 atendimentos que usam ela. Vamos ter que criar um controle desse tipo agora." (2026-12-14)

## 1. Objetivo

Hoje cada atendimento concluído baixa do estoque a quantidade inteira do material (1 espuma por barba). A loja precisa dizer que **uma unidade rende N usos**: o estoque só perde 1 unidade depois de N usos, e a tela mostra quanto resta da unidade em uso. Quem cadastra é quem tem escrita em Materiais; o consumo acontece sozinho ao concluir atendimentos, todos os dias.

## 2. Regras de negócio

| Código | Regra | Onde é garantida |
|---|---|---|
| MAT-02 | `quantidade_atual` só muda por movimentação (trigger) | banco (inalterada) |
| MAT-05 | A edição do material não mexe no estoque | rota + banco (inalterada) |
| AGE-20 | Concluir baixa os materiais; reabrir estorna; tudo na mesma transação | serviço `estoque.py` + banco |
| ABE-01 | Estoque pode ficar negativo (provisório) | inalterada |
| **MAT-09** (nova) | Todo material tem `usos_por_unidade` (inteiro de 1 a 10000, padrão **1**). 1 = como hoje: o atendimento gasta a quantidade em unidades. Maior que 1 = a unidade **rende N usos** | banco (CHECK) + 422 na rota |
| **MAT-10** (nova) | Em material com `usos_por_unidade > 1`, a quantidade por atendimento (em `servico_materiais` e `agendamento_materiais`) é contada em **usos**: inteiro ≥ 1. Fração = 422. Quantidade fracionada gravada antes de o material passar a ter usos vale **arredondada para cima** na baixa | rota (422) + serviço (arredondamento) |
| **MAT-11** (nova) | Baixa por usos: concluir soma os usos em `usos_consumidos` (a unidade em uso). A cada N usos completos sai **1 unidade** do estoque e o contador fica com o resto (0 a N−1). A movimentação `saida_atendimento` grava `usos` (negativo) e, em `quantidade`, as unidades que saíram (0 ou negativa). O cálculo é do **banco**, na mesma transação da conclusão | banco (trigger) |
| **MAT-12** (nova) | Estorno por usos (reabrir um concluído): devolve os usos que as baixas daquele atendimento registraram **na contagem atual** (`ajuste` com `usos` positivo e o motivo de sempre). Se o contador não tiver usos suficientes, volta 1 unidade ao estoque (conta inversa da MAT-11). Movimentação antiga sem `usos` continua estornada pela quantidade | serviço + banco |
| **MAT-13** (nova) | `usos_consumidos` nunca é alterado diretamente: só pela movimentação. Mudar `usos_por_unidade` **zera** `usos_consumidos` (a contagem da unidade em uso recomeça) sem movimentar o estoque. Entrada, ajuste e perda manuais continuam em **unidades** e não mexem no contador. "Repor" continua comparando unidades (`quantidade_atual < estoque_minimo`) | banco (trigger) + rota |
| **MAT-14** (nova, rodada 1 da revisão) | Cada mudança de `usos_por_unidade` abre uma **nova contagem** (`materiais.usos_versao` + 1); a baixa em usos grava a contagem em que aconteceu (`movimentacoes_estoque.usos_versao`). O estorno de baixas de uma **contagem anterior** devolve só as **unidades que aquelas baixas tiraram do estoque** (a soma das `quantidade` delas; pode ser nenhuma) e **não mexe** na contagem atual: nunca volta ao estoque mais do que saiu. Vale também quando o material voltou a ter 1 uso por unidade. O estorno fica registrado com os usos devolvidos, para não ser repetido | serviço + banco (trigger) |

**Diretrizes aplicáveis:** `DIR-001` (painel lateral: nada de modal), `DIR-002` (identidade visual, só tokens), `DIR-004` (mobile first: `Tabela` em cartões abaixo de 768 px, sem rolagem horizontal). Cada agente lê o arquivo completo.

**Acesso:** igual ao de hoje. Cadastrar/editar o material e ver o estoque: `materiais` (leitura vê, escrita altera). Quantidade no serviço: escrita em `servicos`. Quantidade no atendimento: escrita na agenda. Módulo Materiais desligado: nada de consumo nem baixa (MAT-07), e os campos novos não aparecem em Serviços nem no agendamento.

**Exemplo que os testes devem reproduzir:** espuma com `usos_por_unidade = 50`, 5 un em estoque, serviço Barba usa 1 uso. As 49 primeiras barbas concluídas: estoque 5 un, contador 1…49. A 50ª: estoque 4 un, contador 0.

## 3. Banco (migração 0010, reversível)

**`materiais`**
- `usos_por_unidade integer NOT NULL DEFAULT 1`, `CHECK (usos_por_unidade BETWEEN 1 AND 10000)`.
- `usos_consumidos integer NOT NULL DEFAULT 0`, `CHECK (usos_consumidos >= 0 AND usos_consumidos < usos_por_unidade)`.
- Trigger de proteção (o mesmo de `quantidade_atual`): no `INSERT`, `usos_consumidos` tem de ser 0; no `UPDATE`, só muda quando vem do trigger da movimentação (`pg_trigger_depth() >= 2`); quando `usos_por_unidade` muda, o próprio trigger grava `usos_consumidos = 0`.

**`movimentacoes_estoque`**
- `usos integer NULL`, `CHECK (usos <> 0)`.
- `quantidade <> 0` passa a `quantidade <> 0 OR usos IS NOT NULL` (movimentação só de usos tem quantidade 0).
- Sinais: `entrada` e `perda` não têm `usos`; `saida_atendimento` com `usos` exige `usos < 0` e `quantidade <= 0`; `ajuste` com `usos` exige `usos > 0`, `quantidade >= 0` e `agendamento_id` preenchido (é o estorno). Sem `usos`, valem os CHECKs de hoje.
- `usos` entra nas colunas imutáveis de `proteger_movimentacao`.

**Trigger da movimentação com `usos`** (N = `usos_por_unidade` do material, travado):
- N = 1: não mexe em `quantidade_atual` nem em `usos_consumidos`; `quantidade` gravada = 0.
- N > 1: `total = usos_consumidos − NEW.usos`; `unidades = floor(total / N)` (negativa na devolução); `resto = total − unidades × N`; grava `NEW.quantidade = −unidades`, `quantidade_atual = quantidade_atual − unidades`, `usos_consumidos = resto`. O valor de `quantidade` enviado pelo Python é ignorado: quem calcula é o banco.
- Sem `usos`: como hoje (`quantidade_atual += quantidade`).

Auditoria, RLS, FKs e colunas de controle: sem mudança (as tabelas já existem). `downgrade` remove colunas, CHECKs e volta as funções; pode recusar se houver movimentação só de usos (documente no cabeçalho da migração).

### Migração 0011, reversível (MAT-14, rodada 1 da revisão)

Migração separada porque a 0010 já está aplicada no banco de desenvolvimento, com movimentações em usos.

**`materiais`**
- `usos_versao integer NOT NULL DEFAULT 1`, `CHECK (usos_versao >= 1)`: número da contagem em vigor. Mesma proteção de `usos_consumidos`: no `INSERT` vale 1; nunca é alterada diretamente; quando `usos_por_unidade` muda, o trigger que zera `usos_consumidos` também soma 1 em `usos_versao`.

**`movimentacoes_estoque`**
- `usos_versao integer NULL`, preenchida se e somente se `usos` está preenchido (`CHECK ((usos IS NULL) = (usos_versao IS NULL))`), `>= 1`, imutável. Movimentações em usos que já existirem na subida recebem a contagem atual do material.

**Trigger da movimentação com `usos`** (acrescenta ao comportamento da 0010):
- `saida_atendimento`: grava em `usos_versao` a contagem atual do material (o valor enviado é ignorado). Conta como na 0010.
- `ajuste` (estorno) com `usos_versao` ausente ou igual à do material: estorno da **contagem atual**. Conta como na 0010.
- `ajuste` com `usos_versao` **menor** que a do material: estorno de **contagem anterior**. Não mexe em `usos_consumidos`; `quantidade` = `GREATEST(0, LEAST(saldo de unidades que aquele agendamento tirou naquela contagem, saldo de unidades que a contagem inteira tirou do material))`, calculada pelo banco; `quantidade_atual += quantidade`. O teto pela contagem inteira existe porque um estorno feito ainda na contagem atual pode já ter devolvido a unidade que outro atendimento fechou (5 usos por unidade, 10 un: Z gasta 3, A gasta 3 e fecha a unidade → 9 un; Z reabre → 10 un; muda N; A reabre → continua 10 un).
- `usos_versao` maior que a do material: recusado.
- Material com `usos_por_unidade = 1` não gera baixa em usos, então todo estorno em usos dele é de contagem anterior (devolve as unidades que saíram).

**Serviço (`estornar_materiais`):** agrupa as movimentações do atendimento por material em (a) sem `usos`, estornadas pela quantidade como hoje, e (b) uma por `usos_versao`; para cada grupo com saldo de usos diferente de zero, lança o `ajuste` com os usos devolvidos e a `usos_versao` do grupo. A ordem de travamento por `material_id` não muda.

`usos_versao` é interna: não entra em nenhuma saída da API.

## 4. Contrato da API

Nenhuma rota nova. Campos novos em rotas existentes (todas em `/api/loja`).

### `POST /materiais` e `PUT /materiais/{id}`
- **Permissão:** `exigir('materiais', 'escrita')` (inalterada).
- **Entrada (campo novo):**
  | Campo | Tipo | Obrigatório | Null | Regra |
  |---|---|---|---|---|
  | `usos_por_unidade` | int | não | não | 1 a 10000. Ausente no `POST` = 1; ausente no `PUT` = mantém o valor atual |
- **Saída (`MaterialSaida`, também em `GET /materiais` e `GET /materiais/{id}`):** campos novos
  ```json
  { "usos_por_unidade": 50, "usos_consumidos": 12, "usos_restantes": 38 }
  ```
  `usos_restantes` = `usos_por_unidade − usos_consumidos`; **`null` quando `usos_por_unidade = 1`**. Os outros dois nunca são `null`.
- **Erros novos:**
  | Status | Quando | `detail` / `erros[]` |
  |---|---|---|
  | 422 | `usos_por_unidade` fora de 1..10000, fracionado ou não numérico | campo `usos_por_unidade`: "Informe um número inteiro de 1 a 10000." |
- `PUT` que muda `usos_por_unidade`: resposta já vem com `usos_consumidos = 0`; nenhuma movimentação é criada; `quantidade_atual` não muda.

### `GET /materiais/{id}/movimentacoes` e `POST /materiais/{id}/movimentacoes`
- **Saída (`MovimentacaoSaida`):** campo novo `usos: int | null` (negativo = usos gastos; positivo = devolvidos no estorno; `null` nas movimentações em unidades). Com `usos`, `quantidade` é o número de unidades que saiu (≤ 0) ou voltou (≥ 0) e **pode ser 0**.
- `POST` (entrada, ajuste, perda): sem mudança, sempre em unidades, `usos` sai `null`.

### `GET /servicos`, `GET /servicos/{id}`, `GET /servicos/opcoes`, `GET /apoio/agendamento`, `GET /agendamentos/{id}`
- Campo novo **`usos_por_unidade: int`** (nunca `null`) em cada material de: `servico.materiais[]`, `opcoes.materiais[]`, `apoio.materiais[]` e `agendamento.materiais[]` (inclusive nas respostas de escrita que devolvem o agendamento). Diz se `quantidade` daquele material é em unidades (1) ou em usos (> 1).

### `POST /servicos`, `PUT /servicos/{id}` e `PUT /agendamentos/{id}/materiais`
- **Regra nova (MAT-10):** material com `usos_por_unidade > 1` e `quantidade` não inteira → **422**, `detail` e `erros: [{campo: "materiais", mensagem: 'O material "<nome>" é contado em usos: informe um número inteiro.'}]`. Material com `usos_por_unidade = 1` continua aceitando fração (até 2 casas).
- Demais erros: os de hoje.

### Conclusão e reabertura (`POST /agendamentos/{id}/pagamento`, `POST .../status`, `PUT /agendamentos/{id}`)
- Sem mudança de contrato. Efeito novo no estoque conforme MAT-11 e MAT-12. Com `PERMITIR_ESTOQUE_NEGATIVO = False`, a conferência de material com usos compara os usos disponíveis (`quantidade_atual × N − usos_consumidos`) com os usos pedidos.

## 5. Contrato de tela

### Telas e componentes (todas já existem; nenhuma rota nova no front)

**Materiais (`pages/Materiais.jsx`)**
- Formulário (grupo "Estoque"): campo novo **"Rende quantos usos"** (`usosPorUnidade`, `InputNumber` inteiro, 1 a 10000, padrão 1), com ajuda: "Quantos atendimentos uma unidade rende. Ex.: 1 espuma de barbear rende 50 barbas. Deixe 1 se cada atendimento gasta a unidade inteira." Na edição, se o valor foi alterado e `usosConsumidos > 0`, aviso curto: "Ao salvar, a contagem da unidade em uso recomeça."
- Lista, coluna "Em estoque": continua `5 un`. Com `usosPorUnidade > 1`, linha de apoio embaixo: `em uso: 38 de 50 usos` (os que **restam**) ou `rende 50 usos` quando `usosConsumidos = 0`.
- Painel "Estoque": dois itens novos no resumo quando `usosPorUnidade > 1`: **Rende** (`50 usos por un`) e **Unidade em uso** (`38 de 50 usos restantes`, ou `Nenhuma aberta` com `usosConsumidos = 0`). No formulário de lançamento, nota: "Entradas, ajustes e perdas são lançados em unidades (un)."
- Histórico (tabela do painel), coluna "Quantidade": movimentação com `usos` mostra `−1 uso` / `−3 usos` (ou `+1 uso` no estorno) e, quando `quantidade ≠ 0`, também as unidades: `−1 uso · −1 un`. Sem `usos`: como hoje.

**Serviços (`pages/Serviços.jsx`)**
- Linha de material do formulário: o campo de quantidade ganha sufixo (`un`, `cx`… ou **`uso`/`usos`** quando o material escolhido tem `usosPorUnidade > 1`); nesse caso aceita só inteiro (mínimo 1, sem casas). Trocar o material da linha ajusta o campo.
- Coluna "Materiais por atendimento": `1 uso de Espuma de barbear` / `2 un de Lâmina de barbear`.

**Agendamento (`components/AgendamentoPainel.jsx`)**
- "Materiais usados": mesma regra de sufixo e de inteiro; o resumo "Materiais usados: …" usa `uso`/`usos`.

**SUPERADMIN (`superadmin/HistoricoAlteracoes.jsx`)**
- Rótulos das colunas novas no histórico: `usos_por_unidade` = "Usos por unidade", `usos_consumidos` = "Usos gastos da unidade em uso", `usos` = "Usos", `usos_versao` = "Contagem de usos" (MAT-14).

Esboço da lista:
```
Material            Categoria    Em estoque            Mínimo   Estoque
Espuma de barbear   Cosméticos   5 un  ⟲               2 un     Em dia
                                 em uso: 38 de 50 usos
Lâmina de barbear   Lâminas      200 un ⟲              50 un    Em dia
```

### Hooks de dados (fronteira entre frontend-ui e frontend-dev)

Nenhum hook novo; os existentes ganham campos. Enquanto a camada `data/api` não os entregar, a tela trata ausência como `usosPorUnidade = 1`, `usosConsumidos = 0`, `usosRestantes = null`, `usos = null`.

| Hook | Objeto | Campos novos |
|---|---|---|
| `useMateriais()`, `useEstoqueMaterial().material` | `Material` | `usosPorUnidade`, `usosConsumidos`, `usosRestantes` |
| `useEstoqueMaterial().movimentacoes.itens` | `Movimentacao` | `usos` |
| `useServicos().itens[].materiais[]`, `useOpcoesServico().materiais[]`, `useApoioAgendamento().apoio.materiais[]`, `useAgendamento().agendamento.materiais[]` | material do vínculo | `usosPorUnidade` |

| Tela | API | Tipo na tela | Pode ser null |
|---|---|---|---|
| `usosPorUnidade` | `usos_por_unidade` | int ≥ 1 | não (ausente = 1) |
| `usosConsumidos` | `usos_consumidos` | int ≥ 0 | não (ausente = 0) |
| `usosRestantes` | `usos_restantes` | int | sim (material sem usos) |
| `usos` (movimentação) | `usos` | int com sinal | sim |

`salvar(valores)` do material envia `usosPorUnidade` → `usos_por_unidade`. Erros: o hook rejeita no padrão da skill `integracao-api`; o 422 de `usos_por_unidade` aparece no campo `usosPorUnidade`; o 422 da MAT-10 aparece no campo `materiais` (Serviços e agendamento).

### Estados obrigatórios
- Material sem usos (`usosPorUnidade = 1`): nada muda em nenhuma tela (sem linha de apoio, sem itens novos, sufixo da unidade).
- Somente leitura: campo desabilitado, itens de consulta visíveis.
- Módulo Materiais desligado: telas de Serviços e agendamento como hoje (sem a parte de materiais).
- Nome longo de material e contador grande (`9999 de 10000 usos`) não quebram o cartão no celular (375 px).
- Estoque negativo com unidade em uso: mostra normalmente (`−1 un`, `em uso: 20 de 50 usos`).

## 6. Critérios de aceite

- [ ] Cadastro um material com "Rende quantos usos" = 50 e ele aparece na lista com `rende 50 usos`.
- [ ] Um serviço usa 1 uso desse material; concluir 49 atendimentos não muda as unidades em estoque e o painel mostra a unidade em uso diminuindo; o 50º baixa 1 unidade e zera a contagem.
- [ ] Atendimento que usa 3 usos, material com 5 usos por unidade: dois atendimentos baixam 1 unidade e deixam 1 uso gasto.
- [ ] Reabrir um concluído devolve os usos; se a conclusão tinha fechado uma unidade, a unidade volta e o contador volta ao valor anterior.
- [ ] Reabrir A depois de B ter concluído (A fechou a unidade, B abriu a seguinte) deixa o total certo: unidades e contador batem com os usos líquidos.
- [ ] Material com 1 uso por unidade se comporta exatamente como antes (movimentação sem `usos`, frações aceitas).
- [ ] Mudar "Rende quantos usos" zera a contagem da unidade em uso, não cria movimentação e não muda o estoque.
- [ ] Quantidade fracionada num material com usos é recusada (422, mensagem no campo de materiais) em Serviços e no agendamento.
- [ ] Quantidade fracionada antiga + material que passou a ter usos: a baixa arredonda para cima.
- [ ] Entrada, ajuste e perda manuais não mexem na contagem de usos.
- [ ] `UPDATE` direto em `usos_consumidos` é recusado pelo banco; movimentação com `usos` não pode ser alterada.
- [ ] Histórico do estoque mostra `−1 uso` e, na que fechou a unidade, `−1 uso · −1 un`.
- [ ] Loja A não vê nem altera material da loja B (404); perfil só leitura recebe 403 ao salvar; módulo Materiais desligado: concluir não gera movimentação.
- [ ] Duas conclusões simultâneas do mesmo material somam os usos sem perder nenhum.
- [ ] Concluir, mudar "Rende quantos usos" e reabrir não põe no estoque unidade que não saiu: 50 usos por unidade, 5 un, 10 barbas concluídas, muda para 2 usos, reabre as 10 → continua 5 un e contagem 0 (MAT-14).
- [ ] Atendimento que fechou uma unidade, depois o material muda os usos (inclusive para 1): reabrir esse atendimento devolve exatamente essa unidade; reabrir os outros não devolve nada.
- [ ] Depois da mudança, concluir e reabrir de novo o mesmo atendimento funciona na contagem nova, e nenhum estorno se repete.
- [ ] `alembic downgrade` e `upgrade` da 0010 e da 0011 funcionam (teste de migrações).
- [ ] Telas em 375 px: lista em cartões, sem rolagem horizontal; nenhum modal novo; só tokens de cor.

## 7. Fora do escopo

- Corrigir à mão a contagem da unidade em uso (ex.: a espuma acabou no 40º uso, ou a unidade aberta foi perdida). Hoje: lançar perda/ajuste em unidades.
- Entrada, ajuste ou perda lançados em usos.
- Alerta de "Repor" considerando os usos restantes.
- Relatório de consumo por serviço ou por profissional.

## 8. Decisões e perguntas

Decisões tomadas pelo coordenador a partir do pedido (o usuário não foi interrompido; todas fáceis de trocar):
1. **A unidade sai do estoque quando os usos acabam** (no N-ésimo uso), como o usuário descreveu, e não quando a unidade é aberta.
2. **A quantidade no serviço/atendimento passa a ser em usos** para material com usos (MAT-10).
3. **Mudar os usos por unidade zera a contagem** da unidade em uso (MAT-13).
4. **Lançamentos manuais continuam em unidades** (MAT-13).
5. **Reabrir um atendimento concluído antes de uma mudança dos usos por unidade só devolve unidade inteira que ele tirou do estoque** (MAT-14). Os usos gastos na contagem antiga não voltam para a contagem nova: a loja recomeçou a contagem de propósito.

Perguntas ao usuário (não bloqueiam): quer um botão para "encerrar a unidade em uso" quando ela acaba antes do previsto? "Repor" deve considerar os usos restantes?

## 9. Histórico de revisão

- 2026-12-14 · frontend-ui entregou (lint 0 erros, build ok; telas de Materiais e Serviços conferidas em 375 e 1280 px com a resposta da API simulada no navegador, porque a migração ainda não estava aplicada). **Divergências aceitas pelo coordenador:**
  - O 422 da MAT-10 (campo `materiais`) aparece embaixo da lista de materiais (`Form.ErrorList`), em Serviços e no agendamento.
  - No agendamento, a regra de inteiro só é cobrada na tela quando os materiais foram mexidos: uma quantidade fracionada antiga não trava as outras alterações do atendimento (a baixa arredonda para cima, MAT-10).
  - As opções de material com usos mostram "(em usos)" depois do nome, em Serviços e no agendamento.
  - Funções comuns às três telas em `frontend/src/utils/materiais.js`.
- 2026-12-14 · backend entregou (pytest 1272 passed, 1 skipped por ser segunda-feira; ruff check e format limpos; migração `0010_usos_por_unidade.py`). O cálculo ficou numa função nova do banco (`calcular_movimentacao_usos`, BEFORE INSERT, com o material travado). **Divergência aceita:** o `downgrade` é recusado quando existe movimentação só de usos (quantidade 0), com a contagem na mensagem. Migração aplicada no banco local pelo coordenador.
- 2026-12-14 · frontend-dev integrou (lint 0 erros, build ok; só `frontend/src/data/`); fluxos conferidos no navegador contra a API real. Sem divergências.
- 2026-12-14 · **Revisão, rodada 1: REPROVADO.** Um achado bloqueante, do backend; front-end sem achados.
  - **A1 (bloqueante, backend):** mudar `usos_por_unidade` zera a contagem; reabrir depois um atendimento concluído antes da mudança devolvia os usos contra o contador zerado e criava unidade que nunca saiu (50 usos, 5 un, 10 barbas, muda para 2, reabre as 10 → 10 un). **Decisão do coordenador:** regra nova MAT-14 (contagens numeradas; estorno de contagem anterior devolve só as unidades que saíram), migração 0011 e critérios de aceite novos.
  - **S1 (sugestão, resolvida pela MAT-14):** com o material de volta a 1 uso por unidade, reabrir o atendimento que fechou a unidade não a devolvia.
  - **S2 (sugestão, não aplicada):** `schemas/comum.Entrada` usa `extra='ignore'`, mas as skills (SEG-04, INT-09) falam em `forbid`; campo desconhecido é descartado sem erro. Já era assim antes desta funcionalidade.
  - **S3 (sugestão, não aplicada):** `usos_por_unidade` aceita texto numérico (`"50"`), pela conversão do Pydantic. Sem efeito prático.
- 2026-12-14 · **Correção da rodada 1.** backend: migração `0011_contagem_de_usos.py` (MAT-14), `estornar_materiais` agrupando por material e contagem, 43 testes em `test_usos_por_unidade.py`, teste novo de reaberturas simultâneas e teste da 0011 em `test_migracoes`. Suíte inteira: 1281 passed, 1 failed, 1 skipped; a falha era de um teste da própria entrega (`test_filtro_de_situacao` supunha uma ordem entre dois agendamentos no mesmo horário), corrigido e repetido 3 vezes só no arquivo; a suíte inteira fica para a rodada 2. `ruff` limpo. frontend-ui: rótulo `usos_versao` no histórico do SUPERADMIN (lint e build ok). Migração 0011 aplicada no banco local pelo coordenador. **Divergências aceitas:**
  - O estorno de contagem anterior ganhou um teto pela contagem inteira (a fórmula da primeira versão desta seção devolveria uma unidade duas vezes); a seção 3 foi corrigida.
  - Índice novo `movimentacoes_estoque_usos_versao_idx` em `(loja_id, material_id, usos_versao) WHERE usos IS NOT NULL`.
  - O `downgrade` da 0011 não recusa nada (só se perde a numeração das contagens).
  - A subida da 0011 preenche `usos_versao = 1` nas movimentações em usos que já existirem, o que gera um "alterar" na auditoria com origem `sistema`. Só afeta bancos que já tinham a 0010 com baixas em usos (o de desenvolvimento).
- 2026-12-14 · **Revisão, rodada 2: APROVADO.** A1 e S1 resolvidos; nenhum achado novo. Rodado pelo revisor: `pytest` da suíte inteira (1282 passed, 1 skipped, 0 falhas), `ruff check` e `ruff format --check` limpos, lint e build do front ok, mais 8 testes exploratórios fora do repositório (várias mudanças de N seguidas, mesmo N em contagens diferentes, teto pela contagem inteira, baixa em unidades e em usos no mesmo atendimento, proteções do banco, limite do saldo). **Sugestão não aplicada:** o estorno de contagem anterior que estoura o limite do saldo responde "Valor fora do limite permitido." em vez da mensagem de saldo do estoque (caso extremo). **Não conferido:** a subida da 0011 sobre um banco em que o material já tinha mudado de N com baixas da 0010 (só o banco de desenvolvimento; todas ficam na contagem 1).
