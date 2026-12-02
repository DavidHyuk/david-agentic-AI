#!/usr/bin/env python3
# __author__ = 'David Choi (bestshoot21@gmail.com)'
"""Link a LeetCode browser session and maintain a private, read-only snapshot.

LeetCode does not publish a personal-history API.  This standalone helper uses
the account's ``LEETCODE_SESSION`` cookie only for read-only GraphQL requests;
it never submits code, changes profile data, or stores a password.  It saves
the latest accepted source for recent problems in an owner-only local snapshot
so the Coding Coach can discuss David's actual implementation. The session is
entered through a hidden terminal prompt (or standard input), not a command
argument, and is written with owner-only permissions.

Usage:
  python3 leetcode_sync.py connect --username <leetcode-handle>
  python3 leetcode_sync.py sync
  python3 leetcode_sync.py ask-leet [--problem PROBLEM_SLUG]
  python3 leetcode_sync.py status
  python3 leetcode_sync.py disconnect
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import getpass
from http.cookies import CookieError, SimpleCookie
import json
import os
from pathlib import Path
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

API_URL = 'https://leetcode.com/graphql/'
USER_AGENT = 'david-agentic-ai/leetcode-sync (personal read-only coach)'
USERNAME_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
MAX_HISTORY = 100
MAX_SOLUTION_SNAPSHOTS = 20
MAX_SOLUTION_CODE_CHARS = 200_000
DEFAULT_CDP_URL = 'http://127.0.0.1:19222'
DEFAULT_CHROMIUM_EXECUTABLE = '/snap/bin/chromium'
AUTO_LOGIN_RETRY_SECONDS = 3600
ASK_LEET_START = datetime.fromisoformat('2026-12-02T20:29:35+00:00')  # Min Stack Accepted
ASK_LEET_SLUG = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
ASK_LEET_ID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)

USER_STATUS_QUERY = '''query userStatus { userStatus { username } }'''
HISTORY_QUERY = '''query history($username: String!, $limit: Int!) {
  matchedUser(username: $username) {
    submitStatsGlobal { acSubmissionNum { difficulty count submissions } }
  }
  recentAcSubmissionList(username: $username, limit: $limit) { title titleSlug timestamp }
}'''
RECENT_SUBMISSIONS_QUERY = '''query recentSubmissions($username: String!, $limit: Int!) {
  recentSubmissionList(username: $username, limit: $limit) {
    id title titleSlug timestamp statusDisplay lang
  }
}'''
SUBMISSION_DETAILS_QUERY = '''query submissionDetails($submissionId: Int!) {
  submissionDetails(submissionId: $submissionId) {
    code timestamp statusCode
    lang { name verboseName }
    question { title titleSlug }
  }
}'''
ASK_LEET_LIST_QUERY = '''query chatSessionsWithGroups($limit: Int, $questionSlug: String, $skip: Int) {
  chatSessionsWithGroups(limit: $limit, questionSlug: $questionSlug, skip: $skip) {
    sessions { id linkedQuestionSlug title updatedAt currentMessageId }
  }
}'''
ASK_LEET_DETAIL_QUERY = '''query chatSession($sessionId: ID!) {
  chatSession(sessionId: $sessionId) {
    id updatedAt currentMessageId
    messages { id parent role content createdAt }
  }
}'''


class LeetCodeSyncError(ValueError):
    """A safe-to-display connection, response, or local-state error."""


class LeetCodeAuthError(LeetCodeSyncError):
    """The linked session no longer authenticates the intended account."""


def default_home() -> Path:
    return Path(os.environ.get('HERMES_HOME', '~/.hermes')).expanduser()


def default_session_path(home: Path | None = None) -> Path:
    return (home or default_home()) / 'data/interview/leetcode_session.json'


def default_snapshot_path(home: Path | None = None) -> Path:
    return (home or default_home()) / 'data/interview/leetcode_history.json'


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def validate_username(username: str) -> str:
    value = (username or '').strip()
    if not USERNAME_RE.fullmatch(value):
        raise LeetCodeSyncError('LeetCode username must contain 1–64 letters, digits, _ or - only.')
    return value


def validate_session(session: str) -> str:
    value = (session or '').strip()
    if len(value) < 20 or any(char.isspace() for char in value):
        raise LeetCodeSyncError('LEETCODE_SESSION is missing or malformed.')
    return value


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise LeetCodeSyncError(f'Cannot read {path.name}; preserve it for recovery.') from exc


def save_private_json(path: Path, value: dict) -> None:
    """Atomically write private session or history data with owner-only access."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
        path.chmod(0o600)
    finally:
        temporary.unlink(missing_ok=True)


def load_connection(path: Path) -> dict:
    data = read_json(path)
    if not isinstance(data, dict) or data.get('version') != 1:
        raise LeetCodeSyncError('No valid LeetCode session is linked. Run connect first.')
    return {
        'username': validate_username(str(data.get('username', ''))),
        'session': validate_session(str(data.get('session', ''))),
        'csrf_token': str(data.get('csrf_token', '')).strip(),
        'linked_at': str(data.get('linked_at', '')),
    }


