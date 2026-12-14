# Nome dos locais em Dados da loja e filtro de situação nos Agendamentos

- **Slug:** rotulos-e-filtro-situacao · **Branch:** feat/usos-material-e-ajustes · **Status:** aprovada
- **Área:** painel da loja
- **Pedido original:** "1) Em /painel/locais, 'Como a loja chama os locais': coloca isso no menu de configurações, em Dados da loja. 3) O menu Agendamentos vai ter um filtro de status e vai vir inicialmente preenchido somente com os finalizados, para ver nele os finalizados e, em Agenda, os em aberto." (2026-12-14)

## 1. Objetivo

Dois ajustes de organização do painel, usados por quem administra a loja e pela recepção no dia a dia:
- a escolha de como a loja chama os locais (Sala, Cadeira…) é uma configuração: sai da tela de Locais e vai para **Configurações › Dados da loja**;
- **Agenda** vira a tela do que ainda vai acontecer (em aberto) e **Agendamentos** a do que já terminou (finalizados), com um filtro de situação para ver o resto.

## 2. Regras de negócio

| Código | Regra | Onde é garantida |
|---|---|---|
| GER-03 | Textos do painel que variam por loja vêm de `loja_configuracoes` | inalterada |
| CFG-04 | Configuração que não é dado cadastral fica em `loja_configuracoes` | inalterada |
| ~~LOC-04~~ | Substituída pela CFG-07 | — |
| **CFG-07** (nova, substitui LOC-04) | Os rótulos dos locais (`rotulo_local`, `rotulo_local_plural`, padrão "Local"/"Locais") são vistos e editados em **Configurações › Dados da loja**, com leitura/escrita em **Dados da loja** (`config_loja`), e só com o módulo **Locais** ativo. A tela de Locais não mostra mais essa seção. Continuam mudando os textos do painel (menu, títulos, campos) | rota (`exigir` + módulo) + tela |
| AGE-07 | Conflito de horário ignora só `cancelado` e `nao_compareceu` | banco (inalterada: concluído continua ocupando o horário) |
| AGE-18 | Situações finais: `concluido`, `cancelado`, `nao_compareceu` | inalterada |
| **AGE-30** (nova) | A lista **Agendamentos** tem filtro de **Situação** (várias de uma vez). Abre com as **finais** marcadas (Concluído, Cancelado, Não compareceu). Filtro vazio = todas as situações | tela + `GET /agendamentos?status=` (já existe) |
| **AGE-31** (nova) | A **Agenda** (semana, mês e painel do dia) mostra só os agendamentos **em aberto**: `pendente`, `agendado`, `confirmado`. Os finais ficam na lista Agendamentos | tela + `GET /agenda?status=` |

**Diretrizes aplicáveis:** `DIR-001` (nada de modal), `DIR-002` (identidade visual, só tokens), `DIR-004` (mobile first: barra de filtros empilhada, `Tabela` em cartões, sem rolagem horizontal até 360 px). Cada agente lê o arquivo completo.

**Acesso:**
- Rótulos: ver = leitura em `config_loja`; salvar = escrita em `config_loja`. Módulo Locais desligado: a seção não aparece e a API responde 403. Quem só tem escrita em *Locais* deixa de poder mudar o nome (consequência do pedido).
- Filtro e Agenda: os mesmos de hoje (`agenda_propria` / `agenda_equipe`); quem só tem Minha agenda continua vendo só os próprios.

## 3. Banco

Nenhuma alteração.

## 4. Contrato da API

### `GET /api/loja/configuracoes/rotulos-locais` (nova; substitui `GET /api/loja/locais/rotulos`)
- **Permissão:** `exigir('config_loja')` **e** módulo `locais` ativo.
- **Saída 200** (o `RotulosSaida` de hoje):
  ```json
  { "rotulo_local": "Cadeira", "rotulo_local_plural": "Cadeiras", "criado_em": "datetime", "atualizado_em": "datetime", "atualizado_por": "uuid|null", "atualizado_por_nome": "string|null" }
  ```
  Podem vir `null`: `atualizado_por`, `atualizado_por_nome`.
