# __author__ = 'David Choi (bestshoot21@gmail.com)'
"""Offline coach scheduling, evidence, hint gating, reporting, and staged CLI tests."""
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlparse

import pytest

import interview_progress as ip
import stage

REPO = Path(__file__).resolve().parent.parent
CATALOG = REPO / 'skills/career/interview-prep/references/coach_catalog.json'


@pytest.fixture
def current_catalog():
    return json.loads(CATALOG.read_text())


@pytest.fixture
def catalog(current_catalog):
    """Exercise original planning contracts against a catalog without introductions."""
    introductions = ip.coding_foundation_ids(current_catalog)
    current_catalog.pop('coding_foundations')
    current_catalog.pop('coding_practice_sets')
    current_catalog.pop('coding_practice_extras')
    current_catalog['problems'] = [row for row in current_catalog['problems'] if row['id'] not in introductions]
    return current_catalog


def feedback(**overrides):
    return dict(duration=30, independent=True, hint_level=0, confidence=5,
                solution_viewed=False, lesson='Check boundary cases') | overrides


def navigate(state, catalog, action, *, assignment=None, topic=None, problem=None, today='2026-10-09'):
    active = ip.active_coding_assignment(state, catalog, today)
    return ip.coding_navigation_action(state, catalog, today, action,
                                      active['id'] if active else None,
                                      assignment_id=assignment, topic=topic, problem=problem)['assignment']


def test_choose_curriculum_problem_resumes_the_exact_assignment_and_preserves_hints(current_catalog):
    state = ip.empty_state()
    catalog = current_catalog
    today = '2026-12-09'
    earlier = ip.plan(state, catalog, 'coding', today, next_assignment=True)
    slug = 'binary-tree-level-order-traversal'
    assert slug in ip.coding_foundation_requirements(catalog, set())
    choice = navigate(state, catalog, 'problem', problem=slug, today=today)
    assert earlier['paused'] and ip.active_coding_assignment(state, catalog, today) is choice
    assert choice['chosen_problem'] and choice['item_id'] == slug
    assert catalog['coding_curriculum'][choice['curriculum_slot']]['problem'] == slug
    assert ip.plan(state, catalog, 'coding', today, scheduled=True) is choice
    ip.record_hint(state, choice['id'])
    another = navigate(state, catalog, 'problem', problem='spiral-matrix', today=today)
    assert choice['paused'] and ip.active_coding_assignment(state, catalog, today) is another
    assert navigate(state, catalog, 'problem', problem=slug, today=today) is choice
    assert choice['hint_level'] == 1 and not choice['paused'] and another['paused']
    assert navigate(state, catalog, 'problem', problem=slug, today=today) is choice
    assert state['coding'] == []


def test_skip_advances_without_completion_and_survives_daily_cron(catalog):
    state = ip.empty_state()
    current = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    ip.record_hint(state, current['id'])
    next_problem = navigate(state, catalog, 'skip', assignment=current['id'])
    assert next_problem['item_id'] == 'valid-anagram'  # A skipped prerequisite cannot block it.
    assert current['skipped'] and not current['completed']
    assert state['coding'] == [] and ip.coding_navigation_snapshot(state, catalog, '2026-10-09')['core_completed'] == 0
    assert ip.plan(state, catalog, 'coding', '2026-10-12', next_assignment=True) == next_problem
    assert ip.plan(state, catalog, 'coding', '2026-10-12') == next_problem
    snapshot = ip.coding_navigation_snapshot(state, catalog, '2026-10-12')
    assert snapshot['skip_history'][0]['skip_dates'] == ['2026-10-09']
    assert snapshot['topics'][0]['problems'][0]['status'] == 'skipped'


def test_resume_preserves_exposure_and_repeated_skip_history(catalog):
    state = ip.empty_state()
    first = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    for _ in range(3):
        ip.record_hint(state, first['id'])
    ip.record_hint(state, first['id'], solution=True)
    following = navigate(state, catalog, 'skip', assignment=first['id'])
    resumed = navigate(state, catalog, 'resume', assignment=first['id'])
    assert resumed is first and resumed['hint_level'] == 3 and resumed['solution_viewed']
    assert following['paused'] and not following['completed']
    assert ip.plan(state, catalog, 'coding', '2026-10-12', next_assignment=True) is resumed
    again = navigate(state, catalog, 'skip', assignment=first['id'])
    assert again is following
    assert first['skip_dates'] == ['2026-10-09', '2026-10-09']
    navigate(state, catalog, 'resume', assignment=first['id'])
    row = ip.record_session(state, catalog, first['id'], '2026-10-09', feedback())
    assert not row['independent'] and row['solution_viewed'] and row['hint_level'] == 3
    snapshot = ip.coding_navigation_snapshot(state, catalog, '2026-10-09')
    assert snapshot['skip_history'][0]['status'] == 'completed'
    assert snapshot['topics'][0]['completed_count'] == 1


def test_topic_switch_resumes_exact_problem_and_bypasses_other_topic_prerequisites(catalog):
    state = ip.empty_state()
    original = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    ip.record_hint(state, original['id'])
    selected = navigate(state, catalog, 'topic', topic='Two Pointers')
    assert selected['item_id'] == 'valid-palindrome'
    assert original['paused'] and not original.get('superseded')
    ip.record_session(state, catalog, selected['id'], '2026-10-09', feedback())
    following = ip.plan(state, catalog, 'coding', '2026-10-10', next_assignment=True)
    assert following['item_id'] == 'move-zeroes'
    returned = navigate(state, catalog, 'topic', topic='HashMap', today='2026-10-10')
    assert returned is original and original['hint_level'] == 1
    assert following['paused']
    assert state['coding_navigation']['previous_topic'] == 'Two Pointers'
    assert navigate(state, catalog, 'topic', topic='Two Pointers', today='2026-10-10') is following


def test_skip_last_problem_advances_to_next_topic(catalog):
    state = ip.empty_state()
    current = navigate(state, catalog, 'topic', topic='Two Pointers')
    for _ in range(5):
        ip.record_session(state, catalog, current['id'], '2026-10-09', feedback())
        current = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    assert current['item_id'] == 'longest-palindromic-substring'
    following = navigate(state, catalog, 'skip', assignment=current['id'])
    assert following['pattern_block'] == 'Sliding Window'
    assert navigate(state, catalog, 'topic', topic='Two Pointers') is None
    assert navigate(state, catalog, 'resume', assignment=current['id']) is current


@pytest.mark.parametrize('action,kwargs', [
    ('topic', {'topic': 'unknown'}), ('resume', {'assignment_id': 'system_design:unknown'}),
    ('skip', {'assignment_id': 'missing'}),
])
def test_invalid_navigation_preserves_state(catalog, action, kwargs):
    state = ip.empty_state()
    current = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    before = deepcopy(state)
    with pytest.raises(ValueError):
        ip.coding_navigation_action(state, catalog, '2026-10-09', action, current['id'], **kwargs)
    assert state == before


def test_stale_skip_and_paused_feedback_cannot_corrupt_progress(catalog):
    state = ip.empty_state()
    first = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    navigate(state, catalog, 'skip', assignment=first['id'])
    before = deepcopy(state)
    with pytest.raises(ValueError, match='현재 문제가 바뀌었습니다'):
        ip.coding_navigation_action(state, catalog, '2026-10-09', 'skip', first['id'],
                                    assignment_id=first['id'])
    with pytest.raises(ValueError, match='다시 연 뒤'):
        ip.record_session(state, catalog, first['id'], '2026-10-09', feedback())
    with pytest.raises(ValueError):
        ip.record_hint(state, first['id'])
    assert state == before


def test_skip_every_problem_keeps_recoverable_history(catalog):
    state = ip.empty_state()
    current = ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)
    first_id = current['id']
    for _ in range(len(catalog['coding_curriculum'])):
        if current is None:
            break
        current = navigate(state, catalog, 'skip', assignment=current['id'])
    assert current is None
    assert state['coding'] == []
    history = ip.coding_navigation_snapshot(state, catalog, '2026-10-09')['skip_history']
    assert len(history) == len(catalog['coding_curriculum'])
    assert navigate(state, catalog, 'resume', assignment=first_id)['id'] == first_id


def test_navigation_cli_persists_and_read_only_snapshot_does_not_rewrite(tmp_path, catalog, capsys):
    catalog_path, state_path = tmp_path / 'catalog.json', tmp_path / 'state.json'
    catalog_path.write_text(json.dumps(catalog))
    args = ['--state', str(state_path), '--catalog', str(catalog_path), '--date', '2026-10-09']
    assert ip.main(args + ['plan', 'coding', '--next', '--format', 'json']) == 0
    first = json.loads(capsys.readouterr().out)
    assert ip.main(args + ['coding-skip', '--assignment', first['id'],
                          '--expected-assignment', first['id']]) == 0
    second = json.loads(capsys.readouterr().out)['assignment']
    before = state_path.read_bytes()
    assert ip.main(args + ['coding-navigation']) == 0
    assert json.loads(capsys.readouterr().out)['skip_history'][0]['assignment'] == first['id']
    assert state_path.read_bytes() == before
    assert ip.main(args + ['coding-resume', '--assignment', first['id'],
                          '--expected-assignment', second['id']]) == 0
    assert json.loads(capsys.readouterr().out)['assignment']['id'] == first['id']


def design_feedback(**overrides):
    return dict(duration=50, confidence=5, requirements_score=5, architecture_score=5,
                trade_off_score=5, failure_mode_score=5,
                next_improvement='Quantify peak traffic') | overrides


def external_sources():
    chat_id = '6aa8637a-349c-83e8-90c9-7fab3acedc50'
    project_id = 'g-p-example'
    url = f'https://chatgpt.com/g/{project_id}/c/{chat_id}'
    project = {'id': project_id, 'conversations': [{'id': chat_id, 'url': url}]}
    chat = {'id': chat_id, 'url': url, 'title': 'LeetCode hints', 'messages': [
        {'role': 'user', 'text': 'Why does assigning a string character fail?'},
        {'role': 'assistant', 'text': 'Strings are immutable; compare lowercase characters.'},
        {'role': 'user', 'text': 'Why does repeated pop become quadratic?'},
        {'role': 'assistant', 'text': 'Middle deletion shifts the remaining elements.'}]}
    proofs = [{'slug': 'valid-palindrome', 'title': 'Valid Palindrome',
               'accepted_at': '2026-09-29T16:36:57+00:00'},
              {'slug': 'move-zeroes', 'title': 'Move Zeroes',
               'accepted_at': '2026-09-30T15:54:01+00:00'}]
    payload = {'chat_id': chat_id, 'entries': [
        {'slug': proof['slug'], 'accepted_at': proof['accepted_at'],
         'message_indices': [index * 2, index * 2 + 1],
         'lesson': 'Observed lesson', 'hint_notes': 'Received explanation'}
        for index, proof in enumerate(proofs)]}
    return payload, {'version': 1, 'recent_accepted': proofs}, chat, project


