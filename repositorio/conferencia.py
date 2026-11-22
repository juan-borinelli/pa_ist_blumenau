"""UC05 + UC06 · Liberação do lote, avaliação dos relatórios e conferência."""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from supabase import Client

from login import exigir_permissao
from pipeline.avaliacao import (
    AmostraParaAvaliar,
    LegislacaoAplicada,
    RelatorioAvaliado,
    ResultadoParaAvaliar,
    avaliar_relatorio,
)
from pipeline.conformidade import Criterio
from pipeline.unidades import CatalogoUnidades
from repositorio import ErroNegocio, em_blocos, executar, todas_as_linhas

log = logging.getLogger("ist")
FUSO = ZoneInfo("America/Sao_Paulo")


def _dec(v: object) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _data_local(v: str | None) -> date | None:
    """timestamptz do banco -> data em São Paulo (a vigência é por dia)."""
    return None if not v else datetime.fromisoformat(v).astimezone(FUSO).date()


# ---------------- UC05 · liberação ----------------
def amostras_incompletas(sb: Client, ids_amostra: list[int]) -> set[int]:
    """Amostras com resultado sem valor ou não reconhecido: não entram em conferência (resposta do IST)."""
    incompletas: set[int] = set()
    for bloco in em_blocos([str(i) for i in ids_amostra]):
        linhas = (
            sb.table("resultado_ensaio")
            .select("id_amostra")
            .in_("id_amostra", list(bloco))
            .in_("status_resultado", ["sem_resultado", "nao_reconhecido"])
            .execute()
            .data
        )
        incompletas |= {linha["id_amostra"] for linha in linhas}
    return incompletas


def liberar(sb: Client, id_lote: int) -> tuple[int, list[int]]:
    """Libera (cria os relatórios e aplica as legislações padrão) e avalia cada relatório.

    Devolve (relatórios criados, relatórios cuja avaliação falhou). A falha não desfaz a liberação: o relatório
    fica em conferência e o coordenador usa "Reavaliar".
    """
    exigir_permissao("lote.liberar")
    criados = executar(sb.rpc("liberar_lote", {"p_id_lote": id_lote})).data or []
    falhas = []
    for r in criados:
        try:
            avaliar_e_gravar(sb, r["id_relatorio"])
        except Exception:
            log.exception("falha ao avaliar relatorio=%s lote=%s", r["id_relatorio"], id_lote)
            falhas.append(r["id_relatorio"])
    return len(criados), falhas


def rejeitar(sb: Client, id_lote: int, motivo: str) -> None:
    exigir_permissao("lote.liberar")
    if not motivo.strip():
        raise ErroNegocio("Informe o motivo da rejeição (o técnico vê esse texto).")
    executar(
        sb.table("lote_importacao")
        .update({"status_lote": "rejeitado", "motivo_rejeicao": motivo.strip()[:500]})
        .eq("id_lote", id_lote)
    )


# ---------------- UC06 · conferência ----------------
def relatorios_em_conferencia(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("relatorio")
            .select(
                "id_relatorio, parecer_conclusivo, criado_em, "
                "amostra(id_amostra, codigo_interno, codigo_externo, data_hora_coleta, id_lote, "
                "ponto_coleta(nome_ponto, cliente(nome_reduzido, razao_social)))"
            )
            .eq("status_relatorio", "em_conferencia")
            .order("id_relatorio")
        )
    )


def relatorios_conferidos(sb: Client) -> list[dict[str, Any]]:
    """Encaminhados para aprovação (UC11), para o coordenador ver onde foram parar."""
    return todas_as_linhas(
        lambda: (
            sb.table("relatorio")
            .select(
                "id_relatorio, parecer_conclusivo, conferido_em, usuario!relatorio_conferido_por_fkey(nome), "
                "amostra(codigo_interno, ponto_coleta(nome_ponto, cliente(nome_reduzido, razao_social)))"
            )
            .eq("status_relatorio", "conferido")
            .order("conferido_em", desc=True)
        )
    )


