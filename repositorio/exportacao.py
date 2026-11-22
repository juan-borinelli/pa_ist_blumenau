"""UC07 · Exportar relatório de conformidade (só relatórios aprovados). Toda exportação vai para a auditoria."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.exportacao import LinhaParecer, LinhaResultado, gerar_xlsx
from repositorio import ErroNegocio, executar, todas_as_linhas
from repositorio.conferencia import FUSO, _data_local, dados_do_relatorio

LIMITE = 200  # relatórios por arquivo


def limites_do_periodo(inicio: date, fim: date) -> tuple[str, str]:
    """[início 00:00, fim + 1 dia 00:00) no fuso de São Paulo, em ISO 8601 com offset (o banco guarda em UTC)."""
    return (
        datetime.combine(inicio, time.min, FUSO).isoformat(),
        datetime.combine(fim + timedelta(days=1), time.min, FUSO).isoformat(),
    )


def aprovados(sb: Client, inicio: date, fim: date) -> list[dict[str, Any]]:
    """Aprovados no período, datas inclusivas pelo dia de São Paulo."""
    de, ate = limites_do_periodo(inicio, fim)
    return todas_as_linhas(
        lambda: (
            sb.table("relatorio")
            .select(
                "id_relatorio, parecer_conclusivo, aprovado_em, "
                "amostra(codigo_interno, codigo_externo, data_hora_coleta, ponto_coleta(nome_ponto, "
                "cliente(nome_reduzido, razao_social)))"
            )
            .eq("status_relatorio", "aprovado")
            .gte("aprovado_em", de)
            .lt("aprovado_em", ate)
            .order("aprovado_em", desc=True)
        )
    )


def _cliente(amostra: dict[str, Any]) -> tuple[str, str]:
    p = amostra.get("ponto_coleta") or {}
    c = p.get("cliente") or {}
    return c.get("nome_reduzido") or c.get("razao_social") or "", p.get("nome_ponto", "")


def _linhas(dados: dict[str, Any], aprovador: str) -> tuple[list[LinhaResultado], LinhaParecer]:
    rel, amostra = dados["relatorio"], dados["relatorio"]["amostra"]
    cliente, ponto = _cliente(amostra)
    coleta = _data_local(amostra["data_hora_coleta"])
    legs = dados["legislacoes"]
    av = {(a["id_resultado"], a["id_legislacao"]): a for a in dados["avaliacoes"]}
    resultados = []
    for r in dados["resultados"]:
        e = r["ensaio"]
        base = dict(
            amostra=amostra["codigo_interno"], codigo_externo=amostra["codigo_externo"], cliente=cliente, ponto=ponto,
            data_coleta=coleta, codigo_ensaio=e["codigo_ensaio"], ensaio=e["descricao_resumida"] or e["descricao"],
            resultado_original=r["resultado_original"], operador=r["operador_resultado"],
            valor_numerico=None if r["valor_numerico"] is None else Decimal(str(r["valor_numerico"])),
            unidade=(e.get("unidade_medida") or {}).get("sigla", ""),
        )  # fmt: skip
        avaliado = [lg for lg in legs if (r["id_resultado"], lg["id_legislacao"]) in av]
        if not avaliado:
            resultados.append(LinhaResultado(**base, legislacao=None, classe=None, vmp=None, situacao=None))
        for lg in avaliado:
            a = av[(r["id_resultado"], lg["id_legislacao"])]
            resultados.append(
                LinhaResultado(
                    **base,
                    legislacao=lg["legislacao"]["nome_legislacao"],
                    classe=(lg.get("classe_legislacao") or {}).get("nome_classe"),
                    vmp=(a.get("criterio_regulatorio") or {}).get("texto_vmp"),
                    situacao=a["status"],
                )
            )
    parecer = LinhaParecer(
        amostra["codigo_interno"], amostra["codigo_externo"], cliente, ponto, coleta,
        ", ".join(lg["legislacao"]["nome_legislacao"] for lg in legs), rel["parecer_conclusivo"],
        rel["parecer_final"] or rel["parecer_sugerido"] or "", aprovador, _data_local(rel["aprovado_em"]),
    )  # fmt: skip
    return resultados, parecer


def exportar(sb: Client, ids_relatorio: list[int]) -> bytes:
    """Monta o .xlsx e registra EXPORT na auditoria antes de entregar (sem registro, sem arquivo)."""
    exigir_permissao("relatorio.exportar")
    if not ids_relatorio:
        raise ErroNegocio("Selecione ao menos um relatório.")
    if len(ids_relatorio) > LIMITE:
        raise ErroNegocio(f"Exporte no máximo {LIMITE} relatórios por arquivo.")
    todos = [dados_do_relatorio(sb, i) for i in ids_relatorio]
    if any(d["relatorio"]["status_relatorio"] != "aprovado" for d in todos):
        raise ErroNegocio("Só relatórios aprovados podem ser exportados.")
    ids_aprovador = sorted({d["relatorio"]["aprovado_por"] for d in todos if d["relatorio"]["aprovado_por"]})
    nomes = {
        u["id_usuario"]: u["nome"]
        for u in sb.table("usuario").select("id_usuario, nome").in_("id_usuario", ids_aprovador).execute().data
    }
    resultados: list[LinhaResultado] = []
    pareceres: list[LinhaParecer] = []
    for d in todos:
        linhas, parecer = _linhas(d, nomes.get(d["relatorio"]["aprovado_por"], ""))
        resultados += linhas
        pareceres.append(parecer)
    conteudo = gerar_xlsx(resultados, pareceres)
    executar(
        sb.rpc(
            "registrar_evento",
            {
                "p_acao": "EXPORT",
                "p_entidade": "relatorio",
                "p_detalhe": f"{len(ids_relatorio)} relatório(s): {', '.join(map(str, ids_relatorio))}",
            },
        )
    )
    return conteudo