def test_external_learning_advances_catalog_without_fabricated_grades(catalog):
    state = ip.empty_state()
    for day in range(1, 7):
        assignment = ip.plan(state, catalog, 'coding', f'2026-09-{day:02}', next_assignment=True)
        ip.record_session(state, catalog, assignment['id'], assignment['date'], feedback())
    pending = ip.plan(state, catalog, 'coding', '2026-09-28', next_assignment=True)
    review = dict(pending, id='explicit-review', session_type='review')
    state['assignments'][review['id']] = review
    assert pending['item_id'] == 'valid-palindrome'
    graded = deepcopy(state['coding'])
    sources = external_sources()
    result = ip.import_coding_history(state, catalog, '2026-10-04', *sources)
    assert result['imported'] == 2
    assert state['coding'] == graded
    assert pending['completed'] and not review['completed']
    assert ip.coding_navigation_snapshot(state, catalog, '2026-10-04')['core_completed'] == 8
    assert ip.coding_navigation_snapshot(state, catalog, '2026-09-28')['core_completed'] == 6
    next_problem = ip.plan(state, catalog, 'coding', '2026-10-04', next_assignment=True)
    assert next_problem['item_id'] == 'two-sum-ii-input-array-is-sorted'
    before = deepcopy(state)
    assert ip.import_coding_history(state, catalog, '2026-10-04', *sources)['unchanged'] == 2
    assert ip.plan(state, catalog, 'coding', '2026-10-04', next_assignment=True) == next_problem
    assert state == before
    extra = state['external_coding']['move-zeroes']
    assert catalog['coding_curriculum'][extra['curriculum_slot']]['problem'] == 'move-zeroes'
    assert extra['source']['messages'][0]['role'] == 'user'
    assert not any(key in extra for key in ('duration', 'confidence', 'hint_level', 'independent'))
    assert ip.weekly_report(state, catalog, '2026-10-04')['coding_sessions_completed'] == 0
    # Actual later self-assessment can still enrich an externally closed assignment.
    row = ip.record_session(state, catalog, pending['id'], '2026-10-04', feedback())
    assert row['duration'] == 30


def test_external_extra_practice_does_not_change_catalog_cursor(catalog):
    state = ip.empty_state()
    payload, snapshot, chat, project = external_sources()
    payload['entries'] = [payload['entries'][0] | {'slug': 'extra-practice'}]
    snapshot['recent_accepted'][0]['slug'] = 'extra-practice'
    ip.import_coding_history(state, catalog, '2026-10-04', payload, snapshot, chat, project)
    assert state['external_coding']['extra-practice']['curriculum_slot'] is None
    assert ip.coding_navigation_snapshot(state, catalog, '2026-10-04')['core_completed'] == 0


@pytest.mark.parametrize('failure', ['outside_project', 'no_accepted', 'bad_index',
                                      'conflict', 'future', 'no_user'])
def test_external_import_rejects_invalid_batch_without_partial_writes(catalog, failure):
    state = ip.empty_state()
    payload, snapshot, chat, project = external_sources()
    if failure == 'outside_project':
        project['conversations'] = []
    elif failure == 'no_accepted':
        snapshot['recent_accepted'].pop()
    elif failure == 'bad_index':
        payload['entries'][1]['message_indices'] = [999]
    elif failure == 'conflict':
        ip.import_coding_history(state, catalog, '2026-10-04', payload, snapshot, chat, project)
        payload['entries'][1]['lesson'] = 'Different lesson'
    elif failure == 'future':
        payload['entries'][1]['accepted_at'] = '2026-10-10T00:00:00+00:00'
        snapshot['recent_accepted'][1]['accepted_at'] = payload['entries'][1]['accepted_at']
    else:
        payload['entries'][1]['message_indices'] = [3]
    before = deepcopy(state)
    with pytest.raises(ValueError):
        ip.import_coding_history(state, catalog, '2026-10-04', payload, snapshot, chat, project)
    assert state == before


def test_external_import_cli_uses_cached_private_sources(tmp_path, catalog):
    payload, snapshot, chat, project = external_sources()
    root = tmp_path / 'chatgpt'
    (root / 'browser-chats').mkdir(parents=True)
    files = {'payload.json': payload, 'leetcode.json': snapshot, 'catalog.json': catalog,
             'chatgpt/browser-project.json': project,
             f'chatgpt/browser-chats/{chat["id"]}.json': chat}
    for name, value in files.items():
        (tmp_path / name).write_text(json.dumps(value))
    argv = ['--state', str(tmp_path / 'state.json'), '--catalog', str(tmp_path / 'catalog.json'),
            '--date', '2026-10-04', 'import-coding-history', '--file', str(tmp_path / 'payload.json'),
            '--chatgpt-home', str(root), '--leetcode-history', str(tmp_path / 'leetcode.json')]
    assert ip.main(argv) == 0
    original = (tmp_path / 'state.json').read_bytes()
    assert ip.main(argv) == 0
    assert (tmp_path / 'state.json').read_bytes() == original


def complete(state, catalog, day, track='coding', **overrides):
    assignment = ip.plan(state, catalog, track, day)
    result = feedback(**overrides) if track == 'coding' else design_feedback(**overrides)
    return ip.record_session(state, catalog, assignment['id'], day, result)


@pytest.mark.parametrize('independent,hint,confidence,solution,days', [
    (True, 0, 5, True, 2), (False, 3, 1, False, 2), (True, 0, 2, False, 2),
    (False, 2, 4, False, 7), (False, 3, 5, False, 2), (True, 0, 3, False, 7),
    (True, 0, 4, False, 21), (True, 0, 5, False, 21), (False, 1, 4, False, 7),
])
def test_review_intervals(independent, hint, confidence, solution, days):
    assert ip.review_days(independent, hint, confidence, solution) == days


def test_refresh_review_dates_only_changes_pending_latest_legacy_rows(catalog, tmp_path):
    today = '2026-12-03'
    attempt = {'independent': False, 'hint_level': 3, 'confidence': 5, 'solution_viewed': False}
    state = ip.empty_state()
    state['coding'] = [
        dict(attempt, item_id='maximum-depth-of-binary-tree', date=today, next_review_date='2026-12-10'),
        dict(attempt, item_id='valid-parentheses', date='2026-11-26', next_review_date=today),
        dict(attempt, item_id='min-stack', date='2026-12-02', next_review_date='2026-12-09', hint_level=2),
        dict(attempt, item_id='daily-temperatures', date='2026-12-01', next_review_date='2026-12-08'),
        dict(attempt, item_id='daily-temperatures', date='2026-12-02', next_review_date='2026-12-23',
             independent=True, hint_level=0),
    ]
    saved = tmp_path / 'state.json'
    catalog_path = tmp_path / 'catalog.json'
    catalog_path.write_text(json.dumps(catalog))
    ip.save_state(saved, state)
    command = ['--state', str(saved), '--catalog', str(catalog_path), '--date', today,
               'refresh-coding-review-dates']
    assert ip.main(command) == 0
    state['coding'][0]['next_review_date'] = '2026-12-05'
    assert ip.load_state(saved) == state
    after = saved.read_bytes()
    assert ip.main(command) == 0
    assert saved.read_bytes() == after


def test_catalog_is_ordered_and_links_are_problem_specific(current_catalog):
    catalog = current_catalog
    seen = set()
    ordered_problems = sorted(catalog['problems'], key=lambda item: item['recommended_order'])
    for order, problem in enumerate(ordered_problems, 1):
        assert problem['id'] not in seen
        assert set(problem['prerequisites']) <= seen
        seen.add(problem['id'])
        assert problem['recommended_order'] == order
        assert problem['difficulty'] in ('Easy', 'Medium')
        assert problem['name'] and problem['pattern'] and problem['goal']
        assert isinstance(problem['leetcode_id'], int)
        urls = [('leetcode_url', 'leetcode.com')]
        if 'neetcode_url' in problem:
            urls.append(('neetcode_url', 'neetcode.io'))
        for key, domain in urls:
            parsed = urlparse(problem[key])
            assert parsed.scheme == 'https' and parsed.netloc == domain
            assert parsed.path.startswith('/problems/') and not parsed.query
    expected_counts = {'HashMap': 6, 'Two Pointers': 6, 'Sliding Window': 6, 'Stack': 4,
                       'Binary Search': 6, 'Tree / BFS / DFS': 10, 'Heap': 6, 'Graph': 10}
    assert len(catalog['coding_curriculum']) == 54
    assert len(catalog['coding_optional']) == 13
    for key, counts in [('coding_curriculum', expected_counts),
                        ('coding_optional', {'Intervals / Sorting': 2, 'Prefix Sum': 2,
                                             'Linked List': 2, 'Backtracking': 2, 'Dynamic Programming': 5})]:
        blocks = {}
        for slot in catalog[key]:
            blocks.setdefault(slot['pattern_block'], []).append(slot)
        assert {topic: len(slots) for topic, slots in blocks.items()} == counts
        for slots in blocks.values():
            assert [slot['block_index'] for slot in slots] == list(range(1, len(slots) + 1))
            assert all(slot['block_size'] == len(slots) for slot in slots)
    assert catalog['coding_policy']['core_review_weights'] == {
        'Tree / BFS / DFS': 20, 'Graph': 20, 'HashMap': 20, 'Two Pointers': 10,
        'Sliding Window': 10, 'Heap': 8, 'Binary Search': 7, 'Stack': 5,
    }
    core = {slot['problem'] for slot in catalog['coding_curriculum']}
    optional = {slot['problem'] for slot in catalog['coding_optional']}
    assert len(core) == 54 and len(optional) == 13
    assert {'longest-palindromic-substring', 'minimum-size-subarray-sum',
            'binary-tree-right-side-view', 'surrounded-regions', 'evaluate-division',
            'meeting-rooms-ii', 'find-first-and-last-position-of-element-in-sorted-array'} <= core
    assert {'boats-to-save-people', 'maximum-number-of-vowels-in-a-substring-of-given-length',
            'count-good-nodes-in-binary-tree', 'pacific-atlantic-water-flow', 'is-graph-bipartite',
            'design-twitter', 'find-minimum-in-rotated-sorted-array'} <= catalog['coding_variants'].keys()
    core_difficulty = Counter(item['difficulty'] for item in catalog['problems'] if item['id'] in core)
    assert core_difficulty == {'Easy': 14, 'Medium': 40}
    assert not ip.archived_coding_ids(catalog) & seen
    difficulty = {item['id']: item['difficulty'] for item in catalog['problems']}
    for topic in expected_counts:
        levels = [difficulty[slot['problem']] for slot in catalog['coding_curriculum']
                  if slot['pattern_block'] == topic]
        assert levels == sorted(levels)
    assert not optional & ip.core_practice_ids(catalog)
    assert set(catalog['coding_variants'].values()) == set(expected_counts)
    introductions = ip.coding_foundation_sequences(catalog)
    assert introductions.keys() <= core | optional
    foundation_ids = ip.coding_foundation_ids(catalog)
    assert len(foundation_ids) == sum(map(len, introductions.values())) == 15
    assert not foundation_ids & (core | optional | catalog['coding_variants'].keys())
    assert all(difficulty[slug] == 'Easy' for slug in foundation_ids)
    assert seen == core | optional | catalog['coding_variants'].keys() | foundation_ids
    design = catalog['system_design']
    assert Counter(item['track'] for item in design) == {
        'general': 6, 'ml': 4, 'agent': 5,
    }
    assert [item['recommended_order'] for item in design] == list(range(1, 16))
    assert len({item['id'] for item in design}) == len(design)
    for item in design:
        assert item['track'] in ip.DESIGN_TRACK_TARGETS
        assert item['difficulty_level'] in ip.DESIGN_DIFFICULTIES
        assert item['target_minutes'] == 45
        assert 3 <= len(item['clarification_questions']) <= 5
        assert item['prompt'] and item['topics'] and item['hidden_constraints']
        assert item['reference_solution']
        assert 'reference_solution' not in item['prompt'].lower()


