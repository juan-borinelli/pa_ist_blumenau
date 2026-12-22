"""Auditoria de 21/12/2026, achado 15: o PDF de legislação é lido num processo separado, com tetos."""

import zlib

import pytest

from pipeline import legislacao_pdf
from pipeline.arquivo import ArquivoInvalido


def _pdf(conteudo: bytes, flate: bool = True, paginas: int = 1) -> bytes:
    """PDF mínimo com `paginas` páginas, cada uma com o seu stream (mesmo conteúdo), fonte Helvetica padrão."""
    stream = zlib.compress(conteudo) if flate else conteudo
    filtro = b"/Filter /FlateDecode " if flate else b""
    kids = b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(paginas))
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % paginas,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i in range(paginas):
        objs.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            b"/Contents %d 0 R >>" % (5 + 2 * i)
        )
        objs.append(b"<< " + filtro + b"/Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    saida, posicoes = b"%PDF-1.4\n", []
    for n, obj in enumerate(objs, start=1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % n + obj + b"\nendobj\n"
    xref = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    saida += b"".join(b"%010d 00000 n \n" % p for p in posicoes)
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return saida


TEXTO = b"BT /F1 12 Tf 72 700 Td (Ensaios da Legislacao) Tj ET"


def test_pdf_simples_lido_no_processo_isolado():
    ((texto, palavras),) = legislacao_pdf.extrair_paginas(_pdf(TEXTO))
    assert "Ensaios da Legislacao" in texto
    assert [p["text"] for p in palavras] == ["Ensaios", "da", "Legislacao"]
    assert set(palavras[0]) == {"text", "x0", "x1", "top", "bottom"}


def test_bomba_de_descompactacao_recusada(monkeypatch):
    monkeypatch.setattr(legislacao_pdf, "DESCOMPACTADO_MAXIMO_PDF", 1_000_000)
    bomba = _pdf(TEXTO + b"\n" + b" " * 5_000_000)  # 5 MB de espaços viram poucos KB comprimidos
    assert len(bomba) < 50_000
    with pytest.raises(ArquivoInvalido, match="conteúdo grande demais"):
        legislacao_pdf.extrair_paginas(bomba)


def test_bomba_soma_todas_as_paginas(monkeypatch):
    monkeypatch.setattr(legislacao_pdf, "DESCOMPACTADO_MAXIMO_PDF", 1_000_000)
    with pytest.raises(ArquivoInvalido, match="conteúdo grande demais"):
        legislacao_pdf.extrair_paginas(_pdf(TEXTO + b"\n" + b" " * 400_000, paginas=3))


def test_pagina_com_caracteres_demais_recusada(monkeypatch):
    monkeypatch.setattr(legislacao_pdf, "CARACTERES_POR_PAGINA", 100)
    with pytest.raises(ArquivoInvalido, match="texto demais"):
        legislacao_pdf.extrair_paginas(_pdf(b"BT /F1 12 Tf 72 700 Td (" + b"a" * 500 + b") Tj ET"))


def test_paginas_demais_recusadas(monkeypatch):
    monkeypatch.setattr(legislacao_pdf, "PAGINAS_MAXIMAS", 2)
    with pytest.raises(ArquivoInvalido, match="mais de 2 páginas"):
        legislacao_pdf.extrair_paginas(_pdf(TEXTO, paginas=3))


def test_tempo_esgotado_recusado(monkeypatch):
    monkeypatch.setattr(legislacao_pdf, "TEMPO_MAXIMO_PDF", 0.01)
    with pytest.raises(ArquivoInvalido, match="demorou demais"):
        legislacao_pdf.extrair_paginas(_pdf(TEXTO))


def test_pdf_corrompido_no_processo_isolado_vira_mensagem_segura():
    with pytest.raises(ArquivoInvalido, match="Não foi possível ler o PDF"):
        legislacao_pdf.extrair_paginas(b"%PDF-1.4 lixo")
