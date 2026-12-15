"""Send a phone notification when new London + Essex jobs are found.

Needs two GitHub secrets:
  VAPID_PRIVATE_KEY   the private half of the app's notification key
  PUSH_SUBSCRIPTIONS  the code copied from the app's "Turn on alerts" button.
                      For more than one phone, put the codes in a list: [code1, code2]
"""
import json
import os
import sys

from pywebpush import webpush, WebPushException

ROOT = __file__.rsplit('/scripts/', 1)[0]


def main():
    key = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    subs_raw = os.environ.get('PUSH_SUBSCRIPTIONS', '').strip()
    if not key or not subs_raw:
        print('Notifications not set up yet, skipping.')
        return 0
    if os.environ.get('TEST_ALERT'):
        payload = json.dumps({'title': 'Make That Money', 'body': 'Test alert: job alerts are working on this phone.', 'url': './'})
        return send(key, subs_raw, payload)
    new = json.load(open(f'{ROOT}/data/new.json')).get('new_london_essex', [])
    if not new:
        print('No new London + Essex jobs today.')
        return 0
    jobs = {j['id']: j for j in json.load(open(f'{ROOT}/data/jobs.json'))['jobs']}
    found = [jobs[i] for i in new if i in jobs]
    if not found:
        return 0
    if len(found) == 1:
        body = f"{found[0]['title']}" + (f" · {found[0]['company']}" if found[0]['company'] else '')
    else:
        body = f"{len(found)} new jobs in London + Essex, including {found[0]['title']}"
    payload = json.dumps({'title': 'Make That Money', 'body': body, 'url': './'})
    return send(key, subs_raw, payload)


def send(key, subs_raw, payload):
    subs = json.loads(subs_raw)
    if isinstance(subs, dict):
        subs = [subs]
    sent = 0
    for sub in subs:
        try:
            webpush(sub, payload, vapid_private_key=key,
                    vapid_claims={'sub': 'https://janryusaryu.github.io'}, ttl=86400)
            sent += 1
        except WebPushException as e:
            print(f'Could not notify one phone: {e}')
    print(f'Sent to {sent} of {len(subs)} phones.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
