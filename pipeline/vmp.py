"""Problema 2 · Interpretação do VMP escrito como texto ('até 15,00', 'de 6,00 a 9,00').

Usado no cadastro de critérios (UC12) e na verificação cruzada da importação (layout expedicao).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from pipeline.numeros import NUMERO_BR, decimal_para_texto_br, texto_br_para_decimal

# a unidade não começa com dígito, ponto nem vírgula: 'até 4.61' não vira máximo 4 com unidade '.61'
_UNIDADE = r"\s*(?P<unidade>[^\d\s.,][^\s]*)?"


def _num(nome: str) -> str:
    return f"(?P<{nome}>{NUMERO_BR})"


_PADROES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(rf"^(?:ate|<=|≤)\s*{_num('max')}{_UNIDADE}$"), "maximo"),
    (re.compile(rf"^(?:inferior a|menor que|<)\s*{_num('max')}{_UNIDADE}$"), "maximo_estrito"),
    (re.compile(rf"^(?:de|entre)\s*{_num('min')}\s*(?:a|e|ate)\s*{_num('max')}{_UNIDADE}$"), "faixa"),
    (re.compile(rf"^(?:minimo de|no minimo|>=|≥)\s*{_num('min')}{_UNIDADE}$"), "minimo"),
    (re.compile(rf"^(?:superior a|maior que|>)\s*{_num('min')}{_UNIDADE}$"), "minimo_estrito"),
]
_SEM_LIMITE = {"", "n.a", "n.a.", "na", "n/a", "nao cadastrado", "nao aplicavel"}
_AUSENTE = {"ausente", "ausencia", "ausentes"}
_DESCONHECIDOS = {"pa"}  # perguntar ao IST (docs/06-decisoes.md, pergunta 7)


@dataclass(frozen=True)
class VmpInterpretado:
    situacao: str  # limite | sem_limite | desconhecido | nao_interpretado
    tipo_limite: str | None = None  # faixa | maximo | minimo | qualitativo | composto
    valor_min: Decimal | None = None
    min_estrito: bool = False
    valor_max: Decimal | None = None
    max_estrito: bool = False
    valor_qualitativo: str | None = None
    unidade: str | None = None
    texto: str = ""

    def descricao(self) -> str:
        if self.situacao != "limite":
            return self.situacao.replace("_", " ")
        vmin = decimal_para_texto_br(self.valor_min) if self.valor_min is not None else None
        vmax = decimal_para_texto_br(self.valor_max) if self.valor_max is not None else None
        if self.tipo_limite == "faixa":
            return f"faixa {vmin} ≤ v ≤ {vmax}"
        if self.tipo_limite == "maximo":
            return f"máximo v {'<' if self.max_estrito else '≤'} {vmax}"
        if self.tipo_limite == "minimo":
            return f"mínimo v {'>' if self.min_estrito else '≥'} {vmin}"
        if self.tipo_limite == "qualitativo":
            return f"qualitativo = {self.valor_qualitativo}"
        return "composto (avaliação manual no MVP)"


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    # NFKD remove '≤' e '≥'; preserve-os
    if "≤" in texto or "≥" in texto:
        sem_acento = texto.lower()
    return re.sub(r"\s+", " ", sem_acento.strip().lower())


def interpretar_vmp(texto: str | None) -> VmpInterpretado:
    original = (texto or "").strip()
    t = _normalizar(original)

    if t in _SEM_LIMITE:
        return VmpInterpretado(situacao="sem_limite", texto=original)
    if t in _AUSENTE:
        return VmpInterpretado(
            situacao="limite", tipo_limite="qualitativo", valor_qualitativo="Ausente", texto=original
        )
    if t in _DESCONHECIDOS:
        return VmpInterpretado(situacao="desconhecido", texto=original)
    if " ou " in t:
        return VmpInterpretado(situacao="limite", tipo_limite="composto", texto=original)

    for regex, tipo in _PADROES:
        m = regex.match(t)
        if not m:
            continue
        grupos = m.groupdict()
        vmin = texto_br_para_decimal(grupos["min"]) if grupos.get("min") else None
        vmax = texto_br_para_decimal(grupos["max"]) if grupos.get("max") else None
        unidade = _unidade_original(original, grupos.get("unidade"))
        if tipo == "faixa" and vmin is not None and vmax is not None and vmin > vmax:
            return VmpInterpretado(situacao="nao_interpretado", texto=original)
        return VmpInterpretado(
            situacao="limite",
            tipo_limite=tipo.removesuffix("_estrito"),
            valor_min=vmin,
            min_estrito=tipo == "minimo_estrito",
            valor_max=vmax,
            max_estrito=tipo == "maximo_estrito",
            unidade=unidade,
            texto=original,
        )
    return VmpInterpretado(situacao="nao_interpretado", texto=original)


def _unidade_original(original: str, unidade_normalizada: str | None) -> str | None:
    """Recupera a unidade com a grafia original (com acento e maiúsculas)."""
    if not unidade_normalizada:
        return None
    pedaco = original.strip().split()[-1]
    # tira só o número colado à esquerda ('0,10µg/L'); dígitos da unidade ficam ('NMP/100mL')
    return re.sub(r"^-?[\d.,]+", "", pedaco) or unidade_normalizada
