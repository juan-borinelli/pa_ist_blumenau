-- =====================================================================
-- 0004 · Operação: lotes, pendências, amostras, resultados, relatórios,
--        avaliações, alertas e histórico do relatório
-- =====================================================================

create table public.lote_importacao (
  id_lote           integer generated always as identity primary key,
  id_usuario        uuid not null default auth.uid() references public.usuario (id_usuario),
  nome_arquivo      text not null check (length(nome_arquivo) <= 255),
  hash_sha256       char(64) not null check (hash_sha256 ~ '^[0-9a-f]{64}$'),
  layout            text not null check (layout in ('amostra_resultado', 'expedicao')),
  status_lote       text not null default 'aguardando_liberacao'
                    check (status_lote in ('aguardando_liberacao', 'liberado', 'rejeitado', 'cancelado')),
  qtd_amostras      integer not null default 0,
  qtd_resultados    integer not null default 0,
  versao_pipeline   text not null,
  criado_em         timestamptz not null default now(),
  liberado_por      uuid references public.usuario (id_usuario),
  liberado_em       timestamptz,
  motivo_rejeicao   text
);
comment on table public.lote_importacao is 'O arquivo NÃO é guardado. O hash prova qual arquivo gerou quais resultados.';
create index lote_hash_idx on public.lote_importacao (hash_sha256);

create table public.amostra (
  id_amostra               integer generated always as identity primary key,
  codigo_interno           text not null unique check (codigo_interno ~ '^[0-9]+(/[0-9]{4})?$'),  -- '118420/2025' ou '67634'
  codigo_externo           text check (length(codigo_externo) <= 40),                            -- '39851.BNU.2025'
  id_ponto_coleta          integer references public.ponto_coleta (id_ponto_coleta),  -- nulo até resolver a pendência
  id_origem                integer references public.origem_amostra (id_origem),
  descricao_ponto_origem   text,          -- texto do UltraLIMS, usado para vincular o ponto
  data_hora_coleta         timestamptz,
  data_hora_recebimento    timestamptz,
  data_inicio              timestamptz,
  data_conclusao           timestamptz,
  data_promessa_relatorio  date,
  status_amostra           text not null default 'importada'
                           check (status_amostra in ('importada', 'em_conferencia', 'conferida', 'aprovada', 'cancelada')),
  observacao               text,
  id_lote                  integer not null references public.lote_importacao (id_lote),  -- último lote que a atualizou
  criado_em                timestamptz not null default now()
);
create index amostra_ponto_idx on public.amostra (id_ponto_coleta, data_hora_coleta desc);

create table public.resultado_ensaio (
  id_resultado           bigint generated always as identity primary key,
  id_amostra             integer not null references public.amostra (id_amostra),
  id_ensaio              integer not null references public.ensaio (id_ensaio),
  id_celula              integer references public.celula_realizacao (id_celula),
  id_lote                integer not null references public.lote_importacao (id_lote),
  resultado_original     text not null,                                   -- exatamente como veio
  operador_resultado     text check (operador_resultado in ('=', '<', '>')),
  valor_numerico         numeric,
  valor_texto            text check (valor_texto in ('Ausente', 'Presente', 'Sim', 'Não')),
  id_unidade             integer references public.unidade_medida (id_unidade),   -- unidade de trabalho
  limite_quantificacao   numeric,
  limite_deteccao        numeric,
  incerteza              numeric,
  acreditado             boolean,
  lote_analitico         text check (length(lote_analitico) <= 30),
  data_inicio_ensaio     timestamptz,
  data_conclusao_ensaio  timestamptz,
  prazo_vencido          boolean,
  status_resultado       text not null
                         check (status_resultado in ('valido', 'sem_resultado', 'nao_reconhecido', 'nao_analitico')),
  unique (id_amostra, id_ensaio),
  check (status_resultado <> 'valido'
         or (operador_resultado is not null and (valor_numerico is not null or valor_texto is not null)))
);
comment on column public.resultado_ensaio.status_resultado is 'valido = interpretado pela pipeline; sem_resultado = placeholder ________; nao_reconhecido = formato desconhecido (pendência); nao_analitico = descarte, foto, coordenada, QC.';

create table public.pendencia_importacao (
  id_pendencia    bigint generated always as identity primary key,
  id_lote         integer not null references public.lote_importacao (id_lote),
  id_amostra      integer references public.amostra (id_amostra),
  id_resultado    bigint references public.resultado_ensaio (id_resultado),
  tipo            text not null check (tipo in (
                    'amostra_sem_ponto', 'ensaio_desconhecido', 'valor_nao_reconhecido', 'sem_resultado',
                    'unidade_divergente', 'coordenada_divergente', 'criterio_faltante', 'amostra_ja_aprovada',
                    'vmp_divergente', 'limite_conflitante')),
  bloqueante      boolean not null,
  nivel_resolucao smallint not null default 1 check (nivel_resolucao between 1 and 3),  -- quem pode resolver
  mensagem        text not null,
  valor_original  text,            -- apagado pelo job de limpeza 30 dias após resolver
  resolvida       boolean not null default false,
  resolvida_por   uuid references public.usuario (id_usuario),
  resolvida_em    timestamptz,
  resolucao       text
);
create index pendencia_aberta_idx on public.pendencia_importacao (id_lote) where not resolvida;

