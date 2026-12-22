"""Peças de tela compartilhadas pelas páginas (sem regra de negócio: só exibição)."""

from __future__ import annotations

import zlib
from collections.abc import Iterable
from typing import Any

import pandas as pd
import streamlit as st

from formatos import texto_literal

ROTULO_STATUS = {
    "atende": "atende",
    "nao_atende": "NÃO ATENDE",
    "inconclusivo": "inconclusivo",
    "nao_avaliavel": "não avaliável",
    "sem_criterio": "sem critério",
}
ROTULO_CONCLUSIVO = {"favoravel": "favorável", "desfavoravel": "desfavorável", "inconclusivo": "inconclusivo"}


def tabela_vereditos(dados: dict[str, Any]) -> pd.DataFrame:
    """Uma linha por resultado; para cada legislação do relatório, o VMP aplicado e a situação."""
    nome_da = {lg["id_legislacao"]: lg["legislacao"]["nome_legislacao"] for lg in dados["legislacoes"]}
    av = {(a["id_resultado"], a["id_legislacao"]): a for a in dados["avaliacoes"]}
    linhas = []
    for r in dados["resultados"]:
        e = r["ensaio"]
        linha = {
            "Ensaio": f"{e['codigo_ensaio']} · {e['descricao_resumida'] or e['descricao']}",
            "Resultado": r["resultado_original"],
            "Unidade": (e.get("unidade_medida") or {}).get("sigla", ""),  # a do cadastro do ensaio (acreditação)
        }
        for id_leg, nome in nome_da.items():
            a = av.get((r["id_resultado"], id_leg))
            linha[f"VMP · {nome}"] = ((a or {}).get("criterio_regulatorio") or {}).get("texto_vmp", "")
            linha[f"Situação · {nome}"] = ROTULO_STATUS[a["status"]] if a else "—"
        linhas.append(linha)
    return pd.DataFrame(linhas)


def _cor(valor: str) -> str:
    if valor == ROTULO_STATUS["nao_atende"]:
        return "color: #c62828; font-weight: bold"
    if valor in (ROTULO_STATUS["inconclusivo"], ROTULO_STATUS["nao_avaliavel"]):
        return "color: #e65100; font-weight: bold"
    return ""


def mostrar_vereditos(dados: dict[str, Any]) -> list[dict[str, Any]]:
    """Tabela com destaque (não atende em vermelho e negrito) e a lista dos itens a ver. Devolve esses itens."""
    tabela = tabela_vereditos(dados)
    situacao = [c for c in tabela.columns if c.startswith("Situação")]
    st.dataframe(tabela.style.map(_cor, subset=situacao) if situacao else tabela, hide_index=True, width="stretch")
    st.caption("'—' = ensaio não avaliado (não analítico, ou ainda não revisado no catálogo).")
    a_ver = [a for a in dados["avaliacoes"] if a["status"] in ("inconclusivo", "nao_avaliavel")]
    if a_ver:
        nome_da = {lg["id_legislacao"]: lg["legislacao"]["nome_legislacao"] for lg in dados["legislacoes"]}
        nome_ensaio = {r["id_resultado"]: r["ensaio"]["codigo_ensaio"] for r in dados["resultados"]}
        st.markdown("**Itens que precisam ser vistos**")
        for a in a_ver:
            st.write(
                f"- Ensaio {texto_literal(nome_ensaio.get(a['id_resultado'], ''))} · "
                f"{texto_literal(nome_da.get(a['id_legislacao'], ''))}: "
                f"{ROTULO_STATUS[a['status']]}. {texto_literal(a['motivo'])}"
            )
    return a_ver


def chave_lista(prefixo: str, ids: Iterable[object]) -> str:
    """Chave de tabela selecionável que muda quando a lista de registros muda.

    A seleção do st.dataframe é por número de linha; se outra pessoa incluir ou mudar um registro entre o clique
    na linha e o clique no botão, a mesma linha apontaria para outro registro. Com a chave nova, a seleção zera.
    """
    return f"{prefixo}_{zlib.crc32(','.join(map(str, ids)).encode()):08x}"


def cliente_ponto(amostra: dict[str, Any]) -> str:
    p = amostra.get("ponto_coleta") or {}
    c = p.get("cliente") or {}
    return f"{c.get('nome_reduzido') or c.get('razao_social') or ''} · {p.get('nome_ponto', '')}"