def test_plan_retries_and_missed_days_do_not_count_as_completion(catalog):
    state = ip.empty_state()
    first = deepcopy(ip.plan(state, catalog, 'coding', '2026-09-08'))
    assert first == ip.plan(state, catalog, 'coding', '2026-09-08')
    assert ip.plan(state, catalog, 'coding', '2026-10-08')['item_id'] == 'contains-duplicate'
    assert state['coding'] == []
    assert ip.weekly_report(state, catalog, '2026-10-11')['coding_sessions_completed'] == 0


def test_explicit_next_plan_tracks_a_second_same_day_problem(catalog):
    state = ip.empty_state()
    first = ip.plan(state, catalog, 'coding', '2026-09-08')
    ip.record_session(state, catalog, first['id'], '2026-09-08', feedback())

    second = ip.plan(state, catalog, 'coding', '2026-09-08', next_assignment=True)

    assert second['id'] == 'coding:2026-09-08:2'
    assert second['item_id'] == 'valid-anagram'
    assert not second['completed']
    assert ip.plan(state, catalog, 'coding', '2026-09-08', next_assignment=True) == second
    assert ip.plan(state, catalog, 'coding', '2026-09-08') == first


def test_curriculum_change_supersedes_open_problem_that_skips_active_block(catalog):
    state = ip.empty_state()
    for offset in range(4):
        complete(state, catalog, f'2026-09-{8 + offset:02d}')
    stale = ip.plan(state, catalog, 'coding', '2026-09-12', next_assignment=True)
    stale['item_id'] = 'valid-palindrome'

    replacement = ip.plan(state, catalog, 'coding', '2026-09-12', next_assignment=True)

    assert stale['superseded'] is True
    assert replacement['item_id'] == 'top-k-frequent-elements'
    assert replacement['pattern_block'] == 'HashMap'
    assert replacement['block_index'] == 5 and replacement['block_size'] == 6
    assert 'Pattern block: HashMap · 5/6' in ip.render_message(replacement, catalog)
    assert ip.plan(state, catalog, 'coding', '2026-09-13', next_assignment=True) == replacement


