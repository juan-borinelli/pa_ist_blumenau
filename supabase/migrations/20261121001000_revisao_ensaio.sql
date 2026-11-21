-- =====================================================================
-- 0010 · UC10 · Pendência sabe a qual ensaio se refere; revisão do ensaio
-- fecha as pendências ensaio_desconhecido dele (decisão de 21/11/2026).
-- =====================================================================

alter table public.pendencia_importacao
  add column id_ensaio integer references public.ensaio (id_ensaio);
create index pendencia_ensaio_idx on public.pendencia_importacao (id_ensaio) where not resolvida;

-- Pendências já gravadas: o ensaio está na mensagem ('Ensaio 123 (...) não está cadastrado')
update public.pendencia_importacao p
   set id_ensaio = e.id_ensaio
  from public.ensaio e
 where p.tipo = 'ensaio_desconhecido' and p.id_ensaio is null
   and p.mensagem like 'Ensaio ' || e.codigo_ensaio || ' %';
update public.pendencia_importacao p
   set id_ensaio = r.id_ensaio
  from public.resultado_ensaio r
 where p.id_resultado = r.id_resultado and p.id_ensaio is null;

-- gravar_lote (0009) passa a preencher pendencia_importacao.id_ensaio
create or replace function public.gravar_lote(p_lote jsonb)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare
  v_lote integer;
  v_conflitos text;
begin
  perform exigir('lote.importar');

  -- Reimportação só de amostra ainda 'importada' cujo lote não está aguardando liberação (rejeitado, cancelado,
  -- ou liberado com a amostra incompleta: reimportar é como ela recebe os resultados que faltavam).
  -- Amostra aprovada não vem em p_lote->'amostras' (vira pendência amostra_ja_aprovada).
  -- A prévia já recusa os outros casos; isto protege contra duas importações simultâneas.
  select string_agg(a.codigo_interno, ', ' order by a.codigo_interno) into v_conflitos
  from jsonb_array_elements(p_lote->'amostras') x
  join amostra a on a.codigo_interno = x->>'codigo_interno'
  join lote_importacao l on l.id_lote = a.id_lote
  where a.status_amostra <> 'importada' or l.status_lote = 'aguardando_liberacao';
  if v_conflitos is not null then
    raise exception 'Amostras já importadas em outro lote em andamento: %', left(v_conflitos, 300);
  end if;

  insert into lote_importacao (nome_arquivo, hash_sha256, layout, versao_pipeline, qtd_amostras, qtd_resultados)
  values (p_lote->>'nome_arquivo', p_lote->>'hash_sha256', p_lote->>'layout', p_lote->>'versao_pipeline',
          jsonb_array_length(p_lote->'amostras'), jsonb_array_length(p_lote->'resultados'))
  returning id_lote into v_lote;

  insert into ensaio (codigo_ensaio, descricao, situacao_cadastro, avalia_conformidade)
  select x->>'codigo_ensaio', coalesce(nullif(x->>'descricao', ''), 'Ensaio ' || (x->>'codigo_ensaio')),
         'pendente_revisao', false
  from jsonb_array_elements(p_lote->'ensaios_novos') x
  on conflict (codigo_ensaio) do nothing;

  insert into amostra (codigo_interno, codigo_externo, descricao_ponto_origem, data_hora_coleta, data_conclusao, id_lote)
  select x->>'codigo_interno', x->>'codigo_externo', x->>'descricao_ponto',
         (x->>'data_coleta')::timestamptz, (x->>'data_conclusao')::timestamptz, v_lote
  from jsonb_array_elements(p_lote->'amostras') x
  on conflict (codigo_interno) do update
    set codigo_externo = excluded.codigo_externo,
        descricao_ponto_origem = excluded.descricao_ponto_origem,
        data_hora_coleta = excluded.data_hora_coleta,
        data_conclusao = excluded.data_conclusao,
        id_lote = excluded.id_lote;

  insert into resultado_ensaio (
    id_amostra, id_ensaio, id_lote, resultado_original, operador_resultado, valor_numerico, valor_texto,
    id_unidade, limite_quantificacao, data_inicio_ensaio, data_conclusao_ensaio, status_resultado)
  select a.id_amostra, e.id_ensaio, v_lote, x->>'resultado_original', x->>'operador',
         (x->>'valor_numerico')::numeric, x->>'valor_texto',
         coalesce((x->>'id_unidade')::integer, e.id_unidade), (x->>'lq')::numeric,
         (x->>'data_inicio_ensaio')::timestamptz, (x->>'data_conclusao_ensaio')::timestamptz, x->>'status'
  from jsonb_array_elements(p_lote->'resultados') x
  join amostra a on a.codigo_interno = x->>'codigo_amostra'
  join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  on conflict (id_amostra, id_ensaio) do update
    set id_lote = excluded.id_lote,
        resultado_original = excluded.resultado_original,
        operador_resultado = excluded.operador_resultado,
        valor_numerico = excluded.valor_numerico,
        valor_texto = excluded.valor_texto,
        id_unidade = excluded.id_unidade,
        limite_quantificacao = excluded.limite_quantificacao,
        data_inicio_ensaio = excluded.data_inicio_ensaio,
        data_conclusao_ensaio = excluded.data_conclusao_ensaio,
        status_resultado = excluded.status_resultado;

  insert into pendencia_importacao (id_lote, id_amostra, id_resultado, id_ensaio, tipo, bloqueante, nivel_resolucao,
                                    mensagem, valor_original)
  select v_lote, a.id_amostra, r.id_resultado, e.id_ensaio, x->>'tipo', (x->>'bloqueante')::boolean,
         (x->>'nivel_resolucao')::smallint, left(x->>'mensagem', 500), x->>'valor_original'
  from jsonb_array_elements(p_lote->'pendencias') x
  left join amostra a on a.codigo_interno = x->>'codigo_amostra'
  left join ensaio e on e.codigo_ensaio = x->>'codigo_ensaio'
  left join resultado_ensaio r on r.id_amostra = a.id_amostra and r.id_ensaio = e.id_ensaio;

  return v_lote;
