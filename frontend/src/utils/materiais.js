// Quantidade de material em unidades (un, cx...) ou em usos (MAT-09, MAT-10).
// Sem o campo vindo da API, o material vale 1 uso por unidade: tudo como antes.

const numero = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 })

export const formatarNumero = (n) => numero.format(n)

/** Quantos usos uma unidade rende (1 = contado em unidades). */
export const usosPorUnidade = (material) => {
  const n = Number(material?.usosPorUnidade)
  return Number.isInteger(n) && n >= 1 ? n : 1
}

/** A quantidade por atendimento deste material é contada em usos? */
export const contaUsos = (material) => usosPorUnidade(material) > 1

/** "uso" ou "usos" (abaixo de 2 é singular: "1 uso", "−1 uso"). */
export const palavraUsos = (n) => (n !== 0 && Math.abs(n) < 2 ? 'uso' : 'usos')

/** Sufixo do campo de quantidade: a unidade ou uso/usos. */
export const sufixoQuantidade = (material, quantidade) =>
  contaUsos(material) ? palavraUsos(Number(quantidade) || 0) : material?.unidade || undefined

/** "1 uso", "3 usos", "2 un", "0,5 cx". */
export function quantidadeMaterial(quantidade, material) {
  if (quantidade == null || !Number.isFinite(Number(quantidade))) return '—'
  const q = Number(quantidade)
  return contaUsos(material)
    ? `${numero.format(q)} ${palavraUsos(q)}`
    : `${numero.format(q)} ${material?.unidade ?? ''}`.trim()
}

/**
 * Regra do campo de quantidade: em usos, só inteiro (MAT-10). ignorar = true quando a lista não vai
 * ser enviada (quantidade fracionada antiga, de antes de o material ter usos, não trava o resto do formulário).
 */
export const regraQuantidadeInteira = (material, ignorar = false) => ({
  validator: (_, q) =>
    !ignorar && contaUsos(material) && q != null && !Number.isInteger(Number(q))
      ? Promise.reject(new Error('Este material é contado em usos: informe um número inteiro.'))
      : Promise.resolve(),
})
