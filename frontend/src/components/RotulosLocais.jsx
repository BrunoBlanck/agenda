import { useState } from 'react'
import { App, Button, Form, Input, Skeleton } from 'antd'
import Secao from './base/Secao.jsx'
import EstadoVazio from './base/EstadoVazio.jsx'
import { useRotulosLocal } from '../data/useLocais.js'
import { MAPA_ERROS_ROTULOS } from '../data/api/locais.js'
import { useTratarErro } from '../data/api/useTratarErro.js'

// Como a loja chama os locais (CFG-07): fica em Configurações > Dados da loja, só com o módulo Locais.
// Muda o menu e os textos do painel (salvar recarrega a sessão).
export default function RotulosLocais({ somenteLeitura }) {
  const [form] = Form.useForm()
  const { message } = App.useApp()
  const tratarErro = useTratarErro()
  const { rotulos, carregando, erro, recarregar, salvar } = useRotulosLocal()
  const [salvando, setSalvando] = useState(false)

  const enviar = async (v) => {
    setSalvando(true)
    try {
      await salvar(v)
      message.success('Nome dos locais salvo.')
    } catch (e) {
      tratarErro(e, { form, mapa: MAPA_ERROS_ROTULOS })
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Secao
      titulo="Como a loja chama os locais"
      descricao="Muda o nome no menu e nos formulários. Ex.: Sala (escola), Cadeira (barbearia), Maca (estética), Consultório (clínica)."
    >
      {carregando ? (
        <div className="rotulos-locais-carregando" aria-busy="true" aria-label="Carregando">
          <Skeleton.Input active />
          <Skeleton.Input active />
        </div>
      ) : erro && !rotulos ? (
        <EstadoVazio
          compacto
          titulo="Não foi possível carregar o nome dos locais"
          descricao={erro.mensagem}
          acao={<Button onClick={recarregar}>Tentar de novo</Button>}
        />
      ) : (
        <Form
          // Recria o formulário quando os valores salvos mudam (depois de salvar ou recarregar)
          key={rotulos?.atualizadoEm ?? 'rotulos'}
          form={form}
          layout="inline"
          initialValues={{ singular: rotulos?.singular, plural: rotulos?.plural }}
          disabled={somenteLeitura || salvando}
          onFinish={enviar}
          colon={false}
          className="form-em-linha"
        >
          <Form.Item name="singular" label="Um" rules={[{ required: true, whitespace: true, message: 'Informe o singular' }]}>
            <Input placeholder="Sala" maxLength={40} />
          </Form.Item>
          <Form.Item name="plural" label="Vários" rules={[{ required: true, whitespace: true, message: 'Informe o plural' }]}>
            <Input placeholder="Salas" maxLength={40} />
          </Form.Item>
          {!somenteLeitura && (
            <Button htmlType="submit" loading={salvando}>
              Salvar nome
            </Button>
          )}
        </Form>
      )}
    </Secao>
  )
}
