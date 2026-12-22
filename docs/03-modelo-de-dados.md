# Modelo de dados v2

Versão de 21/11/2026. Ponto de partida: `Dicionario_de_Dados_conformidade.pdf` (fonte oficial; o modelo conceitual que o gerou se perdeu). Sobre ele foram aplicados os ajustes da revisão de 20/11 e o escopo dos casos de uso v2.

O schema físico está em `supabase/migrations/` (23 arquivos em 07/12/2026, aplicados em ordem). Os testes em `supabase/tests/10_fluxo_e_permissoes.sql` cobrem 145 verificações de fluxo e permissão. Todos passam em PostgreSQL 16 com o `auth` do Supabase simulado.

## Convenções

- PK com o nome do dicionário (`id_cliente`, `id_amostra`...). FK com o mesmo nome da PK que referencia (`id_cliente` em `ponto_coleta`), no lugar de `FK_Cliente_id_cliente`.
- `text` com `CHECK (length(...) <= n)` no lugar de `VARCHAR(n)`: mesmo desempenho no Postgres e erro mais claro.
- Data com hora = `timestamptz`. Só data = `date`.
- Desativar (`ativo = false`) em vez de apagar sempre que houver histórico ligado.
- RLS ligado e forçado em todas as tabelas. Toda tabela nova precisa de RLS e de políticas na mesma migration.

## Diagrama

```mermaid
erDiagram
  cargo ||--o{ usuario : "tem"
  cargo ||--o{ permissao : "nível mínimo"
  cliente ||--o{ ponto_coleta : "possui"
  ponto_coleta ||--o{ ponto_legislacao_padrao : "aplica"
  ponto_coleta ||--o{ amostra : "origina"
  ponto_coleta ||--o{ ponto_alias : "sugerido por"
  matriz ||--o{ origem_amostra : "classifica"
  origem_amostra ||--o{ amostra : "tipo"
  unidade_medida ||--o{ unidade_alias : "grafias"
  unidade_medida ||--o{ ensaio : "unidade de trabalho"
  celula_realizacao ||--o{ resultado_ensaio : "realiza"
  orgao_emissor ||--o{ legislacao : "emite"
  legislacao ||--o{ classe_legislacao : "possui"
  legislacao ||--o{ criterio_regulatorio : "define"
  classe_legislacao ||--o{ criterio_regulatorio : "restringe"
  ensaio ||--o{ criterio_regulatorio : "é limitado por"
  matriz ||--o{ criterio_regulatorio : "restringe"
  lote_importacao ||--o{ amostra : "importa"
  lote_importacao ||--o{ resultado_ensaio : "importa"
  lote_importacao ||--o{ pendencia_importacao : "gera"
  amostra ||--o{ resultado_ensaio : "possui"
  ensaio ||--o{ resultado_ensaio : "corresponde"
  amostra ||--o| relatorio : "tem (ativo)"
  relatorio ||--o{ relatorio_legislacao : "até 3"
  legislacao ||--o{ relatorio_legislacao : "aplicada"
  relatorio ||--o{ avaliacao_conformidade : "contém"
  resultado_ensaio ||--o{ avaliacao_conformidade : "avaliado"
  criterio_regulatorio ||--o{ avaliacao_conformidade : "aplicado"
  resultado_ensaio ||--o| alerta_desvio : "pode gerar"
  relatorio ||--o{ relatorio_historico : "histórico"
```

## Grupos de tabelas

| Grupo | Tabelas | Migration |
| --- | --- | --- |
| Segurança | `cargo`, `permissao`, `usuario`, `configuracao`, `auditoria`, `tentativa_login` | 0001 |
| Cadastros | `cliente`, `ponto_coleta`, `matriz`, `origem_amostra`, `unidade_medida`, `unidade_alias`, `celula_realizacao`, `ensaio` | 0002 |
| Regulatório | `orgao_emissor`, `legislacao`, `classe_legislacao`, `criterio_regulatorio`, `conversao_unidade`, `ponto_legislacao_padrao`, `regra_correlacao` | 0003 |
| Operação | `lote_importacao`, `pendencia_importacao`, `amostra`, `resultado_ensaio`, `relatorio`, `relatorio_legislacao`, `avaliacao_conformidade`, `alerta_desvio`, `relatorio_historico` | 0004 |
| Regras | Triggers de fluxo, imutabilidade e histórico; auditoria genérica | 0005 |
| Acesso | RLS e privilégios | 0006 |
| Funções | `liberar_lote`, `resolver_pendencia`, `historico_ponto_analito`, `limpar_dados_temporarios` | 0007 |
| Vínculo manual | `ponto_alias`, `ponto_coleta.id_origem_padrao`, `amostra.vinculo_tipo/vinculado_por/vinculado_em`, `vincular_amostras()` | 0008 |

