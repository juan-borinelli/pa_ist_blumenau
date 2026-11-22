"""UC09 · Regras de cadastro de clientes e pontos de coleta, e o problema 3 no vínculo.

Problema 3 (docs/04-pipeline.md): a coordenada do ensaio 8438 é comparada com a do ponto quando a amostra é
vinculada (na importação ela ainda não tem ponto). Divergência vira pendência coordenada_divergente (nível 2,
não bloqueante); o valor original fica só na pendência.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from pipeline.coordenadas import Coordenada, comparar_com_ponto, distancia_m, extrair_coordenada

UFS = frozenset("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())


def so_digitos(texto: str | None) -> str:
    return re.sub(r"\D", "", texto or "")


def cnpj_valido(cnpj: str | None) -> bool:
    """Confere os dois dígitos verificadores. Aceita com ou sem máscara."""
    d = so_digitos(cnpj)
    if len(d) != 14 or len(set(d)) == 1:
        return False
    for tamanho in (12, 13):
        pesos = [*range(tamanho - 7, 1, -1), *range(9, 1, -1)]
        soma = sum(int(n) * p for n, p in zip(d[:tamanho], pesos, strict=True))
        dv = 0 if soma % 11 < 2 else 11 - soma % 11
        if int(d[tamanho]) != dv:
            return False
    return True


def ler_coordenada(texto: str | None) -> Decimal | None:
    """'-26,9' ou '-26.900000' -> Decimal. Levanta ValueError se não for número."""
    t = (texto or "").strip().replace(",", ".")
    if not t:
        return None
    try:
        return Decimal(t)
    except InvalidOperation as exc:
        raise ValueError(texto) from exc


@dataclass(frozen=True)
class Cliente:
    razao_social: str
    nome_reduzido: str | None
    cnpj: str | None
    email: str | None
    telefone: str | None

    def erros(self) -> list[str]:
        erros = []
        if not 2 <= len(self.razao_social.strip()) <= 150:
            erros.append("Razão social deve ter de 2 a 150 caracteres.")
        if self.cnpj and not cnpj_valido(self.cnpj):
            erros.append("CNPJ inválido.")
        if self.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.email.strip()):
            erros.append("E-mail inválido.")
        return erros

    def para_banco(self) -> dict[str, object]:
        return {
            "razao_social": self.razao_social.strip(),
            "nome_reduzido": (self.nome_reduzido or "").strip() or None,
            "cnpj": so_digitos(self.cnpj) or None,
            "email": (self.email or "").strip() or None,
            "telefone": (self.telefone or "").strip() or None,
        }


@dataclass(frozen=True)
class Ponto:
    id_cliente: int
    nome_ponto: str
    codigo_ponto: str | None
    cidade: str | None
    uf: str | None
    latitude: str | None  # como digitado
    longitude: str | None
    id_origem_padrao: int | None

    def _coordenadas(self) -> tuple[Decimal | None, Decimal | None]:
        return ler_coordenada(self.latitude), ler_coordenada(self.longitude)

    def erros(self) -> list[str]:
        erros = []
        if not self.nome_ponto.strip():
            erros.append("Informe o nome do ponto.")
        if self.uf and self.uf.strip().upper() not in UFS:
            erros.append("UF inválida.")
        try:
            lat, lon = self._coordenadas()
        except ValueError:
            return [*erros, "Latitude e longitude devem ser números (ex.: -26,900000)."]
        if (lat is None) != (lon is None):
            erros.append("Informe latitude e longitude juntas, ou nenhuma.")
        if lat is not None and not -90 <= lat <= 90:
            erros.append("Latitude fora de -90 a 90.")
        if lon is not None and not -180 <= lon <= 180:
            erros.append("Longitude fora de -180 a 180.")
        for valor in (lat, lon):
            if valor is not None and valor.as_tuple().exponent < -6:  # type: ignore[operator]
                erros.append("Use no máximo 6 casas decimais nas coordenadas.")
                break
        return erros

    def para_banco(self) -> dict[str, object]:
        lat, lon = self._coordenadas()
        return {
            "id_cliente": self.id_cliente,
            "nome_ponto": self.nome_ponto.strip(),
            "codigo_ponto": (self.codigo_ponto or "").strip() or None,
            "cidade": (self.cidade or "").strip() or None,
            "uf": (self.uf or "").strip().upper() or None,
            "latitude": None if lat is None else str(lat),
            "longitude": None if lon is None else str(lon),
            "id_origem_padrao": self.id_origem_padrao,
        }


@dataclass(frozen=True)
class ColetaComCoordenada:
    id_lote: int
    id_amostra: int
    codigo_amostra: str
    coordenada: str  # amostra.coordenada_coleta


def pendencias_de_coordenada(
    coletas: list[ColetaComCoordenada], ponto: Coordenada | None, tolerancia_m: float, nome_ponto: str
) -> list[dict[str, object]]:
    """Linhas de pendencia_importacao (coordenada_divergente, nível 2, não bloqueante) para o vínculo."""
    pendencias = []
    for c in coletas:
        coord = extrair_coordenada(c.coordenada)
        if coord is None:
            continue  # não é coordenada válida
        situacao = comparar_com_ponto(coord, ponto, tolerancia_m)
        if situacao == "ok":
            continue
        if situacao == "sem_coordenada_no_ponto":
            mensagem = f"Amostra {c.codigo_amostra}: o ponto {nome_ponto} não tem coordenadas; a coleta informou uma"
        else:
            assert ponto is not None
            metros = round(distancia_m(coord, ponto))
            mensagem = (
                f"Amostra {c.codigo_amostra}: coleta a {metros} m do ponto {nome_ponto} (tolerância {tolerancia_m:g} m)"
            )
        if not coord.em_santa_catarina:
            mensagem += "; a coordenada está fora de Santa Catarina"
        pendencias.append(
            {
                "id_lote": c.id_lote,
                "id_amostra": c.id_amostra,
                "tipo": "coordenada_divergente",
                "bloqueante": False,
                "nivel_resolucao": 2,
                "mensagem": mensagem[:500],
                "valor_original": c.coordenada,
            }
        )
    return pendencias


@dataclass(frozen=True)
class Usuario:
    """UC13 · Linha de `usuario` (o e-mail e a senha ficam só no Supabase Auth)."""

    nome: str
    id_cargo: int
    matricula: str | None = None
    registro_profissional: str | None = None
    funcao: str | None = None

    def erros(self) -> list[str]:
        erros = []
        if not 2 <= len(self.nome.strip()) <= 150:
            erros.append("Nome deve ter de 2 a 150 caracteres.")
        if self.id_cargo not in (1, 2, 3):
            erros.append("Cargo inválido.")
        for rotulo, valor, limite in (
            ("Matrícula", self.matricula, 30),
            ("Registro profissional", self.registro_profissional, 30),
            ("Função", self.funcao, 80),
        ):
            if valor and len(valor.strip()) > limite:
                erros.append(f"{rotulo} com mais de {limite} caracteres.")
        return erros

    def para_banco(self) -> dict[str, object]:
        return {
            "nome": self.nome.strip(),
            "id_cargo": self.id_cargo,
            "matricula": (self.matricula or "").strip() or None,
            "registro_profissional": (self.registro_profissional or "").strip() or None,
            "funcao": (self.funcao or "").strip() or None,
        }
