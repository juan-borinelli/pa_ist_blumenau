"""UC10 · Regras do catálogo técnico: revisão de ensaio e analito normalizado.

Ver docs/04-pipeline.md, "Duplicidade de níveis na Portaria SES 1468/2022": `ensaio.analito` agrupa códigos do mesmo
parâmetro (sem acento, minúsculo), e o histórico (A7) e a correlação (A8) usam o analito, não o código.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CATEGORIAS = ("analitico", "controle_qualidade", "administrativo", "metadado_campo")


def normalizar_analito(texto: str | None) -> str | None:
    """'Chumbo Total ' -> 'chumbo total'; 'Paration-Metil' -> 'paration-metil'. Até 120 caracteres."""
    if not texto:
        return None
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    chave = re.sub(r"\s+", " ", sem_acento).strip().lower()[:120]
    return chave or None


@dataclass(frozen=True)
class RevisaoEnsaio:
    descricao: str
    descricao_resumida: str | None
    analito: str | None
    categoria: str
    avalia_conformidade: bool
    id_unidade: int | None
    id_celula: int | None
    concluir: bool  # True = situacao_cadastro 'ativo' (fecha as pendências ensaio_desconhecido)

    def erros(self) -> list[str]:
        erros = []
        if not self.descricao.strip():
            erros.append("Informe a descrição do ensaio.")
        if self.categoria not in CATEGORIAS:
            erros.append("Categoria inválida.")
        if self.avalia_conformidade and self.categoria != "analitico":
            erros.append("Só ensaio analítico é avaliado contra legislação.")
        if self.avalia_conformidade and self.id_unidade is None:
            erros.append("Ensaio avaliado precisa de unidade (é a unidade do relatório e da comparação).")
        if self.avalia_conformidade and not normalizar_analito(self.analito):
            erros.append("Ensaio avaliado precisa de analito (agrupa o histórico e a correlação).")
        if self.descricao_resumida and len(self.descricao_resumida) > 60:
            erros.append("Descrição resumida com mais de 60 caracteres.")
        return erros

    def para_rpc(self) -> dict[str, object]:
        """Corpo de revisar_ensaio(id, jsonb) (migration 0010)."""
        return {
            "descricao": self.descricao.strip(),
            "descricao_resumida": (self.descricao_resumida or "").strip() or None,
            "analito": normalizar_analito(self.analito),
            "categoria": self.categoria,
            "avalia_conformidade": self.avalia_conformidade,
            "id_unidade": self.id_unidade,
            "id_celula": self.id_celula,
            "situacao_cadastro": "ativo" if self.concluir else "pendente_revisao",
        }