def dados_do_relatorio(sb: Client, id_relatorio: int) -> dict[str, Any]:
    """Tudo o que a conferência mostra e a avaliação precisa, de uma vez."""
    rel = (
        sb.table("relatorio")
        .select(
            "id_relatorio, status_relatorio, parecer_sugerido, parecer_conclusivo, parecer_final, diagnostico, "
            "recomendacao, sugestao, observacao_devolucao, conferido_por, conferido_em, aprovado_por, aprovado_em, "
            "id_amostra, "
            "amostra(codigo_interno, codigo_externo, data_hora_coleta, data_conclusao, id_origem, "
            "id_ponto_coleta, origem_amostra(id_matriz, descricao), "
            "ponto_coleta(nome_ponto, cliente(nome_reduzido, razao_social)))"
        )
        .eq("id_relatorio", id_relatorio)
        .execute()
        .data
    )
    if not rel:
        raise ErroNegocio(f"Relatório {id_relatorio} não encontrado.")
    rel = rel[0]
    legislacoes = (
        sb.table("relatorio_legislacao")
        .select("ordem, id_legislacao, id_classe, legislacao(nome_legislacao), classe_legislacao(nome_classe)")
        .eq("id_relatorio", id_relatorio)
        .order("ordem")
        .execute()
        .data
    )
    resultados = todas_as_linhas(
        lambda: (
            sb.table("resultado_ensaio")
            .select(
                "id_resultado, id_ensaio, resultado_original, operador_resultado, valor_numerico, valor_texto, "
                "id_unidade, status_resultado, ensaio(codigo_ensaio, descricao, descricao_resumida, "
                "avalia_conformidade, id_unidade, analito, unidade_medida(sigla))"
            )
            .eq("id_amostra", rel["id_amostra"])
            .order("id_resultado")
        )
    )
    avaliacoes = todas_as_linhas(
        lambda: (
            sb.table("avaliacao_conformidade")
            .select("id_resultado, id_legislacao, status, motivo, id_criterio, criterio_regulatorio(texto_vmp)")
            .eq("id_relatorio", id_relatorio)
            .order("id_avaliacao")
        )
    )
    return {
        "relatorio": rel,
        "legislacoes": legislacoes,
        "resultados": resultados,
        "avaliacoes": avaliacoes,
        "alertas": alertas_dos_resultados(sb, [r["id_resultado"] for r in resultados]),
    }


def alertas_dos_resultados(sb: Client, ids_resultado: list[int]) -> list[dict[str, Any]]:
    alertas: list[dict[str, Any]] = []
    for bloco in em_blocos([str(i) for i in ids_resultado]):
        alertas += (
            sb.table("alerta_desvio")
            .select(
                "id_alerta, id_resultado, regra, n_historico, media, desvio_padrao, limite_alerta, valor, "
                "status_alerta, observacao, ciente_em"
            )
            .in_("id_resultado", list(bloco))
            .order("id_alerta")
            .execute()
            .data
        )
    return alertas


def _criterios(sb: Client, ids_legislacao: list[int], ids_ensaio: list[int]) -> list[Criterio]:
    if not ids_legislacao or not ids_ensaio:
        return []
    linhas: list[dict[str, Any]] = []
    for bloco in em_blocos([str(i) for i in ids_ensaio]):
        linhas += (
            sb.table("criterio_regulatorio")
            .select(
                "id_criterio, id_legislacao, id_classe, id_ensaio, id_matriz, id_origem, id_unidade, tipo_limite, "
                "valor_min_permitido, min_estrito, valor_max_permitido, max_estrito, valor_qualitativo, "
                "vigencia_inicio, vigencia_fim, ativo"
            )
            .in_("id_legislacao", ids_legislacao)
            .in_("id_ensaio", list(bloco))
            .execute()
            .data
        )
    return [
        Criterio(
            c["id_criterio"],
            c["id_legislacao"],
            c["id_classe"],
            c["id_ensaio"],
            c["id_matriz"],
            c["id_origem"],
            c["id_unidade"],
            c["tipo_limite"],
            _dec(c["valor_min_permitido"]),
            c["min_estrito"],
            _dec(c["valor_max_permitido"]),
            c["max_estrito"],
            c["valor_qualitativo"],
            date.fromisoformat(c["vigencia_inicio"]),
            date.fromisoformat(c["vigencia_fim"]) if c["vigencia_fim"] else None,
            c["ativo"],
        )  # fmt: skip
        for c in linhas
    ]


