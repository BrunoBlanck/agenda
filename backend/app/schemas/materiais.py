"""Materiais, categorias e movimentações de estoque (estrutura.md, 2.10, 2.11 e 2.15)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BeforeValidator,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    model_validator,
)

from app.models.enums import TipoMovimentacao
from app.schemas.comum import Controle, DecimalSaida, Entrada, Quantidade, regra, texto, texto_opcional


def _unidade_padrao(valor: Any) -> Any:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return 'un'
    return valor


Unidade = Annotated[texto(10), BeforeValidator(_unidade_padrao), Field(description='un, cx, pct, ml...')]
NaoNegativa = Annotated[Quantidade, Field(ge=0)]

USOS_MAX = 10_000  # igual ao CHECK ck_materiais_usos_por_unidade (migração 0010)
MSG_USOS_POR_UNIDADE = f'Informe um número inteiro de 1 a {USOS_MAX}.'


def _usos_por_unidade(valor: Any, handler: ValidatorFunctionWrapHandler) -> int:
    """MAT-09: inteiro de 1 a USOS_MAX. Fração, texto, nulo ou fora da faixa: uma mensagem só."""
    if isinstance(valor, bool):
        raise regra(MSG_USOS_POR_UNIDADE)
    try:
        numero = handler(valor)
    except ValidationError:
        raise regra(MSG_USOS_POR_UNIDADE) from None
    if not 1 <= numero <= USOS_MAX:
        raise regra(MSG_USOS_POR_UNIDADE)
    return numero


UsosPorUnidade = Annotated[
    int,
    WrapValidator(_usos_por_unidade),
    Field(description=f'Quantos atendimentos uma unidade rende (1 a {USOS_MAX}; 1 = a unidade inteira)'),
]


class CategoriaEntrada(Entrada):
    nome: texto(80)


class CategoriaSaida(Controle):
    id: UUID
    nome: str


class MaterialEdicao(Entrada):
    nome: texto(150)
    categoria_id: UUID | None = None
    unidade: Unidade = 'un'
    estoque_minimo: NaoNegativa = Decimal(0)
    ativo: bool = True
    usos_por_unidade: UsosPorUnidade = Field(
        default=1, description='Ausente no cadastro = 1; ausente na edição = mantém o valor atual'
    )


class MaterialNovo(MaterialEdicao):
    quantidade_inicial: NaoNegativa = Field(
        default=Decimal(0), description='Lançada como uma movimentação de entrada (o estoque só muda assim)'
    )


class MaterialSaida(Controle):
    id: UUID
    nome: str
    categoria_id: UUID | None
    categoria_nome: str | None = None
    unidade: str
    quantidade_atual: DecimalSaida
    estoque_minimo: DecimalSaida
    ativo: bool
    repor: bool = Field(default=False, description='Quantidade abaixo do estoque mínimo')
    usos_por_unidade: int
    usos_consumidos: int = Field(description='Usos gastos da unidade em uso (0 a usos_por_unidade - 1)')
    usos_restantes: int | None = Field(
        default=None, description='usos_por_unidade - usos_consumidos; nulo quando usos_por_unidade = 1'
    )


class MovimentacaoEntrada(Entrada):
    """Lançamento manual. A saída por atendimento é automática, ao concluir o agendamento."""

    tipo: Literal['entrada', 'ajuste', 'perda']
    quantidade: Quantidade = Field(
        description='entrada: positiva; perda: informe a quantidade perdida (vira negativa); '
        'ajuste: positiva soma, negativa subtrai'
    )
    motivo: texto_opcional(200) = Field(default=None, description='Obrigatório em ajuste e perda')

    @model_validator(mode='after')
    def _regras(self) -> 'MovimentacaoEntrada':
        if self.quantidade == 0:
            raise regra('A quantidade não pode ser zero.')
        if self.tipo == 'entrada' and self.quantidade < 0:
            raise regra('A entrada deve ter quantidade positiva.')
        if self.tipo == 'perda':
            self.quantidade = -abs(self.quantidade)
        if self.tipo in ('ajuste', 'perda') and not self.motivo:
            raise regra('Informe o motivo do ajuste ou da perda.')
        return self


class MovimentacaoSaida(Controle):
    id: UUID
    material_id: UUID
    tipo: TipoMovimentacao
    quantidade: DecimalSaida = Field(description='Unidades (com usos: as que saíram ou voltaram, pode ser 0)')
    usos: int | None = Field(description='Negativo = usos gastos; positivo = devolvidos; nulo = em unidades')
    agendamento_id: UUID | None
    funcionario_id: UUID | None
    funcionario_nome: str | None = None
    motivo: str | None
    criado_em: datetime
