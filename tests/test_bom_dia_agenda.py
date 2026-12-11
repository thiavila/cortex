import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
AGENDA = ROOT / 'skills/bom-dia/agenda.py'
BOARD = ROOT / 'skills/tarefas/local.py'


class BomDiaAgendaTest(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory(prefix='cortex-bom-dia-qa-')
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.env = {'PATH': os.defpath, 'CORTEX_LOCAL_DIR': str(self.root / 'unused'),
                    'PYTHONDONTWRITEBYTECODE': '1'}
        self.scope = {}
        for scope in ('personal', 'work'):
            store = self.root / scope
            board = self.run_json(BOARD, '--root', str(store), 'init', '--name', scope,
                                  '--locale', 'pt-BR', '--fuso', 'America/Sao_Paulo')['board']
            self.scope[scope] = (str(store), board)
            self.board(scope, op='set', data={
                'titulo': 'Marcar avaliação', 'status': 'a_fazer',
                'proximo_passo': 'Marcar avaliação', 'prazo': '2027-01-07',
                'chaves': ['agenda:fixture-event'],
                'historico': [{'em': '2027-01-04T08:00:00-03:00', 'texto': 'Registro prévio'}],
            })
        self.personal = {'conector': 'fixture-calendar', 'conta': 'personal@example.test',
                         'calendario': 'personal-calendar'}
        self.work = {'conector': 'fixture-calendar', 'conta': 'work@example.test',
                     'calendario': 'work-calendar'}
        self.event = {'id': 'fixture-event', 'inicio': '2027-01-11T16:00:00Z', 'estado': 'confirmado'}
        self.clock = {'fuso': 'America/Sao_Paulo', 'agora': '2027-01-05T12:00:00-03:00'}
        self.copy = {'passo': 'Aguardar a sessão de {inicio}.',
                     'historico': 'Sessão confirmada para {inicio}.',
                     'marcado': 'Sessão marcada para {inicio}. Aguardar a sessão.'}

    def run_json(self, script, *args, data=None):
        run = subprocess.run(
            [sys.executable, '-B', str(script), *args], text=True,
            input=json.dumps(data), capture_output=True, env=self.env, cwd=self.root,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def board(self, scope, collection='tasks', id='evaluation', **request):
        store, board = self.scope[scope]
        return self.run_json(BOARD, '--root', store, '--board', board, 'call',
                             data={'collection': collection, 'id': id, **request})

    def plan(self, scope='personal', **options):
        source = self.personal if scope == 'personal' else self.work
        payload = {
            **self.clock, 'fontes_aprovadas': [source],
            'leituras': [{**source, 'completa': True, 'eventos': [self.event]}],
            'card': self.board(scope, op='get'), 'passo_agendamento': 'Marcar avaliação',
            'vinculo_confirmado': {**source, 'id': self.event['id']}, 'texto': self.copy,
        }
        return self.run_json(AGENDA, 'conciliar', data={**payload, **options})

    def apply(self, outcome, scope='personal'):
        operation = outcome['operacao']
        self.board(scope, **operation)
        return self.board(scope, op='get')

    def test_window_uses_local_calendar_days(self):
        result = self.run_json(AGENDA, 'janela',
                               data={**self.clock, 'agora': '2027-01-06T00:00:00Z'})
        self.assertEqual(result, {'inicio': '2026-12-29T00:00:00-03:00',
                                  'fim_exclusivo': '2027-01-13T00:00:00-03:00'})

    def test_two_scopes_real_write_readback_and_idempotence(self):
        work_before = self.board('work', op='get')
        before = self.board('personal', op='get')
        self.assertEqual(before['data']['status'], 'a_fazer')
        result = self.plan()
        self.assertEqual(result['linha_briefing'], 'Sessão marcada para 2027-01-11 13:00. Aguardar a sessão.')
        after = self.apply(result)
        card = after['data']
        self.assertEqual(card['status'], 'esperando')
        self.assertEqual(card['proximo_passo'], 'Aguardar a sessão de 2027-01-11 13:00.')
        self.assertEqual(card['agenda_bom_dia']['evento'], {**self.personal, 'id': 'fixture-event'})
        self.assertEqual(card['agenda_bom_dia']['inicio'], '2027-01-11T13:00:00-03:00')
        self.assertEqual(card['historico'][1:], before['data']['historico'])
        self.assertEqual(card['prazo'], before['data']['prazo'])
        index = self.board('personal', collection='indice', id='ativos', op='get')
        self.assertEqual(index['data']['itens']['evaluation']['s'], 'esperando')
        self.assertEqual(self.board('work', op='get'), work_before)

        again = self.plan(vinculo_confirmado=None)
        self.assertEqual(again['linha_briefing'], result['linha_briefing'])
        self.assertNotIn('operacao', again)
        self.assertEqual(self.board('personal', op='get'), after)

        self.assertEqual(self.apply(self.plan(scope='work'), 'work')['data']['status'], 'esperando')
        self.assertEqual(self.board('personal', op='get'), after)

    def test_ambiguous_or_non_confirmed_evidence_does_not_write(self):
        cases = [
            ('cancelado', [{**self.event, 'estado': 'cancelado'}]),
            ('recusado', [{**self.event, 'estado': 'recusado'}]),
            ('remarcacao_incerta', [{**self.event, 'estado': 'remarcacao_incerta'}]),
            ('sem_confirmacao', [{**self.event, 'estado': 'tentativo'}]),
            ('horario_chegou', [{**self.event, 'inicio': '2027-01-04T16:00:00Z'}]),
            ('sem_evidencia_na_janela', [{**self.event, 'inicio': '2027-01-13T03:00:00Z'}]),
            ('ambiguo', [self.event, {**self.event, 'inicio': '2027-01-12T16:00:00Z'}]),
        ]
        before = self.board('personal', op='get')
        for expected, events in cases:
            with self.subTest(expected=expected):
                plan = self.plan(leituras=[{**self.personal, 'completa': True, 'eventos': events}])
                self.assertEqual(plan['estado'], expected)
                self.assertNotIn('operacao', plan)
        self.assertEqual(self.board('personal', op='get'), before)

    def test_unapproved_or_incomplete_sources_and_unqualified_keys(self):
        foreign = {**self.work, 'completa': True, 'eventos': [self.event]}
        local = {**self.personal, 'completa': True, 'eventos': []}
        cases = [
            ('fonte_indisponivel', {'vinculo_confirmado': {**self.work, 'id': self.event['id']},
                                   'leituras': [foreign, local]}),
            ('sem_evidencia_na_janela', {'leituras': [foreign, local]}),
            ('fonte_indisponivel', {'leituras': [{**local, 'completa': False, 'eventos': [self.event]}]}),
            ('vinculo_a_confirmar', {'vinculo_confirmado': None}),
            ('fora_do_fluxo', {'passo_agendamento': 'Comparecer à avaliação'}),
        ]
        before = self.board('personal', op='get')
        for expected, inputs in cases:
            with self.subTest(expected=expected):
                plan = self.plan(**inputs)
                self.assertEqual(plan, {'estado': expected})
        self.assertEqual(self.board('personal', op='get'), before)

    def test_event_grant_is_for_one_card_and_exact_occurrence(self):
        foreign_ref = {**self.work, 'id': self.event['id']}
        direct = {**self.event, **foreign_ref}
        grant = {'card_id': 'evaluation', 'evento': foreign_ref}
        options = {'vinculo_confirmado': foreign_ref, 'autorizacao_evento': grant}
        for overrides in (
            {'autorizacao_evento': None, 'leitura_por_id': direct},
            {'autorizacao_evento': {**grant, 'card_id': 'another-card'}, 'leitura_por_id': direct},
            {'leitura_por_id': {**direct, 'id': 'another-event'}},
            {'leituras': [{**self.work, 'completa': True, 'eventos': [self.event]}]},
        ):
            with self.subTest(overrides=overrides):
                self.assertEqual(self.plan(**(options | overrides)), {'estado': 'fonte_indisponivel'})
        before = self.board('personal', op='get')
        result = self.plan(**options, leitura_por_id=direct)
        self.assertEqual(result['estado'], 'marcado')
        self.assertNotIn('operacao', result)
        self.assertEqual(self.board('personal', op='get'), before)

    def test_past_event_for_an_already_waiting_card_only_reports(self):
        before = self.board('personal', op='get')
        waiting = self.board('personal', op='update', if_version=before['version'],
                             data={'status': 'esperando', 'proximo_passo': 'Aguardar avaliação'})
        past = {**self.event, 'inicio': '2027-01-04T16:00:00Z'}
        foreign_ref = {**self.work, 'id': self.event['id']}
        result = self.plan(vinculo_confirmado=foreign_ref,
                           autorizacao_evento={'card_id': 'evaluation', 'evento': foreign_ref},
                           leitura_por_id={**past, **foreign_ref})
        self.assertEqual(result, {'estado': 'horario_chegou', 'inicio': '2027-01-04T13:00:00-03:00'})
        self.assertEqual(self.board('personal', op='get'), waiting)

    def test_verified_reschedule_preserves_history_and_manual_work(self):
        before = self.apply(self.plan())
        moved = {**self.event, 'inicio': '2027-01-12T16:00:00Z'}
        reading = [{**self.personal, 'completa': True, 'eventos': [moved]}]
        changed = self.apply(self.plan(leituras=reading, vinculo_confirmado=None))
        self.assertEqual(changed['data']['historico'][1:], before['data']['historico'])
        self.assertEqual(changed['data']['proximo_passo'], 'Aguardar a sessão de 2027-01-12 13:00.')
        self.board('personal', op='update', if_version=changed['version'],
                   data={'proximo_passo': 'Organizar documentos'})
        self.assertEqual(self.plan(leituras=reading, vinculo_confirmado=None), {'estado': 'passo_alterado'})


if __name__ == '__main__':
    unittest.main()