def login_environment(home: Path) -> dict:
    """Read only opt-in login variables; never evaluate shell expressions."""
    values = {key: os.environ[key] for key in ('LEETCODE_LOGIN', 'LEETCODE_PASSWORD')
              if key in os.environ}
    path = home / 'leetcode-login.env'
    if path.is_file():
        if path.stat().st_mode & 0o077:
            raise LeetCodeSyncError('Set leetcode-login.env permissions to 600 before using automatic login.')
        for line in path.read_text().splitlines():
            key, separator, value = line.partition('=')
            key = key.strip().removeprefix('export ')
            if not separator or key not in ('LEETCODE_LOGIN', 'LEETCODE_PASSWORD') or key in values:
                continue
            try:
                parts = shlex.split(value, comments=True)
            except ValueError:
                raise LeetCodeSyncError('Invalid quoting in leetcode-login.env.') from None
            if len(parts) > 1:
                raise LeetCodeSyncError('Quote values containing spaces in leetcode-login.env.')
            values[key] = parts[0] if parts else ''
    return values


def recover_connection(connection_path: Path, connection: dict) -> bool:
    """Attempt one bounded login per hour using the existing browser runtime."""
    home = default_home()
    credentials = login_environment(home)
    if not all(credentials.get(key) for key in ('LEETCODE_LOGIN', 'LEETCODE_PASSWORD')):
        return False
    status_path = connection_path.parent / 'leetcode-auto-login.json'
    previous = read_json(status_path, {}) or {}
    try:
        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(previous['last_attempt_at'])).total_seconds()
    except (KeyError, TypeError, ValueError):
        elapsed = AUTO_LOGIN_RETRY_SECONDS
    if elapsed < AUTO_LOGIN_RETRY_SECONDS:
        return False
    status = {'last_attempt_at': utc_now(), 'status': 'running'}
    save_private_json(status_path, status)
    runtime = home / 'venvs/youtube-history/bin/python'
    try:
        with tempfile.TemporaryDirectory(prefix='leetcode-auto-', dir=connection_path.parent) as directory:
            temporary = Path(directory)
            session_path = temporary / 'session.json'
            # A separate lock path prevents deadlock with the parent's source sync.
            command = [str(runtime) if runtime.is_file() else sys.executable, str(Path(__file__).resolve()),
                       '--session-file', str(session_path), '--snapshot-file', str(temporary / 'history.json'),
                       'login', '--environment', '--username', connection['username']]
            with subprocess.Popen(command, env={**os.environ, **credentials, 'HERMES_HOME': str(home)},
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, start_new_session=True) as process:
                try:
                    returncode = process.wait(timeout=90)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)
                    raise LeetCodeSyncError('Automatic LeetCode login timed out.') from None
            if returncode:
                raise LeetCodeSyncError('Automatic LeetCode login failed; complete login in the Jun workbench.')
            candidate = load_connection(session_path)
            if candidate['username'].lower() != connection['username'].lower():
                raise LeetCodeAuthError('Automatic login returned a different LeetCode account.')
            verify_connection(candidate)
            save_private_json(connection_path, {'version': 1, **candidate})
            connection.update(candidate)
    except (LeetCodeSyncError, OSError, subprocess.SubprocessError):
        save_private_json(status_path, {**status, 'status': 'failed'})
        raise LeetCodeAuthError('Automatic LeetCode login failed; complete login in the Jun workbench.') from None
    save_private_json(status_path, {**status, 'status': 'ok'})
    return True


def response_cookie_updates(headers: list[str]) -> dict:
    """Accept only nondeleted LeetCode credentials issued by the service."""
    updates = {}
    for header in headers:
        cookies = SimpleCookie()
        try:
            cookies.load(header)
        except CookieError:
            continue
        for name, cookie in cookies.items():
            key = {'LEETCODE_SESSION': 'session', 'csrftoken': 'csrf_token'}.get(name)
            if (not key or not cookie.value or cookie['max-age'] == '0'
                    or cookie['domain'].lstrip('.').lower() not in ('', 'leetcode.com')
                    or len(cookie.value) > 8192 or any(c.isspace() for c in cookie.value)):
                continue
            if key == 'session':
                try:
                    validate_session(cookie.value)
                except LeetCodeSyncError:
                    continue
            updates[key] = cookie.value
    return updates