create table public.relatorio (
  id_relatorio           integer generated always as identity primary key,
  numero_relatorio       text unique check (length(numero_relatorio) <= 30),
  id_amostra             integer not null references public.amostra (id_amostra),
  status_relatorio       text not null default 'em_conferencia'
                         check (status_relatorio in ('em_conferencia', 'conferido', 'aprovado', 'cancelado')),
  parecer_conclusivo     text check (parecer_conclusivo in ('favoravel', 'desfavoravel', 'inconclusivo')),
  parecer_sugerido       text,     -- gerado pela pipeline (A6)
  parecer_final          text,     -- definido pelo Gerente; se vazio na aprovação, recebe o sugerido
  diagnostico            text,
  recomendacao           text,
  sugestao               text,
  data_validade_analise  date,
  conferido_por          uuid references public.usuario (id_usuario),
  conferido_em           timestamptz,
  aprovado_por           uuid references public.usuario (id_usuario),
  aprovado_em            timestamptz,
  criado_em              timestamptz not null default now()
);
create unique index relatorio_amostra_ativo_idx on public.relatorio (id_amostra) where status_relatorio <> 'cancelado';

-- Substitui CONTEM: legislações e classes escolhidas para o relatório (até 3)
create table public.relatorio_legislacao (
  id_relatorio   integer not null references public.relatorio (id_relatorio) on delete cascade,
  ordem          smallint not null check (ordem between 1 and 3),
  id_legislacao  integer not null references public.legislacao (id_legislacao),
  id_classe      integer,
  primary key (id_relatorio, ordem),
  unique (id_relatorio, id_legislacao),
  foreign key (id_legislacao, id_classe) references public.classe_legislacao (id_legislacao, id_classe)
);

-- Substitui RESULTADO_ENSAIO.atendimento_criterio: um veredito por resultado × legislação
create table public.avaliacao_conformidade (
  id_avaliacao     bigint generated always as identity primary key,
  id_relatorio     integer not null references public.relatorio (id_relatorio) on delete cascade,
  id_resultado     bigint not null references public.resultado_ensaio (id_resultado),
  id_legislacao    integer not null references public.legislacao (id_legislacao),
  id_classe        integer,
  id_criterio      integer references public.criterio_regulatorio (id_criterio),  -- nulo = sem critério
  status           text not null check (status in ('atende', 'nao_atende', 'inconclusivo', 'nao_avaliavel', 'sem_criterio')),
  motivo           text,
  limite_aplicado  jsonb,          -- cópia do critério no momento da avaliação
  fator_conversao  numeric,        -- preenchido quando houve conversão de unidade
  versao_pipeline  text not null,
  avaliado_em      timestamptz not null default now(),
  unique (id_relatorio, id_resultado, id_legislacao),
  check (status = 'sem_criterio' or id_criterio is not null)
);
comment on column public.avaliacao_conformidade.status is 'sem_criterio = a legislação não regula este ensaio (informativo). Só vira pendência bloqueante quando o VMP exportado do UltraLIMS indica limite e não há critério cadastrado.';

create table public.alerta_desvio (
  id_alerta      bigint generated always as identity primary key,
  id_resultado   bigint not null unique references public.resultado_ensaio (id_resultado),
  regra          text not null,     -- ex.: 'media + 1.2*dp, 6 meses'
  n_historico    integer not null,
  media          numeric not null,
  desvio_padrao  numeric not null,
  limite_alerta  numeric not null,
  valor          numeric not null,
  status_alerta  text not null default 'aberto' check (status_alerta in ('aberto', 'ciente')),
  observacao     text,
  ciente_por     uuid references public.usuario (id_usuario),
  ciente_em      timestamptz,
  criado_em      timestamptz not null default now()
);

-- "usuário A alterou de X para Y" (pedido do IST), escrito só por trigger
create table public.relatorio_historico (
  id_historico    bigint generated always as identity primary key,
  id_relatorio    integer not null references public.relatorio (id_relatorio),
  quando          timestamptz not null default now(),
  id_usuario      uuid,
  campo           text not null,
  valor_anterior  text,
  valor_novo      text
);
create index relatorio_historico_idx on public.relatorio_historico (id_relatorio, quando);
