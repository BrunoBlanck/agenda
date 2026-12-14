import { useState } from 'react'
import { App, Button, DatePicker, Popconfirm, Select, Tooltip } from 'antd'
import { DeleteOutlined, DisconnectOutlined, EditOutlined, EyeOutlined, PlusOutlined } from '@ant-design/icons'
import { useAcesso } from '../data/useAcesso.js'
import { STATUS_EM_ABERTO, STATUS_FINAIS, useFiltrosAgenda, useListaAgendamentos } from '../data/useAgendamentos.js'
import { statusAgendamento } from '../data/dominio.js'
import { excluirAgendamento } from '../data/api/agendamentos.js'
import { enviarData } from '../data/api/conversao.js'
import { useTratarErro } from '../data/api/useTratarErro.js'
import { rotulosLocal } from '../data/locais.js'
import { dataBR, duracaoTexto, horaCurta } from '../utils/formatos.js'
import AgendamentoPainel from '../components/AgendamentoPainel.jsx'
import { SituacaoComPagamento } from '../components/PagamentoAtendimento.jsx'
import { usePainel } from '../components/base/usePainel.js'
import LocalInfo from '../components/LocalInfo.jsx'
import { localDe } from '../components/agenda/util.js'
import { EtiquetaStatus } from '../components/Etiquetas.jsx'
import Pagina from '../components/base/Pagina.jsx'
import Secao from '../components/base/Secao.jsx'
import BarraFiltros from '../components/base/BarraFiltros.jsx'
import Tabela from '../components/base/Tabela.jsx'
import EstadoVazio from '../components/base/EstadoVazio.jsx'

const rotuloOpcao = (item) => (item.ativo === false ? `${item.nome} (inativo)` : item.nome)

const opcoesSituacao = Object.entries(statusAgendamento).map(([value, s]) => ({ value, label: s.label }))
const mesmasSituacoes = (a, b) => a.length === b.length && a.every((s) => b.includes(s))

