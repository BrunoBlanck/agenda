"""Contagens de usos numeradas (MAT-14): reabrir depois de mudar os usos por unidade não cria unidade.

Mudar ``usos_por_unidade`` zera ``usos_consumidos`` (MAT-13). Sem saber em que contagem cada baixa aconteceu,
reabrir depois um atendimento concluído antes da mudança devolvia os usos dele contra o contador zerado e
"reabria" unidades que nunca saíram do estoque.

- **materiais.usos_versao** (>= 1, nasce 1): número da contagem em vigor. Só muda quando ``usos_por_unidade``
  muda (o trigger que zera ``usos_consumidos`` soma 1); alteração direta é recusada.
- **movimentacoes_estoque.usos_versao**: a contagem em que a movimentação em usos aconteceu. Preenchida se e
  somente se ``usos`` está preenchido; imutável. A baixa (``saida_atendimento``) grava sempre a contagem
  atual (o valor enviado é ignorado); o estorno (``ajuste``) leva a contagem da baixa que devolve (ausente =
  a atual); maior que a atual é recusada.
- **Estorno de contagem anterior** (``ajuste`` com ``usos_versao`` menor que a do material): não mexe em
  ``usos_consumidos``; devolve só as unidades que as baixas daquele atendimento tiraram do estoque naquela
  contagem, em saldo, e nunca mais do que a contagem inteira tirou (soma de todos os atendimentos dela):
  ``quantidade = GREATEST(0, LEAST(saiu_do_atendimento, saiu_da_contagem))``. O limite pela contagem impede
  devolver duas vezes a mesma unidade quando o estorno de outro atendimento, ainda na contagem atual, já a
  devolveu pela conta inversa (MAT-12).
- Movimentações em usos que já existem recebem a contagem atual do material (1).

**Downgrade:** remove as colunas e volta as funções da 0010. A numeração das contagens se perde: reabrir
depois um atendimento de contagem anterior volta a seguir a conta da 0010.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-14
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CALCULAR_USOS_0010 = """
    CREATE OR REPLACE FUNCTION calcular_movimentacao_usos() RETURNS trigger LANGUAGE plpgsql AS $$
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
CALCULAR_USOS = """
    -- MAT-11, MAT-12 e MAT-14: movimentação em usos. O banco calcula as unidades (NEW.quantidade) e o
    -- resto da unidade em uso, com o material travado (conclusões simultâneas somam uma depois da outra)
    CREATE OR REPLACE FUNCTION calcular_movimentacao_usos() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
      n             integer;
      consumidos    integer;
      versao        integer;
      total         bigint;
      unidades      bigint;
      saiu_contagem numeric;
      saiu_aqui     numeric;
    BEGIN
      IF NEW.usos IS NULL THEN
        RETURN NEW;  -- usos_versao sem usos: o CHECK recusa
      END IF;
      SELECT usos_por_unidade, usos_consumidos, usos_versao INTO n, consumidos, versao
        FROM materiais
       WHERE loja_id = NEW.loja_id AND id = NEW.material_id
         FOR UPDATE;
      IF NOT FOUND THEN
        RETURN NEW;  -- a FK recusa a movimentação
      END IF;
      IF NEW.tipo <> 'ajuste' OR NEW.usos_versao IS NULL THEN
        NEW.usos_versao := versao;  -- a baixa acontece sempre na contagem atual
      ELSIF NEW.usos_versao > versao THEN
        RAISE EXCEPTION 'A contagem de usos informada ainda não existe neste material.'
          USING ERRCODE = 'check_violation';
      END IF;

      IF NEW.usos_versao < versao THEN
        -- MAT-14: estorno de contagem anterior. A contagem atual não muda; voltam só as unidades que as
        -- baixas deste atendimento tiraram naquela contagem, limitadas ao que a contagem inteira tirou
        SELECT coalesce(-sum(quantidade), 0),
               coalesce(-sum(quantidade) FILTER (WHERE agendamento_id = NEW.agendamento_id), 0)
          INTO saiu_contagem, saiu_aqui
          FROM movimentacoes_estoque
         WHERE loja_id = NEW.loja_id AND material_id = NEW.material_id
           AND usos IS NOT NULL AND usos_versao = NEW.usos_versao;
        NEW.quantidade := GREATEST(0, LEAST(saiu_aqui, saiu_contagem));
        IF NEW.quantidade > 0 THEN
          UPDATE materiais SET quantidade_atual = quantidade_atual + NEW.quantidade
           WHERE loja_id = NEW.loja_id AND id = NEW.material_id;
        END IF;
        RETURN NEW;
      END IF;

      IF n = 1 THEN  -- contagem atual de material sem usos: registra os usos e não mexe no estoque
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

PROTEGER_MATERIAL_0010 = """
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
        IF NEW.usos_versao <> 1 THEN
          RAISE EXCEPTION 'A primeira contagem de usos do material é a de número 1.'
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
        -- MAT-13 e MAT-14: começa uma nova contagem, sem movimentar o estoque
        NEW.usos_consumidos := 0;
        NEW.usos_versao := OLD.usos_versao + 1;
        RETURN NEW;
      END IF;
      IF NEW.usos_consumidos IS DISTINCT FROM OLD.usos_consumidos AND pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'A contagem de usos do material só muda por uma movimentação de estoque.'
          USING ERRCODE = 'check_violation';
      END IF;
      IF NEW.usos_versao IS DISTINCT FROM OLD.usos_versao THEN
        RAISE EXCEPTION 'Uma nova contagem de usos só começa quando mudam os usos por unidade.'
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


