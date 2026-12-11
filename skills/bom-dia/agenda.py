"""Plan a calendar window or reconcile a booking against an open Cortex task.

This helper takes structured JSON on stdin. It never queries a calendar or
writes a board. The caller applies the returned versioned operation through the
active board's normal transport.
"""

import argparse
from datetime import datetime, time, timedelta
import json
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


SOURCE_FIELDS = ('conector', 'conta', 'calendario')
EVENT_FIELDS = (*SOURCE_FIELDS, 'id')
OPEN_STATUSES = {'entrada', 'a_fazer', 'fazendo', 'esperando'}


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('timestamp needs a UTC offset')
    return result


def window(now, zone):
    today = now.astimezone(zone).date()
    start = datetime.combine(today - timedelta(days=7), time.min, zone)
    stop = datetime.combine(today + timedelta(days=8), time.min, zone)
    return start, stop


def identity(record, fields):
    values = tuple(record.get(field) for field in fields)
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError('source and event identities must be explicit')
    return values


def reconcile(payload, now, zone):
    doc = payload['card']
    if not doc.get('exists'):
        return {'estado': 'sem_vinculo'}
    card = doc['data']
    if card.get('status') not in OPEN_STATUSES:
        return {'estado': 'fora_do_fluxo'}

    tracked = card.get('agenda_bom_dia')
    explicit = payload.get('vinculo_confirmado')
    bound = explicit or (tracked['evento'] if tracked else None)
    if tracked:
        if card.get('proximo_passo') != tracked['passo'] or card['status'] != 'esperando':
            return {'estado': 'passo_alterado'}
    booking_step = payload.get('passo_agendamento')
    booking_pending = bool(booking_step and card.get('proximo_passo') == booking_step)
    if not tracked and not booking_pending and not (explicit and card['status'] == 'esperando'):
        return {'estado': 'fora_do_fluxo'}

    sources = {identity(item, SOURCE_FIELDS) for item in payload['fontes_aprovadas']}
    target = identity(bound, EVENT_FIELDS) if bound else None
    readings = payload['leituras']
    event_only = bool(target and target[:3] not in sources)
    if event_only:
        grant = payload.get('autorizacao_evento')
        direct = payload.get('leitura_por_id')
        if not grant or grant.get('card_id') != doc['id'] or not direct:
            return {'estado': 'fonte_indisponivel'}
        if identity(grant['evento'], EVENT_FIELDS) != target or identity(direct, EVENT_FIELDS) != target:
            return {'estado': 'fonte_indisponivel'}
        sources = {target[:3]}
        readings = [{**direct, 'completa': True, 'eventos': [direct]}]
    keys = card.get('chaves', [])
    linked_ids = {key.split(':', 1)[1] for key in keys if key.startswith(('agenda:', 'gcal:'))}
    if not target and not linked_ids:
        return {'estado': 'sem_vinculo'}

    start, stop = window(now, zone)
    matches = {}
    complete = set()
    for batch in readings:
        source = identity(batch, SOURCE_FIELDS)
        if source not in sources or (target and source != target[:3]):
            continue
        if batch.get('completa') is True:
            complete.add(source)
        for event in batch['eventos']:
            event_id, = identity(event, ('id',))
            ref = (*source, event_id)
            if target and ref != target or not target and event_id not in linked_ids:
                continue
            # A cancellation tombstone can lack times. Only a qualified link
            # can attribute it without corroborating time-window evidence.
            if event.get('inicio'):
                begins = timestamp(event['inicio']).astimezone(zone)
                if not start <= begins < stop:
                    continue
            elif not target or event.get('estado') != 'cancelado':
                continue
            prior = matches.get(ref)
            if prior is not None and prior != event:
                return {'estado': 'ambiguo'}
            matches[ref] = event

    required = {target[:3]} if target else sources
    if not required or not required <= complete:
        return {'estado': 'fonte_indisponivel'}
    if len(matches) > 1:
        return {'estado': 'ambiguo'}
    if not matches:
        return {'estado': 'sem_evidencia_na_janela'}

    ref, event = next(iter(matches.items()))
    if not target:
        return {'estado': 'vinculo_a_confirmar'}
    state = event['estado']
    if state in {'cancelado', 'recusado', 'remarcacao_incerta'}:
        return {'estado': state}
    if state != 'confirmado':
        return {'estado': 'sem_confirmacao'}

    begins = timestamp(event['inicio']).astimezone(zone)
    result = {'estado': 'horario_chegou' if begins <= now else 'marcado',
              'inicio': begins.isoformat()}
    if begins <= now:
        return result

    event_ref = dict(zip(EVENT_FIELDS, ref))
    local_start = begins.strftime('%Y-%m-%d %H:%M')
    result['linha_briefing'] = payload['texto']['marcado'].replace('{inicio}', local_start)
    if event_only or (not tracked and not booking_pending):
        return result
    if tracked and tracked['evento'] == event_ref and tracked['inicio'] == result['inicio']:
        return result
    step = payload['texto']['passo'].replace('{inicio}', local_start)
    entry = payload['texto']['historico'].replace('{inicio}', local_start)
    evidence = {'evento': event_ref, 'inicio': result['inicio'], 'passo': step}
    history = [{'em': now.isoformat(), 'texto': entry, 'por': 'bom-dia'}]
    history.extend(card.get('historico', [])[:49])
    result['operacao'] = {
        'op': 'update', 'collection': 'tasks', 'id': doc['id'],
        'if_version': doc['version'],
        'data': {'status': 'esperando', 'proximo_passo': step,
                 'agenda_bom_dia': evidence, 'historico': history},
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['janela', 'conciliar'])
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
        zone = ZoneInfo(payload['fuso'])
        now = timestamp(payload['agora']) if 'agora' in payload else datetime.now(zone)
        if args.command == 'janela':
            start, stop = window(now, zone)
            result = {'inicio': start.isoformat(), 'fim_exclusivo': stop.isoformat()}
        else:
            result = reconcile(payload, now, zone)
    except (KeyError, TypeError, ValueError, AttributeError, ZoneInfoNotFoundError) as error:
        print(json.dumps({'erro': 'entrada_invalida', 'detalhe': str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
