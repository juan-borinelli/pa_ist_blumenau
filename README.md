# Motor de Conformidade IST Blumenau

Webapp Streamlit + Supabase que importa resultados de ensaio exportados do UltraLIMS, avalia a conformidade com as legislações cadastradas e gera parecer sugerido, alertas de desvio e relatório. Projeto Aplicado I · UniSENAI · CDIA 2026/2.

- Contexto e escopo: [`docs/01-visao-e-escopo.md`](docs/01-visao-e-escopo.md)
- Casos de uso: [`docs/02-casos-de-uso.md`](docs/02-casos-de-uso.md)
- Modelo de dados: [`docs/03-modelo-de-dados.md`](docs/03-modelo-de-dados.md)
- Pipeline: [`docs/04-pipeline.md`](docs/04-pipeline.md)
- Segurança e LGPD: [`docs/05-seguranca.md`](docs/05-seguranca.md)
- Decisões, perguntas ao IST e plano de construção: [`docs/06-decisoes.md`](docs/06-decisoes.md)
- Instruções para o Claude Code: [`CLAUDE.md`](CLAUDE.md)

## Rodando

```bash
uv sync
uv run pytest
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # e preencha
uv run streamlit run main.py
```

Banco: `supabase link --project-ref <ref>` e `supabase db push`; depois `supabase/seed.sql` (e `seed_demo.sql` só em desenvolvimento).
