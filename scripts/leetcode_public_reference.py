#!/usr/bin/env python3
# Author: David Choi. Purpose: import a dated public company-question archive into Jun.
"""Download the pinned public CSVs from GitHub and save local membership evidence."""

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPOSITORY = 'Raunak216/LcInterviewQs'
REVISION = 'a09d3bae6ecf5420ae59e8886e0f9bf660717388'
SNAPSHOT_ON = '2026-05-24'
PERIODS = {
    'Meta': 'six-months', 'Apple': 'six-months', 'Amazon': 'six-months',
    'Microsoft': 'six-months', 'NVIDIA': 'six-months', 'OpenAI': 'six-months',
    'Anthropic': 'all', 'Netflix': 'six-months', 'Uber': 'six-months',
    'LinkedIn': 'six-months', 'AMD': 'six-months', 'Intel': 'all',
    'Qualcomm': 'six-months', 'Zoox': 'all',
}


def read_list(repository, company, period):
    source_path = f'{company.lower()}/{period}.csv'
    raw = subprocess.check_output(['git', '-C', str(repository), 'show', f'{REVISION}:{source_path}'],
                                  timeout=20)
    if not raw or len(raw) > 2_000_000:
        raise ValueError(f'{company}: invalid public CSV size')
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
    if not {'URL', 'ID', 'Difficulty'} <= set(reader.fieldnames or ()):
        raise ValueError(f'{company}: unsupported public CSV schema')
    slugs = set()
    for row in reader:
        match = re.fullmatch(r'https://leetcode\.com/problems/([a-z0-9]+(?:-[a-z0-9]+)*)/?', row['URL'])
        if not match:
            raise ValueError(f'{company}: invalid problem URL')
        slugs.add(match.group(1))
    if not slugs:
        raise ValueError(f'{company}: empty public CSV')
    return company, raw, {'period': period, 'path': source_path, 'total': len(slugs),
                          'sha256': hashlib.sha256(raw).hexdigest(), 'problems': sorted(slugs)}


def save_private(path, data):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def refresh(home):
    with tempfile.TemporaryDirectory(prefix='jun-public-archive-') as repository:
        subprocess.run(['git', 'init', '--quiet', repository], check=True, timeout=10)
        subprocess.run(['git', '-C', repository, 'fetch', '--quiet', '--depth=1',
                        f'https://github.com/{REPOSITORY}.git', REVISION], check=True, timeout=90)
        files = [read_list(repository, name, period) for name, period in PERIODS.items()]
    root = home / 'data/interview'
    archive = root / 'public-company-csv' / REVISION
    for company, raw, _ in files:
        save_private(archive / f'{company}.csv', raw)
    result = {'version': 1, 'snapshot_on': SNAPSHOT_ON, 'revision': REVISION,
              'source': f'https://github.com/{REPOSITORY}/tree/{REVISION}',
              'companies': {company: record for company, _, record in files}}
    save_private(root / 'leetcode_public_company_reference.json',
                 (json.dumps(result, indent=2) + '\n').encode())
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path, default=Path.home() / '.hermes')
    args = parser.parse_args()
    result = refresh(args.home)
    print(json.dumps({key: value for key, value in result.items() if key != 'companies'} | {
        'counts': {name: row['total'] for name, row in result['companies'].items()}}, ensure_ascii=False))