- **Erros:**
  | Status | Quando | `detail` |
  |---|---|---|
  | 401 | sem token | Faça login para continuar. |
  | 403 | sem leitura em Dados da loja | Você não tem permissão para acessar esta área. |
  | 403 | módulo Locais desligado | Este módulo não está ativo na sua loja. |

### `PUT /api/loja/configuracoes/rotulos-locais` (nova; substitui `PUT /api/loja/locais/rotulos`)
- **Permissão:** `exigir('config_loja', 'escrita')` **e** módulo `locais` ativo.
- **Entrada** (o `RotulosEntrada` de hoje):
  | Campo | Tipo | Obrigatório | Null | Regra |
  |---|---|---|---|---|
  | `rotulo_local` | string(40) | sim | não | sem espaços nas pontas, não vazio |
  | `rotulo_local_plural` | string(40) | sim | não | idem |
- **Saída 200:** igual ao `GET`.
- **Erros:** 401; 403 "Você só tem permissão de leitura aqui." (leitura); 403 "Você não tem permissão para acessar esta área."; 403 "Este módulo não está ativo na sua loja."; 422 "Verifique os dados informados." + `erros[]` por campo.

**`GET/PUT /api/loja/locais/rotulos` deixam de existir** (remova as rotas e ajuste os testes). `GET /api/loja/eu` continua trazendo `loja.rotulo_local` e `loja.rotulo_local_plural` para todos.

### `GET /api/loja/agenda` (parâmetro novo)
- `status` (query, repetível: `?status=pendente&status=agendado`), opcional. Valores: `pendente`, `agendado`, `confirmado`, `concluido`, `cancelado`, `nao_compareceu`. **Ausente = todas** (compatível com hoje). Filtra só `agendamentos`; `profissionais`, `jornadas` e `bloqueios` não mudam (os profissionais continuam vindo de todos os agendamentos do período, mais os ativos).
- **Erro novo:** 422 com `erros: [{campo: "status", mensagem: "Opção inválida."}]` para valor fora da lista (mesmo formato de `GET /agendamentos`).

### `GET /api/loja/agendamentos`
- Sem mudança: `status` repetível já existe e é o que a tela passa a usar.

## 5. Contrato de tela

### Telas e componentes

**Dados da loja (`pages/ConfigLoja.jsx`)**
- Nova seção **"Como a loja chama os locais"**, na coluna principal, logo depois de "Identificação e contato" (mesmos textos, campos "Um" e "Vários", botão "Salvar nome" e mensagem "Nome dos locais salvo." de hoje). O componente sai de `pages/Locais.jsx` para `components/RotulosLocais.jsx`.
- Só aparece com o módulo Locais ativo (`moduloAtivo('locais')`). Somente leitura segue `config_loja` (campos desabilitados, sem botão).
- Salvar recarrega a sessão (o menu e os títulos mudam na hora), como hoje.

**Locais (`pages/Locais.jsx`)**
- Sai a seção "Como a loja chama os locais" (a prop `antes` do `CadastroTabela`). Nada mais muda.

**Agendamentos (`pages/Agendamentos.jsx`)**
- Novo filtro **Situação** na `BarraFiltros`: `Select` de múltipla escolha (`aria-label="Situação"`, placeholder "Todas as situações"), opções com os rótulos de `data/dominio.js`. **Valor inicial: Concluído, Cancelado, Não compareceu.** Muitas marcadas não podem estourar a barra (use `maxTagCount="responsive"`).
- "Limpar filtros" aparece quando algo difere do padrão e **volta ao padrão** (profissional, local e período vazios; situação = as três finais). Para ver tudo, o usuário esvazia o campo Situação.
- Descrição da página: "Atendimentos concluídos, cancelados e faltas. Os em aberto ficam na Agenda; mude a situação para ver todos."
- Vazio com filtro: "Nenhum agendamento com esses filtros" (como hoje). Vazio sem nenhum agendamento na loja: como hoje.
- Ao salvar pelo painel um agendamento cuja situação não está no filtro atual (ex.: "Agendar" cria um `agendado`), mostrar aviso: "Agendamento salvo. Ele está na Agenda: esta lista mostra só as situações do filtro."