def _conversoes(sb: Client) -> CatalogoUnidades:
    linhas = todas_as_linhas(
        lambda: (
            sb.table("conversao_unidade")
            .select("id_unidade_origem, id_unidade_destino, fator")
            .order("id_unidade_origem")
        )
    )
    return CatalogoUnidades(
        conversoes={(c["id_unidade_origem"], c["id_unidade_destino"]): Decimal(str(c["fator"])) for c in linhas}
    )


def avaliar(sb: Client, dados: dict[str, Any], hoje: date | None = None) -> RelatorioAvaliado:
    """Monta a entrada da pipeline a partir do banco e avalia (sem gravar)."""
    amostra = dados["relatorio"]["amostra"]
    origem = amostra.get("origem_amostra") or {}
    entrada_amostra = AmostraParaAvaliar(
        _data_local(amostra["data_hora_coleta"]),
        _data_local(amostra["data_conclusao"]),
        origem.get("id_matriz"),
        amostra["id_origem"],
    )
    legislacoes = [
        LegislacaoAplicada(lg["id_legislacao"], lg["id_classe"], lg["legislacao"]["nome_legislacao"])
        for lg in dados["legislacoes"]
    ]
    resultados = [
        ResultadoParaAvaliar(
            r["id_resultado"],
            r["id_ensaio"],
            r["ensaio"]["descricao_resumida"] or r["ensaio"]["descricao"],
            r["operador_resultado"],
            _dec(r["valor_numerico"]),
            r["valor_texto"],
            r["id_unidade"] or r["ensaio"]["id_unidade"],
            r["status_resultado"],
            r["ensaio"]["avalia_conformidade"],
        )
        for r in dados["resultados"]
    ]
    criterios = _criterios(
        sb, [lg.id_legislacao for lg in legislacoes], sorted({r.id_ensaio for r in resultados if r.avalia_conformidade})
    )
    return avaliar_relatorio(
        entrada_amostra, legislacoes, resultados, criterios, _conversoes(sb), hoje or datetime.now(FUSO).date()
    )


def avaliar_e_gravar(sb: Client, id_relatorio: int) -> RelatorioAvaliado:
    """A5 + A6 numa transação; depois A7 (alertas). Falha nos alertas não desfaz a avaliação (fica no log)."""
    from repositorio.historico import gravar_alertas  # import tardio: historico não depende deste módulo

    exigir_permissao("relatorio.conferir")
    dados = dados_do_relatorio(sb, id_relatorio)
    avaliado = avaliar(sb, dados)
    executar(
        sb.rpc(
            "gravar_avaliacoes",
            {
                "p_id_relatorio": id_relatorio,
                "p_avaliacoes": avaliado.avaliacoes,
                "p_parecer_sugerido": avaliado.parecer_sugerido,
                "p_parecer_conclusivo": avaliado.parecer_conclusivo,
            },
        )
    )
    try:
        gravar_alertas(sb, dados)
    except Exception:
        log.exception("falha ao gerar alertas de desvio relatorio=%s", id_relatorio)
    return avaliado


def trocar_legislacoes(sb: Client, id_relatorio: int, itens: list[dict[str, int | None]]) -> bool:
    """Troca as legislações (até 3) e reavalia na hora. Devolve se a lista mudou."""
    exigir_permissao("relatorio.conferir")
    ids = [i["id_legislacao"] for i in itens]
    if len(ids) != len(set(ids)):
        raise ErroNegocio("A mesma legislação aparece mais de uma vez.")
    mudou = executar(sb.rpc("trocar_legislacoes_relatorio", {"p_id_relatorio": id_relatorio, "p_itens": itens})).data
    avaliar_e_gravar(sb, id_relatorio)
    return bool(mudou)


def encaminhar_para_aprovacao(sb: Client, id_relatorio: int) -> None:
    """em_conferencia -> conferido. O banco confere pendência bloqueante e legislação (fn_relatorio_regras)."""
    exigir_permissao("relatorio.conferir")
    executar(sb.table("relatorio").update({"status_relatorio": "conferido"}).eq("id_relatorio", id_relatorio))
