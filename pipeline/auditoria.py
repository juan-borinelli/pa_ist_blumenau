"""UC14 · Trilha de auditoria: rótulos e diferença entre antes e depois (somente leitura, sem banco)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

ROTULO_ACAO = {
    "INSERT": "criou",
    "UPDATE": "alterou",
    "DELETE": "apagou",
    "LOGIN": "entrou no sistema",
    "LOGOUT": "saiu do sistema",
    "EXPORT": "exportou",
    "ACESSO_NEGADO": "acesso negado",
    "IMPORT_PREVIA": "pré-visualizou importação",
    "SENHA_ALTERADA": "alterou a própria senha",
    "SENHA_REDEFINIDA": "redefiniu a senha pelo código do e-mail",
    "LIMPEZA": "limpeza automática (A10)",
}

ROTULO_ENTIDADE = {
    "amostra": "Amostra",
    "resultado_ensaio": "Resultado",
    "relatorio": "Relatório",
    "alerta_desvio": "Alerta de desvio",
    "pendencia_importacao": "Pendência",
    "lote_importacao": "Lote",
    "cliente": "Cliente",
    "ponto_coleta": "Ponto de coleta",
    "ponto_alias": "Apelido de ponto",
    "ponto_legislacao_padrao": "Legislação do ponto",
    "ensaio": "Ensaio",
    "legislacao": "Legislação",
    "classe_legislacao": "Classe",
    "criterio_regulatorio": "Critério",
    "conversao_unidade": "Conversão de unidade",
    "usuario": "Usuário",
    "configuracao": "Configuração",
    "sistema": "Sistema",
}


def rotulo_acao(acao: str) -> str:
    return ROTULO_ACAO.get(acao, acao)


def rotulo_entidade(entidade: str) -> str:
    return ROTULO_ENTIDADE.get(entidade, entidade)


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, dict | list):
        return json.dumps(valor, ensure_ascii=False, sort_keys=True)
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    return str(valor)


def alteracoes(antes: dict[str, Any] | None, depois: dict[str, Any] | None) -> list[tuple[str, str, str]]:
    """(campo, antes, depois) dos campos que mudaram. Na criação, os preenchidos; na exclusão, os que existiam."""
    antes, depois = antes or {}, depois or {}
    campos = sorted(set(antes) | set(depois))
    return [
        (c, _texto(antes.get(c)), _texto(depois.get(c)))
        for c in campos
        if antes.get(c) != depois.get(c) and (antes.get(c) is not None or depois.get(c) is not None)
    ]


def resumo(linha: dict[str, Any]) -> str:
    """Uma linha para a tabela: campos alterados num UPDATE, o detalhe num evento do app."""
    if linha["acao"] == "UPDATE":
        campos = [c for c, _, _ in alteracoes(linha.get("antes"), linha.get("depois"))]
        return ", ".join(campos) if campos else "(sem mudança de valor)"
    return linha.get("detalhe") or ""


def ids_exportados(detalhe: str | None) -> set[int]:
    """Ids de relatório no detalhe do EXPORT ('3 relatório(s): 10, 11, 12'). Texto truncado perde só o final."""
    if not detalhe or ":" not in detalhe:
        return set()
    return {int(n) for n in re.findall(r"\d+", detalhe.split(":", 1)[1])}


def exportacoes_dos_relatorios(eventos: Iterable[dict[str, Any]], ids_relatorio: set[int]) -> list[dict[str, Any]]:
    return [e for e in eventos if ids_exportados(e.get("detalhe")) & ids_relatorio]
