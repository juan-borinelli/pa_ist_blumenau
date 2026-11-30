"""Etapa 1 (A1) · Validação do arquivo enviado, antes de abrir. Ver docs/05-seguranca.md, "Upload e exportação".

O arquivo é processado em memória e não é guardado; só o hash SHA-256 vai para o banco.
"""

from __future__ import annotations

import hashlib
import io
import zipfile

from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook

TAMANHO_MAXIMO = 10 * 1024 * 1024  # 10 MB
DESCOMPACTADO_MAXIMO = 100 * 1024 * 1024  # 100 MB
ENTRADAS_MAXIMAS = 500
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
    try:
        return load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl levanta vários tipos para arquivo corrompido
        raise ArquivoInvalido("Não foi possível ler a planilha. Exporte de novo do UltraLIMS.") from exc
