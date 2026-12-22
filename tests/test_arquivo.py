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


# ---------------- auditoria de 21/12/2026, achados 3 e 13: varredura antes do openpyxl ----------------
_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _xlsx_com_aba(aba: bytes, textos: bytes | None = None) -> bytes:
    partes = {"xl/workbook.xml": b"<workbook/>", "xl/worksheets/sheet1.xml": aba}
    if textos is not None:
        partes["xl/sharedStrings.xml"] = textos
    return _zip(partes)


def _aba(*linhas: bytes) -> bytes:
    return f"<worksheet {_NS}><sheetData>".encode() + b"".join(linhas) + b"</sheetData></worksheet>"


@pytest.fixture
def sem_openpyxl(monkeypatch):
    """Falha o teste se o arquivo chegar ao openpyxl: a recusa tem de vir antes."""

    def proibido(*a, **k):
        raise AssertionError("load_workbook chamado antes da varredura recusar")

    monkeypatch.setattr(arquivo, "load_workbook", proibido)


def test_linha_com_celulas_demais_recusada_antes_de_abrir(sem_openpyxl):
    linha = b"<row>" + b"<c/>" * (arquivo.COLUNAS_MAXIMAS + 1) + b"</row>"
    with pytest.raises(ArquivoInvalido, match="colunas"):
        validar_xlsx(_xlsx_com_aba(_aba(linha)), "bomba.xlsx")


def test_coluna_alta_pelo_endereco_recusada(sem_openpyxl):
    with pytest.raises(ArquivoInvalido, match="colunas"):
        validar_xlsx(_xlsx_com_aba(_aba(b'<row r="1"><c r="ZZZ1"/></row>')), "bomba.xlsx")


def test_indice_de_linha_alto_recusado(sem_openpyxl):
    linha = f'<row r="{arquivo.LINHAS_MAXIMAS + 1}"><c/></row>'.encode()
    with pytest.raises(ArquivoInvalido, match="linhas"):
        validar_xlsx(_xlsx_com_aba(_aba(linha)), "bomba.xlsx")


def test_celulas_demais_no_total_recusadas(sem_openpyxl, monkeypatch):
    monkeypatch.setattr(arquivo, "CELULAS_MAXIMAS", 10)
    with pytest.raises(ArquivoInvalido, match="células"):
        validar_xlsx(_xlsx_com_aba(_aba(*[b"<row>" + b"<c/>" * 5 + b"</row>"] * 3)), "bomba.xlsx")


def test_textos_compartilhados_demais_recusados(sem_openpyxl, monkeypatch):
    monkeypatch.setattr(arquivo, "TEXTOS_MAXIMOS", 5)
    textos = f"<sst {_NS}>".encode() + b"<si><t>a</t></si>" * 6 + b"</sst>"
    with pytest.raises(ArquivoInvalido, match="textos"):
        validar_xlsx(_xlsx_com_aba(_aba(b"<row><c/></row>"), textos), "bomba.xlsx")


def test_parte_grande_demais_recusada(sem_openpyxl, monkeypatch):
    monkeypatch.setattr(arquivo, "PARTE_MAXIMA", 1000)
    with pytest.raises(ArquivoInvalido, match="grande demais"):
        validar_xlsx(_xlsx_com_aba(_aba(b"<row>" + b"<c/>" * 400 + b"</row>")), "bomba.xlsx")
