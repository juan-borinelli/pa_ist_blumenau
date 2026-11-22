"""UC14 · Consultar trilha de auditoria (somente leitura; a RLS exige auditoria.ver)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.auditoria import exportacoes_dos_relatorios
from repositorio import ErroNegocio, em_blocos, todas_as_linhas
from repositorio.exportacao import limites_do_periodo

LIMITE = 500  # linhas na tela; acima disso, pedir filtro
COLUNAS = "id_auditoria, quando, id_usuario, acao, entidade, id_entidade, antes, depois, detalhe"


@dataclass(frozen=True)
class Filtros:
    inicio: date
    fim: date
    id_usuario: str | None = None
    entidade: str | None = None
    codigo_amostra: str | None = None


def usuarios(sb: Client) -> dict[str, str]:
    linhas = todas_as_linhas(lambda: sb.table("usuario").select("id_usuario, nome").order("nome"))
    return {u["id_usuario"]: u["nome"] for u in linhas}


def alvos_da_amostra(sb: Client, codigo: str) -> dict[str, list[str]]:
    """Registros ligados à amostra: ela, o lote, resultados, relatórios, pendências e alertas (ids como texto)."""
    achadas = sb.table("amostra").select("id_amostra, id_lote").eq("codigo_interno", codigo.strip()).execute().data
    if not achadas:
        raise ErroNegocio(f"Amostra {codigo.strip()} não encontrada.")
    ids_amostra = [a["id_amostra"] for a in achadas]

    def ids(tabela: str, coluna: str, filtro: str, valores: list[Any]) -> list[int]:
        if not valores:
            return []
        return [x[coluna] for x in sb.table(tabela).select(coluna).in_(filtro, valores).execute().data]

    resultados = ids("resultado_ensaio", "id_resultado", "id_amostra", ids_amostra)
    alvos = {
        "amostra": ids_amostra,
        "lote_importacao": sorted({a["id_lote"] for a in achadas}),
        "resultado_ensaio": resultados,
        "relatorio": ids("relatorio", "id_relatorio", "id_amostra", ids_amostra),
        "pendencia_importacao": ids("pendencia_importacao", "id_pendencia", "id_amostra", ids_amostra),
        "alerta_desvio": ids("alerta_desvio", "id_alerta", "id_resultado", resultados),
    }
    return {entidade: [str(i) for i in v] for entidade, v in alvos.items() if v}


def buscar(sb: Client, f: Filtros) -> tuple[list[dict[str, Any]], bool]:
    """Linhas do mais novo para o mais velho, no máximo LIMITE. O bool diz se havia mais."""
    exigir_permissao("auditoria.ver")
    if f.inicio > f.fim:
        raise ErroNegocio("A data inicial é depois da final.")
    de, ate = limites_do_periodo(f.inicio, f.fim)

    def base() -> Any:
        q = sb.table("auditoria").select(COLUNAS).gte("quando", de).lt("quando", ate)
        if f.id_usuario:
            q = q.eq("id_usuario", f.id_usuario)
        return q

    def ordenar(q: Any) -> Any:
        return q.order("quando", desc=True).order("id_auditoria", desc=True).limit(LIMITE + 1)

    if not f.codigo_amostra:
        q = base()
        if f.entidade:
            q = q.eq("entidade", f.entidade)
        linhas = ordenar(q).execute().data
        return linhas[:LIMITE], len(linhas) > LIMITE

    alvos = alvos_da_amostra(sb, f.codigo_amostra)
    linhas = []
    for entidade, ids in alvos.items():
        if f.entidade and entidade != f.entidade:
            continue
        for bloco in em_blocos(ids):
            linhas += ordenar(base().eq("entidade", entidade).in_("id_entidade", list(bloco))).execute().data
    if relatorios := alvos.get("relatorio"):
        if not f.entidade or f.entidade == "relatorio":
            exports = ordenar(base().eq("acao", "EXPORT")).execute().data
            linhas += exportacoes_dos_relatorios(exports, {int(i) for i in relatorios})
    linhas.sort(key=lambda x: (x["quando"], x["id_auditoria"]), reverse=True)
    return linhas[:LIMITE], len(linhas) > LIMITE
