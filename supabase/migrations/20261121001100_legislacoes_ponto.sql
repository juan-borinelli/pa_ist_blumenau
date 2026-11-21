-- =====================================================================
-- 0011 · UC09 · Legislações padrão do ponto (A4), trocadas de uma vez.
-- Apagar e reinserir pelo PostgREST deixaria o ponto sem legislação se a
-- segunda chamada falhasse; aqui é uma transação só.
-- =====================================================================

create or replace function public.definir_legislacoes_ponto(p_id_ponto integer, p_itens jsonb)
returns integer
language plpgsql security invoker
set search_path = public
as $$
declare v_qtd integer;
begin
  perform exigir('cadastro.cliente_ponto');
  if jsonb_array_length(coalesce(p_itens, '[]')) > 3 then
    raise exception 'No máximo 3 legislações por ponto';
  end if;
  if not exists (select 1 from ponto_coleta where id_ponto_coleta = p_id_ponto) then
    raise exception 'Ponto % não encontrado', p_id_ponto;
  end if;
  delete from ponto_legislacao_padrao where id_ponto_coleta = p_id_ponto;
  insert into ponto_legislacao_padrao (id_ponto_coleta, ordem, id_legislacao, id_classe)
  select p_id_ponto, i.ordem, (i.item->>'id_legislacao')::integer, (i.item->>'id_classe')::integer
  from jsonb_array_elements(coalesce(p_itens, '[]')) with ordinality as i(item, ordem);
  get diagnostics v_qtd = row_count;
  return v_qtd;
end $$;
revoke execute on function public.definir_legislacoes_ponto(integer, jsonb) from anon, public;
grant execute on function public.definir_legislacoes_ponto(integer, jsonb) to authenticated;