def graphql(query: str, variables: dict, connection: dict, timeout: int = 20) -> dict:
    """Make one authenticated, read-only GraphQL request without logging secrets."""
    cookies = [f"LEETCODE_SESSION={connection['session']}"]
    csrf_token = connection.get('csrf_token', '')
    if csrf_token:
        cookies.append(f'csrftoken={csrf_token}')
    headers = {
        'Content-Type': 'application/json', 'Accept': 'application/json',
        'User-Agent': USER_AGENT, 'Origin': 'https://leetcode.com',
        'Referer': 'https://leetcode.com/', 'Cookie': '; '.join(cookies),
    }
    if csrf_token:
        headers['x-csrftoken'] = csrf_token
    payload = json.dumps({'query': query, 'variables': variables}).encode()
    request = Request(API_URL, data=payload, headers=headers, method='POST')
    try:
        with urlopen(request, timeout=timeout) as response:
            document = json.loads(response.read().decode())
            updates = response_cookie_updates(response.headers.get_all('Set-Cookie', []))
    except (HTTPError, URLError, OSError, json.JSONDecodeError) as exc:
        raise LeetCodeSyncError('LeetCode could not be reached; the saved history was left unchanged.') from exc
    if not isinstance(document, dict) or document.get('errors') or not isinstance(document.get('data'), dict):
        raise LeetCodeSyncError('LeetCode rejected the session or returned an unexpected response.')
    connection.update(updates)
    return document['data']


def verify_connection(connection: dict) -> str:
    data = graphql(USER_STATUS_QUERY, {}, connection)
    status = data.get('userStatus') or {}
    username = status.get('username') if isinstance(status, dict) else None
    if not isinstance(username, str) or not username:
        raise LeetCodeAuthError('LeetCode rejected the session. Log in again and relink a fresh session.')
    if username.lower() != connection['username'].lower():
        raise LeetCodeAuthError('The session belongs to a different LeetCode username.')
    return username


def _timestamp(value: object) -> str | None:
    try:
        return datetime.fromtimestamp(int(str(value)), timezone.utc).isoformat(timespec='seconds')
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_history(data: dict, username: str) -> dict:
    user = data.get('matchedUser')
    if not isinstance(user, dict):
        raise LeetCodeSyncError('LeetCode did not return history for this username.')
    totals = {'All': 0, 'Easy': 0, 'Medium': 0, 'Hard': 0}
    stats = ((user.get('submitStatsGlobal') or {}).get('acSubmissionNum') or [])
    for row in stats:
        if isinstance(row, dict) and row.get('difficulty') in totals and isinstance(row.get('count'), int):
            totals[row['difficulty']] = row['count']
    recent = []
    for row in data.get('recentAcSubmissionList') or []:
        if not isinstance(row, dict):
            continue
        title, slug = row.get('title'), row.get('titleSlug')
        if not isinstance(title, str) or not isinstance(slug, str):
            continue
        recent.append({'title': title, 'slug': slug, 'accepted_at': _timestamp(row.get('timestamp'))})
    return {
        'version': 1, 'username': username, 'synced_at': utc_now(),
        'total_solved': totals['All'],
        'solved_by_difficulty': {key.lower(): totals[key] for key in ('Easy', 'Medium', 'Hard')},
        'recent_accepted': recent,
    }


def accepted_submission_candidates(data: dict) -> list[dict]:
    """Keep the newest Accepted submission for each recent problem.

    The list endpoint is newest-first. Keeping one code sample per slug avoids
    retaining failed attempts or needless duplicate source snapshots.
    """
    candidates: list[dict] = []
    seen_slugs: set[str] = set()
    for row in data.get('recentSubmissionList') or []:
        if not isinstance(row, dict) or row.get('statusDisplay') != 'Accepted':
            continue
        submission_id = str(row.get('id') or '')
        title, slug = row.get('title'), row.get('titleSlug')
        if (not submission_id.isdigit() or not isinstance(title, str)
                or not isinstance(slug, str) or not slug or slug in seen_slugs):
            continue
        seen_slugs.add(slug)
        candidates.append({
            'submission_id': int(submission_id), 'title': title, 'slug': slug,
            'accepted_at': _timestamp(row.get('timestamp')),
            'language': str(row.get('lang') or ''),
        })
        if len(candidates) >= MAX_SOLUTION_SNAPSHOTS:
            break
    return candidates


def fetch_accepted_solutions(connection: dict, recent_submissions: dict,
                             existing: list[dict] | None = None) -> list[dict]:
    """Fetch actual source only for latest recent Accepted submissions."""
    solutions: list[dict] = []
    saved = {row['slug']: row for row in (existing or [])
             if isinstance(row, dict) and row.get('slug') and row.get('code')}
    for candidate in accepted_submission_candidates(recent_submissions):
        previous = saved.get(candidate['slug'])
        if (previous and candidate['accepted_at']
                and previous.get('accepted_at') == candidate['accepted_at']):
            solutions.append(previous)
            continue
        data = graphql(
            SUBMISSION_DETAILS_QUERY,
            {'submissionId': candidate['submission_id']},
            connection,
        )
        details = data.get('submissionDetails')
        if not isinstance(details, dict):
            raise LeetCodeSyncError('LeetCode did not return a submitted solution.')
        question = details.get('question') or {}
        code = details.get('code')
        if (details.get('statusCode') != 10 or not isinstance(code, str) or not code
                or len(code) > MAX_SOLUTION_CODE_CHARS
                or question.get('titleSlug') != candidate['slug']):
            raise LeetCodeSyncError('LeetCode returned an invalid accepted solution.')
        language = details.get('lang') or {}
        solutions.append({
            'title': str(question.get('title') or candidate['title']),
            'slug': candidate['slug'],
            'accepted_at': _timestamp(details.get('timestamp')) or candidate['accepted_at'],
            'language': str(language.get('verboseName') or language.get('name') or candidate['language']),
            'code': code,
        })
    return solutions


