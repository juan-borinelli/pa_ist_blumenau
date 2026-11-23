"""Início · fila de trabalho: quantos itens esperam por cada tarefa que o usuário pode fazer.

Só contagens (count exact + head): nenhuma linha trafega. Dependem da RLS e do nível do usuário,
então não vão para st.cache_data.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from supabase import Client


@dataclass(frozen=True)
class Cartao:
    chave: str
    titulo: str
    ajuda: str
    permissao: str
    pagina: str
    rotulo_link: str


# Na ordem do fluxo: importação → liberação → conferência → aprovação → cadastros.
CARTOES: tuple[Cartao, ...] = (
    Cartao(
        "pendencias",
        "Pendências para resolver",
        "Pendências abertas em lotes aguardando liberação que o seu nível resolve (UC03).",
        "lote.importar",
        "pages/pendencias.py",
        "Pendências e vínculo",
    ),
    Cartao(
        "lotes",
        "Lotes aguardando liberação",
        "Lotes importados que ainda não foram liberados para conferência (UC05).",
        "lote.liberar",
        "pages/liberar.py",
        "Liberar lote",
    ),
    Cartao(
        "em_conferencia",
        "Relatórios em conferência",
        "Relatórios liberados esperando a conferência do coordenador (UC06). Inclui os devolvidos.",
        "relatorio.conferir",
        "pages/conferencia.py",
        "Conferência",
    ),
    Cartao(
        "devolvidos",
        "Devolvidos pelo Gerente",
        "Relatórios em conferência que voltaram da aprovação com observação (UC11).",
        "relatorio.conferir",
        "pages/conferencia.py",
        "Conferência",
    ),
    Cartao(
        "alertas",
        "Alertas de desvio sem ciência",
        "Resultados acima da faixa de alerta do histórico do ponto (A7), em relatórios ainda em conferência.",
        "relatorio.conferir",
        "pages/conferencia.py",
        "Conferência",
    ),
    Cartao(
        "aprovacao",
        "Aguardando aprovação",
        "Relatórios conferidos esperando o parecer final do Gerente técnico (UC11).",
        "relatorio.aprovar",
        "pages/aprovacao.py",
        "Aprovação e parecer",
    ),
    Cartao(
        "ensaios",
        "Ensaios desconhecidos",
        "Pendências de importação com ensaio que não está no catálogo (UC10).",
        "cadastro.catalogo",
        "pages/catalogo.py",
        "Catálogo técnico",
    ),
    Cartao(
        "coordenadas",
        "Coordenadas divergentes",
        "Coletas cuja coordenada ficou longe da cadastrada no ponto (UC09).",
        "cadastro.cliente_ponto",
        "pages/clientes.py",
        "Clientes e pontos",
    ),
)


def cartoes_visiveis(permissoes: frozenset[str]) -> list[Cartao]:
    return [c for c in CARTOES if c.permissao in permissoes]


def _contagem(sb: Client, tabela: str, colunas: str = "*") -> Any:
    return sb.table(tabela).select(colunas, count="exact", head=True)


def _pendencias_abertas(sb: Client, tipo: str) -> Any:
    return _contagem(sb, "pendencia_importacao").eq("tipo", tipo).eq("resolvida", False)


CONSULTAS: dict[str, Callable[[Client, int], Any]] = {
    "pendencias": lambda sb, nivel: (
        _contagem(sb, "pendencia_importacao", "id_pendencia, lote_importacao!inner(status_lote)")
        .eq("resolvida", False)
        .lte("nivel_resolucao", nivel)
        .eq("lote_importacao.status_lote", "aguardando_liberacao")
    ),
    "lotes": lambda sb, _: _contagem(sb, "lote_importacao").eq("status_lote", "aguardando_liberacao"),
    "em_conferencia": lambda sb, _: _contagem(sb, "relatorio").eq("status_relatorio", "em_conferencia"),
    "devolvidos": lambda sb, _: (
        _contagem(sb, "relatorio").eq("status_relatorio", "em_conferencia").not_.is_("observacao_devolucao", "null")
    ),
    "alertas": lambda sb, _: (
        _contagem(
            sb, "alerta_desvio", "id_alerta, resultado_ensaio!inner(amostra!inner(relatorio!inner(status_relatorio)))"
        )
        .eq("status_alerta", "aberto")
        .eq("resultado_ensaio.amostra.relatorio.status_relatorio", "em_conferencia")
    ),
    "aprovacao": lambda sb, _: _contagem(sb, "relatorio").eq("status_relatorio", "conferido"),
    "ensaios": lambda sb, _: _pendencias_abertas(sb, "ensaio_desconhecido"),
    "coordenadas": lambda sb, _: _pendencias_abertas(sb, "coordenada_divergente"),
}


def contar(sb: Client, chave: str, nivel: int) -> int:
    return CONSULTAS[chave](sb, nivel).execute().count or 0