**Agenda (`pages/Agenda.jsx`)**
- Semana, mês e painel do dia recebem só os em aberto (AGE-31). Texto de apoio da página ganha: "Concluídos, cancelados e faltas ficam em Agendamentos."
- Concluir (registrar pagamento), cancelar ou marcar falta pela Agenda: ao salvar, o agendamento some da Agenda (a tela recarrega como hoje).

Esboço da barra de filtros (desktop):
```
[Todos os profissionais ▾] [Qualquer cadeira ▾] [Concluído ✕ Cancelado ✕ +1 ▾] [De — Até]   Limpar filtros
```

### Hooks de dados (fronteira entre frontend-ui e frontend-dev)

| Hook (em `frontend/src/data/`) | Mudança | Ações |
|---|---|---|
| `useRotulosLocal()` (`useLocais.js`) | mesma assinatura: `{ rotulos: {singular, plural, atualizadoEm…} \| null, carregando, erro, recarregar, salvar({singular, plural}) }`. O frontend-dev troca a rota para `/configuracoes/rotulos-locais` | — |
| `useListaAgendamentos(filtros)` (`useAgendamentos.js`) | `filtros.status`: `string[]` (vazio ou ausente = todas). O frontend-dev envia `status` repetido na query | — |
| `useAgenda({ inicio, fim, funcionarioId, status })` (`useAgenda.js`) | `status`: `string[]` (ausente = todas). Provisório do frontend-ui: filtrar no próprio hook; o frontend-dev passa a mandar `status` para a API | — |
| `STATUS_EM_ABERTO` (`useAgendamentos.js`) | constante nova `['pendente', 'agendado', 'confirmado']`, ao lado de `STATUS_FINAIS` | — |

Mapeamento: `singular` ↔ `rotulo_local`, `plural` ↔ `rotulo_local_plural` (como hoje); `status` (tela e API) com os mesmos valores do enum. Erros das ações no padrão da skill `integracao-api` (`MAPA_ERROS_ROTULOS` continua valendo).

### Estados obrigatórios
- Dados da loja: seção carregando (esqueleto), erro com "Tentar de novo", somente leitura, módulo Locais desligado (seção ausente), nome com 40 caracteres.
- Agendamentos: carregando, vazio com filtro, erro, uma situação marcada, todas marcadas, nenhuma (todas), 375 px com a barra empilhada.
- Agenda: semana sem nenhum em aberto mostra a grade vazia de sempre (não é erro).

## 6. Critérios de aceite

- [ ] Em Configurações › Dados da loja, com o módulo Locais ativo, aparece "Como a loja chama os locais"; salvar "Cadeira/Cadeiras" muda o menu na hora.
- [ ] A tela de Locais não mostra mais essa seção.
- [ ] Perfil só com leitura em Dados da loja vê os nomes e não tem botão; a API responde 403 ao `PUT`.
- [ ] Perfil com escrita em Locais e sem acesso a Dados da loja recebe 403 nas rotas novas.
- [ ] Loja com o módulo Locais desligado: seção ausente e 403 "Este módulo não está ativo na sua loja." na API.
- [ ] `GET/PUT /api/loja/locais/rotulos` não existem mais; os rótulos de uma loja não mudam os de outra (teste).
- [ ] Agendamentos abre mostrando só Concluído, Cancelado e Não compareceu; trocar a situação consulta o servidor e volta à página 1; esvaziar mostra todas.
- [ ] "Limpar filtros" volta às três finais.
- [ ] A Agenda (semana, mês, painel do dia) não mostra concluídos, cancelados nem faltas; pendentes do site continuam aparecendo.
- [ ] `GET /agenda?status=x` responde 422 no campo `status`; sem `status`, responde como antes.
- [ ] Quem só tem Minha agenda continua vendo só os próprios, com ou sem `status`.
- [ ] Criar um agendamento pela tela Agendamentos mostra o aviso de que ele está na Agenda.
- [ ] 375 px: filtros empilhados, sem rolagem horizontal; nenhum modal; só tokens.

