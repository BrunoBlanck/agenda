import { useConsulta } from './api/useConsulta.js'
import { carregarAgenda } from './api/agenda.js'
import { enviarData } from './api/conversao.js'

/**
 * Agenda de um período (semana, grade do mês ou dia): GET /api/loja/agenda.
 * periodo: { inicio, fim (dayjs), funcionarioId?, status? (string[]; ausente ou vazio = todas) }.
 * A situação é filtrada no servidor (GET /agenda?status=...&status=..., AGE-31).
 * Quem só tem Minha agenda recebe só os próprios.
 * Retorna { soPropria, profissionais, agendamentos, jornadas, bloqueios, carregando, atualizando, erro, recarregar }.
 */
export function useAgenda({ inicio, fim, funcionarioId = null, status }) {
  const de = enviarData(inicio)
  const ate = enviarData(fim)
  // Ordenada e sem repetidos: a mesma seleção é a mesma chave (não busca de novo a cada renderização)
  const situacoes = Array.isArray(status) && status.length ? [...new Set(status)].sort() : null
  const consulta = useConsulta(
    (sinal) => carregarAgenda({ inicio: de, fim: ate, funcionarioId, status: situacoes ?? undefined }, sinal),
    ['agenda', de, ate, funcionarioId, situacoes],
    { ativo: !!(de && ate) },
  )
  const dados = consulta.dados
  return {
    soPropria: dados?.soPropria ?? false,
    profissionais: dados?.profissionais ?? [],
    agendamentos: dados?.agendamentos ?? [],
    jornadas: dados?.jornadas ?? [],
    bloqueios: dados?.bloqueios ?? [],
    carregando: consulta.carregando,
    atualizando: consulta.atualizando,
    erro: consulta.erro,
    recarregar: consulta.recarregar,
  }
}
