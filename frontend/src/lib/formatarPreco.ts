export function formatarPreco(valor: number | string | null | undefined): string {
    const n = Number(valor)
    const seguro = isNaN(n) ? 0 : n
    return seguro.toLocaleString('pt-PT', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' €'
}