def sync(connection_path: Path, snapshot_path: Path, limit: int = MAX_HISTORY,
         stats_only: bool = False, missing_only: bool = False) -> dict:
    if not 1 <= limit <= MAX_HISTORY:
        raise LeetCodeSyncError(f'History limit must be between 1 and {MAX_HISTORY}.')
    connection = load_connection(connection_path)
    original_credentials = connection['session'], connection.get('csrf_token', '')
    data = graphql(HISTORY_QUERY, {'username': connection['username'], 'limit': limit}, connection)
    snapshot = normalize_history(data, connection['username'])
    previous = read_json(snapshot_path, {}) or {}
    if previous.get('username', '').lower() == connection['username'].lower():
        for key in ('accepted_solutions', 'solutions_synced_at', 'solution_sync_error', 'solution_sync_status'):
            if key in previous:
                snapshot[key] = previous[key]
    # Account progress must survive an unavailable private solution endpoint.
    save_private_json(snapshot_path, snapshot)
    if not stats_only:
        try:
            try:
                verify_connection(connection)
            except LeetCodeAuthError:
                if not recover_connection(connection_path, connection):
                    raise
            recent_submissions = graphql(
                RECENT_SUBMISSIONS_QUERY,
                {'username': connection['username'], 'limit': limit},
                connection,
            )
            fetched = fetch_accepted_solutions(
                connection, recent_submissions,
                snapshot.get('accepted_solutions', []) if missing_only else None,
            )
            saved = {row['slug']: row for row in snapshot.get('accepted_solutions', [])}
            saved.update({row['slug']: row for row in fetched})
            snapshot['accepted_solutions'] = sorted(
                saved.values(), key=lambda row: str(row.get('accepted_at') or ''), reverse=True)
            snapshot['solutions_synced_at'] = utc_now()
            snapshot.pop('solution_sync_error', None)
            snapshot['solution_sync_status'] = 'ok'
        except LeetCodeAuthError as exc:
            snapshot['solution_sync_error'] = str(exc)
            snapshot['solution_sync_status'] = 'reauth_required'
        except LeetCodeSyncError as exc:
            snapshot['solution_sync_error'] = str(exc)
            snapshot['solution_sync_status'] = 'error'
        save_private_json(snapshot_path, snapshot)
    if original_credentials != (connection['session'], connection.get('csrf_token', '')):
        # A public endpoint can issue anonymous cookies too. Never replace the
        # linked credential until the rotated session identifies the same owner.
        try:
            verify_connection(connection)
        except LeetCodeSyncError:
            pass
        else:
            save_private_json(connection_path, {'version': 1, **connection})
    return snapshot


def public_status(connection_path: Path, snapshot_path: Path) -> dict:
    linked = None
    try:
        connection = load_connection(connection_path)
        linked = {'username': connection['username'], 'linked_at': connection['linked_at']}
    except LeetCodeSyncError:
        pass
    snapshot = read_json(snapshot_path, {}) or {}
    return {'linked': linked, 'snapshot': {
        key: snapshot.get(key) for key in ('username', 'synced_at', 'total_solved', 'solved_by_difficulty',
                                         'solution_sync_status', 'solution_sync_error')
    } if isinstance(snapshot, dict) and snapshot else None}


def ask_leet_targets(snapshot: dict) -> dict:
    """Select recent Accepted problems from Min Stack's first accepted timestamp."""
    targets = {}
    for row in snapshot.get('recent_accepted', []) + snapshot.get('accepted_solutions', []):
        slug = row.get('slug', '')
        try:
            accepted = datetime.fromisoformat(row.get('accepted_at') or '')
        except (ValueError, TypeError):
            continue
        if (ASK_LEET_SLUG.fullmatch(slug) and accepted.tzinfo is not None
                and accepted >= ASK_LEET_START):
            targets.setdefault(slug, {'title': row.get('title') or slug})
    return targets


def ask_leet_sessions(slug: str, connection: dict) -> list[dict]:
    """Read the Ask Leet History list scoped to one problem."""
    sessions = {}
    page_size = 10
    for offset in range(0, 500, page_size):
        page = graphql(ASK_LEET_LIST_QUERY, {
            'questionSlug': slug, 'limit': page_size, 'skip': offset,
        }, connection)['chatSessionsWithGroups']
        if not isinstance(page, list):
            raise LeetCodeSyncError('Ask Leet returned an invalid conversation list.')
        rows = [session for group in page for session in group['sessions']]
        for row in rows:
            identifier = row['id']
            if (row['linkedQuestionSlug'] != slug or not ASK_LEET_ID.fullmatch(identifier)
                    or identifier in sessions):
                raise LeetCodeSyncError('Ask Leet conversation scope or pagination changed.')
            sessions[identifier] = row
        if len(rows) < page_size:
            return list(sessions.values())
    raise LeetCodeSyncError('Ask Leet history reached the pagination limit.')