## O que mudou em relação ao dicionário

### Tabelas

| Dicionário | v2 | Motivo |
| --- | --- | --- |
| CLIENTE | `cliente` | + `nome_reduzido` (estava no conceitual), + `ativo`; CNPJ só dígitos, `char(14)`, único |
| PONTO_COLETA | `ponto_coleta` | + `endereco`, `complemento` (conceitual); `uf char(2)`; nome único por cliente |
| MATRIZ, ORIGEM_AMOSTRA | mantidas | O critério depende de matriz e origem (exemplo da Portaria SES 1468) |
| UNIDADE_MEDIDA | mantida + `unidade_alias` | Normalizar "ug/L" e "µg/L" |
| CELULA_REALIZACAO | mantida | Chega na importação (TOX, FQ, ME, MIC...) |
| ENSAIO | `ensaio` | − `FK_CRITERIO` (relação invertida); + `analito`, `categoria`, `avalia_conformidade`, `descricao_resumida`, `situacao_cadastro`; `codigo_ensaio` único |
| PROFISSIONAL | `usuario` + `cargo` + `permissao` | Login pelo Supabase Auth; `perfil_acesso` texto livre virou cargo com nível; e-mail não é duplicado |
| AMOSTRA | `amostra` | `codigo_interno`/`codigo_externo` viram texto (valores reais: `118420/2025`, `39851.BNU.2025`); + datas do conceitual (`data_inicio`, `data_conclusao`, `data_promessa_relatorio`); + `id_lote`, `descricao_ponto_origem` |
| RESULTADO_ENSAIO | `resultado_ensaio` | − `atendimento_criterio` (virou `avaliacao_conformidade`); − FK profissional (não vem na exportação); + `valor_texto`, `id_unidade`, `incerteza`, `acreditado`, `prazo_vencido` (conceitual), `id_lote`; datas com hora; único por amostra + ensaio |
| RELATORIO | `relatorio` | + `parecer_sugerido`/`parecer_final`, `parecer_conclusivo`, `recomendacao`, `sugestao` (conceitual); + quem conferiu e aprovou; − `FK_Cliente` e `FK_Profissional` (deriváveis); um relatório ativo por amostra |
| LEGISLACAO | `legislacao` | FK para o órgão emissor (estava invertida); + `ativo` |
| ORGAO_EMISSOR | `orgao_emissor` | Sem FK para legislação |
| CLASSE_LEGISLACAO | `classe_legislacao` | 1:N com legislação (como no conceitual); + `ativo` |
| LEGISLACAO_CLASSE_POSSUI | removida | Substituída pela FK em `classe_legislacao` |
| CRITERIO_REGULATORIO | `criterio_regulatorio` | FKs para legislação, classe, ensaio, matriz, origem, unidade; `tipo_limite`, operadores estritos, `valor_qualitativo`, `texto_vmp`, vigência e `ativo` (conceitual); sobreposição de vigência barrada |
| CONTEM | `relatorio_legislacao` | + `id_classe` e `ordem` (1ª, 2ª, 3ª legislação) |
| PROPOSTA_COMERCIAL, ITEM_PROPOSTA | removidas | Fora do objetivo (casos de uso UC06 e UC08 antigos removidos); voltam numa migration nova se o escopo crescer |

### Tabelas novas

| Tabela | Para quê |
| --- | --- |
| `cargo`, `permissao` | Hierarquia técnico < coordenador < gerente e permissões por nível |
| `configuracao` | Parâmetros ajustáveis sem deploy (regra do desvio, tolerância de coordenada, segregação de funções) |
| `auditoria` | Quem fez o quê e quando, escrita só por trigger |
| `tentativa_login` | Bloqueio por força bruta. Coluna `tipo`: `senha` e `codigo` contam por e-mail (hash), `troca` conta por usuário. Só as funções `reservar_tentativa` / `liberar_tentativa` e os registros de sucesso gravam (migration `20261221000100`) |
| `unidade_alias` | Grafias da mesma unidade |
| `conversao_unidade` | Fatores aprovados pelo Gerente para comparar unidades diferentes |
| `ponto_legislacao_padrao` | Legislações aplicadas automaticamente às amostras do ponto |
| `regra_correlacao` | Checagens entre ensaios (DBO ≤ DQO etc.) |
| `lote_importacao` | Rastreabilidade do arquivo (hash, layout, versão da pipeline), sem guardar o arquivo |
| `pendencia_importacao` | Tudo que a importação não resolveu sozinha, com o nível de quem pode resolver |
| `avaliacao_conformidade` | Veredito por resultado × legislação, com cópia do limite aplicado |
| `alerta_desvio` | Desvios históricos e a ciência do coordenador |
| `relatorio_historico` | "usuário A alterou de X para Y", pedido pelo IST |
| `ponto_alias` | Memória do painel de vínculo: texto do UltraLIMS → ponto, para sugerir (nunca aplicar sozinho) |

