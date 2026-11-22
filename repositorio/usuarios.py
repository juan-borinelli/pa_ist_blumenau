"""UC13 · Usuários e cargos. Convite e MFA ficam no painel do Supabase (opção a, docs/06-decisoes.md)."""

from __future__ import annotations

from typing import Any

from supabase import Client

from login import exigir_permissao, usuario_logado
from pipeline.cadastros import Usuario
from repositorio import ErroNegocio, executar, todas_as_linhas


def usuarios(sb: Client) -> list[dict[str, Any]]:
    """Usuários com cargo e e-mail (o e-mail vem do Auth por emails_dos_usuarios, migration 0014)."""
    linhas = todas_as_linhas(
        lambda: (
            sb.table("usuario")
            .select("id_usuario, nome, matricula, registro_profissional, funcao, id_cargo, ativo, criado_em")
            .order("nome")
        )
    )
    emails = {e["id_usuario"]: e for e in executar(sb.rpc("emails_dos_usuarios")).data}
    for u in linhas:
        extra = emails.get(u["id_usuario"], {})
        u["email"], u["ultimo_login"] = extra.get("email"), extra.get("ultimo_login")
    return linhas


def cargos(sb: Client) -> list[dict[str, Any]]:
    return sb.table("cargo").select("id_cargo, nome, nivel").order("nivel").execute().data


def contas_sem_cadastro(sb: Client) -> list[dict[str, Any]]:
    return executar(sb.rpc("contas_sem_cadastro")).data


def cadastrar(sb: Client, id_conta: str, usuario: Usuario) -> None:
    """Dá nome e cargo a uma conta convidada pelo painel do Supabase."""
    exigir_permissao("usuario.gerenciar")
    if erros := usuario.erros():
        raise ErroNegocio(" ".join(erros))
    executar(sb.table("usuario").insert({"id_usuario": id_conta, **usuario.para_banco()}))


def atualizar(sb: Client, id_usuario: str, usuario: Usuario, ativo: bool) -> None:
    """O banco impede mudar o próprio cargo ou se desativar (fn_usuario_regras)."""
    exigir_permissao("usuario.gerenciar")
    if erros := usuario.erros():
        raise ErroNegocio(" ".join(erros))
    auth = usuario_logado()
    if auth and auth["id"] == id_usuario and not ativo:
        raise ErroNegocio("Você não pode desativar a própria conta.")
    executar(sb.table("usuario").update({**usuario.para_banco(), "ativo": ativo}).eq("id_usuario", id_usuario))
