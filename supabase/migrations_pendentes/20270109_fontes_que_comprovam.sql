-- RAD-107 e RAD-108: diz que as duas fontes oficiais das regras acidentes-semad e movimentacoes-anm podem servir de prova.
-- Em 30/12/2026 nenhuma fonte do banco tinha essa marca, e sem ela a reavaliação da nota devolve sempre "aguardando vínculo".
-- Só a reavaliação pós-IA lê esta coluna. Não muda coleta, nota, evento nem fila. Pode rodar de novo.
begin;
do $$
declare n int;
begin
  update public.sources s set pode_comprovar = true
    from public.empresas e
   where e.id = s.empresa_id and e.slug = 'minera-minas' and s.ativa
     and s.id in ('cda24b27-5a09-4b44-87f1-daa1100608d7', '0beecf35-fb53-49b7-a2ca-1a503c51911e');
  get diagnostics n = row_count;
  if n <> 2 then raise exception 'esperava 2 fontes ativas (ANM e Semad), achei %', n; end if;
end $$;
commit;
