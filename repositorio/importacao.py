"""UC02 · Catálogo para a prévia e gravação do lote (gravar_lote, migration 0009)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from supabase import Client

from login import exigir_permissao
from pipeline.esquema import codigo_amostra_valido
from pipeline.importacao import CatalogoImportacao, Previa, montar_payload
from pipeline.unidades import CatalogoUnidades, chave_unidade
from repositorio import em_blocos, executar, todas_as_linhas


def carregador_de_catalogo(sb: Client) -> Callable[[list[str]], CatalogoImportacao]:
    """Função que a pipeline chama com os códigos de amostra do arquivo (só essas amostras são consultadas)."""

    def carregar(codigos: list[str]) -> CatalogoImportacao:
        ensaios = todas_as_linhas(lambda: sb.table("ensaio").select("codigo_ensaio, categoria").order("id_ensaio"))
        apelidos = todas_as_linhas(lambda: sb.table("unidade_alias").select("alias, id_unidade").order("alias"))
        aliases = todas_as_linhas(
            lambda: sb.table("ponto_alias").select("texto_normalizado, id_ponto_coleta").order("texto_normalizado")
        )
        aprovadas: set[str] = set()
        em_andamento: dict[str, str] = {}
        validos = [c for c in codigos if codigo_amostra_valido(c)]  # os inválidos serão recusados na prévia
        for bloco in em_blocos(validos):
            existentes = (
                sb.table("amostra")
                .select("codigo_interno, status_amostra, id_lote, lote_importacao(status_lote)")
                .in_("codigo_interno", list(bloco))
                .execute()
                .data
            )
            for a in existentes:
                motivo = _motivo_em_andamento(a)
                if a["status_amostra"] == "aprovada":
                    aprovadas.add(a["codigo_interno"])
                elif motivo:
                    em_andamento[a["codigo_interno"]] = motivo
        return CatalogoImportacao(
            categorias={e["codigo_ensaio"]: e["categoria"] for e in ensaios},
            aliases_ponto={a["texto_normalizado"]: a["id_ponto_coleta"] for a in aliases},
            amostras_aprovadas=aprovadas,
            amostras_em_andamento=em_andamento,
            unidades=CatalogoUnidades(apelidos={chave_unidade(u["alias"]): u["id_unidade"] for u in apelidos}),
        )

    return carregar


def _motivo_em_andamento(amostra: dict[str, Any]) -> str | None:
    """Mesma regra da gravar_lote: só reimporta amostra 'importada' fora de lote aguardando liberação."""
    status = amostra["status_amostra"]
    if status == "aprovada":
        return None
    if status != "importada":
        return f"já está com status '{status.replace('_', ' ')}' e não pode ser reimportada"
    lote = amostra.get("lote_importacao") or {}
    if lote.get("status_lote") == "aguardando_liberacao":
        return f"já está no lote {amostra['id_lote']}, aguardando liberação (cancele esse lote para reimportar)"
    return None


def lotes_com_mesmo_arquivo(sb: Client, hash_sha256: str) -> list[dict[str, Any]]:
    """Todos os lotes já importados deste arquivo, inclusive cancelados (o aviso mostra a situação de cada um)."""
    return (
        sb.table("lote_importacao")
        .select("id_lote, status_lote")
        .eq("hash_sha256", hash_sha256)
        .order("id_lote")
        .execute()
        .data
    )


def gravar_lote(sb: Client, previa: Previa) -> int:
    """Grava tudo numa transação. Levanta ErroNegocio com mensagem do banco quando uma regra é violada."""
    exigir_permissao("lote.importar")
    return executar(sb.rpc("gravar_lote", {"p_lote": montar_payload(previa)})).data
