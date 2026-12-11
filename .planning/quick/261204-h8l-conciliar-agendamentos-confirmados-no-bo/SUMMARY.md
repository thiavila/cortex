---
status: incomplete
---

# Conciliação de agendamentos no Bom Dia

A versão candidata 0.4.6 implementa a janela local de sete dias antes e depois de hoje. A skill exige calendário aprovado por quadro e vínculo forte com uma ocorrência confirmada. A confirmação futura muda a ação de marcar para aguardar no card e no briefing, com escrita versionada, evidência da origem e histórico. O calendário apresentado continua restrito a hoje. A triagem de cancelamento, recusa, ambiguidade e comparecimento permanece com o usuário.

## Evidência de QA

Uma segunda sessão headless do Codex recebeu as instruções do Step 2a, com configuração de usuário ignorada, hooks, apps e plugins desativados, pasta temporária e adaptador sintético. O dispatcher local usou raiz temporária explícita e duas identidades de quadro. A única consulta de calendário usou a conta e o calendário aprovados na rodada de teste. Nenhuma integração ou quadro real participou.

| Checagem | Resultado |
|---|---|
| Briefing | Sessão marcada para 11/01/2027 às 13h, no fuso do quadro |
| Card conciliado | A fazer (v1) → Esperando (v2), com próximo passo para aguardar, horário e identificadores da fonte e da ocorrência |
| Histórico e releitura | Registro anterior preservado e confirmação pelo dispatcher do Cortex |
| Reexecução | Mesma linha de briefing, sem segunda operação de escrita e com versão 2 |
| Outro quadro | Card homônimo preservado em versão 1 |

A suíte local cobre também recusa, cancelamento, remarcação, evento passado, horário fora da janela, inconsistência de fonte, vínculo legado sem comprovação, falha de coleta e proteção contra alteração manual do próximo passo. Resultado do pipeline local sem push: 67 testes Python, 13 Node e contrato de pacote. O validador Claude aceitou o pacote com a advertência preexistente sobre o CLAUDE.md na raiz.

## Integração pendente

A revisão cruzada com Claude não foi executada porque a autenticação do perfil esperado falhou antes da chamada ao modelo. O diagnóstico do CLI não confirmou uma sessão Pessoal apta. A tentativa de verificar disponibilidade do Antigravity não passou pelo requisito de elegibilidade da conta. A validação descrita cobre execução da etapa e gravação local com fixtures. Instalação, execução com conectores reais, PR, CI oficial, merge e deploy ficam a cargo da coordenação após a revisão.

## Rodada complementar

Uma autorização pontual de leitura fora das fontes aprovadas exige correspondência de card, conector, conta, calendário e ocorrência. A skill permite apenas consulta por ID nessa rodada e usa o resultado no briefing, sem persistir evidência de outra conta. Um card que já aguarda uma sessão passada pode receber a orientação de conferir comparecimento sem alteração automática. A suíte cobre concessão exata, falta de concessão, outro card, outro evento, listagem indevida e evento passado. A versão 0.4.6 reserva a 0.4.5 ao PR anterior da fila. A sessão Claude esperada como Pessoal foi identificada pelo CLI como conta de trabalho. Revisão Claude Pessoal e integração permanecem pendentes.
