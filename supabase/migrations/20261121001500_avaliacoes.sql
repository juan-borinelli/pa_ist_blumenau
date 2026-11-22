-- =====================================================================
-- 0015 · Etapa 7 · Gravação atômica da avaliação (A5) e do parecer
-- sugerido (A6) de um relatório, e troca das legislações na conferência
-- (UC06). A avaliação é calculada pela pipeline Python (pipeline/avaliacao.py);
-- o banco só grava, conferindo permissão e status (fn_exige_em_conferencia).
-- =====================================================================

create or replace function public.gravar_avaliacoes(
  p_id_relatorio integer, p_avaliacoes jsonb, p_parecer_sugerido text, p_parecer_conclusivo text)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare v_qtd integer;
begin
  perform exigir('relatorio.conferir');
  if not exists (select 1 from relatorio where id_relatorio = p_id_relatorio and status_relatorio = 'em_conferencia') then
    raise exception 'Relatório % não está em conferência', p_id_relatorio;
  end if;
  delete from avaliacao_conformidade where id_relatorio = p_id_relatorio;
  insert into avaliacao_conformidade (id_relatorio, id_resultado, id_legislacao, id_classe, id_criterio, status, motivo,
                                      limite_aplicado, fator_conversao, versao_pipeline)
  select p_id_relatorio, (x->>'id_resultado')::bigint, (x->>'id_legislacao')::integer, (x->>'id_classe')::integer,
         (x->>'id_criterio')::integer, x->>'status', left(x->>'motivo', 500), x->'limite_aplicado',
         (x->>'fator_conversao')::numeric, x->>'versao_pipeline'
  from jsonb_array_elements(coalesce(p_avaliacoes, '[]')) x;
  get diagnostics v_qtd = row_count;
  -- o resultado precisa ser da amostra do relatório
  if exists (select 1 from avaliacao_conformidade v join resultado_ensaio r using (id_resultado)
             join relatorio rel on rel.id_relatorio = v.id_relatorio
             where v.id_relatorio = p_id_relatorio and r.id_amostra <> rel.id_amostra) then
    raise exception 'Avaliação com resultado de outra amostra';
  end if;
  update relatorio set parecer_sugerido = p_parecer_sugerido, parecer_conclusivo = p_parecer_conclusivo
   where id_relatorio = p_id_relatorio;
  return v_qtd;
end $$;
revoke execute on function public.gravar_avaliacoes(integer, jsonb, text, text) from anon, public;
grant execute on function public.gravar_avaliacoes(integer, jsonb, text, text) to authenticated;

-- UC06 · O coordenador troca ou inclui legislações (até 3). Lista igual à atual não mexe em nada (nem no histórico).
create or replace function public.trocar_legislacoes_relatorio(p_id_relatorio integer, p_itens jsonb)
returns boolean
language plpgsql security invoker
set search_path = public
as $$
declare v_atual jsonb; v_nova jsonb;
begin
  perform exigir('relatorio.conferir');
  if jsonb_array_length(coalesce(p_itens, '[]')) > 3 then
    raise exception 'No máximo 3 legislações por relatório';
  end if;
  select coalesce(jsonb_agg(jsonb_build_array(id_legislacao, id_classe) order by ordem), '[]') into v_atual
  from relatorio_legislacao where id_relatorio = p_id_relatorio;
  select coalesce(jsonb_agg(jsonb_build_array((i->>'id_legislacao')::integer, (i->>'id_classe')::integer) order by o), '[]')
    into v_nova
  from jsonb_array_elements(coalesce(p_itens, '[]')) with ordinality as t(i, o);
  if v_atual = v_nova then
    return false;
  end if;
  delete from relatorio_legislacao where id_relatorio = p_id_relatorio;
  insert into relatorio_legislacao (id_relatorio, ordem, id_legislacao, id_classe)
  select p_id_relatorio, o, (i->>'id_legislacao')::integer, (i->>'id_classe')::integer
  from jsonb_array_elements(coalesce(p_itens, '[]')) with ordinality as t(i, o);
  return true;
end $$;
revoke execute on function public.trocar_legislacoes_relatorio(integer, jsonb) from anon, public;
grant execute on function public.trocar_legislacoes_relatorio(integer, jsonb) to authenticated;
