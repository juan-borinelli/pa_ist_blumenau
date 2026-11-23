"""A7 · alerta de desvio, A8 · regras de correlação e UC08 · histórico do ponto + analito."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from supabase import Client

from login import exigir_permissao
from pipeline.correlacao import Regra
from pipeline.historico import Alerta, ParametrosDesvio, PontoHistorico, alerta_desvio
from repositorio import ErroNegocio, executar, todas_as_linhas

log = logging.getLogger("ist")
FUSO = ZoneInfo("America/Sao_Paulo")


def parametros(sb: Client) -> ParametrosDesvio:
    """Lidos de configuracao (desvio_k, desvio_meses, desvio_max_resultados, desvio_min_historico)."""

    def config(chave: str, padrao: object) -> object:
        valor = sb.rpc("config", {"p_chave": chave}).execute().data
        return padrao if valor is None else valor

    return ParametrosDesvio(
        k=Decimal(str(config("desvio_k", "1.2"))),
        meses=int(config("desvio_meses", 6)),
        maximo=int(config("desvio_max_resultados", 6)),
        minimo=int(config("desvio_min_historico", 3)),
    )


def historico(sb: Client, id_ponto: int, analito: str, ate: datetime, meses: int) -> list[dict[str, Any]]:
    """Linhas de historico_ponto_analito (migration 0019), do mais novo para o mais velho, antes de `ate`.

    Só amostras que passaram da liberação; `aprovada` diz se entra na estatística.
    """
    return (
        executar(
            sb.rpc(
                "historico_ponto_analito",
                {"p_id_ponto": id_ponto, "p_analito": analito, "p_ate": ate.isoformat(), "p_meses": meses},
            )
        ).data
        or []
    )


def pontos_historico(linhas: list[dict[str, Any]]) -> list[PontoHistorico]:
    return [
        PontoHistorico(
            datetime.fromisoformat(h["data_hora_coleta"]).astimezone(FUSO).date(),
            h["operador"],
            Decimal(str(h["valor"])),
            h["id_unidade"],
            h["aprovada"],
        )
        for h in linhas
    ]


def alertas_do_relatorio(sb: Client, dados: dict[str, Any], params: ParametrosDesvio) -> list[tuple[int, Alerta]]:
    """Calcula (sem gravar) os alertas dos resultados da amostra contra o histórico do ponto."""
    amostra = dados["relatorio"]["amostra"]
    if not amostra.get("id_ponto_coleta") or not amostra.get("data_hora_coleta"):
        return []
    coleta = datetime.fromisoformat(amostra["data_hora_coleta"])
    alertas = []
    for r in dados["resultados"]:
        analito = r["ensaio"].get("analito")
        if not analito or r["status_resultado"] != "valido" or r["operador_resultado"] != "=":
            continue
        linhas = historico(sb, amostra["id_ponto_coleta"], analito, coleta, params.meses)
        valor = None if r["valor_numerico"] is None else Decimal(str(r["valor_numerico"]))
        unidade = r["id_unidade"] or r["ensaio"]["id_unidade"]
        if a := alerta_desvio(r["operador_resultado"], valor, unidade, pontos_historico(linhas), params):
            alertas.append((r["id_resultado"], a))
    return alertas


def gravar_alertas(sb: Client, dados: dict[str, Any]) -> int:
    """Insere os alertas novos. Alerta já existente (inclusive com ciência registrada) não é sobrescrito."""
    exigir_permissao("relatorio.conferir")
    alertas = alertas_do_relatorio(sb, dados, parametros(sb))
    if not alertas:
        return 0
    linhas = [
        {
            "id_resultado": id_resultado,
            "regra": a.regra,
            "n_historico": a.n_historico,
            "media": str(a.media),
            "desvio_padrao": str(a.desvio_padrao),
            "limite_alerta": str(a.limite_alerta),
            "valor": str(a.valor),
        }
        for id_resultado, a in alertas
    ]
    executar(sb.table("alerta_desvio").upsert(linhas, on_conflict="id_resultado", ignore_duplicates=True))
    return len(linhas)


def registrar_ciencia(sb: Client, id_alerta: int, observacao: str) -> None:
    """O banco grava quem e quando (fn_alerta_ciencia)."""
    exigir_permissao("relatorio.conferir")
    executar(
        sb.table("alerta_desvio")
        .update({"status_alerta": "ciente", "observacao": observacao.strip()[:500] or None})
        .eq("id_alerta", id_alerta)
    )


def regras_correlacao(sb: Client) -> list[Regra]:
    linhas = todas_as_linhas(
        lambda: (
            sb.table("regra_correlacao")
            .select("analito_menor, analito_maior, descricao")
            .eq("ativo", True)
            .order("id_regra")
        )
    )
    return [Regra(r["analito_menor"], r["analito_maior"], r["descricao"]) for r in linhas]


def analitos(sb: Client) -> list[str]:
    linhas = todas_as_linhas(lambda: sb.table("ensaio").select("analito").not_.is_("analito", "null").order("analito"))
    return sorted({linha["analito"] for linha in linhas})


def limites_do_analito(sb: Client, id_ponto: int, analito: str) -> list[dict[str, Any]]:
    """Critérios vigentes das legislações padrão do ponto para os ensaios do analito (para desenhar no gráfico)."""
    exigir_permissao("historico.analisar")
    legs = (
        sb.table("ponto_legislacao_padrao")
        .select("id_legislacao, id_classe, legislacao(nome_legislacao)")
        .eq("id_ponto_coleta", id_ponto)
        .execute()
        .data
    )
    ensaios = sb.table("ensaio").select("id_ensaio").eq("analito", analito).execute().data
    if not legs or not ensaios:
        return []
    hoje = datetime.now(FUSO).date().isoformat()
    criterios = (
        sb.table("criterio_regulatorio")
        .select(
            "id_legislacao, id_classe, valor_min_permitido, valor_max_permitido, id_unidade, texto_vmp, vigencia_fim"
        )
        .in_("id_legislacao", [lg["id_legislacao"] for lg in legs])
        .in_("id_ensaio", [e["id_ensaio"] for e in ensaios])
        .eq("ativo", True)
        .lte("vigencia_inicio", hoje)
        .execute()
        .data
    )
    nomes = {lg["id_legislacao"]: lg["legislacao"]["nome_legislacao"] for lg in legs}
    classes = {(lg["id_legislacao"], lg["id_classe"]) for lg in legs}
    return [
        c | {"legislacao": nomes[c["id_legislacao"]]}
        for c in criterios
        if (c["id_legislacao"], c["id_classe"]) in classes and (c["vigencia_fim"] is None or c["vigencia_fim"] >= hoje)
    ]


def exigir_ponto_e_analito(id_ponto: int | None, analito: str | None) -> None:
    if id_ponto is None or not analito:
        raise ErroNegocio("Escolha o ponto e o analito.")
