-- =====================================================================
-- 0005 · Regras de negócio no banco (triggers) e auditoria
-- O app valida antes; estas regras garantem o fluxo mesmo se alguém
-- chamar a API do Supabase direto, sem passar pelo Streamlit.
-- =====================================================================

-- ---------- helpers ----------
create or replace function public.exigir(p_permissao text)
returns void language plpgsql stable
set search_path = public
as $$
begin
  if not tem_permissao(p_permissao) then
    raise exception 'Permissão negada: %', p_permissao using errcode = '42501';
  end if;
end $$;

-- ---------- lote: transições de status ----------
create or replace function public.fn_lote_regras()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if (to_jsonb(new) - 'status_lote' - 'liberado_por' - 'liberado_em' - 'motivo_rejeicao')
     is distinct from (to_jsonb(old) - 'status_lote' - 'liberado_por' - 'liberado_em' - 'motivo_rejeicao') then
    raise exception 'Somente o status do lote pode ser alterado';
  end if;
  if new.status_lote = old.status_lote then
    new.liberado_por := old.liberado_por; new.liberado_em := old.liberado_em;
    return new;
  end if;
  if old.status_lote <> 'aguardando_liberacao' then
    raise exception 'Lote % já está %', old.id_lote, old.status_lote;
  end if;
  case new.status_lote
    when 'liberado' then
      perform exigir('lote.liberar');
      if exists (select 1 from pendencia_importacao
                 where id_lote = old.id_lote and bloqueante and not resolvida) then
        raise exception 'Lote % tem pendências bloqueantes em aberto', old.id_lote;
      end if;
      new.liberado_por := auth.uid(); new.liberado_em := now();
    when 'rejeitado' then
      perform exigir('lote.liberar');
      if coalesce(trim(new.motivo_rejeicao), '') = '' then
        raise exception 'Informe o motivo da rejeição';
      end if;
    when 'cancelado' then
      if not (old.id_usuario = auth.uid() or tem_permissao('lote.liberar')) then
        raise exception 'Só quem importou ou um coordenador pode cancelar o lote' using errcode = '42501';
      end if;
    else
      raise exception 'Status de lote inválido: %', new.status_lote;
  end case;
  return new;
end $$;
create trigger trg_lote_regras before update on public.lote_importacao
for each row execute function public.fn_lote_regras();

-- ---------- amostra e resultado: congelados depois da aprovação ----------
create or replace function public.fn_amostra_congelada()
returns trigger language plpgsql
set search_path = public
as $$
declare
  v_status text;
  v_cancelando boolean := false;
begin
  select status_amostra into v_status from amostra where id_amostra = old.id_amostra;
  if tg_table_name = 'amostra' and tg_op = 'UPDATE' then
    v_cancelando := (to_jsonb(new) ->> 'status_amostra') = 'cancelada' and tem_permissao('relatorio.aprovar');
  end if;
  if v_status = 'aprovada' and not v_cancelando then
    raise exception 'Amostra % já aprovada: resultados não podem mudar', old.id_amostra;
  end if;
  return coalesce(new, old);
end $$;
create trigger trg_amostra_congelada before update or delete on public.amostra
for each row execute function public.fn_amostra_congelada();
create trigger trg_resultado_congelado before update or delete on public.resultado_ensaio
for each row execute function public.fn_amostra_congelada();

-- ---------- pendência: quem resolve e quando ----------
create or replace function public.fn_pendencia_regras()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if new.resolvida and not old.resolvida then
    if coalesce(nivel_usuario(), 0) < old.nivel_resolucao then
      raise exception 'Esta pendência exige cargo de nível %', old.nivel_resolucao using errcode = '42501';
    end if;
    new.resolvida_por := auth.uid(); new.resolvida_em := now();
  elsif not new.resolvida then
    new.resolvida_por := null; new.resolvida_em := null;
  else
    new.resolvida_por := old.resolvida_por; new.resolvida_em := old.resolvida_em;
  end if;
  new.nivel_resolucao := old.nivel_resolucao; new.bloqueante := old.bloqueante; new.tipo := old.tipo;
  return new;