def ask_leet_transcripts(slug: str, connection: dict, previous: list[dict]) -> list[dict]:
    """Keep available user and assistant messages, including alternate branches."""
    saved = {row['id']: row for row in previous}
    transcripts = []
    for row in ask_leet_sessions(slug, connection):
        identifier = row['id']
        prior = saved.get(identifier, {})
        revision = {key: row[key] for key in ('updatedAt', 'currentMessageId')}
        if prior.get('revision') == revision and prior.get('title') == row['title']:
            transcripts.append(prior)
            continue
        detail = graphql(ASK_LEET_DETAIL_QUERY, {'sessionId': identifier}, connection)['chatSession']
        if (detail['id'] != identifier
                or any(detail[key] != value for key, value in revision.items())
                or not isinstance(detail['messages'], list)):
            raise LeetCodeSyncError('Ask Leet conversation changed while it was being read.')
        messages = []
        for message in sorted(detail['messages'], key=lambda item: item['createdAt']):
            role, body = message['role'], message['content']
            if role in ('USER', 'ASSISTANT') and isinstance(body, str) and body.strip():
                messages.append({'id': message['id'], 'parent': message['parent'],
                                 'role': role.lower(), 'text': body})
        transcripts.append({'id': identifier, 'title': row['title'], 'revision': revision,
                            'messages': messages})
    return transcripts


def sync_ask_leet(connection_path: Path, snapshot_path: Path, slug: str | None = None) -> dict:
    """Refresh the private transcript cache, retaining each problem on read failure."""
    connection = load_connection(connection_path)
    snapshot = read_json(snapshot_path, {})
    username = connection['username']
    if snapshot.get('version') != 1 or snapshot.get('username', '').lower() != username.lower():
        raise LeetCodeSyncError('Ask Leet requires an Accepted snapshot for the linked account.')
    path = snapshot_path.with_name('leetcode_ask_leet.json')
    existing = read_json(path, {})
    previous = existing.get('problems', {}) if (
        existing.get('version') == 1 and existing.get('username', '').lower() == username.lower()
    ) else {}
    targets = ask_leet_targets(snapshot)
    if slug:
        if slug not in targets and slug not in previous:
            raise LeetCodeSyncError('Choose an Accepted problem from Min Stack onward.')
        targets = {slug: targets[slug] if slug in targets else previous[slug]}
    else:
        recent = {row['slug'] for row in snapshot.get('recent_accepted', [])}
        targets = {problem: target for problem, target in targets.items()
                   if problem in recent or problem not in previous}
    if not targets:
        return {'status': 'ok', 'problems': {}, 'failed': 0}
    verify_connection(connection)
    problems = dict(previous)
    results = {}
    for problem, target in targets.items():
        try:
            conversations = ask_leet_transcripts(problem, connection, previous.get(problem, {}).get('conversations', []))
        except (LeetCodeSyncError, KeyError, TypeError, ValueError):
            results[problem] = {'status': 'error'}
            continue
        problems[problem] = {'title': target['title'], 'conversations': conversations}
        results[problem] = {'status': 'ok', 'conversations': len(conversations),
                            'messages': sum(len(row['messages']) for row in conversations)}
    failed = sum(result['status'] == 'error' for result in results.values())
    status = 'error' if failed else 'ok'
    save_private_json(path, {'version': 1, 'username': username, 'synced_at': utc_now(),
                             'status': status, 'problems': problems})
    return {'status': status, 'problems': results, 'failed': failed}


def read_session_from_terminal(stdin: bool) -> str:
    if stdin:
        return validate_session(sys.stdin.read())
    supplied = os.environ.get('LEETCODE_SESSION')
    if supplied:
        return validate_session(supplied)
    if not sys.stdin.isatty():
        raise LeetCodeSyncError('Set LEETCODE_SESSION or pass --stdin when no terminal is attached.')
    return validate_session(getpass.getpass('Paste LEETCODE_SESSION (input hidden): '))


def _cookie_value(cookies: list[dict], name: str) -> str:
    for cookie in cookies:
        if cookie.get('name') == name and isinstance(cookie.get('value'), str):
            return cookie['value']
    return ''


