---
name: verificacao-mcp-playwright
description: MCP do Playwright disponível (desde 2026-12-14), loja dom-bigode na porta 5174, e armadilhas para testar baixa de material e pagamento pelo navegador
metadata:
  type: reference
---

- Desde 2026-12-14 há MCP do Playwright (`mcp__plugin_playwright_playwright__*`). `browser_run_code_unsafe` aceita um
  script inteiro (route, waitForResponse, screenshot no scratchpad). Ele cria `D:\bruno\agenda\.playwright-mcp` no
  repositório: apague ao terminar. Token: `page.evaluate(() => sessionStorage.setItem('agenda.sessao.loja.<slug>', t))`
  depois de abrir qualquer página da origem, e navegar de novo.
- Nesta máquina (2026-12-14) o front da sessão fica em `localhost:5174` (a 5173 é de outro sistema) e a loja de
  demonstração é `dom-bigode` (rogerio@dombigode.com / senha123, Administrador, todos os módulos).
- O agendamento **copia os materiais do serviço na criação**: para testar baixa/usos, ligue o material ao serviço
  antes de criar os agendamentos. Na dom-bigode o POST de agendamento exige `local_id` (422 "Escolha o local").
- No `AgendamentoPainel`, "Registrar pagamento" é recusado com o formulário sujo (mesmo voltando o valor), e
  Cancelar abre "Descartar alterações?" (um `.ant-modal`), que bloqueia cliques até escolher "Descartar".
  O rádio da forma de pagamento: clicar no `label.pagamento-forma`, não no input.
- 422 real sem estragar dados: `route.continue({ postData })` trocando só o campo (fração em material com usos,
  `usos_por_unidade: 0`, rótulo em branco).

Relacionado: [[verificacao-playwright]], [[armadilhas-integracao]]