end $$;

-- UC10 · Revisar ensaio: grava o cadastro e, se ficou 'ativo', fecha as pendências ensaio_desconhecido dele.
-- Os campos aceitos são só os do formulário; o resto do jsonb é ignorado.
create or replace function public.revisar_ensaio(p_id_ensaio integer, p_dados jsonb)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare v_resolvidas integer;
begin
  perform exigir('cadastro.catalogo');
  update ensaio set
    descricao           = coalesce(nullif(trim(p_dados->>'descricao'), ''), descricao),
    descricao_resumida  = nullif(trim(p_dados->>'descricao_resumida'), ''),
    analito             = nullif(trim(p_dados->>'analito'), ''),
    categoria           = p_dados->>'categoria',
    avalia_conformidade = (p_dados->>'avalia_conformidade')::boolean,
    id_unidade          = (p_dados->>'id_unidade')::integer,
    id_celula           = (p_dados->>'id_celula')::integer,
    situacao_cadastro   = p_dados->>'situacao_cadastro',
    ativo               = coalesce((p_dados->>'ativo')::boolean, ativo)
  where id_ensaio = p_id_ensaio;
  if not found then
    raise exception 'Ensaio % não encontrado', p_id_ensaio;
  end if;
  if p_dados->>'situacao_cadastro' <> 'ativo' then
    return 0;
  end if;
  update pendencia_importacao
     set resolvida = true, resolucao = 'Ensaio revisado no catálogo (UC10)'
   where id_ensaio = p_id_ensaio and tipo = 'ensaio_desconhecido' and not resolvida;
  get diagnostics v_resolvidas = row_count;
  return v_resolvidas;
end $$;
revoke execute on function public.revisar_ensaio(integer, jsonb) from anon, public;
grant execute on function public.revisar_ensaio(integer, jsonb) to authenticated;
