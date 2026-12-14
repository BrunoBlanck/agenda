"""Rotas do Painel da Loja (/api/loja/...). Todas usam o loja_id do token."""

from fastapi import APIRouter

from app.routers.loja import (
    agenda,
    agendamentos,
    auth,
    clientes,
    configuracoes,
    funcionarios,
    inicio,
    locais,
    materiais,
    notificacoes,
    perfis,
    ponto,
    servicos,
)

router = APIRouter(prefix='/api/loja')
router.include_router(auth.router)
router.include_router(clientes.router)
router.include_router(funcionarios.router)
router.include_router(perfis.router)
router.include_router(locais.router)
router.include_router(materiais.router)
router.include_router(servicos.router)
router.include_router(agendamentos.router)
router.include_router(agenda.router)
router.include_router(ponto.router)
router.include_router(configuracoes.router)
router.include_router(configuracoes.router_site)
router.include_router(configuracoes.router_notificacoes)
router.include_router(configuracoes.router_rotulos)
router.include_router(notificacoes.router)
router.include_router(inicio.router)
