"""UC12 · Critério regulatório a partir do VMP digitado, versões por vigência e limite conflitante.

O VMP é digitado como na lei ("até 15,00", "de 6,00 a 9,00") e interpretado por pipeline/vmp.py, o mesmo
interpretador da verificação cruzada da importação. Critério já usado não muda: encerra a vigência e nasce outro.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from pipeline.numeros import decimal_para_texto_br, texto_br_para_decimal
from pipeline.unidades import CatalogoUnidades
from pipeline.vmp import VmpInterpretado, interpretar_vmp

_MOTIVO_SITUACAO = {
    "sem_limite": "Este VMP diz que a legislação não tem limite para o ensaio: não cadastre critério.",
    "desconhecido": "VMP 'PA' ainda não tem significado confirmado pelo IST (docs/06-decisoes.md, pergunta 7).",
    "nao_interpretado": "VMP não reconhecido. Use, por exemplo, 'até 15,00', 'de 6,00 a 9,00', 'inferior a 40' ou "
    "'Ausente'.",
}


def _decimal_opcional(texto: str | None) -> Decimal | None:
    t = (texto or "").strip()
    return texto_br_para_decimal(t) if t else None


@dataclass(frozen=True)
class NovoCriterio:
    id_legislacao: int
    id_classe: int | None
    id_ensaio: int
    id_matriz: int | None
    id_origem: int | None
    id_unidade: int
    texto_vmp: str
    vigencia_inicio: date
    vigencia_fim: date | None = None
    parecer_favoravel: str | None = None
    parecer_desfavoravel: str | None = None
    alarme_min: str | None = None  # como digitado, padrão BR
    alarme_max: str | None = None

    @property
    def vmp(self) -> VmpInterpretado:
        return interpretar_vmp(self.texto_vmp)

    def erros(self, unidades: CatalogoUnidades) -> list[str]:
        erros = []
        vmp = self.vmp
        if vmp.situacao != "limite":
            erros.append(_MOTIVO_SITUACAO[vmp.situacao])
        elif vmp.unidade and unidades.resolver(vmp.unidade) != self.id_unidade:
            erros.append(f"A unidade escrita no VMP ({vmp.unidade}) é diferente da unidade escolhida para o critério.")
        if self.vigencia_fim is not None and self.vigencia_fim < self.vigencia_inicio:
            erros.append("O fim da vigência é anterior ao início.")
        try:
            _decimal_opcional(self.alarme_min), _decimal_opcional(self.alarme_max)
        except ValueError:
            erros.append("Alarme deve ser número no padrão brasileiro (ex.: 12,5).")
        return erros

    def descricao(self) -> str:
        return self.vmp.descricao()

    def limite(self) -> tuple[object, ...]:
        """O que define o limite (para comparar critérios do mesmo analito)."""
        v = self.vmp
        return (
            v.tipo_limite,
            v.valor_min,
            v.min_estrito,
            v.valor_max,
            v.max_estrito,
            v.valor_qualitativo,
            self.id_unidade,
        )

    def para_banco(self) -> dict[str, object]:
        v = self.vmp

        def texto(d: Decimal | None) -> str | None:
            return None if d is None else str(d)

        return {
            "id_legislacao": self.id_legislacao,
            "id_classe": self.id_classe,
            "id_ensaio": self.id_ensaio,
            "id_matriz": self.id_matriz,
            "id_origem": self.id_origem,
            "id_unidade": self.id_unidade,
            "tipo_limite": v.tipo_limite,
            "valor_min_permitido": texto(v.valor_min),
            "min_estrito": v.min_estrito,
            "valor_max_permitido": texto(v.valor_max),
            "max_estrito": v.max_estrito,
            "valor_qualitativo": v.valor_qualitativo,
            "valor_min_alarme": texto(_decimal_opcional(self.alarme_min)),
            "valor_max_alarme": texto(_decimal_opcional(self.alarme_max)),
            "texto_vmp": self.texto_vmp.strip(),
            "parecer_favoravel": (self.parecer_favoravel or "").strip() or None,
            "parecer_desfavoravel": (self.parecer_desfavoravel or "").strip() or None,
            "vigencia_inicio": self.vigencia_inicio.isoformat(),
            "vigencia_fim": None if self.vigencia_fim is None else self.vigencia_fim.isoformat(),
        }


def limite_do_banco(c: Mapping[str, object]) -> tuple[object, ...]:
    """Mesmo formato de NovoCriterio.limite() para uma linha de criterio_regulatorio."""

    def dec(v: object) -> Decimal | None:
        return None if v is None else Decimal(str(v))

    return (
        c["tipo_limite"],
        dec(c["valor_min_permitido"]),
        c["min_estrito"],
        dec(c["valor_max_permitido"]),
        c["max_estrito"],
        c["valor_qualitativo"],
        c["id_unidade"],
    )


def _vigencias_sobrepostas(ini_a: date, fim_a: date | None, ini_b: date, fim_b: date | None) -> bool:
    return ini_a <= (fim_b or date.max) and ini_b <= (fim_a or date.max)


def limites_conflitantes(
    novo: NovoCriterio, existentes: Iterable[Mapping[str, object]], analito_por_ensaio: Mapping[int, str | None]
) -> list[Mapping[str, object]]:
    """Critérios ativos do MESMO analito, mesma legislação, classe, matriz e origem, vigência sobreposta e limite
    DIFERENTE (docs/04-pipeline.md, Portaria SES 1468). Limites iguais não são conflito."""
    analito = analito_por_ensaio.get(novo.id_ensaio)
    if not analito:
        return []
    conflitos = []
    for c in existentes:
        if not c["ativo"] or c["id_ensaio"] == novo.id_ensaio or analito_por_ensaio.get(c["id_ensaio"]) != analito:
            continue
        mesma_combinacao = (c["id_legislacao"], c["id_classe"], c["id_matriz"], c["id_origem"]) == (
            novo.id_legislacao,
            novo.id_classe,
            novo.id_matriz,
            novo.id_origem,
        )
        inicio, fim = date.fromisoformat(str(c["vigencia_inicio"])), c["vigencia_fim"]
        fim_d = None if fim is None else date.fromisoformat(str(fim))
        if (
            mesma_combinacao
            and _vigencias_sobrepostas(novo.vigencia_inicio, novo.vigencia_fim, inicio, fim_d)
            and limite_do_banco(c) != novo.limite()
        ):
            conflitos.append(c)
    return conflitos


def fim_da_versao_anterior(nova_inicio: date) -> date:
    """A versão anterior termina na véspera da nova (vigências inclusivas não se sobrepõem)."""
    return nova_inicio - timedelta(days=1)


def descricao_limite_banco(c: Mapping[str, object]) -> str:
    """'máximo v ≤ 15,00' para uma linha do banco (mesma redação da prévia do VMP)."""
    tipo, vmin, min_est, vmax, max_est, qual, _ = limite_do_banco(c)
    if tipo == "faixa":
        return f"faixa {decimal_para_texto_br(vmin)} ≤ v ≤ {decimal_para_texto_br(vmax)}"  # type: ignore[arg-type]
    if tipo == "maximo":
        return f"máximo v {'<' if max_est else '≤'} {decimal_para_texto_br(vmax)}"  # type: ignore[arg-type]
    if tipo == "minimo":
        return f"mínimo v {'>' if min_est else '≥'} {decimal_para_texto_br(vmin)}"  # type: ignore[arg-type]
    if tipo == "qualitativo":
        return f"qualitativo = {qual}"
    return "composto (avaliação manual no MVP)"