def login_failure_reason(page_text: str) -> str | None:
    """Turn known public login-page messages into an actionable safe error."""
    text = ' '.join((page_text or '').lower().split())
    if any(phrase in text for phrase in (
            'cloudflare', 'just a moment', 'checking your browser', '보안 확인 수행 중')):
        return ('Cloudflare blocked the headless browser before the LeetCode login form. '
                'Use a normal browser to sign in, then use connect; this helper will not bypass it.')
    if any(phrase in text for phrase in (
            'incorrect password', 'incorrect username', 'invalid password',
            'invalid username', 'invalid credentials', 'wrong password',
            'username or password is incorrect')):
        return 'LeetCode rejected the login ID or password. Check both and try again.'
    if any(phrase in text for phrase in (
            'captcha', 'verify you are human', 'security check', 'verification challenge')):
        return 'LeetCode requires CAPTCHA verification. Complete it in a normal browser, then use connect.'
    if any(phrase in text for phrase in (
            'two-factor', '2fa', 'verification code', 'one-time password')):
        return 'LeetCode requires MFA verification. Complete it in a normal browser, then use connect.'
    return None


def login_in_context(context, username: str, login: str, password: str) -> dict:
    """Submit the normal LeetCode form; stop for challenges or rejected credentials."""
    existing = _cookie_value(context.cookies('https://leetcode.com'), 'LEETCODE_SESSION')
    if existing:
        candidate = {'username': username, 'session': existing, 'csrf_token': _cookie_value(
            context.cookies('https://leetcode.com'), 'csrftoken'), 'linked_at': ''}
        try:
            verify_connection(candidate)
        except LeetCodeAuthError:
            pass  # An expired browser cookie must not prevent a fresh login.
        else:
            return {'session': candidate['session'], 'csrf_token': candidate['csrf_token']}
    page = context.new_page()
    try:
        page.goto('https://leetcode.com/accounts/login/', wait_until='domcontentloaded', timeout=20_000)
        if urlsplit(page.url).hostname != 'leetcode.com':
            raise LeetCodeSyncError('LeetCode redirected login to another site; complete login manually.')
        login_field = page.locator('input[name="login"], #id_login, input[type="email"]').first
        password_field = page.locator('input[name="password"], #id_password, input[type="password"]').first
        if login_field.count() != 1 or password_field.count() != 1:
            reason = login_failure_reason(page.title() + ' ' + page.locator('body').inner_text(timeout=1_000))
            raise LeetCodeSyncError(reason or 'LeetCode login form was not available; complete login manually.')
        login_field.fill(login, timeout=10_000)
        password_field.fill(password, timeout=10_000)
        submit = page.locator('#signin_btn, button[type="submit"], input[type="submit"]').first
        if submit.count() != 1:
            raise LeetCodeSyncError('LeetCode login submit control was not found; complete login manually.')
        submit.click(timeout=10_000)
        deadline = time.monotonic() + 25
        last_checked_session = None
        last_checked_at = 0
        while time.monotonic() < deadline:
            cookies = context.cookies('https://leetcode.com')
            session = _cookie_value(cookies, 'LEETCODE_SESSION')
            now = time.monotonic()
            if session and (session != last_checked_session or now - last_checked_at >= 5):
                last_checked_session = session
                last_checked_at = now
                candidate = {'username': username, 'session': session,
                             'csrf_token': _cookie_value(cookies, 'csrftoken'), 'linked_at': ''}
                try:
                    verify_connection(candidate)
                except LeetCodeAuthError:
                    pass  # LeetCode may issue an anonymous cookie before login completes.
                else:
                    return {'session': candidate['session'], 'csrf_token': candidate['csrf_token']}
            reason = login_failure_reason(page.title() + ' ' + page.locator('body').inner_text(timeout=1_000))
            if reason:
                raise LeetCodeSyncError(reason)
            page.wait_for_timeout(250)
        raise LeetCodeSyncError('LeetCode did not issue an authenticated session; complete login manually.')
    finally:
        page.close()


def login_with_browser(cdp_url: str, username: str, login: str, password: str) -> dict:
    """Use the existing local headless Chromium to obtain a verified session."""
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as exc:
        raise LeetCodeSyncError('Playwright is not installed in this Python environment.') from exc
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(cdp_url, timeout=15_000)
            try:
                if not browser.contexts:
                    raise LeetCodeSyncError('The local Chromium browser has no usable context.')
                return login_in_context(browser.contexts[0], username, login, password)
            finally:
                browser.close()
    except PlaywrightError:
        raise LeetCodeSyncError('Could not use the local Chromium browser; complete login manually.') from None


def login_automatically(username: str, login: str, password: str) -> dict:
    """Use an isolated, short-lived headless browser without a display or CDP service."""
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as exc:
        raise LeetCodeSyncError('Playwright is not installed in the browser runtime.') from exc
    browsers = sorted((default_home() / 'venvs/youtube-history/browsers').glob('chromium-*/chrome-linux*/chrome'))
    executable = os.environ.get('HERMES_CHROMIUM_EXECUTABLE') or (str(browsers[-1]) if browsers else None)
    try:
        with sync_playwright() as playwright:
            options = {'headless': True}
            if executable:
                options['executable_path'] = executable
            browser = playwright.chromium.launch(**options)
            try:
                context = browser.new_context()
                try:
                    return login_in_context(context, username, login, password)
                finally:
                    context.close()
            finally:
                browser.close()
    except PlaywrightError:
        # Browser diagnostics can include form values. Keep them out of logs.
        raise LeetCodeSyncError('Automatic LeetCode browser login failed; complete login manually.') from None


