"""Estoque (estrutura.md, 2.11, 2.14 e 2.15).

materiais.quantidade_atual só muda por movimentacoes_estoque: um trigger soma a quantidade da
movimentação na mesma transação. Movimentações nunca são alteradas nem excluídas.

Material que rende vários usos (usos_por_unidade > 1, MAT-09 a MAT-13): a quantidade por atendimento é
contada em usos. A baixa e o estorno lançam a movimentação com ``usos`` e o banco calcula as unidades
que saem ou voltam e o resto da unidade em uso (migrações 0010 e 0011, ``calcular_movimentacao_usos``).
Cada mudança de ``usos_por_unidade`` abre uma nova contagem (``usos_versao``, MAT-14): o estorno de uma
baixa de contagem anterior devolve só as unidades que ela tirou do estoque.

📌 Ponto em aberto (estrutura.md, 5): o estoque pode ficar negativo. Decisão conservadora desta
etapa: a conclusão do atendimento NÃO é bloqueada por falta de estoque (o material passa a
aparecer como "Repor"). Para bloquear, troque PERMITIR_ESTOQUE_NEGATIVO para False.
"""

from decimal import ROUND_CEILING, Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AgendamentoMaterial, Material, MovimentacaoEstoque
from app.models.enums import TipoMovimentacao
from app.services.comum import conflito, erro_de_campo, invalido

PERMITIR_ESTOQUE_NEGATIVO = True
MOTIVO_ESTORNO = 'Estorno: atendimento reaberto'
SALDO_MAXIMO = Decimal('99999999.99')  # materiais.quantidade_atual é numeric(10,2)
MSG_SALDO = 'Com esta movimentação o estoque passaria do limite permitido (99.999.999,99).'
MSG_ESTOQUE_INSUFICIENTE = 'Estoque insuficiente para concluir o atendimento.'
MSG_USOS_INTEIRO = 'O material "{nome}" é contado em usos: informe um número inteiro.'


def em_usos(quantidade: Decimal) -> int:
    """Quantidade por atendimento em usos (MAT-10): fração gravada antes de o material ter usos sobe."""
    return int(quantidade.to_integral_value(rounding=ROUND_CEILING))


def _variacao_em_unidades(
    material: Material, quantidade: Decimal, usos: int | None, usos_versao: int | None
) -> Decimal:
    """Quanto ``quantidade_atual`` vai mudar. Com usos, a mesma conta do trigger (MAT-11/MAT-12).

    Estorno de contagem anterior (MAT-14): devolve no máximo o que já saiu do estoque; o banco calcula e
    confere o limite do numeric (22003 vira 422), então aqui conta como 0.
    """
    if usos is None:
        return quantidade
    if material.usos_por_unidade == 1 or (usos_versao is not None and usos_versao < material.usos_versao):
        return Decimal(0)
    unidades = (material.usos_consumidos - usos) // material.usos_por_unidade  # arredonda para baixo
    return Decimal(-unidades)


def _travar(db: Session, loja_id: UUID, material_id: UUID) -> Material | None:
    """Material travado (FOR UPDATE) até o fim da transação, inclusive excluído (a baixa de um atendimento
    antigo ainda acontece)."""
    return db.scalar(
        select(Material)
        .where(Material.loja_id == loja_id, Material.id == material_id)
        .with_for_update()
        .execution_options(populate_existing=True, incluir_excluidos=True)
    )


def _lancar(
    db: Session,
    loja_id: UUID,
    material_id: UUID,
    material: Material | None,
    tipo: TipoMovimentacao,
    quantidade: Decimal,
    motivo: str | None,
    agendamento_id: UUID | None,
    usos: int | None,
    usos_versao: int | None = None,
) -> MovimentacaoEstoque:
    if material is not None:
        saldo = material.quantidade_atual + _variacao_em_unidades(material, quantidade, usos, usos_versao)
        if abs(saldo) > SALDO_MAXIMO:
            raise invalido(MSG_SALDO)
    movimentacao = MovimentacaoEstoque(
        loja_id=loja_id,
        material_id=material_id,
        tipo=tipo,
        # Com usos, quem calcula as unidades é o banco (o valor enviado é ignorado)
        quantidade=Decimal(0) if usos is not None else quantidade,
        usos=usos,
        usos_versao=usos_versao,  # a baixa grava a contagem atual (trigger)
        motivo=motivo,
        agendamento_id=agendamento_id,
    )
    db.add(movimentacao)
    db.flush()
    # Os triggers mudaram o material (e, com usos, a quantidade da movimentação): relê
    if usos is not None:
        db.refresh(movimentacao, ['quantidade', 'usos_versao'])
    if material is not None:
        db.refresh(material, ['quantidade_atual', 'usos_consumidos'])
    return movimentacao


