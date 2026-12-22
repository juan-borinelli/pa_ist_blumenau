"""Etapa 1 (A1) · Validação do arquivo enviado, antes de abrir. Ver docs/05-seguranca.md, "Upload e exportação".

O arquivo é processado em memória e não é guardado; só o hash SHA-256 vai para o banco.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile

from defusedxml.ElementTree import iterparse
from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string
from openpyxl.workbook.workbook import Workbook

TAMANHO_MAXIMO = 10 * 1024 * 1024  # 10 MB
DESCOMPACTADO_MAXIMO = 100 * 1024 * 1024  # 100 MB
ENTRADAS_MAXIMAS = 500

# Tetos de leitura da planilha: o arquivo é pequeno em bytes, mas o índice de linha (<row r>), a coluna da célula
# (até XFD) e o número de células por linha vêm do próprio XML. A maior planilha real vista (amostra/resultado)
# tem ~700 linhas, 327 colunas, aba de 0,6 MB e 2.615 textos compartilhados (0,14 MB).
LINHAS_MAXIMAS = 50_000
COLUNAS_MAXIMAS = 2_000
CELULAS_MAXIMAS = 5_000_000
TEXTOS_MAXIMOS = 200_000  # entradas <si> do sharedStrings (o openpyxl guarda todas na memória ao abrir)
PARTE_MAXIMA = 50 * 1024 * 1024  # cada arquivo dentro do zip, descompactado
_RE_COLUNA = re.compile(r"^\$?([A-Za-z]{1,3})")
_ASSINATURA_ZIP = b"PK\x03\x04"


class ArquivoInvalido(ValueError):
    """Mensagem segura para mostrar ao usuário."""


def hash_sha256(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


_ASSINATURA_PDF = b"%PDF-"


def validar_pdf(conteudo: bytes, nome_arquivo: str) -> None:
    """Confere extensão, tamanho e assinatura antes de abrir. O limite de páginas fica em legislacao_pdf."""
    if not nome_arquivo.lower().endswith(".pdf"):
        raise ArquivoInvalido("Envie o relatório 'Ensaios da Legislação' em PDF, exportado do UltraLIMS.")
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("Arquivo maior que 10 MB.")
    if not conteudo.startswith(_ASSINATURA_PDF):
        raise ArquivoInvalido("O arquivo não é um PDF válido.")


def validar_xlsx(conteudo: bytes, nome_arquivo: str) -> Workbook:
    """Confere tamanho, extensão, assinatura ZIP, tamanho descompactado e macro; abre só leitura e só valores."""
    if not nome_arquivo.lower().endswith(".xlsx"):
        raise ArquivoInvalido("Envie a planilha no formato .xlsx exportada do UltraLIMS.")
    if len(conteudo) > TAMANHO_MAXIMO:
        raise ArquivoInvalido("Arquivo maior que 10 MB.")
    if not conteudo.startswith(_ASSINATURA_ZIP):
        raise ArquivoInvalido("O arquivo não é uma planilha .xlsx válida.")
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            entradas = z.infolist()
    except zipfile.BadZipFile as exc:
        raise ArquivoInvalido("O arquivo não é uma planilha .xlsx válida.") from exc
    if len(entradas) > ENTRADAS_MAXIMAS:
        raise ArquivoInvalido("Planilha com estrutura interna grande demais.")
    if sum(e.file_size for e in entradas) > DESCOMPACTADO_MAXIMO:
        raise ArquivoInvalido("Planilha grande demais depois de descompactada (limite de 100 MB).")
    nomes = {e.filename.lower() for e in entradas}
    if any(n.endswith("vbaproject.bin") for n in nomes):
        raise ArquivoInvalido("Planilhas com macro não são aceitas.")
    if "xl/workbook.xml" not in nomes:
        raise ArquivoInvalido("O arquivo não é uma planilha .xlsx válida.")
    if any(e.file_size > PARTE_MAXIMA for e in entradas):
        raise ArquivoInvalido("Planilha com uma parte interna grande demais. Exporte só a tela de resultados.")
    _varrer_xml(conteudo, [e.filename for e in entradas if e.filename.lower().endswith(".xml")])
    try:
        return load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl levanta vários tipos para arquivo corrompido
        raise ArquivoInvalido("Não foi possível ler a planilha. Exporte de novo do UltraLIMS.") from exc


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class _Contagem:
    """Contadores da varredura; cada método confere um teto na abertura do elemento."""

    def __init__(self) -> None:
        self.linhas = self.celulas = self.textos = self.na_linha = 0

    def linha(self, indice: str | None) -> None:
        self.linhas += 1
        self.na_linha = 0
        if self.linhas > LINHAS_MAXIMAS or (indice and indice.isdigit() and int(indice) > LINHAS_MAXIMAS):
            raise ArquivoInvalido(
                f"A planilha passa do limite de {LINHAS_MAXIMAS} linhas. Divida a exportação em arquivos menores."
            )

    def celula(self, endereco: str | None) -> None:
        self.na_linha += 1
        self.celulas += 1
        coluna = _RE_COLUNA.match(endereco or "")
        if self.na_linha > COLUNAS_MAXIMAS or (
            coluna and column_index_from_string(coluna[1].upper()) > COLUNAS_MAXIMAS
        ):
            raise ArquivoInvalido(f"A planilha tem mais de {COLUNAS_MAXIMAS} colunas. Exporte só a tela de resultados.")
        if self.celulas > CELULAS_MAXIMAS:
            limite = f"{CELULAS_MAXIMAS:,}".replace(",", ".")
            raise ArquivoInvalido(
                f"A planilha passa do limite de {limite} células. Divida a exportação em arquivos menores."
            )

    def texto(self) -> None:
        self.textos += 1
        if self.textos > TEXTOS_MAXIMOS:
            limite = f"{TEXTOS_MAXIMOS:,}".replace(",", ".")
            raise ArquivoInvalido(
                f"A planilha tem mais de {limite} textos diferentes. Exporte só a tela de resultados."
            )


def _varrer_parte(fp: object, contagem: _Contagem) -> None:
    pilha: list = []
    for evento, el in iterparse(fp, events=("start", "end")):
        if evento == "end":  # descarta o elemento: a memória fica do tamanho da profundidade do XML
            pilha.pop()
            if pilha:
                pilha[-1].remove(el)
            continue
        pai = _local(pilha[-1].tag) if pilha else ""
        pilha.append(el)
        tag = _local(el.tag)
        if tag == "row":
            contagem.linha(el.get("r"))
        elif tag == "c" and pai == "row":
            contagem.celula(el.get("r"))
        elif tag == "si":
            contagem.texto()


def _varrer_xml(conteudo: bytes, partes: list[str]) -> None:
    """Conta linhas, células e textos compartilhados em todas as partes XML ANTES do openpyxl (auditoria 21/12,
    achados 3 e 13): o openpyxl monta a linha inteira e a tabela de textos inteira antes de qualquer teto.

    Varre todas as partes .xml, e não só xl/worksheets/, porque o caminho da aba vem dos relacionamentos do
    próprio arquivo.
    """
    contagem = _Contagem()
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            for nome in partes:
                with z.open(nome) as fp:
                    _varrer_parte(fp, contagem)
    except ArquivoInvalido:
        raise
    except Exception as exc:  # XML malformado, DTD/entidade (defusedxml), zip corrompido
        raise ArquivoInvalido("Não foi possível ler a planilha. Exporte de novo do UltraLIMS.") from exc
