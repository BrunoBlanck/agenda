"""Usos por unidade do material (MAT-09 a MAT-13) e texto do recurso Locais (CFG-07).

- **materiais.usos_por_unidade** (1 a 10000, padrão 1): quantos atendimentos uma unidade rende. 1 = como
  antes (o atendimento gasta a quantidade em unidades).
- **materiais.usos_consumidos** (0 a N-1): usos já gastos da unidade em uso. Nasce 0 e só muda pela
  movimentação (trigger), como ``quantidade_atual``. Mudar ``usos_por_unidade`` zera a contagem sem
  movimentar o estoque (MAT-13).
- **movimentacoes_estoque.usos** (NULL ou diferente de 0): movimentação contada em usos. ``saida_atendimento``
  com usos negativos (baixa) e ``ajuste`` com usos positivos e ``agendamento_id`` (estorno). Com ``usos``, o
  banco calcula ``quantidade`` (as unidades que saíram ou voltaram, pode ser 0) num trigger ``BEFORE INSERT``,
  com o material travado: ``total = usos_consumidos - usos``, ``unidades = floor(total / N)``,
  ``quantidade = -unidades``, ``usos_consumidos = total - unidades * N``. Com N = 1 nada muda no material e
  ``quantidade`` = 0. O valor de ``quantidade`` enviado é ignorado.
- **recursos (locais):** a escrita em Locais não define mais como a loja chama os locais (CFG-07: passou para
  Dados da loja). Só o texto do catálogo muda.

**Downgrade:** recusa se houver movimentação só de usos (``quantidade = 0``), que não caberia no CHECK antigo
(``quantidade <> 0``); sem elas, remove as colunas (a contagem da unidade em uso se perde) e volta as funções
e os CHECKs da 0001 e o texto da 0002.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-14
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

USOS_MAX = 10_000
LEITURA_LOCAIS = 'Ver salas, cadeiras, links online...'
ESCRITA_LOCAIS_0002 = 'Cadastrar, editar, inativar e definir como a loja chama os locais'
ESCRITA_LOCAIS = 'Cadastrar, editar e inativar'

SINAL_0001 = """
    (tipo <> 'entrada' OR quantidade > 0)
    AND (tipo NOT IN ('saida_atendimento', 'perda') OR quantidade < 0)
"""
# Sem usos, valem os sinais de antes; com usos, a saída de atendimento pode ter 0 unidade
SINAL = """
    (tipo <> 'entrada' OR quantidade > 0)
    AND (tipo <> 'perda' OR quantidade < 0)
    AND (tipo <> 'saida_atendimento' OR quantidade < 0 OR usos IS NOT NULL)
"""

APLICAR_0001 = """
    CREATE OR REPLACE FUNCTION aplicar_movimentacao_estoque() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      UPDATE materiais SET quantidade_atual = quantidade_atual + NEW.quantidade
       WHERE loja_id = NEW.loja_id AND id = NEW.material_id;
      RETURN NULL;
    END $$;
"""
APLICAR = """
    -- Movimentação em unidades (AFTER INSERT). As em usos já mudaram o material no BEFORE INSERT
    CREATE OR REPLACE FUNCTION aplicar_movimentacao_estoque() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.usos IS NULL THEN
        UPDATE materiais SET quantidade_atual = quantidade_atual + NEW.quantidade
         WHERE loja_id = NEW.loja_id AND id = NEW.material_id;
      END IF;
      RETURN NULL;
    END $$;
