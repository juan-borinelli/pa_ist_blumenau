"""Leitura do PDF de legislação num processo separado (auditoria de segurança de 21/12/2026, achado 15).

O pdfminer descompacta cada página sem teto (zlib.decompress sem max_length): um PDF de poucos KB pode virar GB.
Rodando aqui, num processo filho chamado por pipeline/legislacao_pdf.py, o que estourar derruba só este processo,
não o Streamlit de todos. Camadas:

1. teto de bytes descompactados (soma de todas as páginas), aplicado dentro do zlib que o pdfminer usa;
2. teto de caracteres por página, antes de montar as palavras;
3. teto de memória do processo (RLIMIT_AS; vale no Linux, que é onde o app roda);
4. tempo máximo (aplicado por quem chama).

Uso: python -I pdf_isolado.py <paginas_max> <caracteres_por_pagina> <descompactado_max> <memoria_max>
Entrada: bytes do PDF no stdin. Saída: JSON no stdout, {"paginas": [[texto, [palavra, ...]], ...]} ou {"erro": "..."}.
Este arquivo não importa nada do projeto (roda com -I, fora do pacote).
"""

from __future__ import annotations

import io
import json
import sys
import zlib


class Excedido(BaseException):  # noqa: N818 - BaseException: o pdfminer tem `except Exception` em vários pontos
    """Passou do teto de bytes descompactados."""


class _ZlibLimitado:
    """Substitui o módulo zlib dentro do pdfminer: mesmo comportamento, com teto total de saída."""

    error = zlib.error

    def __init__(self, limite: int) -> None:
        self.restante = limite

    def _contar(self, saida: bytes, sobrou: bytes) -> bytes:
        if sobrou or len(saida) > self.restante:
            raise Excedido
        self.restante -= len(saida)
        return saida

    def decompress(self, dados: bytes, *args: object, **kwargs: object) -> bytes:
        d = zlib.decompressobj()
        saida = d.decompress(dados, self.restante + 1)
        self._contar(saida, d.unconsumed_tail)
        if not d.eof:
            raise zlib.error("Error -5 while decompressing data: incomplete or truncated stream")
        return saida

    def decompressobj(self, *args: object, **kwargs: object) -> _ObjetoLimitado:
        return _ObjetoLimitado(self, zlib.decompressobj(*args, **kwargs))


class _ObjetoLimitado:
    def __init__(self, dono: _ZlibLimitado, d: zlib._Decompress) -> None:
        self._dono, self._d = dono, d

    def decompress(self, dados: bytes, max_length: int = 0) -> bytes:
        teto = self._dono.restante + 1
        saida = self._d.decompress(dados, min(max_length, teto) if max_length else teto)
        # com max_length do chamador, sobra legítima fica no unconsumed_tail; só o teto do app é erro
        sobrou = self._d.unconsumed_tail if not max_length or max_length > teto else b""
        return self._dono._contar(saida, sobrou)

    def __getattr__(self, nome: str) -> object:
        return getattr(self._d, nome)


def _limitar_memoria(maximo: int) -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (maximo, maximo))
    except (ImportError, ValueError, OSError):
        pass  # macOS/Windows não aplicam RLIMIT_AS; ficam o teto de bytes, o de caracteres e o tempo


def _responder(dados: dict) -> None:
    json.dump(dados, sys.stdout, ensure_ascii=False)


def main() -> int:
    paginas_max, caracteres_max, descompactado_max, memoria_max = (int(a) for a in sys.argv[1:5])
    conteudo = sys.stdin.buffer.read()
    _limitar_memoria(memoria_max)

    import pdfminer.pdftypes
    import pdfplumber

    pdfminer.pdftypes.zlib = _ZlibLimitado(descompactado_max)  # type: ignore[assignment]
    try:
        with pdfplumber.open(io.BytesIO(conteudo)) as pdf:
            if len(pdf.pages) > paginas_max:
                _responder({"erro": "paginas"})
                return 0
            paginas = []
            for p in pdf.pages:
                if len(p.chars) > caracteres_max:
                    _responder({"erro": "caracteres"})
                    return 0
                palavras = [{k: w[k] for k in ("text", "x0", "x1", "top", "bottom")} for w in p.extract_words()]
                paginas.append([p.extract_text() or "", palavras])
    except Excedido:
        _responder({"erro": "descompactado"})
        return 0
    except MemoryError:
        _responder({"erro": "memoria"})
        return 0
    except Exception:
        _responder({"erro": "ilegivel"})
        return 0
    _responder({"paginas": paginas})
    return 0


if __name__ == "__main__":
    sys.exit(main())