## 7. Fora do escopo

- Filtro de situação dentro da própria Agenda (um "mostrar finalizados").
- Início ("Agenda de hoje") e "Próximos agendamentos" da tela de Locais: continuam como estão.
- Lembrar o último filtro usado entre visitas.

## 8. Decisões e perguntas

Decisões tomadas pelo coordenador a partir do pedido (fáceis de trocar):
1. **"Finalizados" = Concluído, Cancelado e Não compareceu** (as situações finais da AGE-18): tudo o que sai da Agenda aparece em Agendamentos. Se o usuário quis dizer só Concluído, é trocar o valor inicial do filtro.
2. **A Agenda não tem opção para mostrar finalizados** (pedido literal). Efeito colateral conhecido: um horário de atendimento já concluído aparece vazio na grade, mas continua ocupado para novos agendamentos (AGE-07 responde 409).
3. **A permissão dos rótulos passa a ser a de Dados da loja** (CFG-07).

## 9. Histórico de revisão

- 2026-12-14 · frontend-ui entregou (lint 0 erros, build ok; conferido em 375 e 1280 px). **Divergências aceitas pelo coordenador:**
  - Vazio de Agendamentos com o filtro padrão (as três finais) e sem outros filtros: "Nenhum atendimento finalizado ainda", com a ação "Ver todas as situações" (a tela não tem como saber se a loja não tem nenhum agendamento). "Nenhum agendamento ainda" só aparece com a situação vazia e sem outros filtros.
  - Aviso depois de salvar: quando a situação salva é **final** e está fora do filtro, o texto é "Agendamento salvo. Ele não aparece nesta lista: a situação dele está fora do filtro." (dizer "está na Agenda" seria falso). O aviso chega por uma prop nova do `AgendamentoPainel` (`avisoSalvo`).
- 2026-12-14 · backend entregou (mesma rodada de testes da especificação de usos). **Divergências aceitas pelo coordenador:**
  - A seção 3 dizia "Nenhuma alteração" no banco, mas a migração 0010 troca o texto de escrita do recurso Locais no catálogo para "Cadastrar, editar e inativar" (definir os rótulos saiu de Locais). O `downgrade` volta o texto antigo.
  - Erro 422 de parâmetro repetido na query sai com o campo sem a posição: `status` (antes `GET /agendamentos` respondia `status.0`).
  - `status` aceita no máximo 6 valores em `GET /agenda` ("Itens demais (máximo de 6).").
  - `exigir` ganhou o argumento `modulo=`; o nível de acesso é conferido antes do módulo.
- 2026-12-14 · frontend-dev integrou (lint 0 erros, build ok); rótulos, filtro de Situação e Agenda conferidos no navegador contra a API real. Sem divergências.
- 2026-12-14 · **Revisão, rodada 1:** nenhum achado nesta especificação (permissões, isolamento, estados de tela e as três diretrizes conferidos; telas medidas em 375 px). A branch foi reprovada por um achado da outra especificação (`usos-por-unidade.md`, A1).
- 2026-12-14 · **Revisão, rodada 2: APROVADO.** Nenhum achado. O ajuste em `test_filtro_de_situacao` (o teste supunha uma ordem entre dois agendamentos no mesmo horário) foi conferido: a rota já ordena por `(inicio, id)` e o teste continua provando o filtro. Suíte inteira: 1282 passed, 1 skipped.