"""
CALCULAR_USOS = """
    -- MAT-11/MAT-12: movimentação em usos. O banco calcula as unidades (NEW.quantidade) e o resto da
    -- unidade em uso, com o material travado (conclusões simultâneas somam uma depois da outra)
    CREATE FUNCTION calcular_movimentacao_usos() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
      n          integer;
      consumidos integer;
      total      bigint;
      unidades   bigint;
    BEGIN
      IF NEW.usos IS NULL THEN
        RETURN NEW;
      END IF;
      SELECT usos_por_unidade, usos_consumidos INTO n, consumidos
        FROM materiais
       WHERE loja_id = NEW.loja_id AND id = NEW.material_id
         FOR UPDATE;
      IF NOT FOUND THEN
        RETURN NEW;  -- a FK recusa a movimentação
      END IF;
      IF n = 1 THEN  -- material sem usos: registra os usos e não mexe no estoque
        NEW.quantidade := 0;
        RETURN NEW;
      END IF;
      total := consumidos::bigint - NEW.usos;
      unidades := floor(total::numeric / n)::bigint;  -- negativa quando a devolução reabre uma unidade
      NEW.quantidade := -unidades;
      UPDATE materiais
         SET quantidade_atual = quantidade_atual - unidades,
             usos_consumidos = (total - unidades * n)::integer
       WHERE loja_id = NEW.loja_id AND id = NEW.material_id;
      RETURN NEW;
    END $$;
"""

PROTEGER_MATERIAL_0001 = """
    CREATE OR REPLACE FUNCTION proteger_quantidade_material() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'INSERT' AND NEW.quantidade_atual <> 0 THEN
        RAISE EXCEPTION 'O estoque inicial deve ser lançado como uma entrada de estoque.'
          USING ERRCODE = 'check_violation';
      END IF;
      -- pg_trigger_depth() >= 2: a alteração veio do trigger de movimentação
      IF TG_OP = 'UPDATE' AND NEW.quantidade_atual IS DISTINCT FROM OLD.quantidade_atual
         AND pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'A quantidade do material só muda por uma movimentação de estoque.'
          USING ERRCODE = 'check_violation';
      END IF;
      RETURN NEW;
    END $$;
"""
PROTEGER_MATERIAL = """
    CREATE OR REPLACE FUNCTION proteger_quantidade_material() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'INSERT' THEN
        IF NEW.quantidade_atual <> 0 THEN
          RAISE EXCEPTION 'O estoque inicial deve ser lançado como uma entrada de estoque.'
            USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.usos_consumidos <> 0 THEN
          RAISE EXCEPTION 'A contagem de usos do material começa em zero.'
            USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
      END IF;
      -- pg_trigger_depth() >= 2: a alteração veio do trigger de movimentação
      IF NEW.quantidade_atual IS DISTINCT FROM OLD.quantidade_atual AND pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'A quantidade do material só muda por uma movimentação de estoque.'
          USING ERRCODE = 'check_violation';
      END IF;
      IF NEW.usos_por_unidade IS DISTINCT FROM OLD.usos_por_unidade THEN
        -- MAT-13: a contagem da unidade em uso recomeça, sem movimentar o estoque
        NEW.usos_consumidos := 0;
      ELSIF NEW.usos_consumidos IS DISTINCT FROM OLD.usos_consumidos AND pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'A contagem de usos do material só muda por uma movimentação de estoque.'
          USING ERRCODE = 'check_violation';
      END IF;
      RETURN NEW;
    END $$;
