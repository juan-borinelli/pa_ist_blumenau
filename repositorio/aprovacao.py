"""UC11 · Emitir parecer técnico e aprovar resultado (ou devolver ao coordenador)."""

from __future__ import annotations

from typing import Any

from supabase import Client

from login import exigir_permissao, tem_permissao
from repositorio import ErroNegocio, executar, todas_as_linhas

CONCLUSOES = ("favoravel", "desfavoravel", "inconclusivo")


def historico(sb: Client, id_relatorio: int) -> list[dict[str, Any]]:
    """'usuário A alterou de X para Y' (pedido do IST). O nome vem de usuario (id_usuario não tem FK)."""
    linhas = todas_as_linhas(
        lambda: (
            sb.table("relatorio_historico")
            .select("quando, id_usuario, campo, valor_anterior, valor_novo")
            .eq("id_relatorio", id_relatorio)
            .order("quando")
        )
    )
    ids = sorted({h["id_usuario"] for h in linhas if h["id_usuario"]})
    nomes = (
        {
            u["id_usuario"]: u["nome"]
            for u in sb.table("usuario").select("id_usuario, nome").in_("id_usuario", ids).execute().data
        }
        if ids
        else {}
    )
    for h in linhas:
        h["usuario"] = nomes.get(h["id_usuario"], "sistema")
    return linhas


def aprovados_recentes(sb: Client, limite: int = 20) -> list[dict[str, Any]]:
    return (
        sb.table("relatorio")
        .select(
            "id_relatorio, parecer_conclusivo, aprovado_em, usuario!relatorio_aprovado_por_fkey(nome), "
            "amostra(codigo_interno, ponto_coleta(nome_ponto, cliente(nome_reduzido, razao_social)))"
        )
        .eq("status_relatorio", "aprovado")
        .order("aprovado_em", desc=True)
        .limit(limite)
        .execute()
        .data
    )


def _textos(campos: dict[str, str | None]) -> dict[str, str | None]:
    return {k: (campos.get(k) or "").strip() or None for k in ("diagnostico", "recomendacao", "sugestao")}


def aprovar(
    sb: Client, relatorio: dict[str, Any], parecer_final: str, conclusivo: str, textos: dict[str, str | None]
) -> None:
    """conferido -> aprovado numa única atualização. O banco confere permissão, segregação e campos obrigatórios."""
    exigir_permissao("relatorio.aprovar")
    if conclusivo not in CONCLUSOES:
        raise ErroNegocio("Escolha a conclusão do parecer.")
    texto = parecer_final.strip()
    if not texto:
        raise ErroNegocio("O parecer não pode ficar vazio.")
    atual = relatorio["parecer_final"] or relatorio["parecer_sugerido"] or ""
    mudancas: dict[str, Any] = {"status_relatorio": "aprovado", "parecer_conclusivo": conclusivo, **_textos(textos)}
    if texto != atual:  # "Mudar parecer": exige parecer.alterar (o banco confere de novo)
        exigir_permissao("parecer.alterar")
        mudancas["parecer_final"] = texto
    executar(sb.table("relatorio").update(mudancas).eq("id_relatorio", relatorio["id_relatorio"]))


def devolver(sb: Client, id_relatorio: int, observacao: str) -> None:
    exigir_permissao("relatorio.aprovar")
    if not observacao.strip():
        raise ErroNegocio("Escreva o que o coordenador precisa rever.")
    executar(
        sb.table("relatorio")
        .update({"status_relatorio": "em_conferencia", "observacao_devolucao": observacao.strip()[:500]})
        .eq("id_relatorio", id_relatorio)
    )


def pode_mudar_parecer() -> bool:
    return tem_permissao("parecer.alterar")
