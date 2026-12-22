"""Send a phone notification when new London + Essex jobs are found.

Reads subscriptions automatically from the Make That Money Cloudflare Worker
using PUSH_API_SECRET, and also supports any legacy PUSH_SUBSCRIPTIONS secret.

GitHub secrets used:
  VAPID_PRIVATE_KEY   the private half of the app's notification key
  PUSH_API_SECRET     admin token for the Cloudflare Worker subscription store
  PUSH_SUBSCRIPTIONS  optional fallback JSON subscription or list of subscriptions
"""
import json
import os
import sys

import requests
from pywebpush import webpush, WebPushException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUSH_API = os.environ.get('PUSH_API_URL', 'https://mtm-push.waggingarounddagenham.workers.dev').rstrip('/')


def fetch_worker_subs(api_secret):
    if not api_secret:
        return []
    try:
        r = requests.get(
            f'{PUSH_API}/subscriptions',
            headers={'Authorization': f'Bearer {api_secret}'},
            timeout=15,
        )
        r.raise_for_status()
        return r.json().get('subscriptions', [])
    except Exception as e:
        print(f'Could not fetch worker subscriptions: {e}')
        return []


def prune_worker_subs(api_secret, endpoints):
    if not api_secret or not endpoints:
        return
    try:
        r = requests.post(
            f'{PUSH_API}/prune',
            headers={'Authorization': f'Bearer {api_secret}', 'Content-Type': 'application/json'},
            json={'endpoints': endpoints},
            timeout=15,
        )
        r.raise_for_status()
        print(f'Pruned {len(endpoints)} expired subscription(s).')
    except Exception as e:
        print(f'Could not prune expired subscriptions: {e}')


def load_all_subs(api_secret, subs_raw):
    by_ep = {}
    for sub in fetch_worker_subs(api_secret):
        ep = sub.get('endpoint')
        if ep:
            by_ep[ep] = sub
    if subs_raw:
        try:
            legacy = json.loads(subs_raw)
            if isinstance(legacy, dict):
                legacy = [legacy]
            for sub in legacy:
                ep = sub.get('endpoint') if isinstance(sub, dict) else None
                if ep:
                    by_ep[ep] = sub
        except json.JSONDecodeError as e:
            print(f'Could not parse PUSH_SUBSCRIPTIONS secret: {e}')
    return list(by_ep.values())


def main():
    key = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    api_secret = os.environ.get('PUSH_API_SECRET', '').strip()
    subs_raw = os.environ.get('PUSH_SUBSCRIPTIONS', '').strip()
    if not key:
        print('VAPID_PRIVATE_KEY not set, skipping.')
        return 0
    subs = load_all_subs(api_secret, subs_raw)
    if not subs:
        print('No subscribed phones yet, skipping.')
        return 0
    if os.environ.get('TEST_ALERT'):
        payload = json.dumps({'title': 'Make That Money', 'body': 'Test alert: job alerts are working on this phone.', 'url': './'})
        return send(key, subs, payload, api_secret)
    new = json.load(open(os.path.join(ROOT, 'data', 'new.json'), encoding='utf-8')).get('new_london_essex', [])
    if not new:
        print('No new London + Essex jobs today.')
        return 0
    jobs = {j['id']: j for j in json.load(open(os.path.join(ROOT, 'data', 'jobs.json'), encoding='utf-8'))['jobs']}
    found = [jobs[i] for i in new if i in jobs]
    if not found:
        return 0
    if len(found) == 1:
        body = f"{found[0]['title']}" + (f" · {found[0]['company']}" if found[0]['company'] else '')
    else:
        body = f"{len(found)} new jobs in London + Essex, including {found[0]['title']}"
    payload = json.dumps({'title': 'Make That Money', 'body': body, 'url': './'})
    return send(key, subs, payload, api_secret)


def send(key, subs, payload, api_secret=''):
    sent = 0
    dead = []
    for sub in subs:
        try:
            webpush(sub, payload, vapid_private_key=key,
                    vapid_claims={'sub': 'https://janryusaryu.github.io'}, ttl=86400)
            sent += 1
        except WebPushException as e:
            status = getattr(getattr(e, 'response', None), 'status_code', None)
            print(f'Could not notify one phone (status {status}): {e}')
            if status in (404, 410) and sub.get('endpoint'):
                dead.append(sub['endpoint'])
    if dead:
        prune_worker_subs(api_secret, dead)
    print(f'Sent to {sent} of {len(subs)} phones.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
