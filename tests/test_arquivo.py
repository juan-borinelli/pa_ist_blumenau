"""A1 · validação do arquivo antes de abrir (docs/05-seguranca.md)."""

import io
import zipfile

import pytest

from pipeline import arquivo
from pipeline.arquivo import ArquivoInvalido, hash_sha256, validar_xlsx
from tests.fixtures.planilhas import amostra_resultado_xlsx


def _zip(entradas: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in entradas.items():
            z.writestr(nome, dados)
    return buf.getvalue()


def test_planilha_valida_abre_em_modo_leitura():
    wb = validar_xlsx(amostra_resultado_xlsx(), "Resultados.XLSX")
    assert wb.read_only
    wb.close()


@pytest.mark.parametrize(
    ("conteudo", "nome", "mensagem"),
    [
        (b"PK\x03\x04qualquer", "planilha.xls", ".xlsx"),
        (b"PK\x03\x04qualquer", "planilha.xlsm", ".xlsx"),
        (b"%PDF-1.7", "planilha.xlsx", "não é uma planilha"),
        (b"PK\x03\x04corrompido", "planilha.xlsx", "não é uma planilha"),
        (_zip({"qualquer.txt": b"x"}), "planilha.xlsx", "não é uma planilha"),
        (_zip({"xl/workbook.xml": b"<x/>", "xl/vbaProject.bin": b"macro"}), "planilha.xlsx", "macro"),
        (_zip({"xl/workbook.xml": b"<nao e xml valido"}), "planilha.xlsx", "Não foi possível ler"),
    ],
)
def test_recusa(conteudo, nome, mensagem):
    with pytest.raises(ArquivoInvalido, match=mensagem):
        validar_xlsx(conteudo, nome)


def test_recusa_maior_que_10_mb():
    with pytest.raises(ArquivoInvalido, match="10 MB"):
        validar_xlsx(b"PK\x03\x04" + b"0" * arquivo.TAMANHO_MAXIMO, "grande.xlsx")


def test_recusa_bomba_de_descompactacao(monkeypatch):
    monkeypatch.setattr(arquivo, "DESCOMPACTADO_MAXIMO", 1000)
    bomba = _zip({"xl/workbook.xml": b"0" * 2000})  # comprime para poucos bytes
    assert len(bomba) < 1000
    with pytest.raises(ArquivoInvalido, match="descompactada"):
        validar_xlsx(bomba, "bomba.xlsx")


def test_recusa_zip_com_entradas_demais(monkeypatch):
    monkeypatch.setattr(arquivo, "ENTRADAS_MAXIMAS", 3)
    with pytest.raises(ArquivoInvalido, match="estrutura interna"):
        validar_xlsx(_zip({f"x{i}": b"" for i in range(4)}), "muitos.xlsx")


def test_hash_sha256():
    assert hash_sha256(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
