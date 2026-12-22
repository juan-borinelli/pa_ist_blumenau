"""A1 · detecção de layout e adaptação para o formato canônico (docs/04-pipeline.md, "Layouts de entrada")."""

from decimal import Decimal

import pytest

from pipeline.layouts import COLUNAS_CANONICAS, LayoutInvalido, adaptar, detectar_layout
from tests.fixtures.planilhas import linhas_amostra_resultado, linhas_expedicao


def test_detecta_os_dois_layouts():
    assert detectar_layout(linhas_amostra_resultado()[0]) == "amostra_resultado"
    assert detectar_layout(linhas_expedicao()[0]) == "expedicao"
    assert detectar_layout([" Código Amostra ", "Código Amostra Externo", "Data Coleta", "Data Conclusão"]) == (
        "amostra_resultado"
    )


@pytest.mark.parametrize("cabecalho", [["Nome", "Valor"], ["Código Amostra", "Data Coleta"], []])
def test_recusa_cabecalho_desconhecido(cabecalho):
    with pytest.raises(LayoutInvalido, match="Cabeçalho não reconhecido"):
        detectar_layout(cabecalho)


def test_planilha_vazia():
    with pytest.raises(LayoutInvalido, match="vazia"):
        adaptar([])


class TestAmostraResultado:
    def setup_method(self):
        self.layout, self.df, self.avisos = adaptar(linhas_amostra_resultado())

    def test_formato_canonico(self):
        assert self.layout == "amostra_resultado"
        assert list(self.df.columns) == COLUNAS_CANONICAS
        assert not self.avisos

    def test_melt_descarta_vazios_e_guarda_placeholder(self):
        # 3 amostras: 9 + 8 + 2 células preenchidas
        assert len(self.df) == 19
        assert "________" in set(self.df["resultado_original"])

    def test_ensaio_pelo_codigo_mesmo_sem_nome_ou_com_nome_repetido(self):
        a1 = self.df[self.df["codigo_amostra"] == "90001/2026"].set_index("codigo_ensaio")
        assert a1.loc["3586", "descricao_ensaio"] == ""  # "3586 - " vem sem nome
        assert a1.loc["3586", "resultado_original"] == -27.7
        a2 = self.df[self.df["codigo_amostra"] == "90002/2026"]
        assert set(a2.loc[a2["descricao_ensaio"] == "pH", "codigo_ensaio"]) == {"793"}  # pH 793 ≠ 794

    def test_tipo_da_celula_preservado(self):
        valores = set(map(type, self.df["resultado_original"]))
        assert valores == {str, float, int}

    def test_cabecalho_da_amostra_repetido_em_cada_resultado(self):
        a3 = self.df[self.df["codigo_amostra"] == "90003/2026"]
        assert set(a3["data_coleta"]) == {"04/03/2026 10:30:00"}
        assert set(a3["codigo_externo"]) == {"90003.BNU.2026"}
        assert a3["linha_planilha"].tolist() == [4, 4]


def test_amostra_resultado_coluna_estranha_vira_aviso():
    linhas = linhas_amostra_resultado()
    linhas[0] = [*linhas[0], "Observação"]
    _, _, avisos = adaptar(linhas)
    assert [a.mensagem for a in avisos] == ["Coluna 'Observação' ignorada: não está no formato 'código - ensaio'."]


def test_amostra_resultado_ensaio_em_duas_colunas_e_recusado():
    linhas = linhas_amostra_resultado()
    linhas[0] = [*linhas[0][:-1], "794 - pH (duplicado)"]
    with pytest.raises(LayoutInvalido, match="794"):
        adaptar(linhas)


def test_amostra_resultado_espacos_contam_como_vazio_e_linha_vazia_e_ignorada():
    linhas = linhas_amostra_resultado()
    linhas[3][4] = "   "
    linhas.append([None] * len(linhas[0]))
    _, df, _ = adaptar(linhas)
    assert len(df) == 19