end $$;
create trigger trg_pendencia_regras before update on public.pendencia_importacao
for each row execute function public.fn_pendencia_regras();

-- ---------- critério: imutável depois de usado ----------
create or replace function public.fn_criterio_imutavel()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if exists (select 1 from avaliacao_conformidade where id_criterio = old.id_criterio) then
    if tg_op = 'DELETE' then
      raise exception 'Critério % já foi usado em avaliações: encerre a vigência em vez de apagar', old.id_criterio;
    end if;
    if (to_jsonb(new) - 'vigencia_fim' - 'ativo') is distinct from (to_jsonb(old) - 'vigencia_fim' - 'ativo') then
      raise exception 'Critério % já foi usado: altere só vigência ou ativo, e crie um novo critério', old.id_criterio;
    end if;
  end if;
  return coalesce(new, old);
end $$;
create trigger trg_criterio_imutavel before update or delete on public.criterio_regulatorio
for each row execute function public.fn_criterio_imutavel();

-- ---------- usuário: ninguém muda o próprio cargo nem se desativa ----------
create or replace function public.fn_usuario_regras()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if new.id_usuario = auth.uid()
     and (new.id_cargo is distinct from old.id_cargo or new.ativo is distinct from old.ativo) then
    raise exception 'Você não pode alterar o próprio cargo nem se desativar';
  end if;
  new.id_usuario := old.id_usuario; new.criado_em := old.criado_em;
  return new;
end $$;
create trigger trg_usuario_regras before update on public.usuario
for each row execute function public.fn_usuario_regras();

-- ---------- relatório: fluxo em_conferencia -> conferido -> aprovado ----------
create or replace function public.fn_relatorio_regras()
returns trigger language plpgsql
set search_path = public
as $$
declare v_exige_diferente boolean;
begin
  if old.status_relatorio = 'cancelado'
     or (old.status_relatorio = 'aprovado' and new.status_relatorio <> 'cancelado') then
    raise exception 'Relatório % está % e não pode ser alterado', old.id_relatorio, old.status_relatorio;
  end if;

  -- campos de controle nunca vêm do usuário
  new.id_amostra := old.id_amostra; new.criado_em := old.criado_em;
  new.conferido_por := old.conferido_por; new.conferido_em := old.conferido_em;
  new.aprovado_por := old.aprovado_por; new.aprovado_em := old.aprovado_em;

  if new.parecer_final is distinct from old.parecer_final then
    perform exigir('parecer.alterar');
  end if;
  if new.parecer_sugerido is distinct from old.parecer_sugerido then
    perform exigir('relatorio.conferir');
    if old.status_relatorio <> 'em_conferencia' then
      raise exception 'O parecer sugerido só muda durante a conferência';
    end if;
  end if;

  if new.status_relatorio is distinct from old.status_relatorio then
    case
      when old.status_relatorio = 'em_conferencia' and new.status_relatorio = 'conferido' then
        perform exigir('relatorio.conferir');
        if exists (select 1 from pendencia_importacao p join amostra a on a.id_amostra = p.id_amostra
                   where a.id_amostra = old.id_amostra and p.bloqueante and not p.resolvida) then
          raise exception 'Amostra com pendência bloqueante em aberto';
        end if;
        if not exists (select 1 from relatorio_legislacao where id_relatorio = old.id_relatorio) then
          raise exception 'Selecione ao menos uma legislação';
        end if;
        new.conferido_por := auth.uid(); new.conferido_em := now();
      when old.status_relatorio = 'conferido' and new.status_relatorio = 'aprovado' then
        perform exigir('relatorio.aprovar');
        v_exige_diferente := coalesce((config('exigir_aprovador_diferente'))::boolean, false);
        if v_exige_diferente and old.conferido_por = auth.uid() then
          raise exception 'Quem conferiu não pode aprovar o mesmo relatório';
        end if;
        new.parecer_final := coalesce(new.parecer_final, new.parecer_sugerido);
        if coalesce(trim(new.parecer_final), '') = '' or new.parecer_conclusivo is null then
          raise exception 'Parecer e conclusão são obrigatórios para aprovar';
        end if;
        new.aprovado_por := auth.uid(); new.aprovado_em := now();
      when old.status_relatorio = 'conferido' and new.status_relatorio = 'em_conferencia' then
        perform exigir('relatorio.aprovar');        -- devolução ao coordenador
        new.conferido_por := null; new.conferido_em := null;
      when new.status_relatorio = 'cancelado' then
        perform exigir('relatorio.aprovar');
      else
        raise exception 'Transição de % para % não permitida', old.status_relatorio, new.status_relatorio;
    end case;
  elsif old.status_relatorio = 'conferido'
        and (to_jsonb(new) - 'parecer_final' - 'parecer_conclusivo' - 'diagnostico' - 'recomendacao' - 'sugestao')
            is distinct from (to_jsonb(old) - 'parecer_final' - 'parecer_conclusivo' - 'diagnostico' - 'recomendacao' - 'sugestao') then
    raise exception 'Relatório conferido: só o parecer e os textos podem mudar';
  end if;
  return new;
