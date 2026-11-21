"""Objetos simples trocados entre as etapas da pipeline. Ver docs/04-pipeline.md, "Catálogo de pendências"."""

from __future__ import annotations

from dataclasses import dataclass

# tipo -> (bloqueia a liberação, nível que resolve). Espelha o check de pendencia_importacao.tipo.
CATALOGO_PENDENCIAS: dict[str, tuple[bool, int]] = {
    "amostra_sem_ponto": (True, 1),
    "valor_nao_reconhecido": (True, 1),
    "sem_resultado": (False, 1),
    "ensaio_desconhecido": (True, 2),
    "coordenada_divergente": (False, 2),
    "unidade_divergente": (True, 3),
    "vmp_divergente": (True, 3),
    "criterio_faltante": (True, 3),
    "limite_conflitante": (False, 3),
    "amostra_ja_aprovada": (True, 3),
}


@dataclass(frozen=True)
class Pendencia:
    tipo: str
    mensagem: str
    codigo_amostra: str | None = None
    codigo_ensaio: str | None = None
    valor_original: str | None = None

    def __post_init__(self) -> None:
        if self.tipo not in CATALOGO_PENDENCIAS:
            raise ValueError(f"Tipo de pendência desconhecido: {self.tipo!r}")

    @property
    def bloqueante(self) -> bool:
        return CATALOGO_PENDENCIAS[self.tipo][0]

    @property
    def nivel_resolucao(self) -> int:
        return CATALOGO_PENDENCIAS[self.tipo][1]


@dataclass(frozen=True)
class LinhaRecusada:
    """Linha que não entra no lote (listada na prévia, nunca descartada em silêncio)."""

    linha_planilha: int
    motivo: str
    codigo_amostra: str | None = None


@dataclass(frozen=True)
class Aviso:
    """Informação para o técnico na prévia; não bloqueia nem vira pendência."""

    mensagem: str
    codigo_amostra: str | None = None