### Campos do dicionário deixados de fora

`temperatura_ambiente`, `temperatura_transporte` e `condicao_climatica` dependem do serviço de campo, que fica no UltraLIMS e não vem nas exportações. Voltam se o IST exportar esses dados. `data_hora_recebimento` foi mantido, opcional.

## Regras garantidas pelo banco

| Regra | Onde |
| --- | --- |
| Cargo maior herda as permissões do menor | `tem_permissao()` compara `permissao.nivel_minimo` com o nível do usuário |
| Usuário inativo não acessa nada | `nivel_usuario()` só considera `ativo` |
| Lote só é liberado sem pendência bloqueante, por nível 2+ | `fn_lote_regras` |
| Fluxo do relatório: `em_conferencia` → `conferido` → `aprovado` (ou devolução / cancelamento) | `fn_relatorio_regras` |
| Quem conferiu e quem aprovou são preenchidos pelo banco | `fn_relatorio_regras` ignora valores enviados pelo app |
| Parecer final só muda com `parecer.alterar` (nível 3) e entra no histórico | `fn_relatorio_regras`, `fn_relatorio_historico` |
| Relatório aprovado e resultados da amostra aprovada são imutáveis | `fn_relatorio_regras`, `fn_amostra_congelada` |
| Resultado só é incluído, alterado ou apagado com a amostra `importada` (antes da liberação) | `fn_resultado_editavel` |
| Amostra nasce `importada`; o status dela acompanha o relatório; depois da liberação os dados não mudam | `fn_amostra_fluxo` |
| Relatório só nasce `em_conferencia`, no lote liberado, sem conferente nem aprovador | `fn_relatorio_insere` |
| Legislações e avaliações só mudam durante a conferência | `fn_exige_em_conferencia` |
| Critério já usado não muda o limite; só a vigência | `fn_criterio_imutavel` |
| Duas vigências do mesmo critério não se sobrepõem | Restrição `exclude using gist` |
| Ninguém muda o próprio cargo nem se desativa | `fn_usuario_regras` |
| Pendência só é resolvida por quem tem o nível exigido; não muda de lote, amostra nem texto | `fn_pendencia_regras` |
| Bloqueio e nível da pendência vêm do tipo, não do app; ensaio novo sempre abre `ensaio_desconhecido` | `regra_pendencia`, `fn_pendencia_insere`, `gravar_lote` |
| Evento de auditoria só de usuário ativo; `EXPORT` exige `relatorio.exportar` | `registrar_evento` |
| Vínculo registra quem vinculou; ponto só muda antes da liberação | `fn_amostra_vinculo` |
| Auditoria não pode ser alterada nem apagada | Privilégios revogados |

## Como aplicar no Supabase

1. Instale o [Supabase CLI](https://supabase.com/docs/guides/cli) e, na raiz do repositório, rode `supabase link --project-ref <ref do seu projeto>`.
2. `supabase db push` aplica as migrations em ordem.
3. Rode `supabase/seed.sql` uma vez pelo SQL Editor (dados de referência: cargos, permissões, unidades...).
   Depois, `supabase/seed_ensaios.sql` (catálogo de ensaios do UltraLIMS, idempotente; regenere com `uv run python -m scripts.gerar_catalogo_ensaios <planilhas>`).
4. Em desenvolvimento, rode também `supabase/seed_demo.sql` (dados fictícios). Nunca em produção.
5. Crie o primeiro usuário em Authentication → Users e insira a linha dele em `usuario` com `id_cargo = 3` pelo SQL Editor. Os próximos usuários são criados pelo app (UC13).

Para testar localmente sem Supabase: `supabase/tests/rodar_local.sh` (precisa de um PostgreSQL 15+ e de `psql`).