def manual_browser_command(executable, profile, port):
    """Open the regular browser UI; login clicks and credentials belong to the user."""
    return [str(executable), '--no-first-run', '--no-default-browser-check',
            '--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu',
            '--password-store=basic',
            '--user-data-dir=' + str(profile), '--remote-debugging-address=127.0.0.1',
            '--remote-debugging-port=' + str(port), '--window-size=1366,900',
            '--window-position=0,0', 'https://leetcode.com/accounts/login/']


@contextmanager
def manual_browser(executable, profile):
    """Start native Chromium and attach locally to read only issued cookies."""
    from playwright.sync_api import sync_playwright
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    endpoint = f'http://127.0.0.1:{port}'
    process = subprocess.Popen(manual_browser_command(executable, profile, port),
                               stdout=subprocess.DEVNULL, stderr=sys.stderr)
    try:
        deadline = time.monotonic() + 20
        while True:
            if process.poll() is not None:
                raise LeetCodeSyncError('Native Chromium stopped before opening the login window.')
            try:
                with urlopen(endpoint + '/json/version', timeout=1) as response:
                    ready = response.status == 200
            except (OSError, URLError):
                ready = False
            if ready:
                break
            if time.monotonic() >= deadline:
                raise LeetCodeSyncError('Native Chromium did not become ready.')
            time.sleep(0.2)
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(endpoint, timeout=15000)
            try:
                yield browser.contexts[0]
            finally:
                browser.close()
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def login_in_headed_browser(username: str, executable: str, timeout_seconds: int,
                            profile_parent: Path) -> dict:
    """Open a temporary local GUI browser for user-completed verification.

    The user, not automation, enters credentials and completes Cloudflare/MFA.
    The temporary Chromium profile is deleted after extracting the session.
    """
    if timeout_seconds < 30 or timeout_seconds > 900:
        raise LeetCodeSyncError('Headed login timeout must be between 30 and 900 seconds.')
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        raise LeetCodeSyncError(
            'Headed login requires a local graphical display. Run it in a desktop terminal or use connect.'
        )
    browser_path = Path(executable).expanduser()
    if not browser_path.is_file() or not os.access(browser_path, os.X_OK):
        raise LeetCodeSyncError(f'Chromium executable is unavailable: {browser_path}')
    try:
        from playwright.sync_api import Error as PlaywrightError
    except ImportError as exc:
        raise LeetCodeSyncError(
            'Playwright is not installed. Run python3 -m pip install -r requirements.txt.'
        ) from exc
    profile_parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile_parent.chmod(0o700)
    try:
        with tempfile.TemporaryDirectory(prefix='leetcode-login-', dir=profile_parent) as profile:
            os.chmod(profile, 0o700)
            with manual_browser(browser_path, profile) as context:
                print('Complete LeetCode sign-in and any browser verification in the opened window.', flush=True)
                deadline = time.monotonic() + timeout_seconds
                last_checked_session = None
                last_checked_at = 0
                while time.monotonic() < deadline:
                    cookies = context.cookies('https://leetcode.com')
                    session = _cookie_value(cookies, 'LEETCODE_SESSION')
                    now = time.monotonic()
                    if session and (session != last_checked_session or now - last_checked_at >= 5):
                        last_checked_session, last_checked_at = session, now
                        candidate = {'username': username, 'session': session,
                                     'csrf_token': _cookie_value(cookies, 'csrftoken'), 'linked_at': ''}
                        try:
                            verify_connection(candidate)
                        except LeetCodeSyncError:
                            pass  # A cookie alone does not mean manual login is finished.
                        else:
                            return {'session': candidate['session'], 'csrf_token': candidate['csrf_token']}
                    time.sleep(0.5)
                raise LeetCodeSyncError('Timed out waiting for a LeetCode session; no credentials were saved.')

    except LeetCodeSyncError:
        raise
    except PlaywrightError as exc:
        print(f'Local browser diagnostic: {exc}', file=sys.stderr)
        raise LeetCodeSyncError('Could not open local Chromium; verify the graphical desktop and browser path.') from exc