"""


def _proteger_movimentacao(colunas: tuple[str, ...]) -> str:
    novas = ', '.join(f'NEW.{c}' for c in colunas)
    antigas = ', '.join(f'OLD.{c}' for c in colunas)
    return f"""
        CREATE OR REPLACE FUNCTION proteger_movimentacao() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.excluido_em IS NOT NULL AND OLD.excluido_em IS NULL THEN
            RAISE EXCEPTION 'Movimentações de estoque não podem ser excluídas. Lance um ajuste.'
              USING ERRCODE = 'check_violation';
          END IF;
          IF ({novas}) IS DISTINCT FROM ({antigas}) THEN
            RAISE EXCEPTION 'Movimentações de estoque não podem ser alteradas. Lance um ajuste.'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
    """


COLUNAS_IMUTAVEIS_0001 = ('material_id', 'tipo', 'quantidade', 'agendamento_id')
COLUNAS_IMUTAVEIS = (*COLUNAS_IMUTAVEIS_0001, 'usos')


def _texto_locais(escrita: str) -> None:
    conexao = op.get_bind()
    conexao.execute(text("SELECT set_config('app.origem', 'sistema', true)"))
    conexao.execute(
        text(
            "UPDATE recursos SET escrita = :e, descricao = :d WHERE codigo = 'locais' AND excluido_em IS NULL"
        ),
        {'e': escrita, 'd': f'Leitura: {LEITURA_LOCAIS}. Escrita: {escrita}.'},
    )


def upgrade() -> None:
    op.execute(f"""
        ALTER TABLE materiais
          ADD COLUMN usos_por_unidade integer NOT NULL DEFAULT 1
            CONSTRAINT ck_materiais_usos_por_unidade CHECK (usos_por_unidade BETWEEN 1 AND {USOS_MAX}),
          ADD COLUMN usos_consumidos integer NOT NULL DEFAULT 0,
          ADD CONSTRAINT ck_materiais_usos_consumidos
            CHECK (usos_consumidos >= 0 AND usos_consumidos < usos_por_unidade);

        ALTER TABLE movimentacoes_estoque
          ADD COLUMN usos integer,
          DROP CONSTRAINT movimentacoes_estoque_quantidade_check,
          DROP CONSTRAINT movimentacoes_estoque_sinal_ck,
          ADD CONSTRAINT movimentacoes_estoque_quantidade_check CHECK (quantidade <> 0 OR usos IS NOT NULL),
          ADD CONSTRAINT movimentacoes_estoque_sinal_ck CHECK ({SINAL}),
          ADD CONSTRAINT ck_movimentacoes_estoque_usos CHECK (
            usos IS NULL OR (
              usos <> 0 AND (
                (tipo = 'saida_atendimento' AND usos < 0 AND quantidade <= 0)
                OR (tipo = 'ajuste' AND usos > 0 AND quantidade >= 0 AND agendamento_id IS NOT NULL))));
    """)
    op.execute(PROTEGER_MATERIAL)
    op.execute(APLICAR)
    op.execute(CALCULAR_USOS)
    op.execute("""
        CREATE TRIGGER movimentacoes_estoque_usos BEFORE INSERT ON movimentacoes_estoque
          FOR EACH ROW EXECUTE FUNCTION calcular_movimentacao_usos();
    """)
    op.execute(_proteger_movimentacao(COLUNAS_IMUTAVEIS))
    _texto_locais(ESCRITA_LOCAIS)


def downgrade() -> None:
    so_de_usos = (
        op.get_bind()
        .execute(text('SELECT count(*) FROM movimentacoes_estoque WHERE usos IS NOT NULL AND quantidade = 0'))
        .scalar()
    )
    if so_de_usos:
        raise RuntimeError(
            f'Há {so_de_usos} movimentação(ões) de estoque só de usos (sem unidades), que a versão anterior '
            'não aceita. Esta migração não pode ser desfeita com elas.'
        )
    _texto_locais(ESCRITA_LOCAIS_0002)
    op.execute(_proteger_movimentacao(COLUNAS_IMUTAVEIS_0001))
    op.execute("""
        DROP TRIGGER movimentacoes_estoque_usos ON movimentacoes_estoque;
        DROP FUNCTION calcular_movimentacao_usos();
    """)
    op.execute(APLICAR_0001)
    op.execute(PROTEGER_MATERIAL_0001)
    op.execute(f"""
        ALTER TABLE movimentacoes_estoque
          DROP CONSTRAINT ck_movimentacoes_estoque_usos,
          DROP CONSTRAINT movimentacoes_estoque_sinal_ck,
          DROP CONSTRAINT movimentacoes_estoque_quantidade_check,
          DROP COLUMN usos,
          ADD CONSTRAINT movimentacoes_estoque_quantidade_check CHECK (quantidade <> 0),
          ADD CONSTRAINT movimentacoes_estoque_sinal_ck CHECK ({SINAL_0001});

        ALTER TABLE materiais DROP COLUMN usos_consumidos, DROP COLUMN usos_por_unidade;
    """)
