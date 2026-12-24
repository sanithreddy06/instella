"""Exercise a local disposable synthetic import API without resetting any database.

Requires an administrator token in INSTELLA_VERIFY_TOKEN and explicit --disposable.
Use a dedicated loopback backend port >=18000, EMAIL_PROVIDER=log and LLM_PROVIDER=none.
"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter, sleep
from urllib.parse import urlsplit

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--domain', required=True, help='Approved synthetic student email domain')
    parser.add_argument('--count', type=int, default=2000)
    parser.add_argument('--department', default='CSE')
    parser.add_argument('--semester', type=int, default=5)
    parser.add_argument('--disposable', action='store_true')
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if (not args.disposable or url.hostname not in {'127.0.0.1', 'localhost', '::1'}
            or not url.port or url.port < 18000 or not 1 <= args.count <= 10000):
        parser.error('Use --disposable with a dedicated loopback backend port >=18000 and 1–10000 synthetic rows.')
    token = os.environ.get('INSTELLA_VERIFY_TOKEN')
    if not token:
        parser.error('INSTELLA_VERIFY_TOKEN must contain an isolated administrator access token.')
    with httpx.Client(base_url=args.base_url, timeout=1800) as client:
        ready = client.get('/ready')
        ready.raise_for_status()
        if ready.json().get('providers') != {'llm': 'none', 'embeddings': 'lexical', 'email': 'log'}:
            parser.error('The disposable API must use offline providers and logged-only email.')
        client.headers['Authorization'] = f'Bearer {token}'
        csv = 'usn,full_name,email,department,semester,cgpa,attendance\n' + ''.join(
            f'BULKFINAL{i:05},Synthetic Bulk {i},bulk.release.{i}@{args.domain},{args.department},{args.semester},8,90\n'
            for i in range(args.count))
        def call(mode):
            response = client.post('/api/v1/imports/smart-setup/' + mode,
                                   files={'files': ('students.csv', csv, 'text/csv')},
                                   data={'allocate_mentors': 'false'})
            response.raise_for_status()
            payload = response.json()
            assert payload['error_count'] == 0
            return payload
        start = perf_counter()
        preview = call('preview')
        preview_seconds = perf_counter() - start
        start = perf_counter()
        probes = []
        with ThreadPoolExecutor() as executor:
            future = executor.submit(call, 'execute')
            while not future.done():
                probe = perf_counter()
                response = client.get('/ready', timeout=5)
                assert response.status_code == 200
                probes.append(1000 * (perf_counter() - probe))
                sleep(.25)
            imported = future.result()
        execution_seconds = perf_counter() - start
        assert imported['students'] == preview['students']
        repeated = call('execute')
        assert repeated['students'] == {'create': 0, 'update': args.count}
        print(json.dumps({'synthetic_students': args.count, 'first_import': imported['students'],
                          'repeat_import': repeated['students'], 'preview_seconds': round(preview_seconds, 3),
                          'execution_seconds': round(execution_seconds, 3), 'readiness_probes': len(probes),
                          'readiness_max_ms': round(max(probes, default=0), 2)}))


if __name__ == '__main__':
    main()