def parse_args(argv=None) -> argparse.Namespace:
    home = default_home()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-file', type=Path, default=default_session_path(home))
    parser.add_argument('--snapshot-file', type=Path, default=default_snapshot_path(home))
    sub = parser.add_subparsers(dest='command', required=True)
    connect = sub.add_parser('connect', help='verify and store a LeetCode browser session')
    connect.add_argument('--username', required=True)
    connect.add_argument('--stdin', action='store_true', help='read LEETCODE_SESSION from standard input')
    login = sub.add_parser('login', help='sign in through local headless Chromium; passwords are never stored')
    login.add_argument('--username', required=True)
    login.add_argument('--cdp-url', default=os.environ.get('HERMES_BROWSER_CDP_URL', DEFAULT_CDP_URL))
    login_mode = login.add_mutually_exclusive_group()
    login_mode.add_argument('--environment', action='store_true',
                           help='use LEETCODE_LOGIN and LEETCODE_PASSWORD in an isolated headless browser')
    login_mode.add_argument('--headed', action='store_true',
                       help='open a temporary local GUI Chromium for manual Cloudflare/MFA completion')
    login.add_argument('--browser-executable', default=os.environ.get(
        'HERMES_CHROMIUM_EXECUTABLE', DEFAULT_CHROMIUM_EXECUTABLE))
    login.add_argument('--timeout-seconds', type=int, default=300)
    syncing = sub.add_parser('sync', help='refresh the read-only history snapshot')
    syncing.add_argument('--limit', type=int, default=MAX_HISTORY)
    syncing.add_argument('--missing-only', action='store_true',
                         help='reuse unchanged accepted code and retain older downloaded problems')
    syncing.add_argument('--stats-only', action='store_true',
                         help='refresh account counts and recent accepts without fetching source')
    ask_leet = sub.add_parser('ask-leet', help='refresh private Ask Leet history from Min Stack onward')
    ask_leet.add_argument('--problem', help='refresh only this Accepted problem slug')
    sub.add_parser('status', help='show connection and snapshot metadata without secrets')
    sub.add_parser('disconnect', help='remove only the saved session; retain history')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    session_path, snapshot_path = args.session_file.expanduser(), args.snapshot_file.expanduser()
    lock_path = snapshot_path.parent / '.leetcode-sync.lock'
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with lock_path.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.command == 'connect':
                connection = {'version': 1, 'username': validate_username(args.username),
                              'session': read_session_from_terminal(args.stdin),
                              'csrf_token': os.environ.get('LEETCODE_CSRF_TOKEN', '').strip(),
                              'linked_at': utc_now()}
                verified_username = verify_connection(connection)
                connection['username'] = verified_username
                save_private_json(session_path, connection)
                output = {'linked': True, 'username': verified_username,
                          'session_file': str(session_path), 'next': 'Run sync to fetch history.'}
            elif args.command == 'login':
                username = validate_username(args.username)
                # Manual login may take minutes; source reads must remain available.
                fcntl.flock(lock, fcntl.LOCK_UN)
                if args.environment:
                    values = login_environment(default_home())
                    login, password = values.get('LEETCODE_LOGIN'), values.get('LEETCODE_PASSWORD')
                    if not login or not password:
                        raise LeetCodeSyncError('Set LEETCODE_LOGIN and LEETCODE_PASSWORD before automatic login.')
                    credentials = login_automatically(username, login, password)
                elif args.headed:
                    credentials = login_in_headed_browser(
                        username, args.browser_executable, args.timeout_seconds, session_path.parent)
                else:
                    if not sys.stdin.isatty():
                        raise LeetCodeSyncError('The login command requires an interactive terminal.')
                    login = input('LeetCode email or username: ').strip()
                    if not login:
                        raise LeetCodeSyncError('LeetCode email or username is required.')
                    password = getpass.getpass('LeetCode password (input hidden): ')
                    if not password:
                        raise LeetCodeSyncError('LeetCode password is required.')
                    credentials = login_with_browser(args.cdp_url, username, login, password)
                fcntl.flock(lock, fcntl.LOCK_EX)
                connection = {'version': 1, 'username': username, **credentials, 'linked_at': utc_now()}
                verified_username = verify_connection(connection)
                connection['username'] = verified_username
                save_private_json(session_path, connection)
                output = {'linked': True, 'username': verified_username,
                          'session_file': str(session_path), 'next': 'Run sync to fetch history.'}
            elif args.command == 'sync':
                snapshot = sync(session_path, snapshot_path, args.limit, stats_only=args.stats_only, missing_only=args.missing_only)
                output = {'synced': True, 'username': snapshot['username'], 'synced_at': snapshot['synced_at'],
                          'total_solved': snapshot['total_solved'],
                          'recent_accepted_count': len(snapshot['recent_accepted']),
                          'downloaded_solution_count': len(snapshot.get('accepted_solutions', [])),
                          'solution_sync_status': snapshot.get('solution_sync_status'),
                          'solution_sync_error': snapshot.get('solution_sync_error')}
            elif args.command == 'status':
                output = public_status(session_path, snapshot_path)
            elif args.command == 'ask-leet':
                output = sync_ask_leet(session_path, snapshot_path, args.problem)
            else:
                session_path.unlink(missing_ok=True)
                output = {'disconnected': True, 'history_retained': snapshot_path.exists()}
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 1 if args.command == 'ask-leet' and output['failed'] else 0
    except (LeetCodeSyncError, OSError, ValueError) as exc:
        print(f'LeetCode sync error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
