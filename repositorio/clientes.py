"""UC09 · Clientes, pontos de coleta, legislações padrão do ponto e pendências de coordenada."""

from __future__ import annotations

from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.cadastros import Cliente, Ponto
from pipeline.coordenadas import extrair_coordenada
from repositorio import ErroNegocio, executar, todas_as_linhas


def clientes(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("cliente")
            .select("id_cliente, razao_social, nome_reduzido, cnpj, email, telefone, ativo")
            .order("razao_social")
        )
    )


def pontos(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("ponto_coleta")
            .select(
                "id_ponto_coleta, id_cliente, codigo_ponto, nome_ponto, cidade, uf, latitude, longitude, "
                "id_origem_padrao, ativo, ponto_legislacao_padrao(ordem, id_legislacao, id_classe)"
            )
            .order("nome_ponto")
        )
    )


def legislacoes(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("legislacao")
            .select("id_legislacao, nome_legislacao, ativo, classe_legislacao(id_classe, nome_classe, ativo)")
            .order("nome_legislacao")
        )
    )


def origens(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: sb.table("origem_amostra").select("id_origem, descricao, matriz(nome_matriz)").order("id_origem")
    )


def salvar_cliente(sb: Client, id_cliente: int | None, cliente: Cliente) -> int:
    exigir_permissao("cadastro.cliente_ponto")
    if erros := cliente.erros():
        raise ErroNegocio(" ".join(erros))
    if id_cliente is None:
        return executar(sb.table("cliente").insert(cliente.para_banco())).data[0]["id_cliente"]
    executar(sb.table("cliente").update(cliente.para_banco()).eq("id_cliente", id_cliente))
    return id_cliente


def salvar_ponto(sb: Client, id_ponto: int | None, ponto: Ponto) -> int:
    exigir_permissao("cadastro.cliente_ponto")
    if erros := ponto.erros():
        raise ErroNegocio(" ".join(erros))
    if id_ponto is None:
        return executar(sb.table("ponto_coleta").insert(ponto.para_banco())).data[0]["id_ponto_coleta"]
    executar(sb.table("ponto_coleta").update(ponto.para_banco()).eq("id_ponto_coleta", id_ponto))
    return id_ponto


def definir_legislacoes(sb: Client, id_ponto: int, itens: list[dict[str, int | None]]) -> int:
    """Até 3, na ordem do relatório. Troca o conjunto inteiro numa transação (migration 0011)."""
    exigir_permissao("cadastro.cliente_ponto")
    ids = [i["id_legislacao"] for i in itens]
    if len(ids) != len(set(ids)):
        raise ErroNegocio("A mesma legislação aparece mais de uma vez.")
    return executar(sb.rpc("definir_legislacoes_ponto", {"p_id_ponto": id_ponto, "p_itens": itens})).data


def ativar(sb: Client, tabela: str, id_registro: int, ativo: bool) -> None:
    """Desativar em vez de apagar: amostras e relatórios continuam apontando para o cadastro."""
    exigir_permissao("cadastro.cliente_ponto")
    coluna = {"cliente": "id_cliente", "ponto_coleta": "id_ponto_coleta"}[tabela]
    executar(sb.table(tabela).update({"ativo": ativo}).eq(coluna, id_registro))


def pendencias_de_coordenada(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("pendencia_importacao")
            .select(
                "id_pendencia, mensagem, valor_original, id_lote, "
                "amostra(codigo_interno, id_ponto_coleta, ponto_coleta(nome_ponto, latitude, longitude))"
            )
            .eq("tipo", "coordenada_divergente")
            .eq("resolvida", False)
            .order("id_pendencia")
        )
    )


def aceitar_coordenada(sb: Client, pendencia: dict[str, Any]) -> None:
    """A coordenada da coleta passa a ser a do ponto; a pendência é resolvida."""
    exigir_permissao("cadastro.cliente_ponto")
    coord = extrair_coordenada(pendencia["valor_original"])
    amostra = pendencia.get("amostra") or {}
    if coord is None or amostra.get("id_ponto_coleta") is None:
        raise ErroNegocio("Esta pendência não tem uma coordenada válida ou a amostra não tem ponto.")
    executar(
        sb.table("ponto_coleta")
        .update({"latitude": str(round(coord.latitude, 6)), "longitude": str(round(coord.longitude, 6))})
        .eq("id_ponto_coleta", amostra["id_ponto_coleta"])
    )
    executar(
        sb.rpc(
            "resolver_pendencia",
            {
                "p_id_pendencia": pendencia["id_pendencia"],
                "p_resolucao": "Coordenada da coleta aceita no cadastro do ponto (UC09)",
            },
        )
    )


def manter_cadastro(sb: Client, id_pendencia: int, justificativa: str) -> None:
    exigir_permissao("cadastro.cliente_ponto")
    if not justificativa.strip():
        raise ErroNegocio("Explique por que o cadastro do ponto foi mantido.")
    executar(
        sb.rpc(
            "resolver_pendencia",
            {"p_id_pendencia": id_pendencia, "p_resolucao": f"Cadastro do ponto mantido: {justificativa.strip()}"},
        )
    )
