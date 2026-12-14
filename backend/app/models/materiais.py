"""Materiais e estoque (estrutura.md, 2.10, 2.11 e 2.15)."""

import uuid
from decimal import Decimal

from sqlalchemy import Boolean, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, LojaMixin, default_do_banco, gerado_pelo_banco
from app.models.enums import TipoMovimentacao, pg_enum


class CategoriaMaterial(IdMixin, LojaMixin, Base):
    __tablename__ = 'categorias_material'

    nome: Mapped[str] = mapped_column(String(80))


class Material(IdMixin, LojaMixin, Base):
    __tablename__ = 'materiais'

    categoria_id: Mapped[uuid.UUID | None]
    nome: Mapped[str] = mapped_column(String(150))
    unidade: Mapped[str] = mapped_column(String(10))
    # Só muda por movimentacoes_estoque (o banco recusa alteração direta)
    quantidade_atual: Mapped[Decimal] = gerado_pelo_banco(type_=Numeric(10, 2))
    estoque_minimo: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default='0')
    ativo: Mapped[bool] = mapped_column(Boolean, server_default='true')
    # MAT-09: quantos atendimentos uma unidade rende (1 = o atendimento gasta a quantidade em unidades)
    usos_por_unidade: Mapped[int] = mapped_column(Integer, server_default='1')
    # MAT-11/MAT-13: usos gastos da unidade em uso. Só muda pela movimentação (zera ao mudar os usos)
    usos_consumidos: Mapped[int] = gerado_pelo_banco(type_=Integer)
    # MAT-14: número da contagem em vigor (+1 a cada mudança de usos_por_unidade, pelo trigger). Interno
    usos_versao: Mapped[int] = gerado_pelo_banco(type_=Integer)


class MovimentacaoEstoque(IdMixin, LojaMixin, Base):
    """Entrada ou saída de material. Positiva = entrada, negativa = saída.

    Com ``usos`` (material que rende vários usos), ``quantidade`` são as unidades que saíram ou voltaram,
    calculadas pelo banco (pode ser 0), e ``usos_versao`` é a contagem em que aconteceu (MAT-14; a baixa
    grava a atual, o estorno leva a da baixa que devolve).
    """

    __tablename__ = 'movimentacoes_estoque'

    material_id: Mapped[uuid.UUID]
    tipo: Mapped[TipoMovimentacao] = mapped_column(pg_enum(TipoMovimentacao, 'tipo_movimentacao'))
    quantidade: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    usos: Mapped[int | None] = mapped_column(Integer)
    usos_versao: Mapped[int | None] = mapped_column(Integer)
    agendamento_id: Mapped[uuid.UUID | None]
    funcionario_id: Mapped[uuid.UUID | None] = default_do_banco()
    motivo: Mapped[str | None] = mapped_column(String(200))