end $$;
create trigger trg_relatorio_regras before update on public.relatorio
for each row execute function public.fn_relatorio_regras();

-- Ao aprovar, a amostra acompanha
create or replace function public.fn_relatorio_sincroniza_amostra()
returns trigger language plpgsql security definer
set search_path = public
as $$
begin
  if new.status_relatorio is distinct from old.status_relatorio then
    update amostra set status_amostra = case new.status_relatorio
        when 'em_conferencia' then 'em_conferencia'
        when 'conferido' then 'conferida'
        when 'aprovado' then 'aprovada'
        else status_amostra end
    where id_amostra = new.id_amostra and new.status_relatorio <> 'cancelado';
  end if;
  return new;
end $$;
create trigger trg_relatorio_sincroniza_amostra after update on public.relatorio
for each row execute function public.fn_relatorio_sincroniza_amostra();

-- Histórico legível do relatório (pedido do IST)
create or replace function public.fn_relatorio_historico()
returns trigger language plpgsql security definer
set search_path = public
as $$
declare c text;
begin
  foreach c in array array['status_relatorio', 'parecer_conclusivo', 'parecer_sugerido', 'parecer_final',
                           'diagnostico', 'recomendacao', 'sugestao'] loop
    if (to_jsonb(new) ->> c) is distinct from (to_jsonb(old) ->> c) then
      insert into relatorio_historico (id_relatorio, id_usuario, campo, valor_anterior, valor_novo)
      values (new.id_relatorio, auth.uid(), c, to_jsonb(old) ->> c, to_jsonb(new) ->> c);
    end if;
  end loop;
  return new;
end $$;
create trigger trg_relatorio_historico after update on public.relatorio
for each row execute function public.fn_relatorio_historico();

-- Legislações e avaliações só mudam durante a conferência
create or replace function public.fn_exige_em_conferencia()
returns trigger language plpgsql
set search_path = public
as $$
declare v_status text;
begin
  select status_relatorio into v_status from relatorio
  where id_relatorio = coalesce(new.id_relatorio, old.id_relatorio);
  if v_status is distinct from 'em_conferencia' then
    raise exception 'Relatório não está em conferência (status: %)', v_status;
  end if;
  return coalesce(new, old);
end $$;
create trigger trg_relleg_em_conferencia before insert or update or delete on public.relatorio_legislacao
for each row execute function public.fn_exige_em_conferencia();
create trigger trg_avaliacao_em_conferencia before insert or update or delete on public.avaliacao_conformidade
for each row execute function public.fn_exige_em_conferencia();

