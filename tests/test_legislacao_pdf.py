"""UC12 · Importação do PDF "Ensaios da Legislação" do UltraLIMS: leitura por posição, VMP e plano.

As páginas são montadas aqui (palavras com posição), sem PDF real: os PDFs do IST ficam só em input/.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from pipeline.arquivo import ArquivoInvalido, validar_pdf
from pipeline.legislacao_pdf import (
    ContextoImportacao,
    LinhaPdf,
    RelatorioLegislacao,
    interpretar_paginas,
    ler_relatorio_legislacao,
    payload_importacao,
    planejar_importacao,
    sugerir,
    vmp_da_linha,
)
from pipeline.unidades import CatalogoUnidades, chave_unidade
from pipeline.vmp import interpretar_vmp

D = Decimal
TEXTO_P1 = (
    "Ensaios da Legislação\n"
    "Legislação: Portaria Teste nº1/2022 Matriz: Água - Teste Origem Amostra: Água Superficial (Água doce)\n"
)


# ---------------------------------------------------------------------------
# Página sintética: títulos e linhas com as posições do layout do UltraLIMS
# ---------------------------------------------------------------------------
def _w(texto, x0, top, largura=None):
    largura = largura if largura is not None else 6 * len(texto)
    return {"text": texto, "x0": x0, "x1": x0 + largura, "top": top, "bottom": top + 8}


def _titulos(top=100):
    return [
        _w("Ensaio", 50, top + 5), _w("Descrição", 185, top + 5), _w("Classe", 380, top + 5),
        _w("Legislação", 418, top + 5), _w("Valor", 515, top), _w("Min", 547, top), _w("Valor", 615, top),
        _w("máx", 647, top), _w("permitido", 510, top + 10), _w("permitido", 610, top + 10),
        _w("Un", 700, top + 5), _w("Medida", 716, top + 5),
    ]  # fmt: skip


def _texto_centrado(texto, centro, top):
    palavras, x = [], centro - 3 * len(texto)
    for p in texto.split(" "):
        palavras.append(_w(p, x, top))
        x += 6 * len(p) + 6
    return palavras


def _linha(top, codigo, descricao, classe="Sem classe", minimo="0.000000", maximo="15.000000", un="mg/L"):
    """descricao: str (uma linha) ou lista de linhas, centradas na vertical em torno do código."""
    linhas_desc = [descricao] if isinstance(descricao, str) else descricao
    palavras = [_w(codigo, 55, top)]
    primeira = top - 5 * (len(linhas_desc) - 1)
    for k, texto in enumerate(linhas_desc):
        palavras += _texto_centrado(texto, 210, primeira + 10 * k)
    palavras += _texto_centrado(classe, 420, top) + [_w(minimo, 530, top), _w(maximo, 630, top)]
    if un:
        palavras += _texto_centrado(un, 725, top)
    return palavras


def _pagina(*linhas, texto=TEXTO_P1):
    palavras = _titulos()
    for linha in linhas:
        palavras += linha
    palavras.append(_w("Software", 500, 900))
    return texto, palavras


def test_le_cabecalho_e_linhas_simples():
    rel = interpretar_paginas(
        [_pagina(_linha(130, "4", "Amônia", maximo="1.200000"), _linha(145, "777", "Cloro Residual", minimo="0.2"))]
    )
    assert (rel.legislacao, rel.matriz, rel.origem) == (
        "Portaria Teste nº1/2022",
        "Água - Teste",
        "Água Superficial (Água doce)",
    )
    assert rel.linhas[0] == LinhaPdf("4", "Amônia", None, D("0.000000"), D("1.200000"), "mg/L", 1)
    assert rel.linhas[1].minimo == D("0.2") and rel.nao_lidas == []


def test_descricao_longa_centrada_nao_vaza_para_o_ensaio_vizinho():
    rel = interpretar_paginas(
        [
            _pagina(
                _linha(130, "17105", "SUB Coliformes Totais (P/A)"),
                _linha(
                    165,
                    "17120",
                    [
                        "SUB Coliformes Totais -",
                        "Determinação qualitativa pela",
                        "técnica de tubos",
                        "múltiplos modificados",
                    ],
                ),  # fmt: skip
                _linha(200, "17121", "Escherichia coli"),
            )
        ]
    )
    assert [linha.descricao for linha in rel.linhas] == [
        "SUB Coliformes Totais (P/A)",
        "SUB Coliformes Totais - Determinação qualitativa pela técnica de tubos múltiplos modificados",
        "Escherichia coli",
    ]
    assert all(linha.classe is None for linha in rel.linhas)


def test_classe_unidade_composta_e_unidade_vazia():
    rel = interpretar_paginas(
        [
            _pagina(
                _linha(130, "10", "Cloraminas", classe="ESPECIFICAÇÃO"),
                _linha(145, "56", "Coliformes", maximo="0.000001", un="Aus/Pres em 100mL"),
                _linha(160, "793", "pH", minimo="6.000000", maximo="9.000000", un=""),
            )
        ]
    )
    assert [(lin.classe, lin.unidade) for lin in rel.linhas] == [
        ("ESPECIFICAÇÃO", "mg/L"),
        (None, "Aus/Pres em 100mL"),
        (None, ""),
    ]


def test_linha_com_numero_ilegivel_vira_aviso_e_nao_some():
    rel = interpretar_paginas([_pagina(_linha(130, "4", "Amônia", maximo="1,2"), _linha(145, "5", "Bromato"))])
    assert [linha.codigo for linha in rel.linhas] == ["5"]
    assert rel.nao_lidas == ["página 1: ensaio 4 com colunas ilegíveis"]


@pytest.mark.parametrize(
    "paginas, mensagem",
    [
        ([], "não é o relatório"),
        ([("Outro relatório", [])], "não é o relatório"),
        ([("Ensaios da Legislação\nsem cabeçalho", [])], "cabeçalho"),
    ],
)
def test_pdf_que_nao_e_o_relatorio_e_recusado(paginas, mensagem):
    with pytest.raises(ArquivoInvalido, match=mensagem):
        interpretar_paginas(paginas)


def test_validar_pdf():
    with pytest.raises(ArquivoInvalido, match="em PDF"):
        validar_pdf(b"%PDF-1.4", "lei.xlsx")
    with pytest.raises(ArquivoInvalido, match="não é um PDF"):
        validar_pdf(b"PK\x03\x04", "lei.pdf")
    with pytest.raises(ArquivoInvalido, match="10 MB"):
        validar_pdf(b"%PDF-" + b"0" * (10 * 1024 * 1024), "lei.pdf")
    validar_pdf(b"%PDF-1.4 ...", "LEI.PDF")


def test_pdf_corrompido_vira_mensagem_segura():
    with pytest.raises(ArquivoInvalido, match="Não foi possível ler"):
        ler_relatorio_legislacao(b"%PDF-1.4 lixo", "lei.pdf")


# ---------------------------------------------------------------------------
# VMP de cada linha
# ---------------------------------------------------------------------------
def _l(minimo="0", maximo="15", un="mg/L", codigo="4", classe=None, pagina=1):
    return LinhaPdf(codigo, f"Ensaio {codigo}", classe, D(minimo), D(maximo), un, pagina)


@pytest.mark.parametrize(
    "minimo, maximo, un, esperado",
    [
        ("0.000000", "15.000000", "mg/L", ("limite", "até 15")),
        ("0.000000", "0.000300", "mg/L", ("limite", "até 0,0003")),
        ("0.000000", "20000.000000", "células/mL", ("limite", "até 20.000")),
        ("0.200000", "0.000000", "mg/L", ("limite", "mínimo de 0,2")),
        ("6.000000", "9.000000", "", ("limite", "de 6 a 9")),
        ("0.000000", "0.000000", "µg/L", ("sem_limite", None)),
        ("0.000000", "0.000000", "Aus/Pres em 100mL", ("sem_limite", None)),
        ("9.000000", "6.000000", "", ("faixa_invertida", None)),
        ("0.000000", "0.000001", "Aus/Pres em 100mL", ("ausente_a_confirmar", None)),
        ("0.000000", "0.000001", "mg/L", ("limite", "até 0,000001")),
    ],
)
def test_vmp_da_linha(minimo, maximo, un, esperado):
    assert vmp_da_linha(_l(minimo, maximo, un), ausente_confirmado=False) == esperado


def test_ausente_so_com_confirmacao():
    assert vmp_da_linha(_l("0", "0.000001", "Aus/Pres em 100mL"), ausente_confirmado=True) == ("limite", "Ausente")


@pytest.mark.parametrize(
    "texto, tipo, vmin, vmax",
    [
        ("até 0,0003", "maximo", None, D("0.0003")),
        ("até 20.000", "maximo", None, D("20000")),
        ("mínimo de 0,2", "minimo", D("0.2"), None),
        ("de 6 a 9", "faixa", D("6"), D("9")),
    ],
)
def test_vmp_gerado_e_lido_pelo_mesmo_interpretador_do_uc12(texto, tipo, vmin, vmax):
    v = interpretar_vmp(texto)
    assert (v.situacao, v.tipo_limite, v.valor_min, v.valor_max) == ("limite", tipo, vmin, vmax)
    assert not v.min_estrito and not v.max_estrito  # o PDF não traz operador: ≤ e ≥


# ---------------------------------------------------------------------------
# Plano de importação
# ---------------------------------------------------------------------------
MG_L, UG_L = 1, 2
UNIDADES = CatalogoUnidades(apelidos={chave_unidade("mg/L"): MG_L, chave_unidade("µg/L"): UG_L, "ug/l": UG_L})
INICIO = date(2022, 6, 1)


def _rel(*linhas):
    return RelatorioLegislacao("Portaria Teste", "Água", "Superficial", list(linhas))


def _ctx(**kw):
    base = dict(id_legislacao=None, id_matriz=3, id_origem=7, vigencia_inicio=INICIO, unidades=UNIDADES)
    return ContextoImportacao(**(base | kw))


def _criterio(id_criterio=50, id_ensaio=100, maximo="15", inicio="2020-01-01", fim=None, id_classe=None):
    return {
        "id_criterio": id_criterio, "id_legislacao": 9, "id_classe": id_classe, "id_ensaio": id_ensaio,
        "id_matriz": 3, "id_origem": 7, "id_unidade": MG_L, "tipo_limite": "maximo", "valor_min_permitido": None,
        "min_estrito": False, "valor_max_permitido": maximo, "max_estrito": False, "valor_qualitativo": None,
        "vigencia_inicio": inicio, "vigencia_fim": fim, "ativo": True,
    }  # fmt: skip


def test_legislacao_nova_tudo_novo_e_ensaio_fora_do_catalogo_marcado():
    itens = planejar_importacao(_rel(_l(codigo="4"), _l(codigo="5")), _ctx(ensaio_por_codigo={"4": {"id_ensaio": 1}}))
    assert [(i.codigo, i.status, i.ensaio_novo, i.texto_vmp, i.id_unidade) for i in itens] == [
        ("4", "novo", False, "até 15", MG_L),
        ("5", "novo", True, "até 15", MG_L),
    ]


def test_linhas_repetidas_e_ug_igual_a_micrograma_viram_uma_so():
    itens = planejar_importacao(
        _rel(_l(maximo="90", un="ug/L"), _l(maximo="90", un="µg/L"), _l(maximo="90", un="µg/L")), _ctx()
    )
    assert len(itens) == 1 and itens[0].status == "novo" and itens[0].repeticoes == 3


def test_mesmo_codigo_em_classes_diferentes_sao_criterios_diferentes():
    itens = planejar_importacao(_rel(_l(), _l(classe="ESPECIFICAÇÃO")), _ctx())
    assert [(i.classe, i.status) for i in itens] == [(None, "novo"), ("ESPECIFICAÇÃO", "novo")]


def test_limites_diferentes_no_mesmo_codigo_pedem_escolha():
    rel = _rel(_l(maximo="13", pagina=3), _l(maximo="0", pagina=3))
    (item,) = planejar_importacao(rel, _ctx())
    assert item.status == "conflito" and len(item.variantes) == 2
    assert item.variantes[0].rotulo() == "mín 0 · máx 13 mg/L (página 3)"
    (escolhido,) = planejar_importacao(rel, _ctx(escolhas={item.chave: 0}))
    assert (escolhido.status, escolhido.texto_vmp) == ("novo", "até 13")
    (ignorado,) = planejar_importacao(rel, _ctx(escolhas={item.chave: None}))
    assert ignorado.status == "ignorado"


def test_unidade_diferente_no_mesmo_codigo_e_conflito():
    (item,) = planejar_importacao(_rel(_l(maximo="1", un="ppb"), _l(maximo="1", un="µg/L")), _ctx())
    assert item.status == "conflito"


def test_unidade_nao_cadastrada_bloqueia_com_orientacao():
    (item,) = planejar_importacao(_rel(_l(un="Bq/L")), _ctx())
    assert item.status == "bloqueado" and "Bq/L" in item.motivo and "UC10" in item.motivo


def test_sem_limite_e_ausente_a_confirmar_nao_entram():
    itens = planejar_importacao(
        _rel(_l("0", "0", codigo="1"), _l("0", "0.000001", "Aus/Pres em 100mL", codigo="2")), _ctx()
    )
    assert [i.status for i in itens] == ["sem_limite", "a_confirmar"]


def test_comparacao_com_o_cadastro_igual_nova_versao_e_bloqueios():
    ensaios = {"4": {"id_ensaio": 100}}
    base = dict(id_legislacao=9, ensaio_por_codigo=ensaios)
    (igual,) = planejar_importacao(_rel(_l()), _ctx(**base, criterios=[_criterio()]))
    assert igual.status == "igual"
    (versao,) = planejar_importacao(_rel(_l(maximo="10")), _ctx(**base, criterios=[_criterio()]))
    assert (versao.status, versao.id_criterio_anterior) == ("nova_versao", 50)
    (mesma_data,) = planejar_importacao(
        _rel(_l(maximo="10")), _ctx(**base, criterios=[_criterio(inicio=INICIO.isoformat())])
    )
    assert mesma_data.status == "bloqueado" and "posterior" in mesma_data.motivo
    (futuro,) = planejar_importacao(_rel(_l()), _ctx(**base, criterios=[_criterio(inicio="2030-01-01")]))
    assert futuro.status == "bloqueado" and "01/01/2030" in futuro.motivo
    (encerrado,) = planejar_importacao(_rel(_l(maximo="10")), _ctx(**base, criterios=[_criterio(fim="2021-12-31")]))
    assert encerrado.status == "novo"
    outra_origem = _criterio() | {"id_origem": 8}
    (novo,) = planejar_importacao(_rel(_l(maximo="10")), _ctx(**base, criterios=[outra_origem]))
    assert novo.status == "novo"


def test_payload_so_leva_o_que_entra_sem_float():
    itens = planejar_importacao(
        _rel(
            _l(codigo="4"),
            _l(codigo="5", classe="ESPECIFICAÇÃO", maximo="0.0003"),
            _l(codigo="5", maximo="0.0003"),
            _l("0", "0", codigo="6"),
        ),
        _ctx(ensaio_por_codigo={"4": {"id_ensaio": 1}}),
    )
    p = payload_importacao(itens, _ctx(ensaio_por_codigo={"4": {"id_ensaio": 1}}), {"id_legislacao": 9})
    assert p["legislacao"] == {"id_legislacao": 9}
    assert p["classes"] == ["ESPECIFICAÇÃO"]
    assert p["ensaios"] == [{"codigo_ensaio": "5", "descricao": "Ensaio 5", "id_unidade": MG_L}]
    assert [(c["codigo_ensaio"], c["classe"], c["valor_max_permitido"]) for c in p["criterios"]] == [
        ("4", None, "15"),
        ("5", "ESPECIFICAÇÃO", "0.0003"),
        ("5", None, "0.0003"),
    ]
    c = p["criterios"][0]
    assert (c["tipo_limite"], c["id_matriz"], c["id_origem"], c["vigencia_inicio"]) == ("maximo", 3, 7, "2022-06-01")
    assert "id_legislacao" not in c and "id_ensaio" not in c


def test_classe_ja_cadastrada_nao_e_recriada():
    itens = planejar_importacao(_rel(_l(classe="Especificação")), _ctx(id_legislacao=9))
    ctx = _ctx(id_legislacao=9, classe_por_nome={"especificacao": 4})
    assert payload_importacao(itens, ctx, {"id_legislacao": 9})["classes"] == []


@pytest.mark.parametrize(
    "nome, esperado",
    [
        ("Água Superficial (Água doce)", 1),  # começa igual
        ("agua tratada", 2),  # sem acento e minúsculo
        ("Água Consumo Humano", None),
    ],
)
def test_sugerir_origem(nome, esperado):
    assert sugerir(nome, {1: "Água Superficial", 2: "Água Tratada", 3: "Água Subterrânea"}) == esperado


# ---------------------------------------------------------------------------
# PDFs reais do IST (só na máquina de quem tem input/; pulado no CI)
# ---------------------------------------------------------------------------
PDFS = Path(__file__).parent.parent / "input" / "legislações"
ESPERADO = {"GM888- ACH": 268, "GM888 AT": 250, "SES1468 - ASU": 66, "SES1468 ACH": 69, "SES1468 AT": 71,
            "SES1468 SUBT": 70}  # fmt: skip


@pytest.mark.skipif(not PDFS.exists(), reason="PDFs reais ausentes (normal no CI)")
@pytest.mark.parametrize("trecho, linhas", ESPERADO.items())
def test_pdfs_reais_sao_lidos_inteiros(trecho, linhas):
    (arquivo,) = [f for f in PDFS.glob("*.pdf") if trecho in f.name]
    rel = ler_relatorio_legislacao(arquivo.read_bytes(), arquivo.name)
    assert len(rel.linhas) == linhas and rel.nao_lidas == []
    assert all(linha.descricao and linha.codigo.isdigit() for linha in rel.linhas)
    assert {linha.classe for linha in rel.linhas} <= {None, "ESPECIFICAÇÃO", "Àgua tratada"}
