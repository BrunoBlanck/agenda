# Agenda e agendamentos (`AGE-*`)

Fonte: `estrutura.md` 2.5, 2.6, 2.13, 2.14, 6.1 e o README (Regras de agendamento). No código: `backend/app/services/agendamentos.py` (constante `TRANSICOES`), `disponibilidade.py`, `horarios_livres.py`.

## Criação
- **AGE-01** Todo agendamento tem cliente (obrigatório), profissional (obrigatório), `inicio` e `fim` (`fim > inicio`).
- **AGE-02** Com o módulo **Serviços** ativo: serviço obrigatório; a **duração** vem do serviço (`fim = inicio + duracao_minutos`), mas pode ser ajustada à mão.
- **AGE-03** Só profissionais **habilitados** para o serviço (par existe em `servico_funcionarios`) e **ativos**.
- **AGE-04** **Preço congelado:** o agendamento copia o preço do serviço na criação; mudar o preço do serviço depois não altera agendamentos.
- **AGE-05** Materiais do serviço são **copiados** para `agendamento_materiais` na criação (com o módulo Materiais ativo) e recopiados se o serviço mudar antes de concluir. Podem ser ajustados até a conclusão. Mudar os materiais do serviço não afeta agendamentos já criados.
- **AGE-06** Criado no painel começa `agendado` ou `confirmado`. `pendente` só vem do site.

## Conflitos e disponibilidade
- **AGE-07** **Sem conflito de profissional:** dois agendamentos ativos do mesmo profissional não se sobrepõem. Garantido no banco (`EXCLUDE USING gist`), ignorando `cancelado`, `nao_compareceu` e excluídos. Conflito = 409 com mensagem clara.
- **AGE-08** **Jornada:** o atendimento precisa caber **inteiro** numa faixa da jornada do **perfil** do profissional (`perfil_horarios`), no mesmo dia, no fuso da loja. Um dia pode ter várias faixas (almoço). `dia_semana` 0 = domingo … 6 = sábado.
- **AGE-09** **Bloqueios:** profissional bloqueado quando há bloqueio da **loja inteira** (perfil e funcionário NULL), do **perfil** dele ou **dele próprio**. No máximo um de `perfil_id`/`funcionario_id` preenchido.
- **AGE-10** Jornada e bloqueios são conferidos ao criar e quando muda horário ou profissional (não quando só muda o status).
- **AGE-11** Jornadas e bloqueios só são alterados com **escrita** em *Horários e bloqueios* (`config_agendamentos`).

## Locais
- **AGE-12** Com o módulo **Locais** ativo: local obrigatório, **ativo** e **permitido** para o serviço. Serviço **sem nenhum local vinculado** pode usar **qualquer local ativo** (inclusive criados depois). Com Serviços desligado, qualquer local ativo serve.
- **AGE-13** **Sem conflito de local:** mesma regra do AGE-07 por `local_id` (agendamentos sem local não entram). Pedidos `pendente` do site também ocupam o local.
- **AGE-14** Módulo **Locais desligado**: `local_id` é ignorado/NULL e as regras de local não se aplicam; agendamentos antigos mantêm o local.
- **AGE-15** Módulo **Serviços desligado**: agendamento **sem serviço**, duração obrigatória e preço manuais; AGE-03 não se aplica; ao editar, o `servico_id` antigo é mantido.
- **AGE-16** Local online: link fixo em `locais.link_padrao`; link por atendimento em `agendamentos.link_reuniao` (vazio = usa o padrão).

## Status
- **AGE-17** Transições permitidas (nenhuma outra):

```
pendente   -> confirmado | cancelado            (aceitar / recusar pedido do site)
agendado   -> confirmado | cancelado | nao_compareceu
confirmado -> concluido  | cancelado | nao_compareceu
```

`agendado` não vai direto para `concluido`.
- **AGE-18** `concluido`, `cancelado` e `nao_compareceu` são **finais**. Só o Administrador (`acesso_total`) reabre, para `agendado` ou `confirmado`.
- **AGE-19** `cancelado` exige `motivo_cancelamento` (recusar pedido do site também).
- **AGE-20** Ir para `concluido` dá **baixa** nos materiais (`saida_atendimento`, na mesma transação), só com o módulo Materiais ativo. Reabrir um concluído gera **estorno** (`ajuste` positivo, motivo "Estorno: atendimento reaberto"). Concluir de novo gera nova saída. Material com usos por unidade: baixa e estorno em **usos** (MAT-11, MAT-12).
- **AGE-21** Agendamento final não é editado (reabra antes). **Concluído não é excluído.**

## Visibilidade
- **AGE-22** Só *Minha agenda*: vê e altera apenas onde `funcionario_id` é ele. Com *Agenda da equipe*: todos. Leitura só vê; escrita cria, remarca, muda status e cancela.
- **AGE-23** Histórico do cliente exige leitura em *Clientes* e mostra só os agendamentos que o usuário pode ver na agenda (`parcial = true` quando há outros).
- **AGE-24** Todo o histórico do agendamento (remarcação, status, troca de profissional/local) vem da `auditoria`.
- **AGE-25** Transições exclusivas do cliente pelo site (SIT-23/24), em `TRANSICOES_DO_CLIENTE` (`app/services/conta_agendamentos.py`): `pendente`/`agendado`/`confirmado` → `cancelado`; `agendado`/`confirmado` → `pendente` e `pendente` → `pendente` com outro horário (remarcação). O `TRANSICOES` do painel não muda: nenhum caminho do painel volta um agendamento a `pendente`.
- **AGE-26** Concluir = registrar o pagamento (2026-10-07): só `POST /agendamentos/{id}/pagamento` leva a `concluido`, a partir de `confirmado`, na mesma transação da baixa de materiais (AGE-20) e com `FOR UPDATE`. `/status` e `PUT` com `concluido` = 422 "Para concluir o atendimento, registre o pagamento.". Já concluído = 409 "Este atendimento já está pago.". Concluir não notifica (NOT-02).
- **AGE-27** Pagamento em `agendamento_pagamentos` (migração 0009): `forma` (`credito`, `debito`, `dinheiro`, `pix`), `valor` decimal(10,2) de 0 a 99 999 999,99 (zero = cortesia; a tela preenche com o `preco`, que não muda), `pago_em`, `criado_por`. **Um pagamento ativo por agendamento** (índice único parcial; provisório).
- **AGE-28** Reabrir um concluído (só Administrador) exclui logicamente o pagamento ativo, junto com o estorno de materiais. Concluir de novo exige novo pagamento.
- **AGE-29** Concluídos antigos sem pagamento continuam válidos (`pagamento = null`): painel mostra "Pagamento não registrado", site mostra só "Concluído".
- **AGE-30** (2026-12-14) A lista **Agendamentos** tem filtro de **Situação** (várias de uma vez, `GET /agendamentos?status=` repetível). Abre com as situações **finais** marcadas (Concluído, Cancelado, Não compareceu); filtro vazio = todas.
- **AGE-31** (2026-12-14) A **Agenda** (semana, mês e painel do dia) mostra só os agendamentos **em aberto** (`pendente`, `agendado`, `confirmado`), pedidos com `GET /agenda?status=` (ausente = todas). Os finais ficam na lista Agendamentos. O conflito de horário não muda (AGE-07: concluído continua ocupando o horário).
