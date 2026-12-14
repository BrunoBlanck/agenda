"""Como a loja chama os locais, em Configurações › Dados da loja (CFG-07, substitui a LOC-04).

GET/PUT /api/loja/configuracoes/rotulos-locais: leitura/escrita em Dados da loja (config_loja) e só com o
módulo Locais ligado. As rotas antigas (/api/loja/locais/rotulos) não existem mais.
"""

from app.main import app
from tests.fabricas import mudar_modulo, usuario_com

URL = '/api/loja/configuracoes/rotulos-locais'
SALAS = {'rotulo_local': 'Sala', 'rotulo_local_plural': 'Salas'}
MSG_MODULO = 'Este módulo não está ativo na sua loja.'
MSG_SEM_ACESSO = 'Você não tem permissão para acessar esta área.'
MSG_SO_LEITURA = 'Você só tem permissão de leitura aqui.'


def test_ver_e_definir_os_rotulos(cliente, lojas):
    a, _ = lojas
    padrao = cliente.get(URL, headers=a.h_admin)
    assert padrao.status_code == 200, padrao.json()
    corpo = padrao.json()
    assert (corpo['rotulo_local'], corpo['rotulo_local_plural']) == ('Local', 'Locais')
    assert {'criado_em', 'atualizado_em', 'atualizado_por', 'atualizado_por_nome'} <= set(corpo)

    novo = cliente.put(
        URL, json={'rotulo_local': ' Cadeira ', 'rotulo_local_plural': 'Cadeiras'}, headers=a.h_admin
    )
    assert novo.status_code == 200, novo.json()
    assert (novo.json()['rotulo_local'], novo.json()['rotulo_local_plural']) == ('Cadeira', 'Cadeiras')
    assert novo.json()['atualizado_por'] == str(a.admin.id)
    assert novo.json()['atualizado_por_nome'] == 'Admin'
    assert cliente.get(URL, headers=a.h_admin).json()['rotulo_local'] == 'Cadeira'
    # O menu de todos muda (GET /eu continua trazendo os rótulos, inclusive para quem não vê Dados da loja)
    eu = cliente.get('/api/loja/eu', headers=a.h_prof).json()
    assert (eu['loja']['rotulo_local'], eu['loja']['rotulo_local_plural']) == ('Cadeira', 'Cadeiras')

    no_limite = cliente.put(
        URL, json={'rotulo_local': 'x' * 40, 'rotulo_local_plural': 'y' * 40}, headers=a.h_admin
    )
    assert no_limite.status_code == 200


def test_dados_invalidos(cliente, lojas):
    a, _ = lojas
    for corpo, campo in (
        ({'rotulo_local': '', 'rotulo_local_plural': 'Salas'}, 'rotulo_local'),
        ({'rotulo_local': '   ', 'rotulo_local_plural': 'Salas'}, 'rotulo_local'),
        ({'rotulo_local': 'Sala', 'rotulo_local_plural': 'x' * 41}, 'rotulo_local_plural'),
        ({'rotulo_local': 'Sala'}, 'rotulo_local_plural'),
        ({'rotulo_local': None, 'rotulo_local_plural': 'Salas'}, 'rotulo_local'),
    ):
        resposta = cliente.put(URL, json=corpo, headers=a.h_admin)
        assert resposta.status_code == 422, corpo
        assert resposta.json()['detail'] == 'Verifique os dados informados.'
        assert [e['campo'] for e in resposta.json()['erros']] == [campo], corpo
    assert cliente.get(URL, headers=a.h_admin).json()['rotulo_local'] == 'Local'


def test_permissao_e_de_dados_da_loja(cliente, lojas, engine_dono):
    a, _ = lojas
    assert cliente.get(URL).json()['detail'] == 'Faça login para continuar.'
    assert cliente.put(URL, json=SALAS).status_code == 401

    leitor = usuario_com(engine_dono, a.loja, {'config_loja': 'leitura'})
    assert cliente.get(URL, headers=leitor).status_code == 200
    so_le = cliente.put(URL, json=SALAS, headers=leitor)
    assert (so_le.status_code, so_le.json()['detail']) == (403, MSG_SO_LEITURA)

    # Escrita em Locais não basta mais (CFG-07)
    de_locais = usuario_com(engine_dono, a.loja, {'locais': 'escrita'})
    for resposta in (cliente.get(URL, headers=de_locais), cliente.put(URL, json=SALAS, headers=de_locais)):
        assert (resposta.status_code, resposta.json()['detail']) == (403, MSG_SEM_ACESSO)
    # Recepção (leitura em Locais, nada em Dados da loja) também não
    assert cliente.get(URL, headers=a.h_recepcao).status_code == 403
    assert cliente.get(URL, headers=a.h_admin).json()['rotulo_local'] == 'Local'


def test_modulo_locais_desligado(cliente, lojas, engine_dono):
    a, _ = lojas
    leitor = usuario_com(engine_dono, a.loja, {'config_loja': 'leitura'})
    mudar_modulo(engine_dono, a.loja.id, 'locais', habilitado=False)
    for resposta in (
        cliente.get(URL, headers=a.h_admin),
        cliente.put(URL, json=SALAS, headers=a.h_admin),
        cliente.get(URL, headers=leitor),
    ):
        assert (resposta.status_code, resposta.json()['detail']) == (403, MSG_MODULO)
    # Dados da loja continua aberto; religar o módulo volta como estava
    assert cliente.get('/api/loja/configuracoes/loja', headers=a.h_admin).status_code == 200
    mudar_modulo(engine_dono, a.loja.id, 'locais', habilitado=True)
    assert cliente.put(URL, json=SALAS, headers=a.h_admin).status_code == 200


def test_rotas_antigas_nao_existem_mais(cliente, lojas):
    a, _ = lojas
    caminhos = set(app.openapi()['paths'])
    assert '/api/loja/locais/rotulos' not in caminhos
    assert URL in caminhos
    # "rotulos" cai em /locais/{local_id}, que exige um id
    assert cliente.get('/api/loja/locais/rotulos', headers=a.h_admin).status_code == 422
    assert cliente.put('/api/loja/locais/rotulos', json=SALAS, headers=a.h_admin).status_code == 422
    assert cliente.get(URL, headers=a.h_admin).json()['rotulo_local'] == 'Local'


def test_isolamento_entre_lojas(cliente, lojas):
    a, b = lojas
    assert cliente.put(URL, json=SALAS, headers=b.h_admin).status_code == 200
    assert cliente.get(URL, headers=a.h_admin).json()['rotulo_local'] == 'Local'
    assert cliente.get(URL, headers=b.h_admin).json()['rotulo_local'] == 'Sala'
    macas = {'rotulo_local': 'Maca', 'rotulo_local_plural': 'Macas'}
    assert cliente.put(URL, json=macas, headers=a.h_admin).status_code == 200
    assert cliente.get(URL, headers=b.h_admin).json()['rotulo_local'] == 'Sala'
