"""UC12 · Legislações, órgãos, classes, critérios (com versões) e conversões de unidade."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.numeros import texto_br_para_decimal
from pipeline.regulatorio import NovoCriterio
from pipeline.unidades import CatalogoUnidades, chave_unidade
from repositorio import ErroNegocio, executar, todas_as_linhas


def orgaos(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(lambda: sb.table("orgao_emissor").select("id_orgao, sigla, nome").order("sigla"))


def legislacoes(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("legislacao")
            .select(
                "id_legislacao, nome_legislacao, numero_legislacao, descricao, id_orgao, data_inicio_vigencia, "
                "data_fim_vigencia, ativo, classe_legislacao(id_classe, nome_classe, descricao, ativo)"
            )
            .order("nome_legislacao")
        )
    )


def criterios(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("criterio_regulatorio")
            .select(
                "id_criterio, id_legislacao, id_classe, id_ensaio, id_matriz, id_origem, id_unidade, tipo_limite, "
                "valor_min_permitido, min_estrito, valor_max_permitido, max_estrito, valor_qualitativo, texto_vmp, "
                "vigencia_inicio, vigencia_fim, ativo"
            )
            .order("id_criterio")
        )
    )


def ensaios(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("ensaio")
            .select("id_ensaio, codigo_ensaio, descricao, analito, id_unidade, avalia_conformidade")
            .order("id_ensaio")
        )
    )


def unidades(sb: Client) -> tuple[list[dict[str, Any]], CatalogoUnidades]:
    lista = todas_as_linhas(lambda: sb.table("unidade_medida").select("id_unidade, sigla").order("sigla"))
    apelidos = todas_as_linhas(lambda: sb.table("unidade_alias").select("alias, id_unidade").order("alias"))
    return lista, CatalogoUnidades(apelidos={chave_unidade(a["alias"]): a["id_unidade"] for a in apelidos})


def matrizes_e_origens(sb: Client) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    matrizes = todas_as_linhas(lambda: sb.table("matriz").select("id_matriz, nome_matriz").order("nome_matriz"))
    origens = todas_as_linhas(
        lambda: sb.table("origem_amostra").select("id_origem, id_matriz, descricao").order("descricao")
    )
    return matrizes, origens


def conversoes(sb: Client) -> list[dict[str, Any]]:
    return todas_as_linhas(
        lambda: (
            sb.table("conversao_unidade")
            .select("id_unidade_origem, id_unidade_destino, fator, aprovado_em, usuario(nome)")
            .order("id_unidade_origem")
        )
    )


# ---------------- gravação ----------------
def salvar_orgao(sb: Client, sigla: str, nome: str) -> None:
    exigir_permissao("regulatorio.editar")
    if not sigla.strip():
        raise ErroNegocio("Informe a sigla do órgão.")
    executar(sb.table("orgao_emissor").insert({"sigla": sigla.strip(), "nome": nome.strip() or None}))


def salvar_legislacao(sb: Client, id_legislacao: int | None, dados: dict[str, Any]) -> int:
    exigir_permissao("regulatorio.editar")
    nome = (dados.get("nome_legislacao") or "").strip()
    if not nome:
        raise ErroNegocio("Informe o nome da legislação (ex.: CONAMA 430/2011).")
    inicio, fim = dados.get("data_inicio_vigencia"), dados.get("data_fim_vigencia")
    if inicio and fim and fim < inicio:
        raise ErroNegocio("O fim da vigência é anterior ao início.")
    linha = {
        "nome_legislacao": nome,
        "numero_legislacao": (dados.get("numero_legislacao") or "").strip() or None,
        "descricao": (dados.get("descricao") or "").strip() or None,
        "id_orgao": dados.get("id_orgao"),
        "data_inicio_vigencia": inicio.isoformat() if inicio else None,
        "data_fim_vigencia": fim.isoformat() if fim else None,
    }
    if id_legislacao is None:
        return executar(sb.table("legislacao").insert(linha)).data[0]["id_legislacao"]
    executar(sb.table("legislacao").update(linha).eq("id_legislacao", id_legislacao))
    return id_legislacao


def ativar_legislacao(sb: Client, id_legislacao: int, ativo: bool) -> None:
    exigir_permissao("regulatorio.editar")
    executar(sb.table("legislacao").update({"ativo": ativo}).eq("id_legislacao", id_legislacao))


def criar_classe(sb: Client, id_legislacao: int, nome: str, descricao: str) -> None:
    exigir_permissao("regulatorio.editar")
    if not nome.strip():
        raise ErroNegocio("Informe o nome da classe (ex.: Classe 2).")
    executar(
        sb.table("classe_legislacao").insert(
            {"id_legislacao": id_legislacao, "nome_classe": nome.strip(), "descricao": descricao.strip() or None}
        )
    )


def ativar_classe(sb: Client, id_classe: int, ativo: bool) -> None:
    exigir_permissao("regulatorio.editar")
    executar(sb.table("classe_legislacao").update({"ativo": ativo}).eq("id_classe", id_classe))


def criar_criterio(sb: Client, novo: NovoCriterio, catalogo: CatalogoUnidades) -> int:
    exigir_permissao("regulatorio.editar")
    if erros := novo.erros(catalogo):
        raise ErroNegocio(" ".join(erros))
    return executar(sb.table("criterio_regulatorio").insert(novo.para_banco())).data[0]["id_criterio"]


def nova_versao(sb: Client, id_criterio: int, novo: NovoCriterio, catalogo: CatalogoUnidades) -> int:
    """Encerra a vigência do critério atual na véspera e cria o novo (migration 0013)."""
    exigir_permissao("regulatorio.editar")
    if erros := novo.erros(catalogo):
        raise ErroNegocio(" ".join(erros))
    return executar(sb.rpc("nova_versao_criterio", {"p_id_criterio": id_criterio, "p_novo": novo.para_banco()})).data


def encerrar_criterio(sb: Client, id_criterio: int, fim: date) -> None:
    """Só a vigência muda: o banco aceita isso mesmo em critério já usado em avaliação."""
    exigir_permissao("regulatorio.editar")
    executar(sb.table("criterio_regulatorio").update({"vigencia_fim": fim.isoformat()}).eq("id_criterio", id_criterio))


def importar_legislacao_pdf(sb: Client, payload: dict[str, Any]) -> dict[str, Any]:
    """Grava a prévia do PDF numa transação (migration 0020). Devolve as contagens."""
    exigir_permissao("regulatorio.editar")
    if not payload.get("criterios"):
        raise ErroNegocio("Nenhum critério para importar.")
    return executar(sb.rpc("importar_legislacao_pdf", {"p": payload})).data


def criar_conversao(sb: Client, origem: int, destino: int, fator_texto: str) -> Decimal:
    """valor_destino = valor_origem × fator. O banco grava quem aprovou (sempre quem está logado)."""
    exigir_permissao("regulatorio.editar")
    if origem == destino:
        raise ErroNegocio("Escolha unidades diferentes.")
    try:
        fator = texto_br_para_decimal(fator_texto)
    except ValueError:
        raise ErroNegocio("Fator deve ser número no padrão brasileiro (ex.: 0,001).") from None
    if fator <= 0:
        raise ErroNegocio("O fator precisa ser maior que zero.")
    executar(
        sb.table("conversao_unidade").insert(
            {"id_unidade_origem": origem, "id_unidade_destino": destino, "fator": str(fator)}
        )
    )
    return fator


def apagar_conversao(sb: Client, origem: int, destino: int) -> None:
    exigir_permissao("regulatorio.editar")
    executar(sb.table("conversao_unidade").delete().eq("id_unidade_origem", origem).eq("id_unidade_destino", destino))