def lancar(
    db: Session,
    loja_id: UUID,
    material_id: UUID,
    tipo: TipoMovimentacao,
    quantidade: Decimal,
    motivo: str | None = None,
    agendamento_id: UUID | None = None,
    *,
    usos: int | None = None,
    usos_versao: int | None = None,
) -> MovimentacaoEstoque:
    """Lança a movimentação (o trigger soma no material).

    Trava o material (FOR UPDATE) e confere o saldo resultante antes de gravar: o numeric(10,2) não
    estoura e lançamentos simultâneos no mesmo material somam um depois do outro. ``usos``: movimentação
    contada em usos (baixa negativa, estorno positivo); ``quantidade`` é ignorada. ``usos_versao``: no
    estorno, a contagem da baixa que ele devolve (MAT-14).
    """
    material = _travar(db, loja_id, material_id)
    return _lancar(
        db, loja_id, material_id, material, tipo, quantidade, motivo, agendamento_id, usos, usos_versao
    )


def baixar_materiais(db: Session, loja_id: UUID, agendamento_id: UUID) -> None:
    """Atendimento concluído: uma saída por material usado (agendamento_materiais).

    Material com usos (MAT-11): a saída vai em usos e o banco decide se fecha uma unidade.
    """
    # Sempre na ordem de material_id: duas baixas simultâneas travam os materiais na mesma ordem
    # (sem deadlock entre atendimentos que usam os mesmos materiais)
    usados = db.scalars(
        select(AgendamentoMaterial)
        .where(AgendamentoMaterial.loja_id == loja_id, AgendamentoMaterial.agendamento_id == agendamento_id)
        .order_by(AgendamentoMaterial.material_id)
    ).all()
    for uso in usados:
        material = _travar(db, loja_id, uso.material_id)
        usos = em_usos(uso.quantidade) if material is not None and material.usos_por_unidade > 1 else None
        if not PERMITIR_ESTOQUE_NEGATIVO and material is not None:
            if usos is None:
                insuficiente = material.quantidade_atual < uso.quantidade
            else:
                disponiveis = material.quantidade_atual * material.usos_por_unidade - material.usos_consumidos
                insuficiente = disponiveis < usos
            if insuficiente:
                raise conflito(MSG_ESTOQUE_INSUFICIENTE)
        _lancar(
            db,
            loja_id,
            uso.material_id,
            material,
            TipoMovimentacao.saida_atendimento,
            -uso.quantidade,
            None,
            agendamento_id,
            None if usos is None else -usos,
        )


def estornar_materiais(db: Session, loja_id: UUID, agendamento_id: UUID) -> None:
    """Atendimento concluído reaberto: devolve o que saiu por ele (nada é apagado).

    Por material, um saldo por contagem de usos (MAT-12, MAT-14): os usos ainda não devolvidos voltam como
    ``ajuste`` com usos positivos e a ``usos_versao`` daquela contagem. Na contagem atual o banco devolve os
    usos ao contador (e reabre a unidade se preciso); numa anterior, devolve só as unidades que saíram.
    Movimentações antigas, sem usos, continuam estornadas pela quantidade. Saldo zerado = já estornado.
    """
    sem_usos = MovimentacaoEstoque.usos.is_(None)
    saldos = db.execute(
        select(
            MovimentacaoEstoque.material_id,
            MovimentacaoEstoque.usos_versao,
            func.sum(MovimentacaoEstoque.quantidade).filter(sem_usos),
            func.sum(MovimentacaoEstoque.usos),
        )
        .where(MovimentacaoEstoque.loja_id == loja_id, MovimentacaoEstoque.agendamento_id == agendamento_id)
        .group_by(MovimentacaoEstoque.material_id, MovimentacaoEstoque.usos_versao)
        # Materiais na ordem de material_id (travas sempre na mesma ordem); contagens da mais antiga
        .order_by(MovimentacaoEstoque.material_id, MovimentacaoEstoque.usos_versao.nulls_first())
    ).all()
    for material_id, usos_versao, saldo_unidades, saldo_usos in saldos:
        if saldo_usos is not None and saldo_usos < 0:
            lancar(
                db,
                loja_id,
                material_id,
                TipoMovimentacao.ajuste,
                Decimal(0),
                MOTIVO_ESTORNO,
                agendamento_id=agendamento_id,
                usos=-saldo_usos,
                usos_versao=usos_versao,
            )
        if saldo_unidades is not None and saldo_unidades < 0:
            lancar(
                db,
                loja_id,
                material_id,
                TipoMovimentacao.ajuste,
                -saldo_unidades,
                MOTIVO_ESTORNO,
                agendamento_id=agendamento_id,
            )


def conferir_quantidades(db: Session, loja_id: UUID, quantidades: dict[UUID, Decimal]) -> None:
    """MAT-10: material contado em usos (usos_por_unidade > 1) só aceita quantidade inteira (422 em
    ``materiais``). Os ids já foram conferidos (existem na loja)."""
    if not quantidades:
        return
    em_usos_por_material = db.execute(
        select(Material.id, Material.nome)
        .where(Material.loja_id == loja_id, Material.id.in_(list(quantidades)), Material.usos_por_unidade > 1)
        .order_by(func.lower(Material.nome), Material.id)
    ).all()
    for material_id, nome in em_usos_por_material:
        quantidade = quantidades[material_id]
        if quantidade != quantidade.to_integral_value():
            raise erro_de_campo('materiais', MSG_USOS_INTEIRO.format(nome=nome))