create or replace function public.fn_relleg_historico()
returns trigger language plpgsql security definer
set search_path = public
as $$
declare v_ant text; v_novo text;
begin
  select l.nome_legislacao || coalesce(' / ' || c.nome_classe, '') into v_ant
  from legislacao l left join classe_legislacao c on c.id_classe = old.id_classe
  where l.id_legislacao = old.id_legislacao;
  select l.nome_legislacao || coalesce(' / ' || c.nome_classe, '') into v_novo
  from legislacao l left join classe_legislacao c on c.id_classe = new.id_classe
  where l.id_legislacao = new.id_legislacao;
  insert into relatorio_historico (id_relatorio, id_usuario, campo, valor_anterior, valor_novo)
  values (coalesce(new.id_relatorio, old.id_relatorio), auth.uid(),
          'legislacao_' || coalesce(new.ordem, old.ordem), v_ant, v_novo);
  return coalesce(new, old);
end $$;
create trigger trg_relleg_historico after insert or update or delete on public.relatorio_legislacao
for each row execute function public.fn_relleg_historico();

-- ---------- alerta: ciência ----------
create or replace function public.fn_alerta_ciencia()
returns trigger language plpgsql
set search_path = public
as $$
begin
  if new.status_alerta = 'ciente' and old.status_alerta = 'aberto' then
    new.ciente_por := auth.uid(); new.ciente_em := now();
  else
    new.ciente_por := old.ciente_por; new.ciente_em := old.ciente_em;
  end if;
  return new;
end $$;
create trigger trg_alerta_ciencia before update on public.alerta_desvio
for each row execute function public.fn_alerta_ciencia();

-- ---------- auditoria genérica ----------
create trigger aud_configuracao     after insert or update or delete on public.configuracao          for each row execute function public.fn_auditar('chave');
create trigger aud_usuario          after insert or update or delete on public.usuario               for each row execute function public.fn_auditar('id_usuario');
create trigger aud_cliente          after insert or update or delete on public.cliente               for each row execute function public.fn_auditar('id_cliente');
create trigger aud_ponto            after insert or update or delete on public.ponto_coleta          for each row execute function public.fn_auditar('id_ponto_coleta');
create trigger aud_ensaio           after insert or update or delete on public.ensaio                for each row execute function public.fn_auditar('id_ensaio');
create trigger aud_legislacao       after insert or update or delete on public.legislacao            for each row execute function public.fn_auditar('id_legislacao');
create trigger aud_classe           after insert or update or delete on public.classe_legislacao     for each row execute function public.fn_auditar('id_classe');
create trigger aud_criterio         after insert or update or delete on public.criterio_regulatorio  for each row execute function public.fn_auditar('id_criterio');
create trigger aud_conversao        after insert or update or delete on public.conversao_unidade     for each row execute function public.fn_auditar('id_unidade_origem');
create trigger aud_ponto_leg        after insert or update or delete on public.ponto_legislacao_padrao for each row execute function public.fn_auditar('id_ponto_coleta');
create trigger aud_lote             after insert or update or delete on public.lote_importacao       for each row execute function public.fn_auditar('id_lote');
create trigger aud_amostra          after update or delete on public.amostra                         for each row execute function public.fn_auditar('id_amostra');
create trigger aud_resultado        after update or delete on public.resultado_ensaio                for each row execute function public.fn_auditar('id_resultado');
create trigger aud_pendencia        after update on public.pendencia_importacao                      for each row execute function public.fn_auditar('id_pendencia');
create trigger aud_relatorio        after insert or update or delete on public.relatorio             for each row execute function public.fn_auditar('id_relatorio');
create trigger aud_alerta           after update on public.alerta_desvio                             for each row execute function public.fn_auditar('id_alerta');