COLUNAS_IMUTAVEIS_0010 = ('material_id', 'tipo', 'quantidade', 'agendamento_id', 'usos')
COLUNAS_IMUTAVEIS = (*COLUNAS_IMUTAVEIS_0010, 'usos_versao')


def upgrade() -> None:
    op.execute("""
        ALTER TABLE materiais
          ADD COLUMN usos_versao integer NOT NULL DEFAULT 1
            CONSTRAINT ck_materiais_usos_versao CHECK (usos_versao >= 1);

        ALTER TABLE movimentacoes_estoque ADD COLUMN usos_versao integer;
    """)
    # Movimentações em usos que já existem: contagem atual do material. Antes de ligar a proteção nova
    # (proteger_movimentacao ainda é a da 0010, que não olha usos_versao)
    conexao = op.get_bind()
    conexao.execute(text("SELECT set_config('app.origem', 'sistema', true)"))
    conexao.execute(
        text("""
            UPDATE movimentacoes_estoque m SET usos_versao = mat.usos_versao
              FROM materiais mat
             WHERE mat.loja_id = m.loja_id AND mat.id = m.material_id AND m.usos IS NOT NULL
        """)
    )
    op.execute("""
        ALTER TABLE movimentacoes_estoque
          ADD CONSTRAINT ck_movimentacoes_estoque_usos_versao
            CHECK ((usos IS NULL) = (usos_versao IS NULL) AND (usos_versao IS NULL OR usos_versao >= 1));

        CREATE INDEX movimentacoes_estoque_usos_versao_idx
            ON movimentacoes_estoque (loja_id, material_id, usos_versao) WHERE usos IS NOT NULL;
    """)
    op.execute(PROTEGER_MATERIAL)
    op.execute(CALCULAR_USOS)
    op.execute(_proteger_movimentacao(COLUNAS_IMUTAVEIS))


def downgrade() -> None:
    op.execute(_proteger_movimentacao(COLUNAS_IMUTAVEIS_0010))
    op.execute(CALCULAR_USOS_0010)
    op.execute(PROTEGER_MATERIAL_0010)
    op.execute("""
        DROP INDEX movimentacoes_estoque_usos_versao_idx;
        ALTER TABLE movimentacoes_estoque
          DROP CONSTRAINT ck_movimentacoes_estoque_usos_versao,
          DROP COLUMN usos_versao;
        ALTER TABLE materiais DROP COLUMN usos_versao;
    """)
