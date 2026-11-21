-- =====================================================================
-- 0007 · Funções chamadas pelo app (supabase.rpc). Todas são
-- SECURITY INVOKER: rodam com as permissões e o RLS de quem chama.
-- =====================================================================

-- UC05 · Liberar lote: cria um relatório por amostra completa e aplica
-- as legislações padrão do ponto (A4). A avaliação (A5–A8) é feita em
-- seguida pela pipeline Python, que grava em avaliacao_conformidade.
create or replace function public.liberar_lote(p_id_lote integer)
returns table (id_relatorio integer, id_amostra integer)
language plpgsql security invoker
set search_path = public
as $$
#variable_conflict use_column
declare
  v_amostra integer; v_ponto integer; v_relatorio integer;
begin
  perform exigir('lote.liberar');

  update lote_importacao set status_lote = 'liberado' where lote_importacao.id_lote = p_id_lote;
  if not found then
    raise exception 'Lote % não encontrado', p_id_lote;
  end if;

  for v_amostra, v_ponto in
    -- 100% dos ensaios concluídos: nenhum resultado sem valor ou não reconhecido
    select a.id_amostra, a.id_ponto_coleta
    from amostra a
    where a.id_lote = p_id_lote
      and a.status_amostra = 'importada'
      and a.id_ponto_coleta is not null
      and not exists (select 1 from resultado_ensaio r
                      where r.id_amostra = a.id_amostra
                        and r.status_resultado in ('sem_resultado', 'nao_reconhecido'))
    order by a.id_amostra
  loop
    insert into relatorio (id_amostra) values (v_amostra) returning relatorio.id_relatorio into v_relatorio;
    insert into relatorio_legislacao (id_relatorio, ordem, id_legislacao, id_classe)
    select v_relatorio, p.ordem, p.id_legislacao, p.id_classe
    from ponto_legislacao_padrao p where p.id_ponto_coleta = v_ponto;
    update amostra set status_amostra = 'em_conferencia' where amostra.id_amostra = v_amostra;
    id_relatorio := v_relatorio; id_amostra := v_amostra;
    return next;
  end loop;
end $$;

-- UC03 · Resolver pendência (o trigger confere o nível exigido)
create or replace function public.resolver_pendencia(p_id_pendencia bigint, p_resolucao text)
returns void
language plpgsql security invoker
set search_path = public
as $$
begin
  if coalesce(trim(p_resolucao), '') = '' then
    raise exception 'Descreva a resolução';
  end if;
  update pendencia_importacao
     set resolvida = true, resolucao = left(p_resolucao, 500)
   where id_pendencia = p_id_pendencia and not resolvida;
  if not found then
    raise exception 'Pendência % não encontrada ou já resolvida', p_id_pendencia;
  end if;
end $$;

-- Histórico de um ponto + analito para o alerta de desvio (A7) e UC08.
-- Usa o analito (não o código) para juntar códigos diferentes do mesmo parâmetro.
create or replace function public.historico_ponto_analito(
  p_id_ponto integer, p_analito text, p_ate timestamptz, p_meses integer default 6, p_max integer default null)
returns table (id_resultado bigint, data_hora_coleta timestamptz, operador text, valor numeric, unidade text)
language sql stable security invoker
set search_path = public
as $$
  select r.id_resultado, a.data_hora_coleta, r.operador_resultado, r.valor_numerico, u.sigla
  from resultado_ensaio r
  join amostra a on a.id_amostra = r.id_amostra
  join ensaio e on e.id_ensaio = r.id_ensaio
  left join unidade_medida u on u.id_unidade = r.id_unidade
  where a.id_ponto_coleta = p_id_ponto
    and e.analito = p_analito
    and r.status_resultado = 'valido'
    and r.valor_numerico is not null
    and a.data_hora_coleta < p_ate
    and a.data_hora_coleta >= p_ate - make_interval(months => p_meses)
    and a.status_amostra <> 'cancelada'
  order by a.data_hora_coleta desc
  limit p_max;
$$;

-- Funções novas recebem EXECUTE para anon/public por padrão no Supabase: revogar explicitamente
revoke execute on function public.liberar_lote(integer), public.resolver_pendencia(bigint, text),
                           public.historico_ponto_analito(integer, text, timestamptz, integer, integer) from anon, public;
grant execute on function public.liberar_lote(integer), public.resolver_pendencia(bigint, text),
                          public.historico_ponto_analito(integer, text, timestamptz, integer, integer) to authenticated;

-- A10 · Limpeza (rodar diário com pg_cron, como role de serviço)
create or replace function public.limpar_dados_temporarios()
returns void
language sql security definer
set search_path = public
as $$
  update pendencia_importacao set valor_original = null
   where resolvida and resolvida_em < now() - interval '30 days' and valor_original is not null;
  delete from tentativa_login where quando < now() - interval '90 days';
$$;
revoke execute on function public.limpar_dados_temporarios() from anon, public, authenticated;