def test_explicit_next_plan_skips_due_review_for_next_unseen_problem(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-08')
    complete(state, catalog, '2026-09-09')
    complete(state, catalog, '2026-09-10')
    # A weak earlier attempt is due, but asking for another problem is an
    # explicit request for a new curriculum item rather than a review slot.
    state['coding'][0].update(confidence=1, next_review_date='2026-09-10')

    next_assignment = ip.plan(state, catalog, 'coding', '2026-09-10', next_assignment=True)

    assert next_assignment['item_id'] == 'group-anagrams'
    assert next_assignment['reason'] == 'next new curriculum item'
    assert next_assignment['session_type'] == 'new'


def test_explicit_review_plan_returns_prior_problem_only_on_review_request(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-08', confidence=2)

    review = ip.plan(state, catalog, 'coding', '2026-09-10', review_assignment=True)

    assert review['item_id'] == 'contains-duplicate'
    assert review['reason'] == 'requested review'
    assert review['session_type'] == 'review'
    with pytest.raises(ValueError, match='either a new problem or a review'):
        ip.plan(state, catalog, 'coding', '2026-09-10', next_assignment=True,
                review_assignment=True)


def test_new_and_review_requests_resume_only_their_own_assignment_type(catalog):
    state = ip.empty_state()
    first = complete(state, catalog, '2026-09-08', confidence=2)
    new_assignment = ip.plan(
        state, catalog, 'coding', '2026-09-10', next_assignment=True)
    review_assignment = ip.plan(
        state, catalog, 'coding', '2026-09-10', review_assignment=True)

    assert new_assignment['item_id'] == 'valid-anagram'
    assert new_assignment['session_type'] == 'new'
    assert review_assignment['item_id'] == first['item_id']
    assert review_assignment['session_type'] == 'review'
    assert ip.plan(
        state, catalog, 'coding', '2026-09-10', next_assignment=True
    ) == new_assignment
    assert ip.plan(
        state, catalog, 'coding', '2026-09-10', review_assignment=True
    ) == review_assignment


def test_due_review_displaces_then_resumes_new_slot(catalog):
    state = ip.empty_state()
    first = complete(state, catalog, '2026-09-08', confidence=2)
    assert first['next_review_date'] == '2026-09-10'
    assert ip.select_item(state, catalog, 'coding', '2026-09-09')['item_id'] == 'valid-anagram'
    review = complete(state, catalog, '2026-09-10')
    assert review['item_id'] == 'contains-duplicate'
    assert review['session_type'] == 'review' and review['curriculum_slot'] is None
    assert ip.plan(state, catalog, 'coding', '2026-09-12')['item_id'] == 'valid-anagram'


def test_latest_strong_review_replaces_old_weak_outcome(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-08', confidence=1, hint_level=3)
    old_assignment = deepcopy(state['assignments']['coding:2026-09-08'])
    complete(state, catalog, '2026-09-10')
    assert state['assignments']['coding:2026-09-08'] == old_assignment
    assert ip.weekly_report(state, catalog, '2026-09-13')['weak_patterns'] == {}
    assert ip.select_item(state, catalog, 'coding', '2026-09-12')['reason'] == 'new curriculum item'


def test_due_weak_items_beat_older_strong_due_items(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-08')
    complete(state, catalog, '2026-09-10', confidence=1)
    assert ip.select_item(state, catalog, 'coding', '2026-10-01')['item_id'] == 'valid-anagram'


def test_scheduled_core_continues_with_variants_and_blind_review(catalog):
    state = ip.empty_state()
    start = date(2026, 9, 1)
    for i, slot in enumerate(catalog['coding_curriculum']):
        day = (start + timedelta(days=i)).isoformat()
        assignment = ip.plan(state, catalog, 'coding', day, scheduled=True)
        assert assignment['item_id'] == slot['problem']
        row = ip.record_session(state, catalog, assignment['id'], day, feedback())
        assert row['curriculum_slot'] == i
        assert ip.plan(state, catalog, 'coding', day, scheduled=True) == assignment

    dp_slots = [slot for slot in catalog['coding_optional'] if slot['pattern_block'] == 'Dynamic Programming']
    for i, slot in enumerate(dp_slots, 54):
        day = (start + timedelta(days=i)).isoformat()
        assignment = ip.plan(state, catalog, 'coding', day, scheduled=True)
        assert assignment['item_id'] == slot['problem']
        ip.record_session(state, catalog, assignment['id'], day, feedback())
    after_dp = 54 + len(dp_slots)
    day = (start + timedelta(days=after_dp)).isoformat()
    progress = ip.coding_navigation_snapshot(state, catalog, day)
    assert progress['core_completed'] == 54
    assert not progress['optional_ready']
    variant = ip.plan(state, catalog, 'coding', day, scheduled=True)
    assert variant['variant'] and variant['item_id'] in catalog['coding_variants']
    assert variant['curriculum_slot'] is None
    ip.record_session(state, catalog, variant['id'], day, feedback(english_explained=True))
    day = (start + timedelta(days=after_dp + 1)).isoformat()
    review = ip.plan(state, catalog, 'coding', day, scheduled=True)
    assert review['blind'] and review['session_type'] == 'review'
    assert review['item_id'] in ip.core_practice_ids(catalog)
    message = ip.render_message(review, catalog)
    assert 'Blind Review' in message and 'LeetCode:' in message
    assert all(part not in message for part in ('Pattern', 'Goal', 'NeetCode:'))
    assert 'English' in message and '35 minutes' in message
    assert ip.plan(state, catalog, 'coding', day, scheduled=True) is review
    ip.record_session(state, catalog, review['id'], day, feedback())
    next_day = (start + timedelta(days=after_dp + 2)).isoformat()
    assert ip.plan(state, catalog, 'coding', next_day, scheduled=True)['variant']
    progress = ip.coding_navigation_snapshot(state, catalog, next_day)
    assert progress['core_completed'] == 54 and progress['variant_completed'] == 1
    assert ip.weekly_report(state, catalog, variant['date'])['english_explanations'] == 1


def test_optional_assignment_is_manual_and_preserved_by_scheduled_core(catalog):
    state = ip.empty_state()
    optional = navigate(state, catalog, 'topic', topic='Backtracking')
    assert optional['item_id'] == 'subsets'
    ip.record_hint(state, optional['id'])
    scheduled = ip.plan(state, catalog, 'coding', '2026-10-09', scheduled=True)
    assert scheduled['item_id'] == 'contains-duplicate'
    assert optional['paused'] and optional['hint_level'] == 1
    resumed = navigate(state, catalog, 'topic', topic='Backtracking')
    assert resumed is optional
    ip.record_session(state, catalog, optional['id'], '2026-10-09', feedback())
    progress = ip.coding_navigation_snapshot(state, catalog, '2026-10-09')
    assert progress['core_completed'] == 0
    assert next(topic for topic in progress['optional_topics'] if topic['name'] == 'Backtracking')['completed_count'] == 1
    assert not progress['review_available']
    assert ip.plan(state, catalog, 'coding', '2026-10-09', next_assignment=True)['item_id'] == 'contains-duplicate'
    assert navigate(state, catalog, 'topic', topic='Backtracking')['item_id'] == 'generate-parentheses'


def test_legacy_slots_are_preserved_and_only_problem_ids_drive_progress(catalog):
    day = '2026-10-09'
    state = ip.empty_state()
    # Old slots 21 and 24 used to be Generate Parentheses and Binary Search.
    state['external_coding'] = {
        'generate-parentheses': dict(date=day, item_id='generate-parentheses', curriculum_slot=21),
        'binary-search': dict(date=day, item_id='binary-search', curriculum_slot=24),
    }
    before = deepcopy(state)
    progress = ip.coding_navigation_snapshot(state, catalog, day)
    assert state == before
    assert progress['core_completed'] == 1
    assert next(topic for topic in progress['topics'] if topic['name'] == 'Binary Search')['completed_count'] == 1
    assert next(topic for topic in progress['optional_topics'] if topic['name'] == 'Backtracking')['completed_count'] == 1
    assert not any(topic['mastery']['assessed_count'] for topic in progress['topics'])
    assert ip.select_new_coding(state, catalog, day, 'Stack')['item_id'] == 'valid-parentheses'
    assert ip.select_new_coding(state, catalog, day, 'Binary Search')['item_id'] == 'search-a-2d-matrix'


def test_adaptive_review_uses_initial_weight_and_evidence(catalog):
    day = '2026-10-09'
    current = '2026-10-17'
    state = ip.empty_state()
    for topic in ('Graph', 'Stack'):
        assignment = navigate(state, catalog, 'topic', topic=topic, today=day)
        ip.record_session(state, catalog, assignment['id'], day, feedback(confidence=3))
    assert ip.select_core_review(state, catalog, current)['item_id'] == 'number-of-provinces'
    state['coding'][1].update(independent=False, hint_level=3, confidence=1,
                              next_review_date='2026-10-11')
    assert ip.select_core_review(state, catalog, current)['item_id'] == 'valid-parentheses'
    mastery = ip.core_mastery(state, catalog, current)
    assert mastery['Stack']['independent_rate'] == 0
    assert mastery['Stack']['mean_hint_level'] == 3
    assert not mastery['Graph']['mastered']


def test_scheduled_first_six_weeks_complete_three_pattern_blocks(catalog):
    state = ip.empty_state()
    start = date(2026, 9, 8)
    items = []
    for offset in range(42):
        day = start + timedelta(days=offset)
        if day.weekday() in (1, 3, 5):
            items.append(complete(state, catalog, day.isoformat())['item_id'])
    assert 'longest-substring-without-repeating-characters' in items
    assert ip.coding_navigation_snapshot(state, catalog, '2026-10-20')['core_completed'] == 18
    assert items[-1] == 'max-consecutive-ones-iii'


def test_due_weak_review_does_not_interrupt_explicit_pattern_block(catalog):
    state = ip.empty_state()
    for i in range(9):
        complete(state, catalog, f'2026-09-{i+1:02}')
    state['coding'][-1].update(confidence=2, next_review_date='2026-09-10')
    chosen = ip.plan(state, catalog, 'coding', '2026-09-10', next_assignment=True)
    assert chosen['item_id'] == '3sum'
    assert chosen['session_type'] == 'new'
    assert chosen['pattern_block'] == 'Two Pointers'
    assert chosen['block_index'] == 4


def test_prerequisite_recovery(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-08')
    altered = deepcopy(catalog)
    altered['coding_curriculum'][1]['problem'] = 'min-stack'
    chosen = ip.select_item(state, altered, 'coding', '2026-09-09')
    assert chosen['item_id'] == 'valid-parentheses'
    assert chosen['reason'] == 'prerequisite practice'
    assert chosen['curriculum_slot'] is None


def test_hint_ladder_survives_reissued_assignment_and_gates_solution(catalog):
    state = ip.empty_state()
    first = ip.plan(state, catalog, 'coding', '2026-09-08')
    with pytest.raises(ValueError, match='hints 1, 2, and 3'):
        ip.record_hint(state, first['id'], solution=True)
    assert ip.record_hint(state, first['id'])['hint_level'] == 1
    second = ip.plan(state, catalog, 'coding', '2026-09-10')
    assert second['hint_level'] == 1
    assert ip.record_hint(state, second['id'])['hint_level'] == 2
    assert ip.record_hint(state, first['id'])['hint_level'] == 3
    ip.record_hint(state, second['id'], solution=True)
    row = ip.record_session(state, catalog, first['id'], '2026-09-10', feedback())
    assert row['hint_level'] == 3 and row['solution_viewed'] and not row['independent']
    assert row['next_review_date'] == '2026-09-12'
    assert ip.record_session(state, catalog, first['id'], '2026-09-10', feedback()) == row
    with pytest.raises(ValueError, match='already completed'):
        ip.record_session(state, catalog, second['id'], '2026-09-10', feedback())


def test_feedback_retry_is_idempotent_and_conflicts_are_rejected(catalog):
    state = ip.empty_state()
    row = complete(state, catalog, '2026-09-08')
    assert ip.record_session(state, catalog, row['id'], row['date'], feedback()) == row
    assert len(state['coding']) == 1
    with pytest.raises(ValueError, match='different feedback'):
        ip.record_session(state, catalog, row['id'], row['date'], feedback(confidence=3))


def test_replaying_hint_three_feedback_keeps_the_original_review_date(catalog):
    state = ip.empty_state()
    day = '2026-12-03'
    result = feedback(hint_level=3, confidence=5)
    row = complete(state, catalog, day, hint_level=3, confidence=5)
    assert row['next_review_date'] == '2026-12-05'
    row['next_review_date'] = '2026-12-10'
    assert ip.record_session(state, catalog, row['id'], day, result) == row


@pytest.mark.parametrize('overrides', [
    {'duration': 0}, {'confidence': 6}, {'confidence': True}, {'hint_level': 4},
    {'lesson': ' '}, {'independent': 'yes'}, {'solution_viewed': 'no'},
])
def test_invalid_feedback_does_not_mutate_state(catalog, overrides):
    state = ip.empty_state()
    assignment = ip.plan(state, catalog, 'coding', '2026-09-08')
    before = deepcopy(state)
    with pytest.raises(ValueError):
        ip.record_session(state, catalog, assignment['id'], '2026-09-08', feedback(**overrides))
    assert state == before


def test_completion_before_assignment_is_rejected(catalog):
    state = ip.empty_state()
    assignment = ip.plan(state, catalog, 'coding', '2026-09-08')
    with pytest.raises(ValueError, match='precede'):
        ip.record_session(state, catalog, assignment['id'], '2026-09-07', feedback())


def test_design_progress_and_weak_dimension_review(catalog):
    state = ip.empty_state()
    row = complete(state, catalog, '2026-09-13', 'system_design', failure_mode_score=2)
    assert row['topic'] == catalog['system_design'][0]['name']
    assert row['next_review_date'] == '2026-09-15'
    assert ip.select_item(state, catalog, 'system_design', '2026-09-20')['item_id'] != row['item_id']
    report = ip.weekly_report(state, catalog, '2026-09-13')
    assert report['weakest_design_dimensions'] == ['failure_mode']
    assert report['system_design_topics_covered'] == [row['topic']]


def test_design_curriculum_balances_tracks_and_enforces_one_active_problem(catalog):
    state = ip.empty_state()
    first = ip.plan(state, catalog, 'system_design', '2026-09-06')
    assert first['item_id'] == 'notification-system'
    assert ip.plan(state, catalog, 'system_design', '2026-09-13') == first
    complete(state, catalog, '2026-09-06', 'system_design')
    second = ip.plan(state, catalog, 'system_design', '2026-09-13')
    complete(state, catalog, '2026-09-13', 'system_design')
    third = ip.plan(state, catalog, 'system_design', '2026-09-20')
    assert [first['design_track'], second['design_track'], third['design_track']] == [
        'general', 'agent', 'ml',
    ]


def design_evaluation(track='general', score=4):
    dimensions = ip.design_score_dimensions(track)
    return {
        'scores': {name: score for name in dimensions},
        'strongest_area': dimensions[0],
        'weakest_area': dimensions[-1],
        'strengths': ['Clear architecture'],
        'weaknesses': ['idempotency'],
        'mistakes': ['Did not quantify retry traffic'],
        'top_3_improvements': ['Quantify load', 'Trace one failure', 'Compare alternatives'],
        'recommended_review_topics': ['idempotency'],
    }


def test_design_interview_lifecycle_and_solution_gate(catalog):
    state = ip.empty_state()
    assignment = ip.plan(state, catalog, 'system_design', '2026-09-06')
    with pytest.raises(ValueError, match='only after feedback'):
        ip.reveal_design_solution(state, catalog, assignment['id'])
    ip.record_design_answer(state, assignment['id'], 'Use an API, queue, and workers.')
    ip.record_design_followup(state, assignment['id'], 'What if a provider times out?',
                              'Retry with an idempotency key.')
    row = ip.record_design_evaluation(
        state, catalog, assignment['id'], '2026-09-06', 45,
        design_evaluation('general'))
    assert row['overall_score'] == 4
    assert row['answer'].startswith('Use an API')
    assert row['followups'][0]['answer'].startswith('Retry')
    solution = ip.reveal_design_solution(state, catalog, assignment['id'])
    assert solution['reference_solution']
    assert state['assignments'][assignment['id']]['solution_viewed'] is True


def test_design_difficulty_changes_only_from_performance(catalog):
    state = ip.empty_state()
    for day in ('2026-09-06', '2026-09-13'):
        assignment = ip.plan(state, catalog, 'system_design', day)
        track = assignment['design_track']
        ip.record_design_answer(state, assignment['id'], 'A complete proposed design.')
        ip.record_design_followup(state, assignment['id'], 'Defend one trade-off.',
                                  'I prefer durability over lower write latency.')
        ip.record_design_evaluation(
            state, catalog, assignment['id'], day, 45,
            design_evaluation(track, score=4))
    assert ip.design_difficulty(state, '2026-09-20') == 3
    assert ip.plan(state, catalog, 'system_design', '2026-09-20')['difficulty_level'] == 3


def test_design_weakness_selects_a_different_scenario(catalog):
    state = ip.empty_state()
    assignment = ip.plan(state, catalog, 'system_design', '2026-09-06')
    ip.record_design_answer(state, assignment['id'], 'Queue notifications by channel.')
    ip.record_design_followup(state, assignment['id'], 'How do you retry?',
                              'Use an idempotency key.')
    ip.record_design_evaluation(
        state, catalog, assignment['id'], '2026-09-06', 45,
        design_evaluation('general'))

    next_assignment = ip.plan(state, catalog, 'system_design', '2026-09-13')

    assert next_assignment['item_id'] == 'distributed-task-queue'
    assert next_assignment['item_id'] != assignment['item_id']
    assert 'idempotency' in next_assignment['topics']


def test_loading_legacy_state_preserves_and_supersedes_open_design_work(tmp_path):
    path = tmp_path / 'coach_state.json'
    path.write_text(json.dumps({
        'version': 1, 'coding': [], 'system_design': [],
        'assignments': {
            'system_design:2026-09-13': {
                'id': 'system_design:2026-09-13', 'track': 'system_design',
                'date': '2026-09-13', 'completed': False,
                'item_id': 'delivery-framework', 'session_type': 'new',
            },
        },
    }))

    state = ip.load_state(path)

    legacy = state['assignments']['system_design:2026-09-13']
    assert legacy['superseded'] is True
    assert 'adaptive interview' in legacy['superseded_reason']


def test_telegram_messages_contain_actual_study_material(catalog):
    state = ip.empty_state()
    for track in ip.TRACKS:
        assignment = ip.plan(state, catalog, track, '2026-09-08')
        message = ip.render_message(assignment, catalog)
        assert len(message) < 4000
        assert 'Today:' in message
        if track == 'coding':
            assert 'https://' in message
            assert '35 min' in message and '20 minutes without AI first' in message
            assert 'Contains Duplicate' in message and 'LeetCode:' in message and 'NeetCode:' in message
            assert 'def ' not in message and 'pseudocode' not in message
        else:
            assert 'Clarification questions' in message and '/answer' in message
            assert 'Reference solution' not in message


def test_weekly_report_uses_completed_sessions_and_monday_window(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-06', confidence=2)
    complete(state, catalog, '2026-09-08', confidence=3, hint_level=2, duration=40)
    complete(state, catalog, '2026-09-10', duration=20)
    ip.plan(state, catalog, 'coding', '2026-09-12')
    report = ip.weekly_report(state, catalog, '2026-09-13')
    assert report['week_start'] == '2026-09-07'
    assert report['coding_sessions_completed'] == 2
    assert report['new_problems'] == 1 and report['review_problems'] == 1
    assert report['average_solving_minutes'] == 30
    assert report['hint_usage'] == {'0': 1, '1': 0, '2': 1, '3': 0}
    assert report['weak_patterns'] == {'Arrays & Hashing': 1}
    assert report['weakest_design_dimensions'] == []
    assert len(report['next_week_recommended_focus']) == 2


def test_weekly_report_empty_and_future_records(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-09-15')
    report = ip.weekly_report(state, catalog, '2026-09-13')
    assert report['coding_sessions_completed'] == 0
    assert report['average_solving_minutes'] is None
    assert report['weak_patterns'] == {}


def test_state_roundtrip_and_corruption_is_not_overwritten(tmp_path, catalog):
    path = tmp_path / 'coach_state.json'
    state = ip.load_state(path)
    complete(state, catalog, '2026-09-08')
    ip.save_state(path, state)
    assert ip.load_state(path) == state
    path.write_text('{broken')
    assert ip.main(['--state', str(path), '--catalog', str(CATALOG), 'plan', 'coding']) == 1
    assert path.read_text() == '{broken'


def test_staged_cli_works_outside_repo_and_restage_preserves_progress(tmp_path):
    home = tmp_path / 'hermes'
    stage.stage_all(home)
    script = home / 'scripts/interview_progress.py'
    assert script.exists()
    assert (home / 'skills/career/interview-prep/references/coach_catalog.json').exists()
    env = {**os.environ, 'HERMES_HOME': str(home)}
    def run(*args):
        return subprocess.run([sys.executable, str(script), '--date', '2026-09-08', *args],
                              cwd=tmp_path, env=env, text=True, capture_output=True, check=True).stdout
    assignment = json.loads(run('plan', 'coding', '--format', 'json'))
    run('log-coding', '--assignment', assignment['id'], '--duration', '35',
        '--independent', 'yes', '--hint-level', '0', '--solution-viewed', 'no',
        '--confidence', '4', '--lesson', 'Test empty input')
    path = home / 'data/interview/coach_state.json'
    before = path.read_bytes()
    stage.stage_all(home)
    assert path.read_bytes() == before
    assert json.loads(run('weekly'))['coding_sessions_completed'] == 1


def test_career_plan_is_read_only_and_routes_existing_daily_work(catalog):
    state = ip.empty_state()
    monday = ip.career_plan(state, catalog, '2026-11-30')
    sunday = ip.career_plan(state, catalog, '2026-12-06')
    assert [block['minutes'] for block in monday['blocks']] == [75, 65, 40]
    assert [block['activity'] for block in monday['blocks']] == ['coding', 'technical_practice', 'outreach']
    assert monday['minutes'] == sum(block['minutes'] for block in monday['blocks']) == 180
    assert monday['blocks'][1]['room'] == 'interview'
    assert sunday['blocks'][1]['room'] == 'design'
    assert '지원·네트워킹' in ip.render_career_plan(monday)
    assert state == ip.empty_state()


def test_biweekly_unseen_diagnostic_keeps_active_core_and_scopes_evidence(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-12-01')
    original = ip.plan(state, catalog, 'coding', '2026-12-03', scheduled=True)
    assert ip.diagnostic_day(date(2026, 12, 5)) and not ip.diagnostic_day(date(2026, 12, 12))
    assert ip.career_plan(state, catalog, '2026-12-05')['blocks'][0]['task'].startswith('Jun에서 처음 보는')
    diag = ip.plan(state, catalog, 'coding', '2026-12-05', scheduled=True)
    assert diag['item_id'] == 'longest-consecutive-sequence' and diag['diagnostic'] and diag['blind']
    assert ip.plan(state, catalog, 'coding', '2026-12-05', scheduled=True) is diag
    assert ip.plan(state, catalog, 'coding', '2026-12-08', scheduled=True) is original
    message = ip.render_message(diag, catalog)
    assert 'Unseen Core Diagnostic' in message and 'all 35 minutes free of hints and AI' in message
    assert 'Pattern:' not in message and 'Goal' not in message
    row = ip.record_session(state, catalog, diag['id'], '2026-12-08', feedback())
    assert row['diagnostic'] and row['session_type'] == 'new'
    report = ip.weekly_report(state, catalog, '2026-12-08')
    assert report['unseen_medium_diagnostic'] == {'attempted': 1, 'timed_independent': 1}
    assert report['blind_reviews'] == 0
    assert ip.coding_navigation_snapshot(state, catalog, '2026-12-08')['core_completed'] == 1


def test_diagnostic_rejects_known_accepted_and_can_skip_without_scoring(catalog):
    state = ip.empty_state()
    complete(state, catalog, '2026-12-01')
    with pytest.raises(ip.NoCodingProblems):
        ip.plan_diagnostic(state, catalog, '2026-12-02', frozenset({'longest-consecutive-sequence'}))
    diagnostic = ip.plan_diagnostic(state, catalog, '2026-12-02')
    assert navigate(state, catalog, 'skip', assignment=diagnostic['id'], today='2026-12-02') is None
    assert diagnostic['skipped'] is True
    assert ip.diagnostic_results(state, '2026-12-02') == {'attempted': 0, 'timed_independent': 0}
    assert ip.coding_navigation_snapshot(state, catalog, '2026-12-02')['skip_history'][0]['diagnostic']
    with pytest.raises(ip.NoCodingProblems):
        ip.plan_diagnostic(state, catalog, '2026-12-03')


def test_archived_hard_assignment_stays_in_history_and_is_replaced(catalog):
    day = '2026-11-30'
    state = ip.empty_state()
    archived = {'id': f'coding:{day}', 'track': 'coding', 'date': day,
                'item_id': 'minimum-window-substring', 'session_type': 'new', 'completed': False,
                'hint_level': 2, 'solution_viewed': False, 'curriculum_slot': 16,
                'pattern_block': 'Sliding Window', 'scheduled': True, 'scheduled_date': day,
                'skip_dates': ['2026-11-29']}
    state['assignments'][archived['id']] = archived
    state['coding_navigation'] = {'topic': 'Sliding Window'}
    state['external_coding'] = {slot['problem']: {'date': '2026-11-29'}
                                for slot in catalog['coding_curriculum'][12:16]}
    original = deepcopy(archived)
    navigation = ip.coding_navigation_snapshot(state, catalog, day)
    assert navigation['active_assignment'] is None
    assert navigation['skip_history'][0]['status'] == 'archived'
    assert navigation['skip_history'][0]['name'] == 'Minimum Window Substring'
    with pytest.raises(ValueError):
        navigate(state, catalog, 'resume', assignment=archived['id'], today=day)
    replacement = ip.plan(state, catalog, 'coding', day, scheduled=True)
    assert replacement['item_id'] == 'minimum-size-subarray-sum'
    assert archived == original and navigation['core_completed'] == 4
    row = ip.record_session(state, catalog, archived['id'], day, feedback())
    assert row['problem'] == 'Minimum Window Substring' and row['hint_level'] == 2
    assert ip.select_core_review(state, catalog, day)['item_id'] != archived['item_id']
    assert ip.coding_navigation_snapshot(state, catalog, day)['core_completed'] == 4


def test_company_import_normalizes_verified_windows_without_summing(catalog):
    now = datetime(2026, 12, 1, 20, tzinfo=timezone.utc)
    csv = ('problem_id,problem_url,company,frequency,frequency_unit,window,collected_at,algorithm_tags\n'
           '1,,Facebook,20,reports,0–3 months,2026-12-01T08:00-08:00,Array|Hash Table\n'
           '1,,Meta,200,reports,0–6 months,2026-12-01T08:00-08:00,\n'
           ',https://leetcode.com/problems/two-sum/?envId=example,Google,,,last_30_days,2026-12-01T08:00-08:00,\n'
           '1,,Amazon,100,score,6 months ago,2026-12-01T08:00-08:00,\n')
    rows = ip.company_observations(csv, catalog, now)
    assert rows[0]['company'] == 'Meta' and rows[0]['algorithm_tags'] == ['Array', 'Hash Table']
    assert rows[0]['problem_url'] == rows[2]['problem_url'] == 'https://leetcode.com/problems/two-sum/'
    assert rows[3]['window'] == 'unknown' and rows[3]['window_label'] == '6 months ago'
    store = {'version': 1, 'observations': {}}
    assert ip.merge_company_observations(store, rows)['added'] == 4
    assert ip.merge_company_observations(store, rows) == {'added': 0, 'unchanged': 4}
    signals = ip.company_priority_context(catalog, store, '2026-12-01')['signals']['two-sum']
    assert signals['companies'] == ['Google', 'Meta']
    assert signals['frequency_recency'] == pytest.approx(.9 * 20 / 30)
    assert signals['cross_company'] == pytest.approx((1.0 + .9) / 4)
    assert len(signals['evidence']) == 2
    previous = deepcopy(store)
    with pytest.raises(ValueError, match='값이 충돌'):
        ip.merge_company_observations(store, [rows[1] | {'frequency': 10}])
    assert store == previous
    assert not ip.company_priority_context(catalog, store, '2028-01-01')['signals']


def priority_fixture(catalog, observations, weights=None):
    """Attach explicitly synthetic observations for an offline ranking test."""
    items = {item['id']: item for item in catalog['problems']}
    store = {'version': 1, 'observations': {}}
    rows = []
    for item_id, company, score in observations:
        item = items[item_id]
        rows.append({'problem_id': item['leetcode_id'], 'problem_url': item['leetcode_url'],
                     'difficulty': item['difficulty'], 'company': company, 'frequency': score,
                     'frequency_unit': 'score', 'window': 'last_30_days',
                     'window_label': 'last 30 days', 'collected_at': '2026-12-01T16:00:00+00:00'})
    ip.merge_company_observations(store, rows)
    if weights:
        store['weights'] = weights
    catalog['_company_priority'] = ip.company_priority_context(catalog, store, '2026-12-01')


@pytest.mark.parametrize('topic, expected, retired, added', [
    ('Tree / BFS / DFS', [
        'maximum-depth-of-binary-tree', 'invert-binary-tree', 'diameter-of-binary-tree',
        'binary-tree-level-order-traversal', 'binary-tree-right-side-view', 'validate-binary-search-tree',
        'kth-smallest-element-in-a-bst', 'path-sum-ii', 'lowest-common-ancestor-of-a-binary-tree',
        'construct-binary-tree-from-preorder-and-inorder-traversal',
    ], 'binary-search-tree-iterator', ('diameter-of-binary-tree', 543, 'Easy')),
    ('Graph', [
        'number-of-provinces', 'number-of-islands', 'clone-graph', 'rotting-oranges',
        'shortest-path-in-binary-matrix', 'surrounded-regions', 'course-schedule', 'course-schedule-ii',
        'evaluate-division', 'accounts-merge',
    ], 'find-if-path-exists-in-graph', ('number-of-provinces', 547, 'Medium')),
])
def test_tree_and_graph_use_the_curriculum_order_with_premium_evidence(catalog, topic, expected, retired, added):
    today = '2026-12-03'
    state = ip.empty_state()
    state['external_coding'] = {}
    priority_fixture(catalog, [(slug, 'Google', 10 + 10 * index) for index, slug in enumerate(expected)])
    new_slug, number, difficulty = added
    assert retired in ip.archived_coding_ids(catalog)
    assert retired not in ip.core_practice_ids(catalog)
    item = next(row for row in catalog['problems'] if row['id'] == new_slug)
    assert (item['leetcode_id'], item['difficulty']) == (number, difficulty)
    assert item['leetcode_url'] == f'https://leetcode.com/problems/{new_slug}/'

    navigation = ip.coding_navigation_snapshot(state, catalog, today)
    problems = next(row['problems'] for row in navigation['topics'] if row['name'] == topic)
    assert [row['item_id'] for row in problems] == expected
    new_status = next(row for row in problems if row['item_id'] == new_slug)
    assert new_status['status'] == 'upcoming' and new_status['assignment'] is None

    for slug in expected:
        selection = ip.select_new_coding(state, catalog, today, topic)
        assert selection['item_id'] == slug and 'priority' in selection
        state['external_coding'][slug] = {'date': today}
    with pytest.raises(ip.NoCodingProblems):
        ip.select_new_coding(state, catalog, today, topic)


def test_every_coding_topic_puts_its_foundations_before_new_work(current_catalog):
    catalog = current_catalog
    today = '2026-12-06'
    introductions = ip.coding_foundation_sequences(catalog)
    slots = catalog['coding_curriculum'] + catalog['coding_optional']
    assert {slot['pattern_block'] for slot in slots if slot['problem'] in introductions} == {
        slot['pattern_block'] for slot in slots} - set(catalog['coding_policy']['phase_one_topics'])
    for anchor, steps in introductions.items():
        state = ip.empty_state()
        anchor_slot = next(slot for slot in slots if slot['problem'] == anchor)
        topic = anchor_slot['pattern_block']
        state['external_coding'] = {slug: {'date': today} for slot in slots
                                    if slot['pattern_block'] == topic
                                    and slot['block_index'] < anchor_slot['block_index']
                                    for slug in (slot['problem'],)}
        for intro in steps:
            selected = ip.select_new_coding(state, catalog, today, topic)
            assert selected['item_id'] == intro and selected['foundation'] and selected['curriculum_slot'] is None
            state['external_coding'][intro] = {'date': today}
        assert ip.select_new_coding(state, catalog, today, topic)['item_id'] == anchor


def test_tree_foundation_holds_saved_medium_until_bfs_practice_is_complete(current_catalog):
    catalog = current_catalog
    today = '2026-12-06'
    state = ip.empty_state()
    topic = 'Tree / BFS / DFS'
    state['coding_navigation'] = {'topic': topic}
    state['external_coding'] = {slug: {'date': today} for slug in (
        'maximum-depth-of-binary-tree', 'invert-binary-tree', 'diameter-of-binary-tree')}
    medium = {'id': 'coding:2026-12-06', 'item_id': 'binary-tree-level-order-traversal',
              'track': 'coding', 'date': today, 'session_type': 'new', 'curriculum_slot': 25,
              'hint_level': 2, 'solution_viewed': False, 'completed': False,
              'scheduled': True, 'scheduled_date': today, 'pattern_block': topic}
    state['assignments'][medium['id']] = medium
    previous_intro = {**medium, 'id': 'coding:2026-12-06:2',
                      'item_id': 'average-of-levels-in-binary-tree', 'foundation': True,
                      'curriculum_slot': None}
    state['assignments'][previous_intro['id']] = previous_intro
    saved_intro = previous_intro.copy()
    assert not ip.active_coding_assignment(state, catalog, today)
    next_push = ip.plan(deepcopy(state), catalog, 'coding', today, scheduled=True)
    assert next_push['item_id'] == 'minimum-depth-of-binary-tree'
    intro = navigate(state, catalog, 'topic', topic=topic, today=today)
    assert intro['item_id'] == 'minimum-depth-of-binary-tree' and intro['foundation']
    assert previous_intro == saved_intro | {'paused': True}
    assert medium['paused'] and not medium['completed']
    with pytest.raises(ValueError, match='기초 연습을 먼저'):
        navigate(state, catalog, 'resume', assignment=medium['id'], today=today)
    with pytest.raises(ValueError, match='기초 연습을 먼저'):
        ip.coding_navigation_action(state, catalog, today, 'foundation', intro['id'],
                                    problem='average-of-levels-in-binary-tree')
    note = ip.render_message(intro, catalog)
    assert note.index('기초 개념') < note.index('LeetCode:')
    nav = ip.coding_navigation_snapshot(state, catalog, today)
    assert (nav['core_completed'], nav['core_total'], nav['foundation_total']) == (3, 54, 15)
    tree = next(row['problems'] for row in nav['topics'] if row['name'] == topic)
    entry = next(row for row in tree if row['item_id'] == medium['item_id'])
    assert entry['status'] == 'blocked'
    assert [(row['item_id'], row['status']) for row in entry['foundations']] == [
        ('minimum-depth-of-binary-tree', 'active'), ('average-of-levels-in-binary-tree', 'blocked')]
    skipped_state = deepcopy(state)
    next_problem = navigate(skipped_state, catalog, 'skip', assignment=intro['id'], today=today)
    assert next_problem['pattern_block'] != topic
    ip.record_session(state, catalog, intro['id'], today, feedback())
    second = ip.plan(state, catalog, 'coding', today, next_assignment=True)
    assert second['id'] == previous_intro['id'] and second['hint_level'] == 2 and not second['paused']
    ip.record_session(state, catalog, second['id'], today, feedback())
    resumed = ip.plan(state, catalog, 'coding', today, next_assignment=True)
    assert resumed['id'] == medium['id'] and resumed['hint_level'] == 2 and not resumed['paused']


def test_practice_sets_cover_the_catalog_in_fives_and_use_saved_review_dates(current_catalog):
    catalog = current_catalog
    groups = catalog['coding_practice_sets']
    ids = [slug for group in groups for slug in group['problems']]
    extra = {row['id'] for row in catalog['coding_practice_extras']}
    assert len(groups) == 30 and len(ids) == 150 and all(len(group['problems']) == 5 for group in groups)
    assert len({group['id'] for group in groups}) == len(groups)
    assert len(set(ids)) == len(ids)
    assert set(ids) == {row['id'] for row in catalog['problems']} | extra
    assert not extra & ip.core_practice_ids(catalog)
    assert {group['topic'] for group in groups} == set(
        ip.coding_topics(catalog) + ip.coding_topics(catalog, 'coding_optional')) | {
            'Array / Matrix', 'String / Parsing'}
    today = '2026-12-07'
    state = ip.empty_state()
    state['coding'].append({'item_id': 'minimum-depth-of-binary-tree', 'date': '2026-12-06',
                            'next_review_date': '2026-12-13', **feedback()})
    prior = deepcopy(state)
    data = ip.coding_navigation_snapshot(state, catalog, today, frozenset({'average-of-levels-in-binary-tree'}))
    bfs = next(group for group in data['practice_sets'] if group['id'] == 'tree-bfs')
    dfs = next(group for group in data['practice_sets'] if group['id'] == 'tree-dfs')
    assert [row['leetcode_id'] for row in bfs['problems']] == [111, 637, 102, 199, 103]
    assert [row['leetcode_id'] for row in dfs['problems']] == [144, 104, 226, 543, 1448]
    assert bfs['completed_count'] == 2
    assert bfs['problems'][0]['review_date'] == '2026-12-13'
    assert bfs['problems'][1]['status'] == 'accepted'
    assert data['core_total'] == 54 and data['core_completed'] == 0
    assert state == prior


def test_practice_progress_counts_each_curriculum_tier(current_catalog):
    today = '2026-12-07'
    state = ip.empty_state()
    solved = ('two-sum', 'minimum-depth-of-binary-tree', 'longest-consecutive-sequence',
              'climbing-stairs', 'merge-intervals', 'binary-search-tree-iterator')
    state['external_coding'] = {slug: {'date': today, 'item_id': slug} for slug in solved}
    seen = frozenset({'two-sum', 'valid-sudoku', 'rotate-list'})
    result = ip.coding_navigation_snapshot(state, current_catalog, today, seen)
    tiers = {row['item_id']: row['tier'] for group in result['practice_sets'] for row in group['problems']}
    assert {slug: tiers[slug] for slug in (*solved[:-1], 'valid-sudoku')} == {
        'two-sum': 'core', 'minimum-depth-of-binary-tree': 'foundation',
        'longest-consecutive-sequence': 'variant', 'climbing-stairs': 'dp',
        'merge-intervals': 'optional', 'valid-sudoku': 'extra',
    }
    assert result['practice_progress'] == {
        'overall': {'completed': 6, 'total': 150},
        'core': {'completed': 1, 'total': 54},
        'foundation': {'completed': 1, 'total': 15},
        'variant': {'completed': 1, 'total': 22},
        'dp': {'completed': 1, 'total': 5},
        'optional': {'completed': 1, 'total': 8},
        'extra': {'completed': 1, 'total': 46},
    }
    assert sum(group['completed_count'] for group in result['practice_sets']) == 6


def test_all_coding_sets_have_bilingual_interview_tips(current_catalog):
    snapshot = ip.coding_navigation_snapshot(ip.empty_state(), current_catalog, '2026-12-10')
    tips = {group['id']: group['interview_tip'] for group in snapshot['practice_sets']}
    assert len(tips) == 30
    for tip in tips.values():
        assert set(tip) == {'signal', 'approach', 'time', 'space', 'phrase'}
        for section in tip.values():
            assert set(section) == {'ko', 'en'}
            assert all(isinstance(text, str) and text.strip() for text in section.values())
        assert all('O(' in text for text in tip['time'].values())
        assert all('O(' in text for text in tip['space'].values())
    assert 'O(w)' in tips['tree-bfs']['space']['en']
    assert 'O(h)' in tips['tree-dfs']['space']['en']


def test_daily_patterns_cover_curriculum_without_using_blind_company_questions(current_catalog):
    catalog = current_catalog
    curriculum = {slug for group in catalog['coding_practice_sets'] for slug in group['problems']}
    companion_ids = {row['id'] for row in catalog['coding_daily_extras']}
    blind_ids = {row['id'] for row in catalog['coding_company_practice']}
    members = [slug for pattern in catalog['coding_daily_patterns'] for slug in pattern['problems']]
    assert len(members) == len(set(members))
    assert set(members) == curriculum | companion_ids
    assert not set(members) & (blind_ids | ip.archived_coding_ids(catalog))
    assert all(len(pattern['problems']) >= 3 for pattern in catalog['coding_daily_patterns'])


def test_hash_array_and_string_sets_cover_new_problems_and_unlock_company_practice(current_catalog):
    catalog = current_catalog
    expected = {'hash-state': [387, 219, 525, 974, 380], 'array-matrix': [867, 1260, 54, 48, 73],
                'string-boundaries': [1768, 28, 796, 151, 6]}
    today = '2026-12-09'
    state = ip.empty_state()
    snapshot = ip.coding_navigation_snapshot(state, catalog, today)
    extras = {item['id']: item for item in catalog['coding_practice_extras']}
    sets = {group['id']: group['problems'] for group in snapshot['practice_sets'] if group['id'] in expected}
    assert {key: [row['leetcode_id'] for row in rows] for key, rows in sets.items()} == expected
    for rows in sets.values():
        assert [row['difficulty'] for row in rows] == sorted(row['difficulty'] for row in rows)
        for row in rows:
            slug = row['item_id']
            assert row['status'] == 'upcoming' and row['kind'] == 'extra'
            assert extras[slug]['leetcode_url'] == f'https://leetcode.com/problems/{slug}/'
    seen = frozenset(row['item_id'] for key in ('array-matrix', 'string-boundaries') for row in sets[key])
    catalog['_company_diagnostic_ranks'] = {'spiral-matrix-ii': [.6], 'string-to-integer-atoi': [.9]}
    check, slug = ip.company_diagnostic_offer(state, catalog, today, seen)
    assert check['completed_sets'] == 2 and check['available']
    assert slug == 'string-to-integer-atoi'


def test_dp_set_opens_with_a_primer_and_continues_in_order(current_catalog):
    catalog = current_catalog
    today = '2026-12-07'
    state = ip.empty_state()
    snapshot = ip.coding_navigation_snapshot(state, catalog, today)
    dp = next(group for group in snapshot['practice_sets'] if group['id'] == 'dynamic-programming')
    assert dp['startable'] and dp['completed_count'] == 0
    assert [(p['leetcode_id'], p['difficulty'], p['status']) for p in dp['problems']] == [
        (70, 'Easy', 'upcoming'), (198, 'Medium', 'upcoming'), (62, 'Medium', 'upcoming'),
        (322, 'Medium', 'upcoming'), (1143, 'Medium', 'upcoming'),
    ]
    core = ip.plan(state, catalog, 'coding', today, next_assignment=True)
    first = navigate(state, catalog, 'topic', topic=dp['topic'], today=today)
    assert core['paused'] and first['item_id'] == dp['problems'][0]['item_id']
    assert '동적 계획법(DP)' in ip.render_message(first, catalog)
    ip.record_session(state, catalog, first['id'], today, feedback())
    today = '2026-12-08'
    second = ip.plan(state, catalog, 'coding', today, scheduled=True)
    assert second['item_id'] == 'house-robber'
    assert ip.plan(state, catalog, 'coding', today, next_assignment=True) is second
    assert core['paused'] and snapshot['core_total'] == 54


def test_company_checkpoint_uses_saved_exports_and_excludes_seen_missed_or_outdated(
        current_catalog, tmp_path):
    catalog = current_catalog
    today = '2026-12-07'
    state = ip.empty_state()
    original = ip.plan(state, catalog, 'coding', today, next_assignment=True)
    first, second = [set(group['problems']) for group in catalog['coding_practice_sets']
                     if group['id'] in ('tree-bfs', 'tree-dfs')]
    pool = {row['id'] for row in catalog['coding_company_practice']}
    assert not pool.intersection(slot for group in catalog['coding_practice_sets'] for slot in group['problems'])
    store = {'version': 1, 'observations': {}}
    path = tmp_path / 'leetcode_company_evidence.json'
    now = datetime(2026, 12, 7, 20, tzinfo=timezone.utc)
    top, fallback = 'maximum-width-of-binary-tree', 'flatten-binary-tree-to-linked-list'
    last = 'all-nodes-distance-k-in-binary-tree'
    ip.import_company_export(extension_csv(
        (top, ''), (fallback, ''), (last, ''), ('delete-node-in-a-bst', 'T')),
        'leetcode_google-six-months_12072026.csv', catalog, store, state, path, today, now)
    ip.import_company_export(extension_csv((top, ''), ('4sum-ii', '')),
                             'leetcode_meta-six-months_12072026.csv', catalog, store, state, path, today, now)
    ip.import_company_export(extension_csv(('delete-node-in-a-bst', '')),
                             'leetcode_google-three-months_12072026.csv', catalog, store, state, path, today, now)
    ip.save_state(path, store)
    ip.attach_company_priority(catalog, path, today)
    def checked(seen):
        return ip.coding_navigation_snapshot(state, catalog, today, seen)['company_diagnostic']

    assert checked(frozenset(first))['completed_sets'] == 1
    assert not checked(frozenset(first))['available']
    seen = frozenset(first | second | {top})
    assert checked(seen) == {'completed_sets': 2, 'next_at': 2, 'due': True,
                            'pending': False, 'available': True, 'attempted': 0, 'passed': 0}
    diagnostic = ip.plan(state, catalog, 'coding', today, next_assignment=True, seen=seen)
    assert diagnostic['item_id'] == fallback and diagnostic['company_checkpoint'] == 1
    assert diagnostic['blind'] and ip.plan(state, catalog, 'coding', today, scheduled=True, seen=seen) is diagnostic
    assert ip.plan(state, catalog, 'coding', today, scheduled=True, seen=seen) is diagnostic
    assert not original.get('paused')
    assert navigate(state, catalog, 'skip', assignment=diagnostic['id'], today=today) is original
    assert checked(seen)['attempted'] == 0
    replacement = ip.plan_company_diagnostic(state, catalog, today, seen)
    assert replacement['item_id'] == last and replacement['company_checkpoint'] == 1
    message = ip.render_message(replacement, catalog)
    assert 'Company Medium Diagnostic' in message and 'tested edge cases' in message
    assert all(value not in message for value in ('Tree / BFS / DFS', 'Goal', 'NeetCode:', 'Google'))
    result = feedback(duration=35, tests_and_complexity=True)
    row = ip.record_session(state, catalog, replacement['id'], today, result)
    assert row['company_checkpoint'] == 1 and row['tests_and_complexity']
    assert ip.record_session(state, catalog, replacement['id'], today, result) == row
    assert checked(seen)['passed'] == 1 and checked(seen)['next_at'] == 4
    assert ip.plan_company_diagnostic(state, catalog, today, seen) is None
    assert ip.active_coding_assignment(state, catalog, today) is original


def test_cached_accepted_solutions_are_also_seen(tmp_path):
    snapshot = tmp_path / 'leetcode_history.json'
    snapshot.write_text(json.dumps({'recent_accepted': [{'slug': 'recent'}],
                                    'accepted_solutions': [{'slug': 'older'}]}))
    assert ip.seen_leetcode_problems(snapshot) == frozenset({'recent', 'older'})


def test_premium_ranks_ready_mediums_without_skipping_easy_or_mutating_history(catalog):
    today = '2026-12-01'
    state = ip.empty_state()
    state['coding_navigation'] = {'topic': 'Sliding Window'}
    item_id = 'minimum-size-subarray-sum'
    priority_fixture(catalog, [(item_id, company, 100) for company in ('Google', 'Meta', 'NVIDIA')])
    initial = ip.plan(state, catalog, 'coding', today, scheduled=True)
    assert initial['item_id'] == 'best-time-to-buy-and-sell-stock'
    ip.record_session(state, catalog, initial['id'], today, feedback())
    before = deepcopy(state)
    summary = ip.premium_priority_summary(state, catalog, today)
    assert summary['recommendations']['new']['title'] == 'Minimum Size Subarray Sum'
    assert state == before
    chosen = ip.plan(state, catalog, 'coding', '2026-12-02', next_assignment=True)
    assert chosen['item_id'] == item_id
    assert chosen['priority']['companies'] == ['Google', 'Meta', 'NVIDIA']


def test_broad_coverage_can_reorder_topics_without_taking_over_explicit_topic(catalog):
    today = '2026-12-01'
    topics = ['HashMap', 'Sliding Window', 'Stack']
    slots = catalog['coding_curriculum']
    hashmap = [slot['problem'] for slot in slots if slot['pattern_block'] == 'HashMap'][:3]
    stack = [slot['problem'] for slot in slots if slot['pattern_block'] == 'Stack'][:3]
    full = [(item_id, company, 100) for item_id in stack for company in ('Meta', 'Google')]
    partial = [(hashmap[0], 'Google', 20)]
    priority_fixture(catalog, full + partial)
    assert ip.evidence_topic_order(catalog, topics) == topics
    priority_fixture(catalog, full + [(item_id, company, 20) for item_id in hashmap
                                     for company in ('Google', 'Amazon')])
    assert ip.evidence_topic_order(catalog, topics) == ['Stack', 'Sliding Window', 'HashMap']
    state = ip.empty_state()
    state['coding_navigation'] = {'topic': 'Sliding Window'}
    assert ip.select_item(state, catalog, 'coding', today)['item_id'] == 'best-time-to-buy-and-sell-stock'


def test_company_review_priority_preserves_due_gate_and_blind_boundary(catalog):
    today = '2026-12-01'
    state = ip.empty_state()
    first = complete(state, catalog, '2026-11-28', confidence=1)
    second = navigate(state, catalog, 'topic', topic='Graph', today='2026-11-30')
    ip.record_session(state, catalog, second['id'], '2026-11-30', feedback())
    priority_fixture(catalog, [(second['item_id'], company, 100) for company in ('Meta', 'Google', 'Uber')])
    selected = ip.select_core_review(state, catalog, today)
    assert selected['item_id'] == first['item_id']
    blind = ip.select_core_review(state, catalog, today, blind=True)
    assert blind['item_id'] == first['item_id'] and 'priority' not in blind
    assert 'Pattern:' not in ip.render_message(blind | {'track': 'coding'}, catalog)


def extension_csv(*rows):
    return ('title_slug,url,is_outdated\r\n' + '\r\n'.join(
        f'{slug},https://leetcode.com/problems/{slug},{flag}' for slug, flag in rows)).encode('utf-8')


def test_extension_google_three_months_import_rank_and_study_history(tmp_path, catalog, capsys):
    state_path = tmp_path / 'coach_state.json'
    state = ip.empty_state()
    state['coding_navigation'] = {'topic': 'Sliding Window'}
    state['external_coding'] = {'best-time-to-buy-and-sell-stock': {'date': '2026-11-30'}}
    ip.save_state(state_path, state)
    original = state_path.read_bytes()
    source_catalog = tmp_path / 'catalog.json'
    source_catalog.write_text(json.dumps(catalog))
    source = tmp_path / 'leetcode_google-three-months_12012026.csv'
    slug = 'minimum-size-subarray-sum'
    raw = b'\xef\xbb\xbf' + extension_csv((slug, ''), ('fruit-into-baskets', ''),
                                               ('minimum-window-substring', 'T'))
    source.write_bytes(raw)
    cli = ['--state', str(state_path), '--catalog', str(source_catalog), '--date', '2026-12-01']
    assert ip.main(cli + ['scan-company-exports', '--directory', str(tmp_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    first = result['imported'][0]
    assert first['total_questions'] == 2 and first['outdated_count'] == 1
    assert first['data_source'] == ip.EXPORT_SOURCE
    assert first['comparison']['before']['new']['item_id'] == 'longest-substring-without-repeating-characters'
    assert first['comparison']['after']['new']['item_id'] == slug
    assert result['status']['company_count'] == 1 and result['status']['question_count'] == 2
    archive = tmp_path / 'company-exports' / (first['digest'] + '.csv')
    assert archive.read_bytes() == raw and archive.stat().st_mode & 0o077 == 0
    store_path = tmp_path / 'leetcode_company_evidence.json'
    persisted = store_path.read_bytes()
    copy = source.with_name('leetcode_google-three-months_12012026 (1).csv')
    copy.write_bytes(raw)
    assert ip.main(cli + ['scan-company-exports', '--directory', str(tmp_path)]) == 0
    duplicate = json.loads(capsys.readouterr().out)
    assert not duplicate['imported'] and duplicate['unchanged'] == 2
    assert state_path.read_bytes() == original and store_path.read_bytes() == persisted
    assert ip.main(cli + ['company-top', '--company', 'Google']) == 0
    ranked = json.loads(capsys.readouterr().out)
    assert ranked['problems'][0]['company_rank'] == 1 and ranked['total_questions'] == 2
    assert [row['slug'] for row in ranked['problems']] == [slug, 'fruit-into-baskets']


def test_export_recency_overlaps_normalizes_rank_and_replaces_old_snapshot(tmp_path, catalog):
    today = '2026-12-01'
    now = datetime(2026, 12, 1, 20, tzinfo=timezone.utc)
    state = ip.empty_state()
    store = {'version': 1, 'observations': {}}
    target = tmp_path / 'leetcode_company_evidence.json'
    id_a, id_b = 'two-sum', 'valid-anagram'
    ip.import_company_export(extension_csv((id_b, ''), (id_a, '')),
                             'leetcode_google-three-months_12012026.csv', catalog, store, state,
                             target, today, now)
    ip.import_company_export(extension_csv((id_a, ''), (id_b, '')),
                             'leetcode_google-six-months_12012026.csv', catalog, store, state,
                             target, today, now)
    signals = ip.company_priority_context(catalog, store, today)['signals']
    assert signals[id_a]['frequency_recency'] == pytest.approx(.9 / 2)
    assert signals[id_a]['companies'] == ['Google'] and len(signals[id_a]['evidence']) == 1
    assert signals[id_a]['evidence'][0]['frequency'] is None
    assert signals[id_a]['evidence'][0]['company_rank'] == 2
    updated = extension_csv((id_b, ''), (id_a, 'T'))
    ip.import_company_export(updated, 'leetcode_google-three-months_12012026 (1).csv', catalog,
                             store, state, target, today, now)
    assert ip.company_top(catalog, store, today, 'Google', 'last_3_months', 10)['total_questions'] == 1
    signals = ip.company_priority_context(catalog, store, today)['signals']
    assert signals[id_a]['evidence'][0]['window_label'] == 'last_6_months'
    assert signals[id_a]['frequency_recency'] == pytest.approx(.7)


def test_bad_extension_download_and_new_refresh_notice_preserve_saved_export(tmp_path, catalog, capsys):
    base = tmp_path / 'catalog.json'
    base.write_text(json.dumps(catalog))
    cli = ['--state', str(tmp_path / 'state.json'), '--catalog', str(base), '--date', '2026-12-01']
    path = tmp_path / 'leetcode_google-three-months_11302026.csv'
    path.write_bytes(extension_csv(('two-sum', '')))
    assert ip.main(cli + ['scan-company-exports', '--directory', str(tmp_path), '--notify']) == 0
    assert 'Google (1문제)' in capsys.readouterr().out
    path = tmp_path / 'leetcode_google-three-months_12012026.csv'
    path.write_bytes(extension_csv(('two-sum', 'T')))
    assert ip.main(cli + ['scan-company-exports', '--directory', str(tmp_path), '--notify']) == 0
    assert capsys.readouterr().out == '[SILENT]\n'
    assert ip.main(cli + ['company-evidence-status']) == 0
    summary = json.loads(capsys.readouterr().out)['exports']
    assert summary['latest_lists'][0]['exported_on'] == '2026-11-30'
    assert summary['scan_failures'] == [path.name]
    assert summary['settings']['refresh_days'] == 14


def test_extension_company_alias_and_settings(catalog):
    store = {'observations': {}, 'company_settings': {'companies': ['Meta', 'Zoox'], 'refresh_days': 7}}
    assert ip.company_export_filename('leetcode_facebook-thirty-days_12012026.csv', catalog, store,
                                      '2026-12-01') == ('Meta', 'last_30_days', '2026-12-01')
    assert ip.company_export_filename('leetcode_zoox-six-months_12012026.csv', catalog, store,
                                      '2026-12-01') == ('Zoox', 'last_6_months', '2026-12-01')
    with pytest.raises(ValueError):
        ip.company_export_filename('leetcode_google-three-months_12022026.csv', catalog, store, '2026-12-01')
    with pytest.raises(ValueError):
        ip.parse_company_export(extension_csv(('two-sum', ''), ('two-sum', 'T')))
