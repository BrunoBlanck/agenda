"""Usos por unidade do material (MAT-09 a MAT-13): cadastro, baixa e estorno por usos, regras de entrada.

Exemplo da especificação: espuma com 50 usos por unidade e 5 un em estoque; a Barba usa 1 uso. As 49
primeiras barbas concluídas não mudam as unidades (o contador vai de 1 a 49); a 50ª baixa 1 unidade e
zera o contador.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import Agendamento, AgendamentoMaterial
from app.models.enums import StatusAgendamento
from app.services import estoque
from tests.fabricas import mudar_modulo, sessao, usuario_com

API = '/api/loja'
MATERIAIS = f'{API}/materiais'
PIX = {'forma': 'pix', 'valor': 50}
MSG_USOS = 'Informe um número inteiro de 1 a 10000.'
MSG_INTEIRO = 'O material "Espuma de barbear" é contado em usos: informe um número inteiro.'
ERRO_INTEIRO = {
    'detail': 'Verifique os dados informados.',
    'erros': [{'campo': 'materiais', 'mensagem': MSG_INTEIRO}],
}
INICIO = datetime(2030, 1, 7, 12, tzinfo=UTC)  # 09:00 em São Paulo


def _material(cliente, cab, **dados):
    corpo = {'nome': 'Espuma de barbear', 'usos_por_unidade': 50, 'quantidade_inicial': 5, **dados}
    resposta = cliente.post(MATERIAIS, json=corpo, headers=cab)
    assert resposta.status_code == 201, resposta.json()
    return resposta.json()


def _estado(cliente, cab, material_id) -> tuple[float, int, int | None]:
    """(unidades em estoque, usos gastos da unidade em uso, usos restantes)."""
    m = cliente.get(f'{MATERIAIS}/{material_id}', headers=cab).json()
    return m['quantidade_atual'], m['usos_consumidos'], m['usos_restantes']


def _confirmados(engine, c, materiais: dict[str, int | str], n: int = 1, desde: int = 0) -> list[str]:
    """``n`` atendimentos confirmados (um por hora, a partir de INICIO + ``desde`` horas) com os materiais
    dados (id -> quantidade). Direto no banco: o que se testa é a baixa, não a agenda."""
    ids = []
    with sessao(engine) as db:
        for i in range(desde, desde + n):
            inicio = INICIO + timedelta(hours=i)
            ag = Agendamento(
                loja_id=c.lt.loja.id,
                cliente_id=UUID(c.maria),
                funcionario_id=c.lt.prof.id,
                inicio=inicio,
                fim=inicio + timedelta(minutes=30),
                status=StatusAgendamento.confirmado,
            )
            db.add(ag)
            db.flush()
            for material_id, quantidade in materiais.items():
                db.add(
                    AgendamentoMaterial(
                        loja_id=c.lt.loja.id,
                        agendamento_id=ag.id,
                        material_id=UUID(material_id),
                        quantidade=Decimal(str(quantidade)),
                    )
                )
            ids.append(str(ag.id))
    return ids


def _pagar(cliente, c, ag_id) -> dict:
    resposta = cliente.post(f'{API}/agendamentos/{ag_id}/pagamento', json=PIX, headers=c.lt.h_admin)
    assert resposta.status_code == 200, resposta.json()
    return resposta.json()


def _reabrir(cliente, c, ag_id) -> None:
    resposta = cliente.post(
        f'{API}/agendamentos/{ag_id}/status', json={'status': 'confirmado'}, headers=c.lt.h_admin
    )
    assert resposta.status_code == 200, resposta.json()


def _movimentacoes(cliente, cab, material_id) -> list[dict]:
    """Do mais antigo ao mais recente."""
    pagina = cliente.get(
        f'{MATERIAIS}/{material_id}/movimentacoes', params={'por_pagina': 100}, headers=cab
    ).json()
    return list(reversed(pagina['itens']))


def _uso_e_unidades(movimentacoes: list[dict]) -> list[tuple]:
    return [(m['tipo'], m['usos'], m['quantidade']) for m in movimentacoes]


# --- Cadastro e edição (MAT-09, MAT-13) ------------------------------------------------------------


def test_cadastro_com_e_sem_usos(cliente, lojas):
    a, _ = lojas
    espuma = _material(cliente, a.h_admin)
    assert (espuma['usos_por_unidade'], espuma['usos_consumidos'], espuma['usos_restantes']) == (50, 0, 50)
    assert espuma['quantidade_atual'] == 5
    gaze = cliente.post(MATERIAIS, json={'nome': 'Gaze'}, headers=a.h_admin).json()  # ausente = 1
    assert (gaze['usos_por_unidade'], gaze['usos_consumidos'], gaze['usos_restantes']) == (1, 0, None)
    limites = [
        _material(cliente, a.h_admin, nome=f'Limite {n}', usos_por_unidade=n)['usos_por_unidade']
        for n in (1, 10000)
    ]
    assert limites == [1, 10000]
    lista = {m['nome']: m for m in cliente.get(MATERIAIS, headers=a.h_admin).json()}
    assert (lista['Espuma de barbear']['usos_restantes'], lista['Gaze']['usos_restantes']) == (50, None)
    assert lista['Limite 10000']['usos_restantes'] == 10000


@pytest.mark.parametrize('valor', [0, -1, 10001, 1.5, 49.99, 'abc', '', None, True, [], {'a': 1}])
def test_usos_por_unidade_invalido(cliente, lojas, valor):
    a, _ = lojas
    resposta = cliente.post(MATERIAIS, json={'nome': 'Espuma', 'usos_por_unidade': valor}, headers=a.h_admin)
    assert resposta.status_code == 422
    assert resposta.json() == {
        'detail': 'Verifique os dados informados.',
        'erros': [{'campo': 'usos_por_unidade', 'mensagem': MSG_USOS}],
    }
    assert cliente.get(MATERIAIS, headers=a.h_admin).json() == []


def test_edicao_mantem_ou_zera_a_contagem(cliente, clinica, engine_dono):
    """MAT-13: mudar os usos por unidade zera a contagem, sem movimentação nem mudança no estoque."""
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    for ag in _confirmados(engine_dono, c, {espuma['id']: 1}, n=3):
        _pagar(cliente, c, ag)
    url = f'{MATERIAIS}/{espuma["id"]}'
    assert _estado(cliente, h, espuma['id']) == (5, 3, 47)
    movimentos = len(_movimentacoes(cliente, h, espuma['id']))

    sem_campo = cliente.put(url, json={'nome': 'Espuma de barbear', 'estoque_minimo': 2}, headers=h).json()
    assert (sem_campo['usos_por_unidade'], sem_campo['usos_consumidos']) == (50, 3)  # ausente = mantém
    igual = cliente.put(url, json={'nome': 'Espuma de barbear', 'usos_por_unidade': 50}, headers=h).json()
    assert igual['usos_consumidos'] == 3  # o mesmo valor não zera
    outro = cliente.put(url, json={'nome': 'Espuma de barbear', 'usos_por_unidade': 10}, headers=h)
    assert outro.status_code == 200, outro.json()
    assert (outro.json()['usos_por_unidade'], outro.json()['usos_consumidos']) == (10, 0)
    assert (outro.json()['usos_restantes'], outro.json()['quantidade_atual']) == (10, 5)
    assert len(_movimentacoes(cliente, h, espuma['id'])) == movimentos  # nenhuma movimentação
    sem_usos = cliente.put(url, json={'nome': 'Espuma de barbear', 'usos_por_unidade': 1}, headers=h).json()
    assert (sem_usos['usos_por_unidade'], sem_usos['usos_consumidos'], sem_usos['usos_restantes']) == (
        1,
        0,
        None,
    )
    invalido = cliente.put(url, json={'nome': 'Espuma de barbear', 'usos_por_unidade': 2.5}, headers=h)
    assert invalido.json()['erros'] == [{'campo': 'usos_por_unidade', 'mensagem': MSG_USOS}]
    nulo = cliente.put(url, json={'nome': 'Espuma de barbear', 'usos_por_unidade': None}, headers=h)
    assert nulo.status_code == 422  # null não é "ausente"
    assert _estado(cliente, h, espuma['id']) == (5, 0, None)


# --- Baixa por usos (MAT-11) -----------------------------------------------------------------------


def test_cinquenta_barbas_baixam_uma_espuma(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    barbas = _confirmados(engine_dono, c, {espuma['id']: 1}, n=50)
    for i, ag in enumerate(barbas[:49], start=1):
        _pagar(cliente, c, ag)
        assert _estado(cliente, h, espuma['id']) == (5, i, 50 - i), i
    _pagar(cliente, c, barbas[49])
    assert _estado(cliente, h, espuma['id']) == (4, 0, 50)

    saidas = [m for m in _movimentacoes(cliente, h, espuma['id']) if m['tipo'] == 'saida_atendimento']
    assert len(saidas) == 50
    assert {(m['usos'], m['quantidade']) for m in saidas[:49]} == {(-1, 0)}  # "−1 uso"
    assert (saidas[49]['usos'], saidas[49]['quantidade']) == (-1, -1)  # "−1 uso · −1 un"
    assert saidas[49]['agendamento_id'] == barbas[49]


def test_tres_usos_com_cinco_por_unidade(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó descolorante', usos_por_unidade=5, quantidade_inicial=10)
    a, b = _confirmados(engine_dono, c, {po['id']: 3}, n=2)
    _pagar(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    _pagar(cliente, c, b)
    assert _estado(cliente, h, po['id']) == (9, 1, 4)  # 6 usos = 1 unidade + 1 uso
    assert _uso_e_unidades(_movimentacoes(cliente, h, po['id'])) == [
        ('entrada', None, 10),
        ('saida_atendimento', -3, 0),
        ('saida_atendimento', -3, -1),
    ]


def test_uso_maior_que_uma_unidade(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    (ag,) = _confirmados(engine_dono, c, {po['id']: 12})
    _pagar(cliente, c, ag)
    assert _estado(cliente, h, po['id']) == (8, 2, 3)
    _reabrir(cliente, c, ag)
    assert _estado(cliente, h, po['id']) == (10, 0, 5)


# --- Estorno por usos (MAT-12) ---------------------------------------------------------------------


def test_reabrir_devolve_os_usos_e_a_unidade(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    a, b = _confirmados(engine_dono, c, {po['id']: 3}, n=2)
    _pagar(cliente, c, a)
    _pagar(cliente, c, b)  # fechou uma unidade
    assert _estado(cliente, h, po['id']) == (9, 1, 4)
    _reabrir(cliente, c, b)  # a unidade volta e o contador volta ao valor anterior
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    estorno = _movimentacoes(cliente, h, po['id'])[-1]
    assert (estorno['tipo'], estorno['usos'], estorno['quantidade']) == ('ajuste', 3, 1)
    assert (estorno['motivo'], estorno['agendamento_id']) == ('Estorno: atendimento reaberto', b)
    _reabrir(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (10, 0, 5)

    # Concluir e reabrir de novo: só o saldo líquido daquele atendimento volta
    _pagar(cliente, c, a)
    _reabrir(cliente, c, a)
    _pagar(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    _reabrir(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (10, 0, 5)


def test_reabrir_a_depois_de_b_ter_aberto_a_unidade_seguinte(cliente, clinica, engine_dono):
    """A fecha a unidade, B abre a seguinte; reabrir A deixa unidades e contador iguais aos usos líquidos."""
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    z, a, b = _confirmados(engine_dono, c, {po['id']: 3}, n=3)
    _pagar(cliente, c, z)
    _pagar(cliente, c, a)  # 6 usos: fecha a 1ª unidade
    assert _estado(cliente, h, po['id']) == (9, 1, 4)
    _pagar(cliente, c, b)  # 9 usos
    assert _estado(cliente, h, po['id']) == (9, 4, 1)
    _reabrir(cliente, c, a)  # sobram Z e B: 6 usos = 1 unidade + 1 uso
    assert _estado(cliente, h, po['id']) == (9, 1, 4)
    _reabrir(cliente, c, z)  # só B: 3 usos, a unidade volta
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    _reabrir(cliente, c, b)
    assert _estado(cliente, h, po['id']) == (10, 0, 5)


def test_estorno_com_material_que_deixou_de_ter_usos(cliente, clinica, engine_dono):
    """MAT-14: com usos_por_unidade = 1 hoje, o estorno é de contagem anterior: registra os usos e devolve só
    as unidades que saíram (nenhuma aqui)."""
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: 2})
    _pagar(cliente, c, ag)
    cliente.put(
        f'{MATERIAIS}/{espuma["id"]}', json={'nome': 'Espuma de barbear', 'usos_por_unidade': 1}, headers=h
    )
    _reabrir(cliente, c, ag)
    assert _estado(cliente, h, espuma['id']) == (5, 0, None)
    assert _uso_e_unidades(_movimentacoes(cliente, h, espuma['id']))[-1] == ('ajuste', 2, 0)


def test_estorno_de_baixa_antiga_em_unidades(cliente, clinica, engine_dono):
    """Movimentação antiga (sem usos) continua estornada pela quantidade, mesmo com o material já em usos."""
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h, usos_por_unidade=1)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: 1})
    _pagar(cliente, c, ag)  # baixa em unidades: -1 un
    assert _estado(cliente, h, espuma['id']) == (4, 0, None)
    cliente.put(
        f'{MATERIAIS}/{espuma["id"]}', json={'nome': 'Espuma de barbear', 'usos_por_unidade': 50}, headers=h
    )
    _reabrir(cliente, c, ag)
    assert _estado(cliente, h, espuma['id']) == (5, 0, 50)
    assert _uso_e_unidades(_movimentacoes(cliente, h, espuma['id']))[-1] == ('ajuste', None, 1)
    _pagar(cliente, c, ag)  # agora em usos
    assert _estado(cliente, h, espuma['id']) == (5, 1, 49)
    _reabrir(cliente, c, ag)  # devolve só o uso; a baixa antiga já foi estornada
    assert _estado(cliente, h, espuma['id']) == (5, 0, 50)


# --- Material sem usos, quantidades e lançamentos manuais (MAT-10, MAT-13) -----------------------------


def test_material_sem_usos_como_antes(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    alcool = _material(cliente, h, nome='Álcool', usos_por_unidade=1, quantidade_inicial=10)
    (ag,) = _confirmados(engine_dono, c, {alcool['id']: '1.5'})
    _pagar(cliente, c, ag)
    assert _estado(cliente, h, alcool['id']) == (8.5, 0, None)
    _reabrir(cliente, c, ag)
    assert _estado(cliente, h, alcool['id']) == (10, 0, None)
    assert _uso_e_unidades(_movimentacoes(cliente, h, alcool['id'])) == [
        ('entrada', None, 10),
        ('saida_atendimento', None, -1.5),
        ('ajuste', None, 1.5),
    ]


def test_quantidade_fracionada_em_material_com_usos(cliente, clinica):
    """MAT-10: em usos, só inteiro (Serviços e agendamento); sem usos, fração continua valendo."""
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    servico = {
        'nome': 'Barba',
        'duracao_minutos': 30,
        'funcionario_ids': [str(c.lt.prof.id)],
        'materiais': [{'material_id': espuma['id'], 'quantidade': 1.5}],
    }
    recusado = cliente.post(f'{API}/servicos', json=servico, headers=h)
    assert (recusado.status_code, recusado.json()) == (422, ERRO_INTEIRO)
    assert 'Barba' not in {s['nome'] for s in cliente.get(f'{API}/servicos', headers=h).json()}

    servico['materiais'] = [
        {'material_id': espuma['id'], 'quantidade': 2.0},
        {'material_id': c.luvas, 'quantidade': 0.5},
    ]
    barba = cliente.post(f'{API}/servicos', json=servico, headers=h)
    assert barba.status_code == 201, barba.json()
    assert sorted((m['nome'], m['quantidade'], m['usos_por_unidade']) for m in barba.json()['materiais']) == [
        ('Espuma de barbear', 2, 50),
        ('Luvas', 0.5, 1),
    ]
    servico['materiais'] = [{'material_id': espuma['id'], 'quantidade': 0.25}]
    editado = cliente.put(f'{API}/servicos/{barba.json()["id"]}', json=servico, headers=h)
    assert (editado.status_code, editado.json()) == (422, ERRO_INTEIRO)

    ag = cliente.post(f'{API}/agendamentos', json=c.dados(), headers=h).json()
    url = f'{API}/agendamentos/{ag["id"]}/materiais'
    fracao = cliente.put(
        url, json={'materiais': [{'material_id': espuma['id'], 'quantidade': 2.5}]}, headers=h
    )
    assert (fracao.status_code, fracao.json()) == (422, ERRO_INTEIRO)
    inteiro = cliente.put(
        url,
        json={
            'materiais': [
                {'material_id': espuma['id'], 'quantidade': 3},
                {'material_id': c.luvas, 'quantidade': 1.25},
            ]
        },
        headers=h,
    )
    assert inteiro.status_code == 200, inteiro.json()
    assert sorted(
        (m['nome'], m['quantidade'], m['usos_por_unidade']) for m in inteiro.json()['materiais']
    ) == [
        ('Espuma de barbear', 3, 50),
        ('Luvas', 1.25, 1),
    ]


def test_fracao_antiga_arredonda_para_cima(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h, usos_por_unidade=1)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: '1.5'})  # gravado quando ainda era em unidades
    cliente.put(
        f'{MATERIAIS}/{espuma["id"]}', json={'nome': 'Espuma de barbear', 'usos_por_unidade': 10}, headers=h
    )
    _pagar(cliente, c, ag)
    assert _estado(cliente, h, espuma['id']) == (5, 2, 8)
    assert _uso_e_unidades(_movimentacoes(cliente, h, espuma['id']))[-1] == ('saida_atendimento', -2, 0)


def test_lancamentos_manuais_nao_mexem_na_contagem(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    for ag in _confirmados(engine_dono, c, {espuma['id']: 1}, n=3):
        _pagar(cliente, c, ag)
    url = f'{MATERIAIS}/{espuma["id"]}/movimentacoes'
    for corpo in (
        {'tipo': 'entrada', 'quantidade': 2},
        {'tipo': 'ajuste', 'quantidade': -1.5, 'motivo': 'Contagem'},
        {'tipo': 'perda', 'quantidade': 1, 'motivo': 'Vazou'},
    ):
        resposta = cliente.post(url, json=corpo, headers=h)
        assert resposta.status_code == 201, resposta.json()
        assert resposta.json()['usos'] is None
    assert _estado(cliente, h, espuma['id']) == (4.5, 3, 47)
    # usos no lançamento manual é ignorado (sempre em unidades; campos desconhecidos são ignorados)
    com_usos = cliente.post(url, json={'tipo': 'entrada', 'quantidade': 1, 'usos': 5}, headers=h)
    assert com_usos.json()['usos'] is None
    assert _estado(cliente, h, espuma['id']) == (5.5, 3, 47)


def test_estoque_negativo_bloqueado_compara_os_usos(cliente, clinica, engine_dono, monkeypatch):
    """Com PERMITIR_ESTOQUE_NEGATIVO = False: usos disponíveis = unidades x N - usos gastos."""
    monkeypatch.setattr(estoque, 'PERMITIR_ESTOQUE_NEGATIVO', False)
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=1)
    primeiro, demais, ultimo = _confirmados(engine_dono, c, {po['id']: 2}, n=3)
    _pagar(cliente, c, primeiro)
    _pagar(cliente, c, demais)  # 4 de 5 usos
    falta = cliente.post(f'{API}/agendamentos/{ultimo}/pagamento', json=PIX, headers=h)
    assert (falta.status_code, falta.json()['detail']) == (
        409,
        'Estoque insuficiente para concluir o atendimento.',
    )
    assert _estado(cliente, h, po['id']) == (1, 4, 1)
    (cabe,) = _confirmados(engine_dono, c, {po['id']: 1}, desde=10)
    _pagar(cliente, c, cabe)
    assert _estado(cliente, h, po['id']) == (0, 0, 5)


# --- Saídas com usos_por_unidade -------------------------------------------------------------------


def test_usos_por_unidade_nas_saidas(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    barba = cliente.post(
        f'{API}/servicos',
        json={
            'nome': 'Barba',
            'duracao_minutos': 30,
            'funcionario_ids': [str(c.lt.prof.id)],
            'materiais': [{'material_id': espuma['id'], 'quantidade': 1}],
        },
        headers=h,
    ).json()
    assert barba['materiais'][0]['usos_por_unidade'] == 50
    servico = cliente.get(f'{API}/servicos/{barba["id"]}', headers=h).json()
    assert servico['materiais'][0]['usos_por_unidade'] == 50
    lista = {s['nome']: s for s in cliente.get(f'{API}/servicos', headers=h).json()}
    assert lista['Limpeza']['materiais'][0]['usos_por_unidade'] == 1
    opcoes = {
        m['nome']: m['usos_por_unidade']
        for m in cliente.get(f'{API}/servicos/opcoes', headers=h).json()['materiais']
    }
    assert opcoes == {'Espuma de barbear': 50, 'Luvas': 1}
    apoio = cliente.get(f'{API}/apoio/agendamento', headers=h).json()
    assert {m['nome']: m['usos_por_unidade'] for m in apoio['materiais']} == opcoes

    ag = cliente.post(
        f'{API}/agendamentos', json=c.dados(servico_id=barba['id'], status='confirmado'), headers=h
    )
    assert ag.status_code == 201, ag.json()
    assert [(m['nome'], m['quantidade'], m['usos_por_unidade']) for m in ag.json()['materiais']] == [
        ('Espuma de barbear', 1, 50)
    ]
    detalhe = cliente.get(f'{API}/agendamentos/{ag.json()["id"]}', headers=h).json()
    assert detalhe['materiais'][0]['usos_por_unidade'] == 50
    pago = _pagar(cliente, c, ag.json()['id'])  # a cópia do serviço é baixada em usos
    assert pago['materiais'][0]['usos_por_unidade'] == 50
    assert _estado(cliente, h, espuma['id']) == (5, 1, 49)


# --- Permissões, módulo e isolamento ---------------------------------------------------------------


def test_permissoes_modulo_e_isolamento(cliente, clinica, lojas, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    _, b = lojas
    espuma = _material(cliente, h)
    url = f'{MATERIAIS}/{espuma["id"]}'
    corpo = {'nome': 'Espuma', 'usos_por_unidade': 10}
    assert cliente.get(url, headers=b.h_admin).status_code == 404
    assert cliente.put(url, json=corpo, headers=b.h_admin).status_code == 404
    leitor = usuario_com(engine_dono, c.lt.loja, {'materiais': 'leitura'})
    assert cliente.get(url, headers=leitor).json()['usos_por_unidade'] == 50
    so_le = cliente.put(url, json=corpo, headers=leitor)
    assert (so_le.status_code, so_le.json()['detail']) == (403, 'Você só tem permissão de leitura aqui.')
    assert (
        cliente.post(MATERIAIS, json={'nome': 'X', 'usos_por_unidade': 5}, headers=leitor).status_code == 403
    )
    assert _estado(cliente, h, espuma['id']) == (5, 0, 50)

    # Módulo Materiais desligado: concluir não gera movimentação nem mexe na contagem (MAT-07)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: 1})
    mudar_modulo(engine_dono, c.lt.loja.id, 'materiais', habilitado=False)
    _pagar(cliente, c, ag)
    mudar_modulo(engine_dono, c.lt.loja.id, 'materiais', habilitado=True)
    assert _estado(cliente, h, espuma['id']) == (5, 0, 50)
    assert [m['tipo'] for m in _movimentacoes(cliente, h, espuma['id'])] == ['entrada']
    # Material de outra loja num serviço ou agendamento da loja B: não encontrado
    servico_b = {
        'nome': 'Barba',
        'duracao_minutos': 30,
        'funcionario_ids': [str(b.prof.id)],
        'materiais': [{'material_id': espuma['id'], 'quantidade': 1.5}],
    }
    invasor = cliente.post(f'{API}/servicos', json=servico_b, headers=b.h_admin)
    assert (invasor.status_code, invasor.json()['detail']) == (422, 'Material não encontrado.')


# --- Banco: a contagem e as movimentações em usos são protegidas (MAT-11, MAT-13) --------------------


def _no_banco(engine_app, c, sql, **params):
    with sessao(engine_app, 'painel', funcionario_id=c.lt.admin.id, loja_id=c.lt.loja.id) as db:
        resultado = db.execute(text(sql), params)
        return resultado.scalar() if resultado.returns_rows else None


def test_contagem_de_usos_so_muda_pela_movimentacao(cliente, clinica, engine_app, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: 1})
    _pagar(cliente, c, ag)
    with pytest.raises(DBAPIError, match='contagem de usos do material só muda por uma movimentação'):
        _no_banco(engine_app, c, 'UPDATE materiais SET usos_consumidos = 5 WHERE id = :i', i=espuma['id'])
    with pytest.raises(DBAPIError, match='contagem de usos do material começa em zero'):
        _no_banco(
            engine_app,
            c,
            'INSERT INTO materiais (loja_id, nome, unidade, usos_por_unidade, usos_consumidos)'
            " VALUES (:l, 'Pó', 'un', 10, 3)",
            l=c.lt.loja.id,
        )
    with pytest.raises(DBAPIError, match='não podem ser alteradas'):
        _no_banco(engine_app, c, 'UPDATE movimentacoes_estoque SET usos = -2 WHERE usos IS NOT NULL')
    with pytest.raises(IntegrityError, match='ck_materiais_usos_por_unidade'):
        _no_banco(
            engine_app, c, 'UPDATE materiais SET usos_por_unidade = 10001 WHERE id = :i', i=espuma['id']
        )
    # Mudar os usos por unidade direto no banco também zera a contagem
    _no_banco(engine_app, c, 'UPDATE materiais SET usos_por_unidade = 20 WHERE id = :i', i=espuma['id'])
    assert _estado(cliente, h, espuma['id']) == (5, 0, 20)


@pytest.mark.parametrize(
    ('tipo', 'usos', 'com_agendamento'),
    [
        ('entrada', 5, False),  # entrada e perda não têm usos
        ('perda', -5, False),
        ('ajuste', 3, False),  # ajuste com usos é o estorno de um atendimento
        ('ajuste', -3, True),
        ('saida_atendimento', 2, True),  # baixa é negativa
        ('saida_atendimento', 0, True),
    ],
)
def test_sinais_das_movimentacoes_em_usos(
    cliente, clinica, engine_app, engine_dono, tipo, usos, com_agendamento
):
    c = clinica
    espuma = _material(cliente, c.lt.h_admin)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: 1})
    with pytest.raises(IntegrityError, match='check constraint'):
        _no_banco(
            engine_app,
            c,
            'INSERT INTO movimentacoes_estoque (loja_id, material_id, tipo, quantidade, usos, agendamento_id, motivo)'
            " VALUES (:l, :m, :t, 1, :u, :a, 'x')",
            l=c.lt.loja.id,
            m=espuma['id'],
            t=tipo,
            u=usos,
            a=ag if com_agendamento else None,
        )


def test_o_banco_calcula_as_unidades(cliente, clinica, engine_app, engine_dono):
    """A quantidade enviada com usos é ignorada: o trigger calcula as unidades pelo contador."""
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    (ag,) = _confirmados(engine_dono, c, {po['id']: 1})
    sql = (
        'INSERT INTO movimentacoes_estoque (loja_id, material_id, tipo, quantidade, usos, agendamento_id)'
        " VALUES (:l, :m, 'saida_atendimento', -999, :u, :a) RETURNING quantidade"
    )
    assert _no_banco(engine_app, c, sql, l=c.lt.loja.id, m=po['id'], u=-4, a=ag) == 0
    assert _estado(cliente, h, po['id']) == (10, 4, 1)
    assert _no_banco(engine_app, c, sql, l=c.lt.loja.id, m=po['id'], u=-7, a=ag) == -2
    assert _estado(cliente, h, po['id']) == (8, 1, 4)


# --- Contagens de usos (MAT-14) ----------------------------------------------------------------------


def _mudar_usos(cliente, cab, material: dict, usos_por_unidade: int) -> None:
    corpo = {'nome': material['nome'], 'usos_por_unidade': usos_por_unidade}
    resposta = cliente.put(f'{MATERIAIS}/{material["id"]}', json=corpo, headers=cab)
    assert resposta.status_code == 200, resposta.json()


def _versoes(engine, material_id) -> tuple[int, list[tuple]]:
    """(contagem atual do material, [(tipo, usos, quantidade, usos_versao)] das movimentações em usos)."""
    with engine.connect() as conexao:
        atual = conexao.execute(
            text('SELECT usos_versao FROM materiais WHERE id = :i'), {'i': material_id}
        ).scalar()
        movimentos = conexao.execute(
            text(
                'SELECT tipo::text, usos, quantidade, usos_versao FROM movimentacoes_estoque'
                ' WHERE material_id = :i AND usos IS NOT NULL ORDER BY criado_em, id'
            ),
            {'i': material_id},
        ).all()
    return atual, [tuple(m) for m in movimentos]


def test_mudar_os_usos_e_reabrir_nao_cria_unidade(cliente, clinica, engine_dono):
    """Achado A1: 50 usos, 5 un, 10 barbas, muda para 2 usos, reabre as 10 -> continua 5 un e contagem 0."""
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    barbas = _confirmados(engine_dono, c, {espuma['id']: 1}, n=10)
    for ag in barbas:
        _pagar(cliente, c, ag)
    assert _estado(cliente, h, espuma['id']) == (5, 10, 40)
    _mudar_usos(cliente, h, espuma, 2)
    assert _estado(cliente, h, espuma['id']) == (5, 0, 2)
    for ag in barbas:
        _reabrir(cliente, c, ag)
        assert _estado(cliente, h, espuma['id']) == (5, 0, 2)
    atual, movimentos = _versoes(engine_dono, espuma['id'])
    assert atual == 2
    assert movimentos == [('saida_atendimento', -1, 0, 1)] * 10 + [('ajuste', 1, 0, 1)] * 10
    for ag in barbas:  # concluir de novo conta na contagem nova
        _pagar(cliente, c, ag)
    assert _estado(cliente, h, espuma['id']) == (0, 0, 2)


@pytest.mark.parametrize('novo', [3, 1])
def test_so_volta_a_unidade_que_saiu(cliente, clinica, engine_dono, novo):
    """O atendimento que fechou a unidade devolve exatamente 1 un; os outros não devolvem nada. Também com o
    material de volta a 1 uso por unidade (sugestão S1)."""
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    z, a, b = _confirmados(engine_dono, c, {po['id']: 3}, n=3)
    for ag in (z, a, b):
        _pagar(cliente, c, ag)  # Z: 3 usos; A: fecha a unidade (6 -> 1 un + 1); B: 4
    assert _estado(cliente, h, po['id']) == (9, 4, 1)
    _mudar_usos(cliente, h, po, novo)
    restantes = novo if novo > 1 else None
    assert _estado(cliente, h, po['id']) == (9, 0, restantes)
    _reabrir(cliente, c, z)
    _reabrir(cliente, c, b)
    assert _estado(cliente, h, po['id']) == (9, 0, restantes)
    _reabrir(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (10, 0, restantes)
    assert _uso_e_unidades(_movimentacoes(cliente, h, po['id']))[-3:] == [
        ('ajuste', 3, 0),
        ('ajuste', 3, 0),
        ('ajuste', 3, 1),
    ]


def test_unidade_ja_devolvida_na_contagem_atual_nao_volta_de_novo(cliente, clinica, engine_dono):
    """A fecha a unidade; reabrir Z (ainda na mesma contagem) já a devolve pela conta inversa. Depois de mudar
    os usos, reabrir A não devolve a mesma unidade outra vez: o limite é o que a contagem inteira tirou."""
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    z, a = _confirmados(engine_dono, c, {po['id']: 3}, n=2)
    _pagar(cliente, c, z)
    _pagar(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (9, 1, 4)
    _reabrir(cliente, c, z)  # 1 - 3 usos: a unidade volta e o contador fica com 3 (os de A)
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    _mudar_usos(cliente, h, po, 4)
    _reabrir(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (10, 0, 4)
    assert _uso_e_unidades(_movimentacoes(cliente, h, po['id']))[-1] == ('ajuste', 3, 0)


def test_estorno_nao_se_repete_entre_contagens(cliente, clinica, engine_dono):
    """Concluir, reabrir e concluir na contagem antiga; mudar os usos; reabrir; concluir e reabrir na nova."""
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    z, a = _confirmados(engine_dono, c, {po['id']: 3}, n=2)
    _pagar(cliente, c, z)
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    _pagar(cliente, c, a)  # A fecha a unidade
    assert _estado(cliente, h, po['id']) == (9, 1, 4)
    _reabrir(cliente, c, a)  # contagem atual: conta inversa
    assert _estado(cliente, h, po['id']) == (10, 3, 2)
    _pagar(cliente, c, a)
    assert _estado(cliente, h, po['id']) == (9, 1, 4)

    _mudar_usos(cliente, h, po, 4)
    assert _estado(cliente, h, po['id']) == (9, 0, 4)
    _reabrir(cliente, c, a)  # contagem anterior: volta a unidade que A tirou, o contador não muda
    assert _estado(cliente, h, po['id']) == (10, 0, 4)
    _pagar(cliente, c, a)  # contagem nova: 3 de 4 usos
    assert _estado(cliente, h, po['id']) == (10, 3, 1)
    _reabrir(cliente, c, a)  # só a baixa da contagem nova é estornada; a antiga já foi
    assert _estado(cliente, h, po['id']) == (10, 0, 4)
    _reabrir(cliente, c, z)  # Z não tirou unidade
    assert _estado(cliente, h, po['id']) == (10, 0, 4)

    atual, movimentos = _versoes(engine_dono, po['id'])
    assert atual == 2
    assert movimentos == [
        ('saida_atendimento', -3, 0, 1),  # Z
        ('saida_atendimento', -3, -1, 1),  # A
        ('ajuste', 3, 1, 1),  # A reaberto na contagem 1
        ('saida_atendimento', -3, -1, 1),  # A de novo
        ('ajuste', 3, 1, 1),  # A reaberto depois da mudança (contagem anterior)
        ('saida_atendimento', -3, 0, 2),  # A na contagem 2
        ('ajuste', 3, 0, 2),
        ('ajuste', 3, 0, 1),  # Z
    ]


def test_mesmo_rendimento_em_contagens_diferentes(cliente, clinica, engine_dono):
    """50 -> 2 -> 50: o número de usos volta a ser o mesmo, mas a contagem é outra."""
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    a, b, d = _confirmados(engine_dono, c, {espuma['id']: 1}, n=3)
    _pagar(cliente, c, a)
    _mudar_usos(cliente, h, espuma, 2)
    _pagar(cliente, c, b)
    _mudar_usos(cliente, h, espuma, 50)
    _pagar(cliente, c, d)
    assert _estado(cliente, h, espuma['id']) == (5, 1, 49)
    _reabrir(cliente, c, a)
    _reabrir(cliente, c, b)
    assert _estado(cliente, h, espuma['id']) == (5, 1, 49)  # o contador é só de D
    _reabrir(cliente, c, d)
    assert _estado(cliente, h, espuma['id']) == (5, 0, 50)
    assert _versoes(engine_dono, espuma['id'])[0] == 3


def test_contagem_nao_aparece_na_api(cliente, clinica, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    espuma = _material(cliente, h)
    (ag,) = _confirmados(engine_dono, c, {espuma['id']: 1})
    _pagar(cliente, c, ag)
    respostas = [
        cliente.get(f'{MATERIAIS}/{espuma["id"]}', headers=h).text,
        cliente.get(MATERIAIS, headers=h).text,
        cliente.get(f'{MATERIAIS}/{espuma["id"]}/movimentacoes', headers=h).text,
        cliente.get(f'{API}/agendamentos/{ag}', headers=h).text,
    ]
    assert not [r for r in respostas if 'usos_versao' in r]


def test_contagem_protegida_no_banco(cliente, clinica, engine_app, engine_dono):
    c, h = clinica, clinica.lt.h_admin
    po = _material(cliente, h, nome='Pó', usos_por_unidade=5, quantidade_inicial=10)
    z, a = _confirmados(engine_dono, c, {po['id']: 3}, n=2)
    _pagar(cliente, c, z)
    movimento = (
        'INSERT INTO movimentacoes_estoque (loja_id, material_id, tipo, quantidade, usos, usos_versao,'
        ' agendamento_id, motivo) VALUES (:l, :m, :t, :q, :u, :v, :a, :mo) RETURNING usos_versao'
    )

    def movimentar(tipo, quantidade, usos, versao, agendamento=None, motivo='x'):
        return _no_banco(
            engine_app,
            c,
            movimento,
            l=c.lt.loja.id,
            m=po['id'],
            t=tipo,
            q=quantidade,
            u=usos,
            v=versao,
            a=agendamento,
            mo=motivo,
        )

    with pytest.raises(DBAPIError, match='nova contagem de usos só começa quando mudam os usos por unidade'):
        _no_banco(engine_app, c, 'UPDATE materiais SET usos_versao = 2 WHERE id = :i', i=po['id'])
    with pytest.raises(DBAPIError, match='primeira contagem de usos do material é a de número 1'):
        _no_banco(
            engine_app,
            c,
            "INSERT INTO materiais (loja_id, nome, unidade, usos_por_unidade, usos_versao) VALUES (:l, 'X', 'un', 5, 2)",
            l=c.lt.loja.id,
        )
    with pytest.raises(DBAPIError, match='não podem ser alteradas'):
        _no_banco(engine_app, c, 'UPDATE movimentacoes_estoque SET usos_versao = 2 WHERE usos IS NOT NULL')
    with pytest.raises(DBAPIError, match='contagem de usos informada ainda não existe'):
        movimentar('ajuste', 0, 3, 2, agendamento=z)
    with pytest.raises(IntegrityError, match='ck_movimentacoes_estoque_usos_versao'):
        movimentar('entrada', 1, None, 1)  # contagem sem usos
    with pytest.raises(IntegrityError, match='ck_movimentacoes_estoque_usos_versao'):
        movimentar('ajuste', 0, 3, 0, agendamento=z)  # contagem 0 não existe
    # Usos sem contagem: o trigger sempre preenche; com ele desligado (só nesta transação), o CHECK recusa
    with (
        pytest.raises(IntegrityError, match='ck_movimentacoes_estoque_usos_versao'),
        sessao(engine_dono) as db,
    ):
        db.execute(text('ALTER TABLE movimentacoes_estoque DISABLE TRIGGER movimentacoes_estoque_usos'))
        db.execute(
            text(
                'INSERT INTO movimentacoes_estoque (loja_id, material_id, tipo, quantidade, usos, agendamento_id)'
                " VALUES (:l, :m, 'saida_atendimento', -1, -3, :a)"
            ),
            {'l': c.lt.loja.id, 'm': po['id'], 'a': a},
        )
    # A baixa grava a contagem atual, mesmo que outra seja enviada
    _mudar_usos(cliente, h, po, 4)
    assert movimentar('saida_atendimento', 0, -1, 1, agendamento=a, motivo=None) == 2
    # Mudar os usos direto no banco também abre uma nova contagem
    _no_banco(engine_app, c, 'UPDATE materiais SET usos_por_unidade = 6 WHERE id = :i', i=po['id'])
    assert _versoes(engine_dono, po['id'])[0] == 3
