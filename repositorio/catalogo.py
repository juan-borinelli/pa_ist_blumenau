"""UC10 · Catálogo técnico: ensaios, unidades e apelidos, matrizes e origens, células."""

from __future__ import annotations

from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.catalogo import RevisaoEnsaio
from pipeline.unidades import chave_unidade
from repositorio import ErroNegocio, executar, todas_as_linhas


def ensaios(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("ensaio")
            .select(
                "id_ensaio, codigo_ensaio, descricao, descricao_resumida, analito, categoria, avalia_conformidade, "
                "id_unidade, id_celula, situacao_cadastro, ativo"
            )
            .order("id_ensaio")
        )
    )


def pendencias_por_ensaio(sb: Client) -> dict[int, int]:
    """id_ensaio -> quantidade de pendências ensaio_desconhecido em aberto."""
    linhas = todas_as_linhas(
        lambda: (
            sb.table("pendencia_importacao")
            .select("id_ensaio")
            .eq("tipo", "ensaio_desconhecido")
            .eq("resolvida", False)
            .order("id_pendencia")
        )
    )
    contagem: dict[int, int] = {}
    for linha in linhas:
        if linha["id_ensaio"] is not None:
            contagem[linha["id_ensaio"]] = contagem.get(linha["id_ensaio"], 0) + 1
    return contagem


def unidades(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(lambda: sb.table("unidade_medida").select("id_unidade, sigla, nome, ativo").order("sigla"))


def apelidos(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(lambda: sb.table("unidade_alias").select("alias, id_unidade").order("alias"))


def celulas(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: sb.table("celula_realizacao").select("id_celula, sigla, descricao, ativo").order("sigla")
    )


def matrizes(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(lambda: sb.table("matriz").select("id_matriz, nome_matriz").order("nome_matriz"))


def origens(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: sb.table("origem_amostra").select("id_origem, id_matriz, descricao").order("descricao")
    )


def revisar_ensaio(sb: Client, id_ensaio: int, revisao: RevisaoEnsaio) -> int:
    """Grava a revisão; devolve quantas pendências ensaio_desconhecido foram fechadas."""
    exigir_permissao("cadastro.catalogo")
    if erros := revisao.erros():
        raise ErroNegocio(" ".join(erros))
    return executar(sb.rpc("revisar_ensaio", {"p_id_ensaio": id_ensaio, "p_dados": revisao.para_rpc()})).data


def criar_unidade(sb: Client, sigla: str, nome: str) -> None:
    """Cria a unidade e o apelido da própria sigla (a importação resolve unidade só por apelido)."""
    exigir_permissao("cadastro.catalogo")
    sigla, nome = sigla.strip(), nome.strip()
    if not sigla:
        raise ErroNegocio("Informe a sigla da unidade.")
    criada = executar(sb.table("unidade_medida").insert({"sigla": sigla, "nome": nome or None})).data
    executar(sb.table("unidade_alias").upsert({"alias": chave_unidade(sigla), "id_unidade": criada[0]["id_unidade"]}))


def criar_apelido(sb: Client, alias: str, id_unidade: int) -> str:
    """Grava a grafia já normalizada (minúsculas, sem espaços, µ unificado), como a importação compara."""
    exigir_permissao("cadastro.catalogo")
    if not alias.strip():
        raise ErroNegocio("Informe a grafia do apelido.")
    chave = chave_unidade(alias)
    existente = sb.table("unidade_alias").select("id_unidade").eq("alias", chave).execute().data
    if existente:
        raise ErroNegocio(f"O apelido '{chave}' já existe.")
    executar(sb.table("unidade_alias").insert({"alias": chave, "id_unidade": id_unidade}))
    return chave


def apagar_apelido(sb: Client, alias: str) -> None:
    exigir_permissao("cadastro.catalogo")
    executar(sb.table("unidade_alias").delete().eq("alias", alias))


def criar_matriz(sb: Client, nome: str) -> None:
    exigir_permissao("cadastro.catalogo")
    if not nome.strip():
        raise ErroNegocio("Informe o nome da matriz.")
    executar(sb.table("matriz").insert({"nome_matriz": nome.strip()}))


def criar_origem(sb: Client, id_matriz: int, descricao: str) -> None:
    exigir_permissao("cadastro.catalogo")
    if not descricao.strip():
        raise ErroNegocio("Informe a descrição da origem.")
    executar(sb.table("origem_amostra").insert({"id_matriz": id_matriz, "descricao": descricao.strip()}))


def criar_celula(sb: Client, sigla: str, descricao: str) -> None:
    exigir_permissao("cadastro.catalogo")
    if not sigla.strip():
        raise ErroNegocio("Informe a sigla da célula.")
    executar(sb.table("celula_realizacao").insert({"sigla": sigla.strip(), "descricao": descricao.strip() or None}))
