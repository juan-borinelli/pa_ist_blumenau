"""UC04 · Consultar amostras, resultados, alertas e parecer (todos os cargos)."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from supabase import Client

from repositorio import em_blocos
from repositorio.conferencia import FUSO, dados_do_relatorio

LIMITE = 500
SITUACOES = ("importada", "em_conferencia", "conferida", "aprovada", "cancelada")


def termo_de_codigo(texto: str) -> str | None:
    """Só os caracteres de um código de amostra ('118420/2025', '39851.BNU.2025'); o resto é descartado."""
    limpo = re.sub(r"[^0-9A-Za-z/.\-]", "", texto or "")[:40]
    return limpo or None


def buscar(
    sb: Client,
    *,
    codigo: str | None = None,
    id_ponto: int | None = None,
    ids_ponto_do_cliente: list[int] | None = None,
    inicio: date | None = None,
    fim: date | None = None,
    situacoes: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Até LIMITE amostras, as mais recentes primeiro. Filtros só por métodos parametrizados (eq, ilike, in_)."""
    q = sb.table("amostra").select(
        "id_amostra, codigo_interno, codigo_externo, data_hora_coleta, status_amostra, id_lote, "
        "ponto_coleta(id_ponto_coleta, nome_ponto, cliente(nome_reduzido, razao_social))"
    )
    if termo := termo_de_codigo(codigo or ""):
        q = q.ilike("codigo_interno", f"%{termo}%")
    if id_ponto is not None:
        q = q.eq("id_ponto_coleta", id_ponto)
    elif ids_ponto_do_cliente is not None:
        if not ids_ponto_do_cliente:
            return []
        q = q.in_("id_ponto_coleta", ids_ponto_do_cliente)
    if inicio:
        q = q.gte("data_hora_coleta", datetime.combine(inicio, time.min, FUSO).isoformat())
    if fim:
        q = q.lt("data_hora_coleta", datetime.combine(fim + timedelta(days=1), time.min, FUSO).isoformat())
    if situacoes:
        q = q.in_("status_amostra", [s for s in situacoes if s in SITUACOES])
    return q.order("data_hora_coleta", desc=True, nullsfirst=False).limit(LIMITE).execute().data


def detalhe(sb: Client, id_amostra: int) -> dict[str, Any]:
    """Resultados da amostra e, se houver relatório (não cancelado), avaliações, parecer e alertas."""
    relatorios = (
        sb.table("relatorio")
        .select("id_relatorio")
        .eq("id_amostra", id_amostra)
        .neq("status_relatorio", "cancelado")
        .execute()
        .data
    )
    if relatorios:
        dados = dados_do_relatorio(sb, relatorios[0]["id_relatorio"])
    else:
        resultados = (
            sb.table("resultado_ensaio")
            .select(
                "id_resultado, resultado_original, status_resultado, "
                "ensaio(codigo_ensaio, descricao, descricao_resumida, unidade_medida(sigla))"
            )
            .eq("id_amostra", id_amostra)
            .order("id_resultado")
            .execute()
            .data
        )
        dados = {"relatorio": None, "legislacoes": [], "resultados": resultados, "avaliacoes": []}
    ids = [str(r["id_resultado"]) for r in dados["resultados"]]
    alertas: list[dict[str, Any]] = []
    for bloco in em_blocos(ids):
        alertas += (
            sb.table("alerta_desvio")
            .select("id_resultado, regra, n_historico, media, desvio_padrao, limite_alerta, valor, status_alerta")
            .in_("id_resultado", list(bloco))
            .execute()
            .data
        )
    dados["alertas"] = alertas
    return dados
