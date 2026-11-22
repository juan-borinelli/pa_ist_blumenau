-- =====================================================================
-- 0016 · UC11 · Devolução ao coordenador com observação. A observação
-- entra no histórico do relatório como os demais campos (pedido do IST).
-- =====================================================================

alter table public.relatorio
  add column observacao_devolucao text check (length(observacao_devolucao) <= 500);
comment on column public.relatorio.observacao_devolucao is
  'Última observação do Gerente ao devolver o relatório para a conferência (UC11). O histórico guarda todas.';

create or replace function public.fn_relatorio_historico()
returns trigger language plpgsql security definer
set search_path = public
as $$
declare c text;
begin
  foreach c in array array['status_relatorio', 'parecer_conclusivo', 'parecer_sugerido', 'parecer_final',
                           'diagnostico', 'recomendacao', 'sugestao', 'observacao_devolucao'] loop
    if (to_jsonb(new) ->> c) is distinct from (to_jsonb(old) ->> c) then
      insert into relatorio_historico (id_relatorio, id_usuario, campo, valor_anterior, valor_novo)
      values (new.id_relatorio, auth.uid(), c, to_jsonb(old) ->> c, to_jsonb(new) ->> c);
    end if;
  end loop;
  return new;
end $$;