export default function Agendamentos() {
  const { agenda, moduloAtivo, loja } = useAcesso()
  const { message } = App.useApp()
  const tratarErro = useTratarErro()
  const [profissional, setProfissional] = useState(null)
  const [local, setLocal] = useState(null)
  const [periodo, setPeriodo] = useState(null)
  // Abre com as situações finais (AGE-30): os em aberto ficam na Agenda. Vazio = todas.
  const [situacoes, setSituacoes] = useState(STATUS_FINAIS)
  const [excluindoId, setExcluindoId] = useState(null)
  const painel = usePainel()

  const comLocais = moduloAtivo('locais')
  const rotulos = rotulosLocal(loja)
  const situacaoPadrao = mesmasSituacoes(situacoes, STATUS_FINAIS)
  const filtrando = !!(profissional || local || periodo) || !situacaoPadrao
  const filtros = useFiltrosAgenda({ ativo: agenda.verEquipe || comLocais })

  // Filtros e paginação no servidor (só os agendamentos que o usuário pode ver). Sem período, os mais
  // recentes primeiro (a página 1 não pode ser o começo do histórico); com período, em ordem de horário.
  const lista = useListaAgendamentos({
    funcionarioId: agenda.verEquipe ? (profissional ?? undefined) : undefined,
    localId: comLocais ? (local ?? undefined) : undefined,
    status: situacoes,
    inicio: periodo?.[0] ? enviarData(periodo[0]) : undefined,
    fim: periodo?.[1] ? enviarData(periodo[1]) : undefined,
    ordem: periodo ? 'asc' : 'desc',
  })

  const excluir = async (a) => {
    setExcluindoId(a.id)
    try {
      await excluirAgendamento(a.id)
      message.success('Agendamento excluído.')
      // Último da página: volta uma página (a lista vem de novo do servidor)
      if (lista.itens.length === 1 && lista.pagina > 1) lista.mudarPagina(lista.pagina - 1)
      else lista.recarregar()
    } catch (e) {
      tratarErro(e, { aoNaoEncontrado: lista.recarregar, aoConflito: lista.recarregar })
    } finally {
      setExcluindoId(null)
    }
  }

  const colunas = [
    { title: 'Data', dataIndex: 'data', cartao: 'subtitulo', render: dataBR },
    { title: 'Horário', dataIndex: 'hora', cartao: 'subtitulo', render: horaCurta },
    { title: 'Cliente', dataIndex: 'clienteNome', cartao: 'titulo', render: (nome) => <strong>{nome ?? '—'}</strong> },
    agenda.verEquipe && { title: 'Profissional', dataIndex: 'funcionarioNome', render: (nome) => nome ?? '—' },
    moduloAtivo('servicos') && { title: 'Serviço', dataIndex: 'servicoNome', render: (nome) => nome ?? '—' },
    comLocais && { title: rotulos.singular, key: 'local', render: (_, a) => <LocalInfo local={localDe(a)} /> },
    { title: 'Duração', dataIndex: 'duracao', align: 'right', render: duracaoTexto },
    {
      title: 'Situação',
      dataIndex: 'status',
      cartao: 'etiqueta',
      render: (s, a) => (s === 'concluido' && a.pagamento ? <SituacaoComPagamento agendamento={a} /> : <EtiquetaStatus status={s} />),
    },
    {
      title: <span className="sr-only">Ações</span>,
      key: 'acoes',
      width: 96,
      align: 'right',
      fixed: 'right',
      render: (_, a) => (
        <span className="acoes-linha">
          <Tooltip title={agenda.editar(a) ? 'Editar' : 'Ver'} rootClassName="dica-icone">
            <Button
              type="text"
              size="small"
              icon={agenda.editar(a) ? <EditOutlined /> : <EyeOutlined />}
              aria-label={agenda.editar(a) ? 'Editar' : 'Ver'}
              onClick={() => painel.abrir(a)}
            />
          </Tooltip>
          {/* Concluído não é excluído (AGE-21): os materiais já saíram do estoque */}
          {agenda.editar(a) && a.status !== 'concluido' && (
            <Popconfirm
              title="Excluir este agendamento?"
              description="Para registrar que o cliente desmarcou, prefira mudar a situação para Cancelado."
              okText="Excluir"
              okButtonProps={{ danger: true }}
              cancelText="Cancelar"
              onConfirm={() => excluir(a)}
            >
              <Tooltip title="Excluir" rootClassName="dica-icone">
                <Button
                  type="text"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  loading={excluindoId === a.id}
                  aria-label="Excluir"
                />
              </Tooltip>
            </Popconfirm>
          )}
        </span>
      ),
    },
  ].filter(Boolean)

  // Limpar volta ao padrão da tela (as três finais), não a "todas"
  const limpar = () => {
    setProfissional(null)
    setLocal(null)
    setPeriodo(null)
    setSituacoes(STATUS_FINAIS)
  }

  const outrosFiltros = !!(profissional || local || periodo)
  const vazio = lista.erro ? (
    <EstadoVazio
      icone={<DisconnectOutlined />}
      titulo="Não foi possível carregar os agendamentos"
      descricao={lista.erro.mensagem}
      acao={<Button onClick={lista.recarregar}>Tentar de novo</Button>}
    />
  ) : !outrosFiltros && situacoes.length === 0 ? (
    <EstadoVazio
      titulo="Nenhum agendamento ainda"
      acao={agenda.criar && <Button onClick={() => painel.abrir({})}>Agendar horário</Button>}
    />
  ) : !filtrando ? (
    <EstadoVazio
      compacto
      titulo="Nenhum atendimento finalizado ainda"
      descricao="Concluídos, cancelados e faltas aparecem aqui. Os em aberto estão na Agenda."
      acao={<Button onClick={() => setSituacoes([])}>Ver todas as situações</Button>}
    />
  ) : (
    <EstadoVazio compacto titulo="Nenhum agendamento com esses filtros" acao={<Button onClick={limpar}>Limpar filtros</Button>} />
  )

  // Salvo pelo painel numa situação fora do filtro: a linha não aparece na lista, então avisa onde está
  const avisoSalvo = (a) => {
    if (!situacoes.length || !a?.status || situacoes.includes(a.status)) return null
    return STATUS_EM_ABERTO.includes(a.status)
      ? 'Agendamento salvo. Ele está na Agenda: esta lista mostra só as situações do filtro.'
      : 'Agendamento salvo. Ele não aparece nesta lista: a situação dele está fora do filtro.'
  }

  return (
    <Pagina
      titulo="Agendamentos"
      descricao="Atendimentos concluídos, cancelados e faltas. Os em aberto ficam na Agenda; mude a situação para ver todos."
      acoes={
        agenda.criar && (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => painel.abrir({})}>
            Agendar
          </Button>
        )
      }
    >
      <Secao rente>
        <BarraFiltros acoes={filtrando && <Button type="link" onClick={limpar}>Limpar filtros</Button>}>
          {agenda.verEquipe && (
            <Select
              allowClear
              placeholder="Todos os profissionais"
              aria-label="Profissional"
              value={profissional}
              onChange={(id) => setProfissional(id ?? null)}
              loading={filtros.carregando}
              notFoundContent={filtros.erro ? filtros.erro.mensagem : undefined}
              showSearch={{ optionFilterProp: 'label' }}
              options={filtros.profissionais.map((f) => ({ value: f.id, label: rotuloOpcao(f) }))}
            />
          )}
          {comLocais && (
            <Select
              allowClear
              placeholder={`Qualquer ${rotulos.singular.toLowerCase()}`}
              aria-label={rotulos.singular}
              value={local}
              onChange={(id) => setLocal(id ?? null)}
              loading={filtros.carregando}
              notFoundContent={filtros.erro ? filtros.erro.mensagem : undefined}
              options={(filtros.locais ?? []).map((l) => ({ value: l.id, label: rotuloOpcao(l) }))}
            />
          )}
          <Select
            mode="multiple"
            allowClear
            className="filtro-situacao"
            placeholder="Todas as situações"
            aria-label="Situação"
            value={situacoes}
            onChange={setSituacoes}
            maxTagCount="responsive"
            showSearch={false}
            options={opcoesSituacao}
          />
          <DatePicker.RangePicker
            className="busca"
            format="DD/MM/YYYY"
            placeholder={['De', 'Até']}
            value={periodo}
            onChange={setPeriodo}
          />
        </BarraFiltros>
        <Tabela
          columns={colunas}
          dataSource={lista.itens}
          loading={lista.atualizando}
          scroll={{ x: 1100 }}
          destaqueId={painel.destaqueId}
          pagination={{
            current: lista.pagina,
            pageSize: lista.porPagina,
            total: lista.total,
            onChange: lista.mudarPagina,
            showSizeChanger: false,
            hideOnSinglePage: true,
          }}
          vazio={vazio}
        />
      </Secao>
      <AgendamentoPainel
        open={painel.aberto}
        agendamento={painel.registro?.id ? painel.registro : null}
        onClose={painel.fechar}
        onSalvo={lista.recarregar}
        avisoSalvo={avisoSalvo}
      />
    </Pagina>
  )
}