class TestExpedicao:
    def setup_method(self):
        self.layout, self.df, self.avisos = adaptar(linhas_expedicao())

    def test_formato_canonico(self):
        assert self.layout == "expedicao"
        assert list(self.df.columns) == COLUNAS_CANONICAS
        assert len(self.df) == 9
        assert not self.avisos  # Número Proposta, Id Contrato etc. são aceitas e ignoradas

    def test_codigo_inteiro_vira_texto_sem_ponto_zero(self):
        assert set(self.df["codigo_amostra"]) == {"70001", "70002"}
        assert set(self.df["codigo_ensaio"]) == {"16", "6178", "793", "782", "8437", "8438", "48"}

    def test_unidades_e_lq(self):
        thm = self.df[self.df["codigo_ensaio"] == "6178"].iloc[0]
        assert (thm["unidade_trabalho"], thm["vmp_1"], thm["unidade_legis_1"]) == ("µg/L", "até 0,10", "mg/L")
        assert thm["lq"] == Decimal("8")
        foto = self.df[self.df["codigo_ensaio"] == "8437"].iloc[0]
        assert foto["unidade_trabalho"] is None  # '  ' vira None
        assert foto["lq"] is None
        turbidez = self.df[self.df["codigo_ensaio"] == "48"].iloc[0]
        assert turbidez["lq"] == Decimal("0.05")

    def test_descricao_ponto_e_status(self):
        assert set(self.df["descricao_ponto"]) == {"Ponto Fictício A (Saída)", "Poço Exemplo B"}
        assert set(self.df["status_ultralims"]) == {"Conferido"}


def test_expedicao_coluna_nova_vira_aviso():
    linhas = linhas_expedicao()
    linhas[0] = [*linhas[0], "Coluna Nova"]
    _, _, avisos = adaptar(linhas)
    assert [a.mensagem for a in avisos] == ["Coluna 'Coluna Nova' ignorada: não é usada pelo sistema."]


# ---------------- planilha que se expande na leitura (auditoria de 04/12, item 12) ----------------
def _xlsx_minimo(linhas_xml: str, dimensao: str = "") -> bytes:
    """.xlsx de poucos KB montado à mão: o tamanho real vem dos atributos r= das linhas e células."""
    import io
    import zipfile

    partes = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'  # noqa: E501
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'  # noqa: E501
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'  # noqa: E501
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '  # noqa: E501
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="A" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'  # noqa: E501
            "</Relationships>"
        ),
        "xl/worksheets/sheet1.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"{dimensao}<sheetData>{linhas_xml}</sheetData></worksheet>"
        ),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, texto in partes.items():
            z.writestr(nome, texto)
    return buf.getvalue()


_CELULA = '<c r="{ref}" t="inlineStr"><is><t>1</t></is></c>'


def test_linha_de_indice_enorme_e_recusada_sem_materializar():
    # recusada já na varredura do validar_xlsx, antes do openpyxl (auditoria de 21/12, achado 3)
    from pipeline.arquivo import LINHAS_MAXIMAS, ArquivoInvalido, validar_xlsx

    conteudo = _xlsx_minimo(
        f'<row r="1">{_CELULA.format(ref="A1")}</row><row r="200000000">{_CELULA.format(ref="A200000000")}</row>'
    )
    assert len(conteudo) < 5_000
    with pytest.raises(ArquivoInvalido, match=str(LINHAS_MAXIMAS)):
        validar_xlsx(conteudo, "x.xlsx")


def test_ler_linhas_confere_os_tetos_de_novo(monkeypatch):
    """Segunda barreira: mesmo que a varredura deixe passar, ler_linhas recusa acima dos tetos."""
    from pipeline import layouts
    from pipeline.arquivo import validar_xlsx

    conteudo = _xlsx_minimo("".join(f'<row r="{i}">{_CELULA.format(ref=f"A{i}")}</row>' for i in range(1, 6)))
    wb = validar_xlsx(conteudo, "x.xlsx")
    monkeypatch.setattr(layouts, "LINHAS_MAXIMAS", 3)
    with pytest.raises(LayoutInvalido, match="3 linhas"):
        layouts.ler_linhas(wb)


def test_coluna_xfd_e_recusada():
    from pipeline.arquivo import ArquivoInvalido, validar_xlsx
    from pipeline.layouts import ler_linhas

    conteudo = _xlsx_minimo(f'<row r="1">{_CELULA.format(ref="A1")}{_CELULA.format(ref="XFD1")}</row>')
    with pytest.raises(ArquivoInvalido, match="colunas"):
        ler_linhas(validar_xlsx(conteudo, "x.xlsx"))


def test_planilha_normal_passa_pelos_tetos():
    from pipeline.arquivo import validar_xlsx
    from pipeline.layouts import ler_linhas

    conteudo = _xlsx_minimo(
        "".join(
            f'<row r="{i}">{_CELULA.format(ref=f"A{i}")}{_CELULA.format(ref=f"LP{i}")}</row>' for i in range(1, 701)
        )  # noqa: E501
    )
    linhas = ler_linhas(validar_xlsx(conteudo, "x.xlsx"))
    assert len(linhas) == 700 and len(linhas[0]) == 328  # LP = coluna 328
