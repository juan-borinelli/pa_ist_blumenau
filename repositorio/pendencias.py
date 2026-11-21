"""UC03 · Lotes aguardando liberação, painel de vínculo e pendências."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.cadastros import ColetaComCoordenada, pendencias_de_coordenada
from pipeline.coordenadas import Coordenada
from pipeline.vinculo import normalizar_texto_ponto
from repositorio import executar, todas_as_linhas

log = logging.getLogger("ist")


def lotes_aguardando(sb: Client) -> list[dict[str, Any]]:
    return (
        sb.table("lote_importacao")
        .select(
            "id_lote, nome_arquivo, layout, qtd_amostras, qtd_resultados, criado_em, id_usuario, "
            "usuario!lote_importacao_id_usuario_fkey(nome)"
        )
        .eq("status_lote", "aguardando_liberacao")
        .order("id_lote", desc=True)
        .execute()
        .data
    )


def amostras_do_lote(sb: Client, id_lote: int) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("amostra")
            .select(
                "id_amostra, codigo_interno, codigo_externo, descricao_ponto_origem, data_hora_coleta, status_amostra, "
                "id_ponto_coleta, vinculo_tipo, ponto_coleta(nome_ponto, cliente(nome_reduzido, razao_social))"
            )
            .eq("id_lote", id_lote)
            .order("codigo_interno")
        )
    )


def pendencias_do_lote(sb: Client, id_lote: int) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("pendencia_importacao")
            .select("id_pendencia, tipo, bloqueante, nivel_resolucao, mensagem, valor_original, id_amostra, resolvida")
            .eq("id_lote", id_lote)
            .eq("resolvida", False)
            .order("id_pendencia")
        )
    )


def pontos_ativos(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("ponto_coleta")
            .select(
                "id_ponto_coleta, codigo_ponto, nome_ponto, cidade, cliente(id_cliente, nome_reduzido, razao_social)"
            )
            .eq("ativo", True)
            .order("id_ponto_coleta")
        )
    )


def aliases_ponto(sb: Client) -> dict[str, int]:
    linhas = todas_as_linhas(
        lambda: sb.table("ponto_alias").select("texto_normalizado, id_ponto_coleta").order("texto_normalizado")
    )
    return {a["texto_normalizado"]: a["id_ponto_coleta"] for a in linhas}


def vincular(sb: Client, amostras: list[dict[str, Any]], id_ponto: int, tipo: str) -> tuple[int, int | None]:
    """Vincula ao ponto (resolve amostra_sem_ponto), ensina o ponto_alias e confere a coordenada (problema 3).

    Devolve (amostras vinculadas, pendências de coordenada criadas). A conferência da coordenada não desfaz o
    vínculo se falhar: devolve None e o erro fica no log.
    """
    exigir_permissao("lote.importar")
    if tipo not in ("manual", "sugestao_confirmada"):
        raise ValueError(tipo)
    ids = [a["id_amostra"] for a in amostras]
    qtd = executar(sb.rpc("vincular_amostras", {"p_ids": ids, "p_id_ponto": id_ponto, "p_tipo": tipo})).data
    textos = sorted({t for a in amostras if (t := normalizar_texto_ponto(a.get("descricao_ponto_origem")))})
    if textos:
        executar(sb.rpc("registrar_alias_ponto", {"p_textos": textos, "p_id_ponto": id_ponto}))
    try:
        return qtd, _conferir_coordenadas(sb, ids, id_ponto)
    except Exception:
        log.exception("falha ao conferir coordenadas do vínculo ponto=%s", id_ponto)
        return qtd, None


def _conferir_coordenadas(sb: Client, ids_amostra: list[int], id_ponto: int) -> int:
    """Compara amostra.coordenada_coleta com o ponto, gera coordenada_divergente e apaga a coordenada da amostra."""
    amostras = (
        sb.table("amostra")
        .select("id_amostra, id_lote, codigo_interno, coordenada_coleta")
        .in_("id_amostra", ids_amostra)
        .not_.is_("coordenada_coleta", "null")
        .execute()
        .data
    )
    if not amostras:
        return 0
    ids = [a["id_amostra"] for a in amostras]
    ja_abertas = {
        x["id_amostra"]
        for x in sb.table("pendencia_importacao")
        .select("id_amostra")
        .in_("id_amostra", ids)
        .eq("tipo", "coordenada_divergente")
        .eq("resolvida", False)
        .execute()
        .data
    }
    ponto = sb.table("ponto_coleta").select("nome_ponto, latitude, longitude").eq("id_ponto_coleta", id_ponto).execute()
    p = ponto.data[0]
    coord_ponto = (
        Coordenada(Decimal(str(p["latitude"])), Decimal(str(p["longitude"])))
        if p["latitude"] is not None and p["longitude"] is not None
        else None
    )
    tolerancia = float(sb.rpc("config", {"p_chave": "coordenada_tolerancia_m"}).execute().data or 100)
    coletas = [
        ColetaComCoordenada(a["id_lote"], a["id_amostra"], a["codigo_interno"], a["coordenada_coleta"])
        for a in amostras
        if a["id_amostra"] not in ja_abertas
    ]
    novas = pendencias_de_coordenada(coletas, coord_ponto, tolerancia, p["nome_ponto"])
    if novas:
        executar(sb.table("pendencia_importacao").insert(novas))
    # minimização (LGPD): depois de comparar, a coordenada só fica na pendência (se divergiu) e no ponto
    executar(sb.table("amostra").update({"coordenada_coleta": None}).in_("id_amostra", ids))
    return len(novas)


def resolver(sb: Client, id_pendencia: int, resolucao: str) -> None:
    exigir_permissao("lote.importar")
    executar(sb.rpc("resolver_pendencia", {"p_id_pendencia": id_pendencia, "p_resolucao": resolucao.strip()}))


def cancelar_lote(sb: Client, id_lote: int) -> None:
    """O trigger fn_lote_regras confere: só quem importou ou um coordenador."""
    exigir_permissao("lote.importar")
    executar(sb.table("lote_importacao").update({"status_lote": "cancelado"}).eq("id_lote", id_lote))
