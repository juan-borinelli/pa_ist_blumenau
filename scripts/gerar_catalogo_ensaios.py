"""Gera supabase/seed_ensaios.sql a partir dos CABEÇALHOS das exportações do UltraLIMS (script fora do app).

Da planilha larga, lê só os nomes das colunas ("794 - pH"); da expedição, só as colunas Código Ensaio e Descrição
Ensaio. O arquivo gerado tem apenas código e descrição: nenhum resultado, amostra, cliente ou ponto.

Uso:
    uv run python -m scripts.gerar_catalogo_ensaios input/tela_amostra_resultado.xlsx input/Tela_Expedição.xlsx
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import load_workbook

from pipeline.arquivo import validar_xlsx
from pipeline.layouts import _RE_COLUNA_ENSAIO, adaptar, detectar_layout, ler_linhas

SAIDA = Path(__file__).parent.parent / "supabase" / "seed_ensaios.sql"


def ensaios_do_arquivo(caminho: Path) -> dict[str, str]:
    conteudo = caminho.read_bytes()
    validar_xlsx(conteudo, caminho.name).close()  # mesmas proteções do upload
    wb = load_workbook(caminho, read_only=True, data_only=True)
    try:
        linhas = ler_linhas(wb)
    finally:
        wb.close()
    if detectar_layout(linhas[0]) == "amostra_resultado":
        encontrados = {}
        for nome in linhas[0]:
            m = _RE_COLUNA_ENSAIO.match(str(nome or ""))
            if m:
                encontrados[m.group(1)] = m.group(2).strip()
        return encontrados
    _, df, _ = adaptar(linhas)
    return {c: (d or "") for c, d in df[["codigo_ensaio", "descricao_ensaio"]].drop_duplicates().itertuples(False)}


def _sql_texto(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def gerar_sql(ensaios: dict[str, str]) -> str:
    linhas = []
    for codigo in sorted(ensaios, key=int):
        descricao = ensaios[codigo] or f"Ensaio {codigo} (sem descrição no UltraLIMS)"
        linhas.append(f"  ({_sql_texto(codigo)}, {_sql_texto(descricao[:200])}, 'pendente_revisao', false)")
    corpo = ",\n".join(linhas)
    return f"""-- =====================================================================
-- seed_ensaios.sql · Catálogo de ensaios do UltraLIMS, gerado pelos CABEÇALHOS das exportações
-- (scripts/gerar_catalogo_ensaios.py). Não contém resultado, amostra, cliente nem ponto.
-- Entram como pendente_revisao, sem unidade, sem analito e sem avaliar conformidade (como os criados na
-- importação): o Coordenador completa e liga a avaliação no UC10.
-- Idempotente: códigos já cadastrados (ex.: os não analíticos do seed.sql) não são alterados.
-- =====================================================================

insert into public.ensaio (codigo_ensaio, descricao, situacao_cadastro, avalia_conformidade) values
{corpo}
on conflict (codigo_ensaio) do nothing;
"""


def main(caminhos: list[str]) -> None:
    ensaios: dict[str, str] = {}
    for caminho in caminhos:
        for codigo, descricao in ensaios_do_arquivo(Path(caminho)).items():
            if descricao or codigo not in ensaios:  # descrição preenchida vence a vazia
                ensaios[codigo] = descricao
    SAIDA.write_text(gerar_sql(ensaios), encoding="utf-8")
    print(f"{len(ensaios)} ensaios em {SAIDA.relative_to(Path.cwd())}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
