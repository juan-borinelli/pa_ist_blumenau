"""Gerador do seed de ensaios: escape de SQL e descrição provisória (scripts/gerar_catalogo_ensaios.py)."""

from scripts.gerar_catalogo_ensaios import gerar_sql


def test_escapa_aspas_e_preenche_descricao_vazia():
    sql = gerar_sql({"10": "Óleos e graxas d'água", "3586": "", "9": "pH"})
    assert "('9', 'pH', 'pendente_revisao', false)," in sql  # ordem numérica, não alfabética
    assert "('10', 'Óleos e graxas d''água', 'pendente_revisao', false)," in sql
    assert "('3586', 'Ensaio 3586 (sem descrição no UltraLIMS)', 'pendente_revisao', false)" in sql
    assert sql.index("('9'") < sql.index("('10'") < sql.index("('3586'")
    assert sql.rstrip().endswith("on conflict (codigo_ensaio) do nothing;")
    assert "noqa" not in sql
