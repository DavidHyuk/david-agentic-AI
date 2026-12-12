#!/usr/bin/env python3
# __author__ = 'David Choi (bestshoot21@gmail.com)'
"""Select interview work and persist evidence-backed coding/design progress.

Standalone, standard-library CLI. Catalog defaults to the staged interview-prep
references; state defaults to $HERMES_HOME/data/interview/coach_state.json.
Coding plans are retry-safe daily assignments. System design is a gated weekly
interview with saved answers, follow-ups, rubric feedback, and delayed reference
solutions. Only explicit feedback advances either curriculum. CLI writes use a
lock and atomic replacement.
"""
from __future__ import annotations

import argparse
import csv
import io
from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

DIMENSIONS = ('requirements', 'architecture', 'trade_off', 'failure_mode')
TRACKS = ('coding', 'system_design')
DESIGN_CORE_DIMENSIONS = (
    'requirement_clarification', 'high_level_architecture', 'data_model',
    'api_design', 'scalability', 'reliability', 'failure_handling',
    'trade_off_reasoning', 'observability', 'communication',
)
DESIGN_TRACK_DIMENSIONS = {
    'general': (),
    'ml': ('ml_problem_formulation', 'data_strategy', 'model_choice',
           'evaluation', 'serving', 'monitoring'),
    'agent': ('agent_loop_design', 'tool_execution', 'context_management',
              'memory', 'retry_recovery', 'evaluation', 'safety_sandboxing',
              'cost_latency_awareness'),
}
DESIGN_TRACK_TARGETS = {'general': 0.40, 'ml': 0.25, 'agent': 0.35}
DESIGN_DIFFICULTIES = {
    1: 'Fundamentals', 2: 'Standard senior interview',
    3: 'Senior deep dive', 4: 'Staff-level trade-offs',
}
CODING_TARGET_MINUTES = 35
DIAGNOSTIC_ANCHOR = date(2026, 12, 5)
SETS_PER_COMPANY_DIAGNOSTIC = 2


def empty_state() -> dict:
    return {'version': 1, 'coding': [], 'system_design': [], 'assignments': {}}


def normalize_state(state: dict) -> dict:
    """Preserve old evidence while retiring pre-interview design assignments."""
    for assignment in state['assignments'].values():
        if (assignment.get('track') == 'system_design'
                and not assignment.get('completed')
                and 'phase' not in assignment):
            assignment['superseded'] = True
            assignment['superseded_reason'] = 'replaced by adaptive interview workflow'
    return state


def load_state(path: Path) -> dict:
    if not path.exists():
        return empty_state()
    state = json.loads(path.read_text())
    if (not isinstance(state, dict) or state.get('version') != 1 or
            any(not isinstance(state.get(k), list) for k in TRACKS) or
            not isinstance(state.get('assignments'), dict)):
        raise ValueError('Unsupported or malformed coach state; preserve it for recovery.')
    return normalize_state(state)


def save_state(path: Path, state: dict) -> None:
    """Replace state atomically; malformed existing JSON is never silently reset."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(state, handle, indent=2, ensure_ascii=False)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def review_days(independent: bool, hint_level: int, confidence: int,
                solution_viewed: bool = False) -> int:
    if solution_viewed or confidence <= 2 or hint_level == 3:
        return 2
    if hint_level >= 2 or confidence == 3:
        return 7
    if independent and confidence >= 4:
        return 21
    return 7


def latest_sessions(state: dict, track: str, today: str) -> dict:
    latest = {}
    for session in sorted(state[track], key=lambda s: s['date']):
        if session['date'] <= today and session.get('item_id'):
            latest[session['item_id']] = session
    return latest


def refresh_coding_review_dates(state: dict, today: str) -> list[dict]:
    """Shorten pending dates assigned by the former level-three hint rule."""
    changes = []
    for row in latest_sessions(state, 'coding', today).values():
        previous = row.get('next_review_date', '')
        if row.get('hint_level') != 3 or previous <= today:
            continue
        completed = date.fromisoformat(row['date'])
        if previous != (completed + timedelta(days=7)).isoformat():
            continue
        interval = review_days(row['independent'], row['hint_level'],
                               row['confidence'], row['solution_viewed'])
        due = (completed + timedelta(days=interval)).isoformat()
        row['next_review_date'] = due
        changes.append({'item_id': row['item_id'], 'previous_date': previous, 'next_review_date': due})
    return changes


def weakness(session: dict, track: str) -> tuple:
    if track == 'coding':
        days = review_days(session['independent'], session['hint_level'],
                           session['confidence'], session['solution_viewed'])
        return days, session['confidence'], -session['hint_level']
    return min(session['confidence'], *(session[d + '_score'] for d in DIMENSIONS)), session['confidence']


class NoCodingProblems(ValueError):
    """No unsolved, unskipped problem is available in the selected scope."""


def coding_completed_ids(state: dict, today: str) -> set:
    completed = {row['item_id'] for row in state['coding']
                 if row['date'] <= today and row.get('item_id')}
    completed.update(row.get('item_id', item_id)
                     for item_id, row in state.get('external_coding', {}).items()
                     if row['date'] <= today)
    return completed


def archived_coding_ids(catalog: dict) -> set:
    return {item['id'] for item in catalog.get('coding_archive', [])}


def coding_foundation_sequences(catalog: dict) -> dict:
    """Read ordered foundations and accept single-problem entries in older catalogs."""
    return {anchor: (steps,) if isinstance(steps, str) else tuple(steps)
            for anchor, steps in catalog.get('coding_foundations', {}).items()}


def coding_foundation_ids(catalog: dict) -> set:
    return {step for steps in coding_foundation_sequences(catalog).values() for step in steps}


def coding_foundation_requirements(catalog: dict, completed: set) -> dict:
    """Find the first unfinished introduction before each new exercise in a topic."""
    introductions = coding_foundation_sequences(catalog)
    pending_by_topic = {}
    requirements = {}
    for slot in catalog['coding_curriculum'] + catalog.get('coding_optional', []):
        slug, topic = slot.get('problem'), slot.get('pattern_block')
        if not slug or slug in completed:
            continue
        unfinished = [step for step in introductions.get(slug, ()) if step not in completed]
        if unfinished:
            first, *later = unfinished
            requirements.update(dict.fromkeys(later, first))
            pending_by_topic.setdefault(topic, first)
        if topic in pending_by_topic:
            requirements[slug] = pending_by_topic[topic]
    return requirements


def coding_problem_metadata(catalog: dict) -> list:
    extras = catalog.get('coding_practice_extras', [])
    extra_topics = {slug: group['topic'] for group in catalog.get('coding_practice_sets', [])
                    for slug in group['problems']}
    return (catalog.get('problems', []) + catalog.get('coding_archive', [])
            + catalog.get('coding_company_practice', [])
            + catalog.get('coding_daily_extras', [])
            + [{**item, 'pattern': extra_topics.get(item['id'], 'Additional Practice')} for item in extras])


def coding_assignments(state: dict, catalog: dict, today: str) -> list:
    unavailable = coding_completed_ids(state, today) | archived_coding_ids(catalog)
    return [row for row in state['assignments'].values()
            if row['track'] == 'coding' and row['date'] <= today
            and not row.get('completed') and not row.get('superseded')
            and row['item_id'] not in unavailable
            and row.get('session_type') != 'review' and not row.get('diagnostic')]


def active_coding_assignment(state: dict, catalog: dict, today: str) -> dict | None:
    blocked = coding_foundation_requirements(catalog, coding_completed_ids(state, today))
    rows = [row for row in coding_assignments(state, catalog, today)
            if (row['item_id'] not in blocked or row.get('chosen_problem'))
            and not row.get('skipped') and not row.get('paused')]
    return rows[-1] if rows else None


def coding_topics(catalog: dict, curriculum: str = 'coding_curriculum') -> list:
    return list(dict.fromkeys(slot['pattern_block'] for slot in
                             catalog.get(curriculum, []) if slot.get('problem') and slot.get('pattern_block')))


def coding_topic_by_item(catalog: dict) -> dict:
    topics = {slot['problem']: slot.get('pattern_block')
              for slot in catalog['coding_curriculum'] + catalog.get('coding_optional', [])
              if slot.get('problem')}
    foundations = {step: topics[anchor] for anchor, steps in coding_foundation_sequences(catalog).items()
                   for step in steps}
    return {**catalog.get('coding_variants', {}), **topics, **foundations}


def timed_independent(session: dict) -> bool:
    return session['independent'] and session['duration'] <= CODING_TARGET_MINUTES


def coding_daily_practice(state: dict, catalog: dict, today: str, seen: frozenset) -> dict | None:
    """Keep today's choices together and use cataloged matches for the same approach."""
    patterns = catalog.get('coding_daily_patterns', [])
    if not patterns:
        return None
    saved = state.get('coding_daily_practice', {})
    saved = saved if saved.get('date') == today else {}
    active = active_coding_assignment(state, catalog, today)
    anchor = saved.get('anchor') or (active or {}).get('item_id')
    if not anchor:
        try:
            anchor = select_item(state, catalog, 'coding', today, prefer_new=True)['item_id']
        except NoCodingProblems:
            return None
    pattern = next((row for row in patterns if anchor in row['problems']), None)
    if not pattern:
        return None
    completed = coding_completed_ids(state, today) | seen
    items = {row['id']: row for row in coding_problem_metadata(catalog)}
    members = [slug for slug in pattern['problems'] if slug in items]
    if len(members) < 3 or anchor not in members:
        return None
    slugs = saved.get('problems', [])
    if len(slugs) != 3 or len(set(slugs)) != 3 or anchor not in slugs or not set(slugs) <= set(members):
        companions = sorted((slug for slug in members if slug != anchor), key=lambda slug: slug in completed)
        selected = {anchor, *companions[:2]}
        slugs = [slug for slug in members if slug in selected]
    return {'date': today, 'anchor': anchor, 'name': pattern['name'],
            'problems': [{**{key: items[slug][key] for key in ('leetcode_id', 'name', 'difficulty')},
                          'item_id': slug, 'completed': slug in completed} for slug in slugs]}


def remember_coding_daily_practice(state: dict, practice: dict) -> None:
    state['coding_daily_practice'] = {'date': practice['date'], 'anchor': practice['anchor'],
                                     'problems': [row['item_id'] for row in practice['problems']]}


def has_weak_core_review(state: dict, catalog: dict, today: str) -> bool:
    eligible = core_practice_ids(catalog)
    return any(item_id in eligible and row['next_review_date'] <= today
               and weakness(row, 'coding')[0] <= 7
               for item_id, row in latest_sessions(state, 'coding', today).items())


def core_mastery(state: dict, catalog: dict, today: str) -> dict:
    """Compute mastery from scored evidence, keeping imported completion ungraded."""
    variants = catalog.get('coding_variants', {})
    topics = coding_topic_by_item(catalog)
    foundations = coding_foundation_ids(catalog)
    latest = latest_sessions(state, 'coding', today)
    mastery = {}
    for topic in coding_topics(catalog):
        attempts = [row for item_id, row in latest.items()
                    if topics.get(item_id) == topic and item_id not in foundations]
        independent = sum(row['independent'] for row in attempts)
        timed = sum(timed_independent(row) for row in attempts)
        transfer = sum(timed_independent(row) for row in attempts if row['item_id'] in variants)
        rate = independent / len(attempts) if attempts else None
        mastery[topic] = {
            'assessed_count': len(attempts), 'independent_rate': rate,
            'mean_hint_level': (sum(row['hint_level'] for row in attempts) / len(attempts)
                                if attempts else None),
            'timed_independent_count': timed, 'timed_variant_count': transfer,
            'mastered': rate is not None and rate >= .8 and timed >= 2 and transfer >= 1,
        }
    return mastery


def coding_navigation_snapshot(state: dict, catalog: dict, today: str,
                               seen: frozenset = frozenset()) -> dict:
    """Build a read-only topic inventory and permanent skip history."""
    completed = coding_completed_ids(state, today)
    introductions = coding_foundation_sequences(catalog)
    foundation_ids = coding_foundation_ids(catalog)
    blocked = coding_foundation_requirements(catalog, completed)
    assignments = coding_assignments(state, catalog, today)
    by_item = {row['item_id']: row for row in assignments}
    active = active_coding_assignment(state, catalog, today)
    if active:
        by_item[active['item_id']] = active
    extras = {item['id'] for item in catalog.get('coding_practice_extras', [])}
    items = {row['id']: row for row in coding_problem_metadata(catalog)}
    archived = archived_coding_ids(catalog)
    policy = catalog.get('coding_policy', {})
    labels = policy.get('topic_labels', {})
    weights = policy.get('core_review_weights', {})
    mastery = core_mastery(state, catalog, today)

    def problem_view(item_id):
        row = by_item.get(item_id, {})
        status = ('completed' if item_id in completed
                  else 'blocked' if item_id in blocked and not row.get('chosen_problem')
                  else 'skipped' if row.get('skipped') else 'paused' if row.get('paused')
                  else 'active' if row else 'upcoming')
        item = items.get(item_id, {})
        return {'item_id': item_id, 'name': item.get('name', item_id),
                'difficulty': item.get('difficulty', ''), 'status': status, 'assignment': row.get('id')}

    def inventory(curriculum):
        topics = {}
        for index, slot in enumerate(catalog.get(curriculum, [])):
            item_id = slot.get('problem')
            if not item_id:
                continue
            topic = slot['pattern_block']
            entry = topics.setdefault(topic, {
                'name': topic, 'label': labels.get(topic, topic), 'problems': [],
                'completed_count': 0, 'review_weight': weights.get(topic),
                'mastery': mastery.get(topic),
            })
            problem = {**problem_view(item_id), 'curriculum_slot': index}
            if item_id in introductions:
                problem['foundations'] = [problem_view(step) for step in introductions[item_id]]
            entry['problems'].append(problem)
            entry['completed_count'] += int(problem['status'] == 'completed')
        return list(topics.values())

    core = inventory('coding_curriculum')
    optional = inventory('coding_optional')
    variants = catalog.get('coding_variants', {})
    latest = latest_sessions(state, 'coding', today)
    practice_sets = []
    practice_progress = {}
    optional_tiers = {problem['item_id']: 'dp' if topic['name'] == 'Dynamic Programming' else 'optional'
                      for topic in optional for problem in topic['problems']}
    practice_totals = Counter()
    practice_completions = Counter()
    for group in catalog.get('coding_practice_sets', []):
        entries = []
        group_completed = 0
        for slug in group['problems']:
            practice = problem_view(slug)
            if practice['status'] in ('upcoming', 'blocked') and slug in seen:
                practice['status'] = 'accepted'
            kind = ('extra' if slug in extras else 'foundation' if slug in foundation_ids
                    else 'variant' if slug in variants else None)
            tier = kind or optional_tiers.get(slug, 'core')
            is_complete = practice['status'] in ('completed', 'accepted')
            practice_totals[tier] += 1
            practice_completions[tier] += is_complete
            group_completed += is_complete
            entries.append({**practice, 'leetcode_id': items[slug]['leetcode_id'], 'kind': kind, 'tier': tier,
                            'review_date': latest.get(slug, {}).get('next_review_date')})
        practice_sets.append({'id': group['id'], 'name': group['name'], 'topic': group['topic'],
                              'startable': group['topic'] in policy.get('phase_one_topics', []),
                              'interview_tip': group.get('interview_tip'),
                              'problems': entries, 'completed_count': group_completed})
    if practice_totals:
        practice_progress = {tier: {'completed': practice_completions[tier], 'total': total}
                             for tier, total in practice_totals.items()}
        practice_progress['overall'] = {'completed': sum(practice_completions.values()),
                                        'total': sum(practice_totals.values())}
    paused_variants = [{'assignment': row['id'], 'name': items[row['item_id']]['name']}
                       for row in by_item.values() if row['item_id'] in variants
                       and row.get('paused') and not row.get('skipped')]
    core_done = sum(topic['completed_count'] for topic in core)
    core_total = sum(len(topic['problems']) for topic in core)
    history = []
    for row in state['assignments'].values():
        if row.get('track') != 'coding' or row['date'] > today or not row.get('skip_dates'):
            continue
        history.append({'assignment': row['id'], 'item_id': row['item_id'],
                        'name': items.get(row['item_id'], {}).get('name', row['item_id']),
                        'difficulty': items.get(row['item_id'], {}).get('difficulty', ''),
                        'topic': row.get('pattern_block'), 'skip_dates': row['skip_dates'],
                        'diagnostic': bool(row.get('diagnostic')),
                        'status': ('completed' if row['item_id'] in completed else
                                   'archived' if row['item_id'] in archived else
                                   'blocked' if row['item_id'] in blocked and not row.get('chosen_problem') else
                                   'skipped' if row.get('skipped') else
                                   'paused' if row.get('paused') else 'active')})
    navigation = state.get('coding_navigation', {})
    company_check, _ = company_diagnostic_offer(state, catalog, today, seen)
    return {'topics': core, 'optional_topics': optional, 'practice_sets': practice_sets,
            'daily_practice': coding_daily_practice(state, catalog, today, seen),
            'practice_progress': practice_progress,
            'fixed_order_topics': policy.get('fixed_new_order', []),
            'core_completed': core_done, 'core_total': core_total,
            'foundation_total': len(foundation_ids),
            'foundation_completed': len(completed & foundation_ids),
            'optional_ready': bool(core_total and core_done == core_total
                                   and all(topic['mastered'] for topic in mastery.values())),
            'deferred_topics': policy.get('deferred', []),
            'variant_completed': len(completed.intersection(variants)),
            'paused_variants': paused_variants,
            'review_available': bool(completed & core_practice_ids(catalog)),
            'weak_review_due': has_weak_core_review(state, catalog, today),
            'diagnostic_available': bool(pending_diagnostic(state, catalog, today)
                                         or diagnostic_candidates(state, catalog, today, seen)),
            'company_diagnostic': company_check,
            'diagnostic_results': diagnostic_results(state, today),
            'skip_history': sorted(history, key=lambda row: row['skip_dates'][-1], reverse=True),
            'selected_topic': (coding_topic_by_item(catalog).get(active['item_id'], active.get('pattern_block')) if active
                               else navigation.get('topic')),
            'previous_topic': navigation.get('previous_topic'),
            'active_assignment': (active or {}).get('id'),
            'selected_review': navigation.get('selected_review'),
            'premium_priority': premium_priority_summary(state, catalog, today)}


def select_new_coding(state: dict, catalog: dict, today: str, topic: str | None = None, *,
                      follow_prerequisites: bool = False) -> dict:
    completed = coding_completed_ids(state, today)
    foundations = coding_foundation_requirements(catalog, completed)
    skipped = {row['item_id'] for row in coding_assignments(state, catalog, today) if row.get('skipped')}
    optional = topic in coding_topics(catalog, 'coding_optional')
    curriculum = catalog['coding_optional'] if optional else catalog['coding_curriculum']
    remaining = [(index, slot) for index, slot in enumerate(curriculum)
                 if slot.get('problem') and slot['problem'] not in completed | skipped
                 and foundations.get(slot['problem']) not in skipped
                 and (topic is None or slot['pattern_block'] == topic)]
    if not remaining:
        raise NoCodingProblems('새 문제가 없습니다. 다른 주제나 스킵 기록에서 문제를 선택하세요.')
    index, slot = remaining[0]
    if slot['problem'] in foundations:
        return {'item_id': foundations[slot['problem']], 'pattern_block': slot['pattern_block'],
                'curriculum_slot': None, 'session_type': 'new', 'foundation': True,
                'reason': 'foundation before curriculum practice'}
    by_id = {row['id']: row for row in catalog['problems']}
    topic_ids = {row['problem'] for row in curriculum
                 if row.get('problem') and row.get('pattern_block') == topic}

    def missing_for(item_id):
        return [item for item in by_id[item_id]['prerequisites']
                if item not in completed | skipped
                and (follow_prerequisites or topic is None or item in topic_ids)]

    priority = {}
    block = slot.get('pattern_block')
    if not optional and block and priority_enabled(catalog, (row['problem'] for _, row in remaining)):
        # Keep introductions ahead of Medium and respect ready prerequisites.
        difficulty = by_id[slot['problem']]['difficulty']
        fixed_order = block in catalog.get('coding_policy', {}).get('fixed_new_order', [])
        ready = [(i, row) for i, row in remaining if row.get('pattern_block') == block
                 and (not fixed_order or i == index)
                 and row['problem'] not in foundations
                 and by_id[row['problem']]['difficulty'] == difficulty and not missing_for(row['problem'])]
        if ready and priority_enabled(catalog, (row['problem'] for _, row in ready)):
            mastery = core_mastery(state, catalog, today)[block]
            need = topic_learner_need(mastery)
            scored = [(priority_score(catalog, by_id[row['problem']], block, need,
                                      coding_level_fit(by_id[row['problem']], mastery)), i, row)
                      for i, row in ready]
            details, index, slot = max(scored, key=lambda entry: (entry[0]['score'], -entry[1]))
            priority = {'priority': details}
    item_id = slot['problem']
    missing = missing_for(item_id)
    if missing:
        return {'item_id': missing[0], 'reason': 'prerequisite practice',
                'curriculum_slot': None, 'session_type': 'new'}
    return {'item_id': item_id, 'reason': 'next new curriculum item',
            'curriculum_slot': None if optional else index, 'session_type': 'new', **priority}


def coding_navigation_action(state: dict, catalog: dict, today: str, action: str,
                             expected_assignment: str | None, *, assignment_id: str | None = None,
                             topic: str | None = None, problem: str | None = None,
                             seen: frozenset = frozenset()) -> dict:
    """Skip/resume/switch under the CLI lock, guarding stale browser actions."""
    date.fromisoformat(today)
    active = active_coding_assignment(state, catalog, today)
    if (active or {}).get('id') != expected_assignment:
        raise ValueError('현재 문제가 바뀌었습니다. 새로고침 후 다시 선택하세요.')
    if action == 'current':
        state.get('coding_navigation', {}).pop('selected_review', None)
        return {'assignment': active}
    daily = None
    if action == 'daily':
        daily = coding_daily_practice(state, catalog, today, seen)
        if not daily or not any(row['item_id'] == problem for row in daily['problems']):
            raise ValueError('오늘 묶음이 바뀌었습니다. 새로고침 후 다시 선택하세요.')
        action = 'problem'
    if action not in ('skip', 'resume', 'topic', 'foundation', 'problem'):
        raise ValueError('Unknown coding navigation action.')
    completed = coding_completed_ids(state, today)
    blocked = coding_foundation_requirements(catalog, completed)
    topics = coding_topic_by_item(catalog)
    assignments = coding_assignments(state, catalog, today)
    target = None
    selection = None
    if action == 'skip':
        diagnostic = state['assignments'].get(assignment_id, {})
        if diagnostic.get('diagnostic'):
            if diagnostic['date'] > today or diagnostic['completed'] or diagnostic.get('skipped'):
                raise ValueError('현재 열린 진단 문제만 제외할 수 있습니다.')
            diagnostic['skipped'] = True
            diagnostic.setdefault('skip_dates', []).append(today)
            return {'assignment': active}
        if not active or assignment_id != active['id']:
            raise ValueError('현재 미완료 새 문제만 스킵할 수 있습니다.')
    elif action == 'resume':
        target = next((row for row in assignments if row['id'] == assignment_id), None)
        if not target or not (target.get('skipped') or target.get('paused') or target is active):
            raise ValueError('이어갈 수 있는 미완료 문제를 선택하세요.')
        if target['item_id'] in blocked and not target.get('chosen_problem'):
            raise ValueError('이 문제 앞에 있는 기초 연습을 먼저 완료하세요.')
        topic = topics.get(target['item_id'])
    elif action == 'foundation':
        if problem not in coding_foundation_ids(catalog) or problem in completed:
            raise ValueError('미완료 기초 문제를 선택하세요.')
        if problem in blocked:
            raise ValueError('이 문제 앞에 있는 기초 연습을 먼저 완료하세요.')
        topic = topics[problem]
        target = next((row for row in reversed(assignments) if row['item_id'] == problem), None)
        selection = {'item_id': problem, 'pattern_block': topic, 'curriculum_slot': None,
                     'session_type': 'new', 'foundation': True, 'reason': 'chosen foundation'}
    elif action == 'problem':
        if not daily and not any(item['id'] == problem for item in
                   catalog['problems'] + catalog.get('coding_practice_extras', [])):
            raise ValueError('커리큘럼에 있는 문제를 선택하세요.')
        target = next((row for row in reversed(assignments) if row['item_id'] == problem), None)
        item = next(row for row in coding_problem_metadata(catalog) if row['id'] == problem)
        topic = topics.get(problem)
        if target is None and problem in completed | seen:
            review = plan(state, catalog, 'coding', today, coding_selection={
                'item_id': problem, 'curriculum_slot': None, 'session_type': 'review',
                'reason': 'chosen curriculum review', 'pattern_block': topic or item['pattern'],
            })
            state.setdefault('coding_navigation', {})['selected_review'] = review['id']
            if daily:
                remember_coding_daily_practice(state, daily)
            return {'assignment': review}
        if target:
            target['chosen_problem'] = True
        else:
            slot = next((index for index, row in enumerate(catalog['coding_curriculum'])
                         if row.get('problem') == problem), None)
            selection = {'item_id': problem, 'pattern_block': topic or item['pattern'],
                         'curriculum_slot': slot, 'session_type': 'new', 'chosen_problem': True,
                         'reason': 'chosen curriculum problem',
                         **({'foundation': True} if problem in coding_foundation_ids(catalog) else {}),
                         **({'variant': True} if problem in catalog.get('coding_variants', {}) else {})}
    elif topic not in coding_topics(catalog) + coding_topics(catalog, 'coding_optional'):
        raise ValueError('알 수 없는 문제 주제입니다.')
    navigation = state.setdefault('coding_navigation', {})
    if daily:
        remember_coding_daily_practice(state, daily)
    elif action == 'problem' and problem not in state.get('coding_daily_practice', {}).get('problems', []):
        state.pop('coding_daily_practice', None)
    navigation.pop('selected_review', None)
    previous_topic = navigation.get('topic')
    if active and not daily:
        previous_topic = topics.get(active['item_id']) or previous_topic
    if action == 'skip':
        navigation['topic'] = previous_topic
        for row in coding_assignments(state, catalog, today):
            if row['item_id'] == active['item_id']:
                row['skipped'] = True
        active.setdefault('skip_dates', []).append(today)
    else:
        topic = previous_topic if daily else topic or previous_topic
        if previous_topic and previous_topic != topic:
            navigation['previous_topic'] = previous_topic
        navigation['topic'] = topic
        if action == 'topic':
            matches = [row for row in assignments
                       if topics.get(row['item_id']) == topic and row['item_id'] not in blocked
                       and not row.get('skipped') and row['item_id'] not in catalog.get('coding_variants', {})]
            target = matches[-1] if matches else None
    for row in coding_assignments(state, catalog, today):
        if not row.get('skipped'):
            row['paused'] = True
    if target:
        for row in coding_assignments(state, catalog, today):
            if row['item_id'] == target['item_id']:
                row['skipped'] = False
                row['paused'] = True
        target['skipped'] = False
        target['paused'] = False
        return {'assignment': target}
    try:
        # A topic click stays in that topic even if all its problems are skipped.
        if action == 'topic':
            selection = select_new_coding(state, catalog, today, topic)
        result = plan(state, catalog, 'coding', today, next_assignment=True,
                      coding_selection=selection, seen=seen)
    except NoCodingProblems:
        result = None
    return {'assignment': result}


def import_coding_history(state: dict, catalog: dict, today: str, payload: dict,
                          snapshot: dict, chat: dict, project: dict) -> dict:
    """Import owner-selected learning with cached chat and actual Accepted proof.

    Completion advances known curriculum items; unknown feedback never enters
    confidence, timing, mastery or review statistics. Validate the entire batch
    before modifying state. Repeated identical imports are no-ops.
    """
    date.fromisoformat(today)
    chat_id = payload['chat_id']
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', chat_id):
        raise ValueError('Invalid conversation ID.')
    member = next((row for row in project.get('conversations', [])
                   if row.get('id') == chat_id), None)
    url = urlsplit(chat.get('url', ''))
    if (not member or chat.get('id') != chat_id or member.get('url') != chat.get('url')
            or url.scheme != 'https' or url.netloc != 'chatgpt.com'
            or not url.path.startswith('/g/' + project['id'] + '/')
            or not url.path.endswith('/c/' + chat_id) or url.query or url.fragment):
        raise ValueError('Conversation is outside the selected cached project.')
    if snapshot.get('version') != 1 or not isinstance(payload.get('entries'), list) or not payload['entries']:
        raise ValueError('A nonempty import and versioned LeetCode snapshot are required.')
    items = {item['id']: item for item in coding_problem_metadata(catalog)}
    slots = {row['problem']: index for index, row in enumerate(catalog['coding_curriculum'])
             if row.get('problem')}
    existing = state.get('external_coding', {})
    records = {}
    for entry in payload['entries']:
        slug = entry['slug']
        if not isinstance(slug, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug) or slug in records:
            raise ValueError('Problem slugs must be valid and unique.')
        proof = next((row for row in snapshot.get('recent_accepted', [])
                      if row.get('slug') == slug and row.get('accepted_at') == entry['accepted_at']), None)
        if not proof:
            raise ValueError('No matching saved LeetCode Accepted evidence.')
        accepted = datetime.fromisoformat(proof['accepted_at'])
        if accepted.tzinfo is None:
            raise ValueError('Accepted timestamp needs a timezone.')
        completed_date = accepted.astimezone(ZoneInfo('America/Los_Angeles')).date().isoformat()
        if completed_date > today:
            raise ValueError('Completion cannot be in the future.')
        indices = entry['message_indices']
        if (not isinstance(indices, list) or not indices or len(indices) != len(set(indices))
                or any(type(index) is not int or not 0 <= index < len(chat['messages']) for index in indices)):
            raise ValueError('Select valid unique source message indices.')
        messages = []
        for index in indices:
            message = chat['messages'][index]
            if message.get('role') not in ('user', 'assistant') or not message.get('text', '').strip():
                raise ValueError('Only observed user/assistant messages are valid sources.')
            messages.append({'index': index, 'role': message['role'], 'text': message['text']})
        if not any(message['role'] == 'user' for message in messages):
            raise ValueError('Learning needs the learner\'s actual conversation context.')
        for key in ('lesson', 'hint_notes'):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise ValueError('Record the observed lesson and hint notes.')
        item = items.get(slug, {})
        record = {'item_id': slug, 'problem': proof['title'], 'date': completed_date,
                  'accepted_at': proof['accepted_at'], 'curriculum_slot': slots.get(slug),
                  'pattern': item.get('pattern', ''), 'lesson': entry['lesson'].strip(),
                  'hint_notes': entry['hint_notes'].strip(), 'assessment_pending': True,
                  'source': {'chat_id': chat_id, 'title': chat['title'], 'url': chat['url'],
                             'messages': messages, 'completion': 'leetcode_accepted'}}
        if slug in existing:
            # The original ordinal belongs to the catalog in use at import time.
            record['curriculum_slot'] = existing[slug].get('curriculum_slot')
            record['pattern'] = existing[slug].get('pattern', '')
            if existing[slug] != record:
                raise ValueError('Conflicting imported learning; preserve the original for reconciliation.')
        records[slug] = record
    added = sum(slug not in existing for slug in records)
    state.setdefault('external_coding', {}).update(records)
    for assignment in state['assignments'].values():
        record = records.get(assignment.get('item_id'))
        if (record and assignment['track'] == 'coding' and not assignment['completed']
                and assignment.get('session_type') != 'review' and assignment['date'] <= today):
            assignment['completed'] = True
            assignment['external_completion'] = {
                'source': 'leetcode_accepted', 'accepted_at': record['accepted_at'],
                'assessment_pending': True}
    return {'imported': added, 'unchanged': len(records) - added, 'problems': list(records)}


def design_score_dimensions(track: str) -> tuple[str, ...]:
    if track not in DESIGN_TRACK_DIMENSIONS:
        raise ValueError(f'Unknown system-design track: {track}')
    return DESIGN_CORE_DIMENSIONS + DESIGN_TRACK_DIMENSIONS[track]


def design_difficulty(state: dict, today: str) -> int:
    """Advance only on repeated strong evidence; regress after a weak session."""
    completed = [row for row in state['system_design'] if row['date'] <= today]
    recent = sorted(completed, key=lambda row: row['date'])[-3:]
    if not recent:
        return 2
    levels = [int(row.get('difficulty_level', 2)) for row in recent]
    scores = [float(row.get('overall_score', 0)) for row in recent
              if row.get('overall_score') is not None]
    current = levels[-1]
    if scores and scores[-1] < 2.75:
        return max(1, current - 1)
    if len(scores) >= 2 and all(score >= 4.0 for score in scores[-2:]):
        return min(4, current + 1)
    return current


def recurring_design_weaknesses(state: dict, today: str) -> Counter:
    weaknesses = Counter()
    for row in state['system_design']:
        if row['date'] > today:
            continue
        for value in row.get('weaknesses', []):
            weaknesses[str(value).strip().lower()] += 1
        for value in row.get('recommended_review_topics', []):
            weaknesses[str(value).strip().lower()] += 1
        for name, score in row.get('scores', {}).items():
            if score <= 2:
                weaknesses[name.replace('_', ' ')] += 1
    return weaknesses


def design_progress(state: dict, catalog: dict, today: str) -> dict:
    completed = [row for row in state['system_design'] if row['date'] <= today]
    track_counts = Counter(row.get('design_track', 'general') for row in completed)
    score_totals = Counter()
    score_counts = Counter()
    for row in completed:
        for name, score in row.get('scores', {}).items():
            score_totals[name] += score
            score_counts[name] += 1
    averages = {name: round(score_totals[name] / score_counts[name], 2)
                for name in score_totals}
    recent_scores = [row.get('overall_score') for row in completed[-4:]
                     if row.get('overall_score') is not None]
    return {
        'sessions_completed': len(completed),
        'track_counts': dict(track_counts),
        'target_mix': DESIGN_TRACK_TARGETS,
        'current_difficulty_level': design_difficulty(state, today),
        'current_difficulty': DESIGN_DIFFICULTIES[design_difficulty(state, today)],
        'recent_average': (round(sum(recent_scores) / len(recent_scores), 2)
                           if recent_scores else None),
        'dimension_averages': averages,
        'recurring_weaknesses': recurring_design_weaknesses(state, today).most_common(8),
    }


def select_design_problem(state: dict, catalog: dict, today: str) -> dict:
    """Select deterministically from balance, weakness overlap, and demonstrated level."""
    items = catalog['system_design']
    completed = [row for row in state['system_design'] if row['date'] <= today]
    used = {row['item_id'] for row in completed}
    candidates = [item for item in items if item['id'] not in used]
    if not candidates:
        recent_ids = {row['item_id'] for row in completed[-3:]}
        candidates = [item for item in items if item['id'] not in recent_ids] or items
    difficulty = design_difficulty(state, today)
    same_level = [item for item in candidates if item['difficulty_level'] == difficulty]
    if same_level:
        candidates = same_level

    track_counts = Counter(row.get('design_track', 'general') for row in completed)
    next_total = len(completed) + 1
    weakness_counts = recurring_design_weaknesses(state, today)

    def rank(item: dict) -> tuple:
        track = item['track']
        balance_deficit = DESIGN_TRACK_TARGETS[track] * next_total - track_counts[track]
        topic_match = sum(weakness_counts.get(topic.lower(), 0)
                          for topic in item.get('topics', []))
        # Prefer a different scenario sharing a weak concept, then restore mix.
        return (topic_match, round(balance_deficit, 4), -item['recommended_order'])

    return max(candidates, key=rank)


def active_design_assignment(state: dict, today: str) -> dict | None:
    active = [assignment for assignment in state['assignments'].values()
              if assignment.get('track') == 'system_design'
              and assignment['date'] <= today
              and not assignment.get('completed')
              and not assignment.get('superseded')
              and assignment.get('session_type') == 'new']
    return sorted(active, key=lambda assignment: (assignment['date'], assignment['id']))[-1] if active else None


def plan_design(state: dict, catalog: dict, today: str) -> dict:
    """Return the sole active weekly interview, never opening a second one."""
    date.fromisoformat(today)
    active = active_design_assignment(state, today)
    if active:
        return active
    week = date.fromisoformat(today).isocalendar()[:2]
    same_week = [assignment for assignment in state['assignments'].values()
                 if assignment.get('track') == 'system_design'
                 and date.fromisoformat(assignment['date']).isocalendar()[:2] == week
                 and not assignment.get('superseded')
                 and assignment.get('session_type') == 'new']
    if same_week:
        return sorted(same_week, key=lambda assignment: assignment['id'])[-1]
    item = select_design_problem(state, catalog, today)
    assignment_id = f'system_design:{today}'
    sequence = 2
    while assignment_id in state['assignments']:
        assignment_id = f'system_design:{today}:{sequence}'
        sequence += 1
    assignment = {
        'id': assignment_id, 'track': 'system_design', 'date': today,
        'completed': False, 'superseded': False, 'item_id': item['id'],
        'reason': 'adaptive weekly selection', 'curriculum_slot': None,
        'session_type': 'new', 'design_track': item['track'],
        'difficulty_level': item['difficulty_level'],
        'topics': item['topics'], 'phase': 'problem', 'answer': '',
        'followups': [], 'feedback': None, 'solution_viewed': False,
    }
    state['assignments'][assignment_id] = assignment
    return assignment


def _design_assignment(state: dict, assignment_id: str) -> dict:
    assignment = state['assignments'].get(assignment_id)
    if not assignment or assignment.get('track') != 'system_design':
        raise ValueError('Unknown system-design assignment.')
    return assignment


def record_design_answer(state: dict, assignment_id: str, answer: str) -> dict:
    assignment = _design_assignment(state, assignment_id)
    if assignment.get('completed'):
        raise ValueError('This interview already has feedback.')
    answer = answer.strip()
    if not answer:
        raise ValueError('Answer must not be empty.')
    if assignment.get('answer') and assignment['answer'] != answer:
        raise ValueError('An answer is already saved; append through a follow-up instead.')
    assignment['answer'] = answer
    assignment['phase'] = 'followup'
    return assignment


def record_design_followup(state: dict, assignment_id: str, question: str,
                           answer: str = '') -> dict:
    assignment = _design_assignment(state, assignment_id)
    if not assignment.get('answer'):
        raise ValueError('Save the proposed design before interviewer follow-ups.')
    if assignment.get('completed'):
        raise ValueError('This interview already has feedback.')
    question = question.strip()
    answer = answer.strip()
    if not question:
        raise ValueError('Follow-up question must not be empty.')
    row = {'question': question, 'answer': answer}
    if (assignment['followups'] and assignment['followups'][-1]['question'] == question
            and not assignment['followups'][-1]['answer']):
        assignment['followups'][-1]['answer'] = answer
    elif not assignment['followups'] or assignment['followups'][-1] != row:
        assignment['followups'].append(row)
    return assignment


def record_design_evaluation(state: dict, catalog: dict, assignment_id: str,
                             today: str, duration: int, evaluation: dict) -> dict:
    assignment = _design_assignment(state, assignment_id)
    date.fromisoformat(today)
    if today < assignment['date']:
        raise ValueError('Completion cannot precede the assignment date.')
    if not assignment.get('answer'):
        raise ValueError('Feedback requires a saved proposed design.')
    if not any(row.get('answer') for row in assignment.get('followups', [])):
        raise ValueError('Feedback requires at least one answered interviewer follow-up.')
    _integer(duration, 'duration in minutes', 1, 180)
    item = next(item for item in catalog['system_design']
                if item['id'] == assignment['item_id'])
    expected = design_score_dimensions(item['track'])
    scores = evaluation.get('scores')
    if not isinstance(scores, dict) or set(scores) != set(expected):
        raise ValueError('Evaluation scores must contain exactly the rubric dimensions for this track.')
    for name in expected:
        _integer(scores[name], name + ' score', 1, 5)
    for key in ('strengths', 'weaknesses', 'mistakes', 'recommended_review_topics'):
        values = evaluation.get(key)
        if not isinstance(values, list) or not all(isinstance(value, str) and value.strip()
                                                   for value in values):
            raise ValueError(f'{key} must be a list of non-empty strings.')
    top = evaluation.get('top_3_improvements')
    if not isinstance(top, list) or len(top) != 3 or not all(
            isinstance(value, str) and value.strip() for value in top):
        raise ValueError('top_3_improvements must contain exactly three items.')
    strongest = evaluation.get('strongest_area')
    weakest = evaluation.get('weakest_area')
    if strongest not in expected or weakest not in expected:
        raise ValueError('strongest_area and weakest_area must name scored rubric dimensions.')
    overall = round(sum(scores.values()) / len(scores), 2)
    row = {
        'id': assignment_id, 'date': today, 'item_id': item['id'],
        'topic': item['name'], 'design_track': item['track'],
        'difficulty_level': assignment['difficulty_level'],
        'difficulty': DESIGN_DIFFICULTIES[assignment['difficulty_level']],
        'topics': item['topics'], 'duration': duration,
        'answer': assignment['answer'], 'followups': assignment['followups'],
        'scores': scores, 'overall_score': overall,
        'strongest_area': strongest, 'weakest_area': weakest,
        'strengths': evaluation['strengths'], 'weaknesses': evaluation['weaknesses'],
        'mistakes': evaluation['mistakes'],
        'top_3_improvements': top,
        'recommended_review_topics': evaluation['recommended_review_topics'],
        'session_type': 'new', 'curriculum_slot': None,
    }
    minimum = min(scores.values())
    interval = 2 if minimum <= 2 else 7 if minimum == 3 else 21
    row['next_review_date'] = (date.fromisoformat(today) + timedelta(days=interval)).isoformat()
    existing = next((current for current in state['system_design']
                     if current['id'] == assignment_id), None)
    if existing:
        if existing != row:
            raise ValueError('This assignment is already logged with different feedback.')
        return existing
    state['system_design'].append(row)
    assignment['feedback'] = evaluation
    assignment['overall_score'] = overall
    assignment['phase'] = 'feedback'
    assignment['completed'] = True
    return row


def reveal_design_solution(state: dict, catalog: dict, assignment_id: str) -> dict:
    assignment = _design_assignment(state, assignment_id)
    if not assignment.get('completed') or not assignment.get('feedback'):
        raise ValueError('Reference solution unlocks only after feedback is saved.')
    item = next(item for item in catalog['system_design']
                if item['id'] == assignment['item_id'])
    assignment['solution_viewed'] = True
    assignment['phase'] = 'solution'
    return {'assignment': assignment_id, 'problem': item['name'],
            'reference_solution': item['reference_solution']}


def design_review_exercise(state: dict, today: str) -> dict:
    weaknesses = recurring_design_weaknesses(state, today)
    focus = weaknesses.most_common(1)[0][0] if weaknesses else 'trade-off reasoning'
    return {
        'focus': focus,
        'exercise': (f'In 10 minutes, revisit {focus}. State one concrete design choice, '
                     'one rejected alternative, one failure scenario, and one observable signal.'),
        'counts_as_weekly_problem': False,
    }


def core_practice_ids(catalog: dict) -> set:
    core = {slot['problem'] for slot in catalog['coding_curriculum'] if slot.get('problem')}
    foundations = {step for anchor, steps in coding_foundation_sequences(catalog).items()
                   if anchor in core for step in steps}
    return core | foundations | catalog.get('coding_variants', {}).keys()


COMPANY_FIELDS = (
    'problem_id', 'problem_url', 'title', 'difficulty', 'algorithm_tags',
    'company', 'frequency', 'frequency_unit', 'window', 'window_label', 'collected_at',
)
WINDOW_LABELS = {
    '30 days': 'last_30_days', 'last 30 days': 'last_30_days',
    '3 months': 'last_3_months', 'last 3 months': 'last_3_months', '0-3 months': 'last_3_months',
    '6 months': 'last_6_months', 'last 6 months': 'last_6_months', '0-6 months': 'last_6_months',
    '6-12 months': '6_to_12_months', 'older than 6 months': 'older_than_6_months',
    'all time': 'all_time',
}


def company_policy(catalog: dict) -> dict:
    return catalog.get('coding_policy', {}).get('priority', {})


def validate_priority_weights(values: dict, defaults: dict) -> dict:
    if (not isinstance(values, dict) or values.keys() != defaults.keys()
            or any(type(weight) is not int or weight < 0 for weight in values.values())
            or sum(values.values()) != 100):
        raise ValueError('추천 가중치는 다섯 항목의 0 이상 정수이며 합계가 100이어야 합니다.')
    return values


def load_company_store(path: Path, policy: dict) -> dict:
    if not path.exists():
        return {'version': 1, 'observations': {}}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('observations'), dict):
        raise ValueError('Premium 데이터 파일을 읽을 수 없습니다. 기존 파일을 보존합니다.')
    if 'weights' in data:
        validate_priority_weights(data['weights'], policy['weights'])
    if 'company_settings' in data:
        validate_company_settings(data['company_settings'])
    if not isinstance(data.get('exports', {}), dict):
        raise ValueError('Premium Export 기록을 읽을 수 없습니다.')
    return data


def evidence_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return (parsed if parsed.tzinfo else parsed.replace(
        tzinfo=ZoneInfo('America/Los_Angeles'))).astimezone(timezone.utc)


def company_observations(text: str, catalog: dict, now: datetime) -> list:
    """Validate owner-transcribed metadata. No browser session or network is used."""
    policy = company_policy(catalog)
    items = coding_problem_metadata(catalog)
    by_id = {str(item['leetcode_id']): item for item in items}
    by_url = {item['leetcode_url']: item for item in items}
    names = {name.casefold(): name for name in policy['companies']} | policy['company_aliases']
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')), strict=True)
    fields = reader.fieldnames or []
    required = {'company', 'window', 'collected_at'}
    if (not required <= set(fields) or not {'problem_id', 'problem_url'} & set(fields)
            or len(set(fields)) != len(fields) or not set(fields) <= set(COMPANY_FIELDS)):
        raise ValueError('CSV 헤더에 company, window, collected_at, problem_id 또는 problem_url을 넣으세요.')
    observations = []
    for entry in reader:
        try:
            if None in entry:
                raise ValueError('열 수가 헤더와 다릅니다.')
            row = {key: (value or '').strip() for key, value in entry.items()}
            url = row.get('problem_url', '')
            if url:
                parsed = urlsplit(url)
                if (parsed.scheme != 'https' or parsed.netloc != 'leetcode.com'
                        or not re.fullmatch(r'/problems/[a-z0-9-]+/?(?:description/?)?', parsed.path)):
                    raise ValueError('LeetCode 문제 URL을 입력하세요.')
                url = f"https://leetcode.com/problems/{parsed.path.split('/')[2]}/"
            problem_id = row.get('problem_id', '')
            if problem_id and not re.fullmatch(r'[1-9][0-9]{0,7}', problem_id):
                raise ValueError('문제 ID는 양의 정수여야 합니다.')
            known = by_id.get(problem_id) or by_url.get(url)
            if known:
                if ((problem_id and problem_id != str(known['leetcode_id']))
                        or (url and url != known['leetcode_url'])):
                    raise ValueError('문제 ID와 URL이 일치하지 않습니다.')
                problem_id, url = str(known['leetcode_id']), known['leetcode_url']
            title = row.get('title') or (known or {}).get('name')
            difficulty = row.get('difficulty') or (known or {}).get('difficulty')
            if (not (problem_id and url and title) or len(title) > 200
                    or difficulty not in ('Easy', 'Medium', 'Hard')
                    or (known and difficulty != known['difficulty'])):
                raise ValueError('문제 ID, URL, 제목 및 표시된 난이도를 확인하세요.')
            tags = list(dict.fromkeys(t.strip() for t in row.get('algorithm_tags', '').split('|') if t.strip()))
            company = ' '.join(row['company'].split())
            if (not company or len(company) > 80 or '://' in company or len(tags) > 30
                    or any(len(tag) > 80 or not tag.isprintable() for tag in tags)
                    or not title.isprintable()):
                raise ValueError('회사명, 제목 또는 알고리즘 태그가 올바르지 않습니다.')
            company = names.get(company.casefold(), company)
            shown = row.get('window_label') or row['window']
            token = row['window'].casefold().replace('–', '-').replace('—', '-')
            window = WINDOW_LABELS.get(token, token if token in policy['windows'] else 'unknown')
            if not shown or len(shown) > 80 or not shown.isprintable():
                raise ValueError('출제 기간 표시를 입력하세요.')
            value, unit = row.get('frequency', ''), row.get('frequency_unit', '')
            if not value:
                if unit:
                    raise ValueError('빈도가 없으면 단위도 비워 두세요.')
                frequency = None
            else:
                match = re.fullmatch(r'[0-9]{1,9}(?:\.[0-9]{1,6})?', value)
                if not match or unit not in ('reports', 'score', 'rank'):
                    raise ValueError('관측한 숫자와 단위 reports, score 또는 rank를 입력하세요.')
                frequency = float(value)
                if (unit == 'score' and frequency > 100
                        or unit != 'score' and not frequency.is_integer()
                        or unit == 'rank' and frequency < 1):
                    raise ValueError('빈도 값이 단위 범위를 벗어났습니다.')
            if not re.match(r'^\d{4}-\d\d-\d\d[T ]\d\d:\d\d', row['collected_at']):
                raise ValueError('수집 시점을 날짜와 시각(ISO 8601)으로 입력하세요.')
            try:
                collected = evidence_datetime(row['collected_at'])
            except ValueError:
                raise ValueError('수집 시점을 날짜와 시각(ISO 8601)으로 입력하세요.') from None
            if collected > now:
                raise ValueError('미래의 수집 시점은 사용할 수 없습니다.')
            observations.append({'problem_id': int(problem_id), 'problem_url': url, 'title': title,
                                 'difficulty': difficulty, 'algorithm_tags': tags, 'company': company,
                                 'frequency': frequency, 'frequency_unit': unit, 'window': window,
                                 'window_label': shown, 'collected_at': collected.isoformat()})
        except ValueError as exc:
            raise ValueError(f'CSV {reader.line_num}행 · {exc}') from None
        if len(observations) > 10000:
            raise ValueError('한 번에 최대 10,000행을 가져올 수 있습니다.')
    if not observations:
        raise ValueError('가져올 관측 데이터가 없습니다.')
    return observations


def merge_company_observations(store: dict, observations: list) -> dict:
    """Merge atomically by observation identity and reject conflicting retries."""
    combined = dict(store['observations'])
    new_count = 0
    for row in observations:
        key = json.dumps((row['problem_id'], row['company'].casefold(),
                          row['window'], row['window_label'].casefold() if row['window'] == 'unknown' else '',
                          row['collected_at']), separators=(',', ':'), ensure_ascii=False)
        previous = combined.get(key)
        if previous is not None and previous != row:
            raise ValueError('같은 문제·회사·기간·수집 시점의 값이 충돌합니다.')
        if previous is None:
            combined[key] = row
            new_count += 1
    if len(combined) > 100_000:
        raise ValueError('저장 가능한 관측 레코드 수를 초과했습니다.')
    store['observations'] = combined
    return {'added': new_count, 'unchanged': len(observations) - new_count}


EXPORT_WINDOWS = {'thirty-days': 'last_30_days', 'three-months': 'last_3_months',
                  'six-months': 'last_6_months'}
EXPORT_FILENAME = re.compile(
    r'leetcode_([a-z0-9-]+)-(thirty-days|three-months|six-months)_([0-9]{8})(?: \([1-9][0-9]*\))?\.csv')
EXPORT_SOURCE = 'leetcode_company_lists_exporter'
EXPORT_LIMIT = 2_000_000


def company_settings(catalog: dict, store: dict) -> dict:
    policy = company_policy(catalog)
    return {'companies': store.get('company_settings', {}).get('companies', policy['companies']),
            'refresh_days': store.get('company_settings', {}).get('refresh_days', policy.get('refresh_days', 14))}


def validate_company_settings(data: dict) -> dict:
    if not isinstance(data, dict) or set(data) != {'companies', 'refresh_days'}:
        raise ValueError('회사 목록과 갱신 간격이 필요합니다.')
    companies, days = data['companies'], data['refresh_days']
    if (not isinstance(companies, list) or not 1 <= len(companies) <= 100
            or any(not isinstance(name, str) or not re.fullmatch(r'[\w][\w .&+-]{0,79}', name)
                   or not name.strip() for name in companies)
            or len({name.casefold() for name in companies}) != len(companies)
            or type(days) is not int or not 1 <= days <= 365):
        raise ValueError('회사명은 중복 없이 입력하고 갱신 간격은 1~365일을 사용하세요.')
    return {'companies': companies, 'refresh_days': days}


def canonical_company(value: str, catalog: dict, store: dict) -> str:
    policy = company_policy(catalog)
    def company_key(name):
        return re.sub(r'[^a-z0-9]', '', name.casefold())
    names = {company_key(name): name for name in policy['companies'] + company_settings(catalog, store)['companies']}
    names.update({company_key(alias): name for alias, name in policy['company_aliases'].items()})
    return names.get(company_key(value), value)


def company_export_filename(filename: str, catalog: dict, store: dict, today: str) -> tuple:
    match = EXPORT_FILENAME.fullmatch(filename)
    if not match:
        raise ValueError('확장 프로그램에서 받은 원본 파일명을 사용하세요.')
    company_slug, duration, stamp = match.groups()
    company = canonical_company(company_slug, catalog, store)
    if company == company_slug:
        known = company_policy(catalog).get('exporter_companies', [])
        company = next((name for name in known if name.lower() == company_slug), company)
    try:
        exported_on = datetime.strptime(stamp, '%m%d%Y').date().isoformat()
    except ValueError:
        raise ValueError('파일명의 Export 날짜가 올바르지 않습니다.') from None
    if exported_on > today:
        raise ValueError('파일명의 Export 날짜가 미래입니다.')
    return company, EXPORT_WINDOWS[duration], exported_on


def parse_company_export(raw: bytes) -> tuple:
    """Read the official exporter format in source order, ignoring user-added columns."""
    if not raw or len(raw) > EXPORT_LIMIT:
        raise ValueError('Export 파일은 비어 있지 않은 최대 2MB CSV여야 합니다.')
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
    fields = reader.fieldnames or []
    if not {'title_slug', 'url', 'is_outdated'} <= set(fields) or len(fields) != len(set(fields)):
        raise ValueError('CSV에 title_slug, url, is_outdated 열이 필요합니다.')
    rows = []
    unique = set()
    for entry in reader:
        slug = (entry.get('title_slug') or '').strip()
        url = (entry.get('url') or '').strip()
        flag = (entry.get('is_outdated') or '').strip().lower()
        if (None in entry or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug)
                or len(slug) > 200 or slug in unique
                or url.rstrip('/') != f'https://leetcode.com/problems/{slug}'
                or flag not in ('', '0', 'false', 'f', '1', 'true', 't')):
            raise ValueError(f'Export CSV {reader.line_num}행의 문제 ID, URL, 중복 또는 상태를 확인하세요.')
        unique.add(slug)
        rows.append({'slug': slug, 'url': f'https://leetcode.com/problems/{slug}/',
                     'is_outdated': flag in ('1', 'true', 't')})
        if len(rows) > 10000:
            raise ValueError('한 Export에서 최대 10,000문제를 가져올 수 있습니다.')
    current = [row for row in rows if not row['is_outdated']]
    if not current:
        raise ValueError('현재 문제가 없는 Export입니다. 기존 정상 자료를 유지합니다.')
    for rank, row in enumerate(current, 1):
        row['company_rank'] = rank
    return rows, len(current)


def read_export_file(path: Path) -> bytes:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('정규 파일만 가져올 수 있습니다.')
        return stream.read(EXPORT_LIMIT + 1)


def archive_company_export(path: Path, digest: str, raw: bytes) -> None:
    archive = path.parent / 'company-exports'
    archive.mkdir(exist_ok=True, mode=0o700)
    target = archive / f'{digest}.csv'
    if target.is_file():
        return
    with tempfile.NamedTemporaryFile(dir=archive, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def latest_company_exports(store: dict, today: str) -> dict:
    latest = {}
    for export in store.get('exports', {}).values():
        key = export['company'].casefold(), export['window']
        if export['exported_on'] > today:
            continue
        current = latest.get(key)
        if not current or (export['exported_on'], export['imported_at']) >= (current['exported_on'], current['imported_at']):
            latest[key] = export
    return latest


def export_recommendation(state: dict, catalog: dict, today: str) -> dict:
    recommendations = {}
    items = {row['id']: row['name'] for row in catalog['problems']}
    for kind in ('new', 'review'):
        try:
            chosen = (select_item(state, catalog, 'coding', today, prefer_new=True)
                      if kind == 'new' else select_core_review(state, catalog, today))
        except NoCodingProblems:
            continue
        if kind == 'new' and chosen['session_type'] == 'review':
            continue
        item_id = chosen['item_id']
        recommendations[kind] = {'item_id': item_id, 'title': items[item_id],
                                 'score': chosen.get('priority', {}).get('score')}
    return recommendations


def import_company_export(raw: bytes, filename: str, catalog: dict, store: dict,
                          state: dict, path: Path, today: str, now: datetime) -> dict:
    company, window, exported_on = company_export_filename(filename, catalog, store, today)
    digest = hashlib.sha256(raw).hexdigest()
    identity = '|'.join((company.casefold(), window, exported_on, digest))
    exports = store.setdefault('exports', {})
    if identity in exports:
        return {'added': False, **company_export_record(exports[identity])}
    rows, total_questions = parse_company_export(raw)
    latest = latest_company_exports(store, today).get((company.casefold(), window))
    # Collision copies of the same full snapshot retain the original import as provenance.
    export = {'company': company, 'window': window, 'exported_on': exported_on,
              'imported_at': now.isoformat(), 'data_source': EXPORT_SOURCE, 'filename': filename,
              'digest': digest, 'total_questions': total_questions,
              'outdated_count': len(rows) - total_questions, 'rows': rows}
    before = export_recommendation(state, catalog, today)
    exports[identity] = export
    try:
        catalog['_company_priority'] = company_priority_context(catalog, store, today)
        export['comparison'] = {'before': before, 'after': export_recommendation(state, catalog, today)}
        archive_company_export(path, digest, raw)
    except Exception:
        del exports[identity]
        catalog['_company_priority'] = company_priority_context(catalog, store, today)
        raise
    return {'added': True, **company_export_record(export),
            'latest': not latest or exported_on >= latest['exported_on']}


def company_export_record(export: dict) -> dict:
    return {key: value for key, value in export.items() if key != 'rows'}


def company_export_status(catalog: dict, store: dict, today: str) -> dict:
    latest = latest_company_exports(store, today)
    active = company_settings(catalog, store)
    target_companies = company_policy(catalog).get('exporter_companies', [])
    target_set = {name.casefold() for name in target_companies}
    configured = {name.casefold() for name in active['companies']}
    snapshots = [export for (company, _), export in latest.items() if company in configured]
    company_names = sorted({row['company'] for row in snapshots})
    problems = {row['slug'] for entry in snapshots for row in entry['rows'] if not row['is_outdated']}
    max_age = active['refresh_days']
    priorities = company_policy(catalog).get('refresh_companies', ('Google',))
    review = set(configured) & target_set & {name.casefold() for name in priorities}
    # Refresh an actively tracked company based on its newest available period.
    overdue = []
    for name in target_companies:
        if name.casefold() not in review:
            continue
        observed = [row for (company, _), row in latest.items() if company == name.casefold()]
        entry = max(observed, key=lambda row: row['exported_on'], default=None)
        due_on = (date.fromisoformat(entry['exported_on']) + timedelta(days=max_age)).isoformat() if entry else None
        if not due_on or today >= due_on:
            overdue.append({'company': name, 'due_on': due_on})
    batches = sorted(store.get('exports', {}).values(), key=lambda row: row['imported_at'], reverse=True)
    return {'settings': active, 'available_in_extension': target_companies, 'total_imports': len(batches),
            'company_count': len(company_names), 'companies': company_names, 'question_count': len(problems),
            'refresh_due': overdue, 'scan_failures': store.get('scan_failures', []),
            'latest_imports': [company_export_record(row) for row in batches[:5]],
            'latest_lists': [{k: row[k] for k in ('company', 'window', 'exported_on', 'total_questions')}
                             for row in sorted(snapshots, key=lambda row: (row['company'], row['window']))]}


def company_top(catalog: dict, store: dict, today: str, name: str, window: str, limit: int) -> dict:
    company = canonical_company(name, catalog, store)
    export = latest_company_exports(store, today).get((company.casefold(), window))
    if not export:
        return {'company': company, 'window': window, 'total_questions': 0, 'problems': []}
    items = {item['id']: item for item in catalog['problems']}
    top = [row for row in export['rows'] if not row['is_outdated']][:limit]
    problems = [{**row, 'title': items.get(row['slug'], {}).get('name', row['slug'])} for row in top]
    return {**company_export_record(export), 'problems': problems}


def scan_company_exports(catalog: dict, store: dict, state: dict, path: Path,
                         today: str, now: datetime, directories: list) -> dict:
    candidates = []
    for directory in directories:
        try:
            for item in directory.iterdir():
                if EXPORT_FILENAME.fullmatch(item.name) and not item.is_symlink():
                    candidates.append((item.stat().st_mtime, item))
        except FileNotFoundError:
            continue
    known_files = {(row['filename'], row.get('source_mtime')) for row in store.get('exports', {}).values()}
    added, failed = [], []
    unchanged = 0
    for modified, file in sorted(candidates):
        if (file.name, modified) in known_files:
            unchanged += 1
            continue
        try:
            outcome = import_company_export(read_export_file(file), file.name, catalog, store, state, path, today, now)
            if outcome['added']:
                # Persist a fast path without using mtime as the evidence date.
                identity = '|'.join((outcome['company'].casefold(), outcome['window'],
                                     outcome['exported_on'], outcome['digest']))
                store['exports'][identity]['source_mtime'] = modified
                added.append(outcome)
            else:
                unchanged += 1
        except (OSError, ValueError, csv.Error):
            failed.append(file.name)
    return {'imported': added, 'unchanged': unchanged, 'failed': failed}


def company_priority_context(catalog: dict, store: dict, today: str) -> dict:
    """Reduce overlapping views to a single weighted observation per problem and company."""
    policy = company_policy(catalog)
    day = date.fromisoformat(today)
    active = {item['leetcode_id']: item for item in catalog['problems']}
    active_slugs = {item['id'] for item in active.values()}
    core = core_practice_ids(catalog)
    allowed = {name.casefold() for name in company_settings(catalog, store)['companies']}
    exports = latest_company_exports(store, today)
    latest = {}
    unmatched = set()
    for row in store['observations'].values():
        item = active.get(row['problem_id'])
        if not item or item['leetcode_url'] != row['problem_url'] or item['difficulty'] != row['difficulty']:
            unmatched.add(row['problem_id'])
            continue
        if item['id'] not in core:
            continue
        company = row['company'].casefold()
        if company not in allowed:
            continue
        collected = evidence_datetime(row['collected_at'])
        local_date = collected.astimezone(ZoneInfo('America/Los_Angeles')).date()
        full_export = exports.get((company, row['window']))
        if full_export and full_export['exported_on'] >= local_date.isoformat():
            continue
        age = (day - local_date).days
        if 0 <= age <= policy['max_snapshot_age_days']:
            key = item['id'], company, row['window']
            if key not in latest or collected > latest[key][0]:
                latest[key] = collected, age, row
    export_dates = []
    exported_rows = 0
    for (company, window), export in exports.items():
        if company not in allowed:
            continue
        collected = evidence_datetime(export['exported_on'])
        age = (day - date.fromisoformat(export['exported_on'])).days
        export_dates.append(collected.isoformat())
        exported_rows += export['total_questions']
        if age > policy['max_snapshot_age_days']:
            continue
        for row in export['rows']:
            slug = row['slug']
            if row['is_outdated']:
                continue
            if slug not in active_slugs:
                unmatched.add(slug)
                continue
            if slug not in core:
                continue
            evidence = {'company': export['company'], 'window_label': window,
                        'frequency': None, 'frequency_unit': 'rank',
                        'company_rank': row['company_rank'], 'total_questions': export['total_questions'],
                        'data_source': export['data_source'], 'collected_at': collected.isoformat(),
                        'exported_on': export['exported_on']}
            latest[(slug, company, window)] = collected, age, evidence
    best = {}
    for (item_id, company, window), (collected, age, row) in latest.items():
        weight = policy['windows'].get(window, 0) * 2 ** (-age / policy['half_life_days'])
        if not weight:
            continue
        rank = (weight, collected)
        key = item_id, company
        if key not in best or rank > best[key][0]:
            best[key] = rank, row
    grouped = {}
    for (item_id, company), ((weight, _), row) in best.items():
        if row['frequency'] == 0:
            continue
        grouped.setdefault(item_id, []).append((weight, row))
    signals = {}
    for item_id, evidence in grouped.items():
        frequencies = []
        for weight, row in evidence:
            value = row['frequency']
            if row.get('company_rank') is not None:
                total = row['total_questions']
                normalized = (total - row['company_rank'] + 1) / total
            elif value is None:
                continue
            else:
                normalized = {'reports': value / (value + policy['report_reference']),
                              'score': value / 100, 'rank': 1 / value}[row['frequency_unit']]
            frequencies.append(weight * normalized)
        signals[item_id] = {
            'frequency_recency': sum(frequencies) / len(frequencies) if frequencies else None,
            'cross_company': min(1., sum(weight for weight, _ in evidence) / policy['breadth_target']),
            'companies': sorted(row['company'] for _, row in evidence),
            'latest_collected_at': max(row['collected_at'] for _, row in evidence),
            'evidence': [{k: row[k] for k in ('company', 'window_label', 'frequency', 'frequency_unit',
                                             'collected_at', 'company_rank', 'total_questions',
                                             'data_source', 'exported_on') if k in row}
                         for _, row in sorted(evidence, key=lambda pair: pair[0], reverse=True)],
        }
    return {
        'weights': store.get('weights', policy['weights']), 'signals': signals,
        'observation_count': len(store['observations']) + exported_rows, 'unmatched_count': len(unmatched),
        'latest_import': max(export_dates + [row['collected_at'] for row in store['observations'].values()],
                             default=None),
    }


def priority_score(catalog: dict, item: dict, topic: str, need: float, fit: float) -> dict:
    context = catalog.get('_company_priority', {})
    policy = company_policy(catalog)
    company = context.get('signals', {}).get(item['id'], {})
    weights = context.get('weights', policy.get('weights', {}))
    topic_weights = catalog['coding_policy']['core_review_weights']
    representative = policy.get('representativeness', {}).get(
        item['id'], .8 if item['id'] in catalog.get('coding_variants', {}) else .9)
    pattern = .55 * topic_weights[topic] / max(topic_weights.values()) + .45 * representative
    parts = {key: company.get(key) for key in ('frequency_recency', 'cross_company')}
    parts.update(pattern=pattern, learner_need=need, level_fit=fit)
    score = sum(weights.get(key, 0) * (value or 0) for key, value in parts.items())
    return {'score': round(score, 3),
            'components': {key: round(value, 3) if value is not None else None for key, value in parts.items()},
            'companies': company.get('companies', []), 'latest_collected_at': company.get('latest_collected_at')}


def has_company_signal(catalog: dict, item_ids) -> bool:
    context = catalog.get('_company_priority', {})
    keys = [key for key in ('frequency_recency', 'cross_company') if context.get('weights', {}).get(key)]
    signals = context.get('signals', {})
    return any(any(signals.get(item_id, {}).get(key) is not None for key in keys) for item_id in item_ids)


def priority_enabled(catalog: dict, item_ids) -> bool:
    weights = catalog.get('_company_priority', {}).get('weights', {})
    defaults = company_policy(catalog).get('weights', {})
    return any(weights.get(key, defaults.get(key)) != defaults.get(key)
               for key in ('pattern', 'learner_need', 'level_fit')) or has_company_signal(catalog, item_ids)


def topic_learner_need(evidence: dict) -> float:
    rate = evidence.get('independent_rate')
    return .5 if rate is None else .75 * (1 - rate) + .25 * (evidence['mean_hint_level'] or 0) / 3


def coding_level_fit(item: dict, evidence: dict) -> float:
    rate = evidence.get('independent_rate')
    if item['difficulty'] == 'Easy':
        return 1.0 if rate is None else 1.0 - .35 * rate
    return .85 if rate is None else .8 + .2 * rate


def evidence_topic_order(catalog: dict, topics: list) -> list:
    """Only swap the positions of comparably covered topics."""
    policy = company_policy(catalog)
    signals = catalog.get('_company_priority', {}).get('signals', {})
    weights = catalog.get('_company_priority', {}).get('weights', {})
    rank = {}
    for topic in topics:
        ids = [slot['problem'] for slot in catalog['coding_curriculum'] if slot.get('pattern_block') == topic]
        observed = [signals[item_id] for item_id in ids if item_id in signals]
        companies = {company for row in observed for company in row['companies']}
        if (observed and len(observed) >= policy['topic_min_problems']
                and len(companies) >= policy['topic_min_companies']
                and len(observed) / len(ids) >= policy['topic_min_coverage']):
            rank[topic] = sum((row['frequency_recency'] or 0) * weights['frequency_recency']
                              + row['cross_company'] * weights['cross_company'] for row in observed) / len(ids)
    ranked = iter(sorted(rank, key=rank.__getitem__, reverse=True))
    return [next(ranked) if topic in rank else topic for topic in topics]


def premium_priority_summary(state: dict, catalog: dict, today: str) -> dict:
    context = catalog.get('_company_priority', {})
    signals = context.get('signals', {})
    policy = company_policy(catalog)
    summary = {
        'status': ('unavailable' if context.get('invalid') else 'ready' if signals else
                   'inactive' if context.get('observation_count') else 'empty'),
        'weights': context.get('weights', policy.get('weights', {})),
        'observation_count': context.get('observation_count', 0),
        'matched_problems': len(signals),
        'companies': len({company for row in signals.values() for company in row['companies']}),
        'unmatched_problems': context.get('unmatched_count', 0),
        'latest_collected_at': context.get('latest_import'),
        'csv_header': ','.join(COMPANY_FIELDS),
        'recommendations': {},
        'exports': context.get('exports'),
    }
    if not priority_enabled(catalog, signals):
        return summary
    items = {item['id']: item for item in catalog['problems']}
    for kind in ('new', 'review'):
        try:
            recommendation = (select_item(state, catalog, 'coding', today, prefer_new=True)
                              if kind == 'new' else select_core_review(state, catalog, today))
        except NoCodingProblems:
            continue
        if 'priority' in recommendation:
            item_id = recommendation['item_id']
            summary['recommendations'][kind] = {
                'title': items[item_id]['name'], **recommendation['priority'],
                'evidence': signals.get(item_id, {}).get('evidence', []),
            }
    return summary


def attach_company_priority(catalog: dict, path: Path, today: str, *, strict=False) -> dict:
    policy = company_policy(catalog)
    try:
        store = load_company_store(path, policy)
        catalog['_company_priority'] = company_priority_context(catalog, store, today)
        catalog['_company_priority']['exports'] = company_export_status(catalog, store, today)
        practice_ids = {item['id'] for item in catalog.get('coding_company_practice', [])}
        company_ranks = {}
        if practice_ids:
            for (_, window), export in latest_company_exports(store, today).items():
                if window != 'last_6_months':
                    continue
                for row in export['rows']:
                    if not row['is_outdated'] and row['slug'] in practice_ids:
                        rank = 1 - (row['company_rank'] - 1) / export['total_questions']
                        company_ranks.setdefault(row['slug'], []).append(rank)
        catalog['_company_diagnostic_ranks'] = company_ranks
        return store
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, ZeroDivisionError):
        catalog['_company_priority'] = {'invalid': True}
        catalog.pop('_company_diagnostic_ranks', None)
        if strict:
            raise ValueError('Premium 데이터 파일을 읽을 수 없습니다. 기존 파일을 보존합니다.') from None
        return {}


def select_core_review(state: dict, catalog: dict, today: str, *,
                       reason: str = 'requested review', blind: bool = False,
                       weak_due_only: bool = False) -> dict:
    """Rank due Core practice by spacing, latest weakness, and topic evidence."""
    eligible = core_practice_ids(catalog)
    latest = latest_sessions(state, 'coding', today)
    mastery = core_mastery(state, catalog, today)
    topics = coding_topic_by_item(catalog)
    weights = catalog.get('coding_policy', {}).get('core_review_weights', {})
    items = {item['id']: item for item in catalog['problems']}
    now = date.fromisoformat(today)
    ranked = []
    for item_id in eligible & latest.keys():
        row = latest[item_id]
        interval, confidence, _ = weakness(row, 'coding')
        due = row['next_review_date'] <= today
        weak = interval <= 7
        if weak_due_only and not (weak and due):
            continue
        topic = topics[item_id]
        evidence = mastery.get(topic, {})
        elapsed = (now - date.fromisoformat(row['date'])).days
        score = (weights.get(topic, 10) * (1 + elapsed / interval)
                 * (1 + (5 - confidence) / 5 + (not row['independent']) + row['hint_level'] / 3)
                 * (2 - (evidence.get('independent_rate') or 0) + (evidence.get('mean_hint_level') or 0) / 3))
        assistance = max(not row['independent'], row['hint_level'] / 3)
        need = (.45 * min(1, elapsed / (2 * interval)) + .20 * (5 - confidence) / 4
                + .20 * assistance + .15 * topic_learner_need(evidence))
        ranked.append(((due, due and weak, score), item_id, need))
    if not weak_due_only:
        for item_id, row in state.get('external_coding', {}).items():
            if item_id in eligible and item_id not in latest and row['date'] <= today:
                elapsed = (now - date.fromisoformat(row['date'])).days
                ranked.append(((False, False, weights.get(topics[item_id], 10) * (1 + elapsed / 21)),
                               item_id, .5 * min(1, elapsed / 21)))
    if not ranked:
        raise NoCodingProblems('복습할 핵심 문제 기록이 없습니다.')
    use_priority = priority_enabled(catalog, (item_id for _, item_id, _ in ranked))
    scores = {item_id: priority_score(catalog, items[item_id], topics[item_id], need,
                                     coding_level_fit(items[item_id], mastery[topics[item_id]]))
              for _, item_id, need in ranked} if use_priority else {}

    def rank(entry):
        (due, weak, old), item_id, _ = entry
        return due, weak, scores.get(item_id, {}).get('score', 0), old, -items[item_id]['recommended_order']

    _, item_id, _ = max(ranked, key=rank)
    return {'item_id': item_id, 'reason': reason, 'curriculum_slot': None,
            'session_type': 'review', **({'blind': True} if blind else {}),
            **({'priority': scores[item_id]} if use_priority and not blind else {})}


def select_core_variant(state: dict, catalog: dict, today: str, *,
                        diagnostic: list | None = None) -> dict:
    variants = catalog.get('coding_variants', {})
    completed = coding_completed_ids(state, today)
    unavailable = {row['item_id'] for row in state['assignments'].values()
                   if row['track'] == 'coding' and row['date'] <= today
                   and (row.get('skipped') or row.get('diagnostic') and not row.get('completed'))}
    candidates = ([item_id for item_id in variants if item_id not in completed | unavailable]
                  if diagnostic is None else diagnostic)
    if not candidates:
        raise NoCodingProblems('새 핵심 변형 문제를 모두 확인했습니다.')
    mastery = core_mastery(state, catalog, today)
    weights = catalog['coding_policy']['core_review_weights']
    presented = Counter(variants[item_id] for item_id in completed & variants.keys())
    items = {item['id']: item for item in catalog['problems']}
    scores = {}
    if priority_enabled(catalog, candidates):
        for item_id in candidates:
            topic = variants[item_id]
            need = topic_learner_need(mastery[topic]) / (1 + .25 * presented[topic])
            scores[item_id] = priority_score(catalog, items[item_id], topic, need,
                                             coding_level_fit(items[item_id], mastery[topic]))

    def priority(item_id):
        topic = variants[item_id]
        evidence = mastery[topic]
        rate = evidence['independent_rate']
        return (scores.get(item_id, {}).get('score', 0),
                weights[topic] * (2 - (rate if rate is not None else .5)
                                  + (evidence['mean_hint_level'] or 0) / 3)
                / (1 + presented[topic] + evidence['timed_variant_count']))

    item_id = max(candidates, key=priority)
    return {'item_id': item_id, 'reason': 'new core variant',
            'curriculum_slot': None, 'session_type': 'new', 'variant': True,
            **({'priority': scores[item_id]} if scores and diagnostic is None else {})}


def diagnostic_day(day: date) -> bool:
    return day >= DIAGNOSTIC_ANCHOR and (day - DIAGNOSTIC_ANCHOR).days % 14 == 0


def pending_diagnostic(state: dict, catalog: dict, today: str, *, company_only: bool = False) -> dict | None:
    archived = archived_coding_ids(catalog)
    return next((row for row in reversed(state['assignments'].values())
                 if row.get('diagnostic') and row['date'] <= today and not row['completed']
                 and (not company_only or row.get('company_checkpoint'))
                 and row['item_id'] not in archived and not row.get('skipped')
                 and not row.get('superseded')), None)


def company_diagnostic_offer(state: dict, catalog: dict, today: str, seen: frozenset) -> tuple[dict, str | None]:
    """Find the next checkpoint and an unseen reported Medium from practiced topics."""
    if not catalog.get('coding_company_practice'):
        return {}, None
    completed = coding_completed_ids(state, today) | seen
    groups = catalog.get('coding_practice_sets', [])
    finished = [group for group in groups if set(group['problems']) <= completed]
    results = [row for row in state['coding'] if row.get('company_checkpoint') and row['date'] <= today]
    next_checkpoint = max((row['company_checkpoint'] for row in results), default=0) + 1
    next_at = next_checkpoint * SETS_PER_COMPANY_DIAGNOSTIC
    due = len(finished) >= next_at
    pending = pending_diagnostic(state, catalog, today, company_only=True)
    candidate = None
    if due and not pending:
        shown = {row['item_id'] for row in state['assignments'].values()
                 if row['track'] == 'coding' and row['date'] <= today}
        practiced = {group['topic'] for group in finished}
        ranks = catalog.get('_company_diagnostic_ranks', {})
        unavailable = completed | shown | archived_coding_ids(catalog)
        eligible = [item['id'] for item in catalog['coding_company_practice']
                    if item['difficulty'] == 'Medium' and item['pattern'] in practiced
                    and item['id'] in ranks and item['id'] not in unavailable]
        candidate = max(eligible, key=lambda slug: (len(ranks[slug]), sum(ranks[slug])), default=None)
    return {'completed_sets': len(finished), 'next_at': next_at if next_at <= len(groups) else None,
            'due': due, 'available': bool(pending or candidate), 'pending': bool(pending),
            'attempted': len(results), 'passed': sum(timed_independent(row) and row.get('tests_and_complexity') is True
                                                     for row in results)}, candidate


def plan_company_diagnostic(state: dict, catalog: dict, today: str, seen: frozenset) -> dict | None:
    active = pending_diagnostic(state, catalog, today, company_only=True)
    if active:
        return active
    status, candidate = company_diagnostic_offer(state, catalog, today, seen)
    if not candidate:
        return None
    assignment_id = daily_assignment_id(state, 'coding', today)
    active = dict(id=assignment_id, track='coding', date=today, completed=False,
                  hint_level=0, solution_viewed=False, diagnostic=True, blind=True,
                  company_checkpoint=status['next_at'] // SETS_PER_COMPANY_DIAGNOSTIC,
                  item_id=candidate, reason='company practice checkpoint',
                  curriculum_slot=None, session_type='new')
    state['assignments'][assignment_id] = active
    return active


def diagnostic_candidates(state: dict, catalog: dict, today: str,
                          seen: frozenset = frozenset()) -> list:
    completed = coding_completed_ids(state, today)
    presented = {row['item_id'] for row in state['assignments'].values()
                 if row['track'] == 'coding' and row['date'] <= today}
    topics = {slot['pattern_block'] for slot in catalog['coding_curriculum']
              if slot.get('problem') in completed}
    variants = catalog.get('coding_variants', {})
    return [item['id'] for item in catalog['problems']
            if variants.get(item['id']) in topics and item['difficulty'] == 'Medium'
            and item['id'] not in completed | presented | seen
            and set(item['prerequisites']) <= completed]


def diagnostic_results(state: dict, today: str) -> dict:
    rows = [row for row in state['coding'] if row.get('diagnostic') and row['date'] <= today][-10:]
    return {'attempted': len(rows), 'timed_independent': sum(timed_independent(row) for row in rows)}


def seen_leetcode_problems(path: Path) -> frozenset:
    try:
        saved = json.loads(path.read_text())
        return frozenset(row['slug'] for key in ('recent_accepted', 'accepted_solutions')
                         for row in saved.get(key, []) if row.get('slug'))
    except (OSError, ValueError, AttributeError, TypeError):
        return frozenset()


def daily_assignment_id(state: dict, track: str, today: str) -> str:
    assignment_id = daily_id = f'{track}:{today}'
    sequence = 2
    while assignment_id in state['assignments']:
        assignment_id = f'{daily_id}:{sequence}'
        sequence += 1
    return assignment_id


def plan_diagnostic(state: dict, catalog: dict, today: str,
                    seen: frozenset = frozenset()) -> dict:
    active = plan_company_diagnostic(state, catalog, today, seen) or pending_diagnostic(state, catalog, today)
    if active:
        return active
    candidates = diagnostic_candidates(state, catalog, today, seen)
    if not candidates:
        raise NoCodingProblems('학습한 Core 유형에서 처음 보는 Medium 변형이 아직 없습니다.')
    selection = select_core_variant(state, catalog, today, diagnostic=candidates)
    assignment_id = daily_assignment_id(state, 'coding', today)
    active = dict(id=assignment_id, track='coding', date=today, completed=False,
                  hint_level=0, solution_viewed=False, diagnostic=True, blind=True, **selection)
    state['assignments'][assignment_id] = active
    return active


def select_item(state: dict, catalog: dict, track: str, today: str,
                prefer_new: bool = False, *, scheduled: bool = False) -> dict:
    """Continue a Core block, then mix unseen variants and spaced blind reviews."""
    if track == 'system_design':
        item = select_design_problem(state, catalog, today)
        return {'item_id': item['id'], 'reason': 'adaptive weekly selection',
                'curriculum_slot': None, 'session_type': 'new'}
    navigation = state.get('coding_navigation', {})
    topic = navigation.get('topic')
    core_topics = coding_topics(catalog)
    phase_one_topics = catalog.get('coding_policy', {}).get('phase_one_topics', [])
    if topic in phase_one_topics:
        try:
            return select_new_coding(state, catalog, today, topic)
        except NoCodingProblems:
            topic = navigation.get('previous_topic')
    if not scheduled and not prefer_new:
        try:
            return select_core_review(state, catalog, today,
                                      reason='due review', weak_due_only=True)
        except NoCodingProblems:
            pass
    if topic in core_topics:
        position = core_topics.index(topic)
        topic_order = [topic] + evidence_topic_order(catalog, core_topics[position + 1:] + core_topics[:position])
        reordered = topic_order != core_topics[position:] + core_topics[:position]
    else:
        ranked_topics = evidence_topic_order(catalog, core_topics)
        reordered = ranked_topics != core_topics
        topic_order = ranked_topics if reordered else [None]
    for target in topic_order:
        try:
            selection = select_new_coding(state, catalog, today, target,
                                          follow_prerequisites=reordered and target != topic)
        except NoCodingProblems:
            continue
        if selection['reason'] == 'next new curriculum item' and not (prefer_new or scheduled):
            selection['reason'] = 'new curriculum item'
        return selection

    representatives = {slot['problem'] for slot in catalog['coding_curriculum'] if slot.get('problem')}
    if representatives <= coding_completed_ids(state, today):
        for target in phase_one_topics:
            try:
                return select_new_coding(state, catalog, today, target)
            except NoCodingProblems:
                continue
        practice = [row for row in state['coding'] if row['date'] <= today
                    and row['item_id'] in core_practice_ids(catalog)]
        last = practice[-1] if practice else {}
        if (prefer_new or last.get('item_id') not in catalog.get('coding_variants', {})
                or last.get('session_type') == 'review'):
            try:
                return select_core_variant(state, catalog, today)
            except NoCodingProblems:
                pass
    return select_core_review(state, catalog, today, reason='consolidation review', blind=True)


def select_review_item(state: dict, catalog: dict, track: str, today: str, *,
                       blind: bool = False) -> dict:
    """Return the highest-value prior exercise for an explicit review request."""
    if track == 'coding':
        return select_core_review(state, catalog, today, blind=blind)
    latest = latest_sessions(state, track, today)
    if not latest:
        raise ValueError('Complete one problem before requesting a review.')
    by_id = {item['id']: item for item in catalog['system_design']}
    ranked = sorted(latest.values(), key=lambda session: (
        session['next_review_date'] > today, weakness(session, track),
        session['next_review_date'], by_id[session['item_id']].get('recommended_order', 0)))
    return {'item_id': ranked[0]['item_id'], 'reason': 'requested review',
            'curriculum_slot': None, 'session_type': 'review'}


def plan(state: dict, catalog: dict, track: str, today: str,
         next_assignment: bool = False, review_assignment: bool = False,
         coding_selection: dict | None = None, *, scheduled: bool = False,
         blind: bool = False, seen: frozenset = frozenset()) -> dict:
    """Return the daily assignment or an explicit new/review follow-up.

    Normal scheduled planning stays idempotent for the whole day.  An explicit
    new-problem request never replaces itself with an old review; an explicit
    review request is the only follow-up path that selects a completed problem.
    """
    if next_assignment and review_assignment:
        raise ValueError('Choose either a new problem or a review, not both.')
    if (scheduled or blind) and track != 'coding':
        raise ValueError('Scheduled Core practice and Blind Review require the coding track.')
    if track == 'system_design' and not review_assignment:
        return plan_design(state, catalog, today)
    if track == 'coding' and not (scheduled or next_assignment or review_assignment or coding_selection):
        review_id = state.get('coding_navigation', {}).get('selected_review')
        selected = state['assignments'].get(review_id)
        if (selected and not selected['completed'] and selected['date'] <= today
                and selected['item_id'] not in archived_coding_ids(catalog)):
            return selected
    day = date.fromisoformat(today)
    navigation_active = track == 'coding' and 'coding_navigation' in state
    archived = archived_coding_ids(catalog) if track == 'coding' else set()
    blocked = (coding_foundation_requirements(catalog, coding_completed_ids(state, today))
               if track == 'coding' else {})
    active_coding_ids = ({row['id'] for row in coding_assignments(state, catalog, today)}
                         if track == 'coding' else set())
    if scheduled:
        same_day = next((row for row in reversed(state['assignments'].values())
                         if row.get('scheduled_date') == today and not row.get('paused')
                         and row['item_id'] not in archived
                         and (row['item_id'] not in blocked or row.get('chosen_problem'))
                         and not row.get('skipped') and not row.get('superseded')), None)
        if same_day:
            return same_day
        evaluation = plan_company_diagnostic(state, catalog, today, seen)
        if not evaluation and diagnostic_day(day):
            try:
                evaluation = plan_diagnostic(state, catalog, today, seen)
            except NoCodingProblems:
                pass
        if evaluation:
            evaluation.update(scheduled=True, scheduled_date=today)
            return evaluation
        active = active_coding_assignment(state, catalog, today)
        if active and active.get('chosen_problem'):
            active.update(scheduled=True, scheduled_date=today)
            return active
        phase_one_topics = catalog.get('coding_policy', {}).get('phase_one_topics', [])
        scheduled_ids = core_practice_ids(catalog) | {
            slot['problem'] for slot in catalog.get('coding_optional', []) if slot['pattern_block'] in phase_one_topics}
        assigned = [row for row in state['assignments'].values()
                    if row.get('scheduled') and not row.get('diagnostic') and row['item_id'] in scheduled_ids
                    and row['item_id'] not in blocked
                    and not row.get('paused') and not row.get('skipped')
                    and not row.get('superseded') and row['date'] <= today
                    and not row['completed']
                    and (row['session_type'] == 'review' or row['id'] in active_coding_ids)]
        if assigned:
            assigned[-1]['scheduled_date'] = today
            return assigned[-1]
        if active and active['item_id'] in scheduled_ids:
            active.update(scheduled=True, scheduled_date=today)
            return active
        coding_selection = select_item(state, catalog, track, today, scheduled=True)
        if active and coding_selection['session_type'] != 'review':
            active['paused'] = True
    elif track == 'coding' and next_assignment and coding_selection is None and not review_assignment and (
            evaluation := plan_company_diagnostic(state, catalog, today, seen)):
        return evaluation
    elif navigation_active and not review_assignment and coding_selection is None:
        active = active_coding_assignment(state, catalog, today)
        if active:
            return active
        next_assignment = True
    daily_id = f'{track}:{today}'
    daily = state['assignments'].get(daily_id)
    if (coding_selection is None and not scheduled and not next_assignment and not review_assignment and daily
            and not daily.get('diagnostic') and daily['item_id'] not in archived
            and daily['item_id'] not in blocked):
        return daily
    track_assignments = [assignment for assignment in state['assignments'].values()
                         if assignment['track'] == track and assignment['date'] <= today
                         and assignment['item_id'] not in archived]
    if coding_selection is None and (next_assignment or review_assignment):
        unfinished = [assignment for assignment in track_assignments
                      if not assignment['completed'] and
                      not assignment.get('superseded') and
                      not assignment.get('skipped') and not assignment.get('paused') and
                      not assignment.get('diagnostic') and
                      (review_assignment or assignment['item_id'] not in blocked) and
                      (assignment.get('session_type') == 'review') == review_assignment
                      and (track != 'coding' or review_assignment or assignment['id'] in active_coding_ids)
                      and (not review_assignment or bool(assignment.get('blind')) == blind)
                      and (track != 'coding' or not review_assignment
                           or assignment['item_id'] in core_practice_ids(catalog))]
        if unfinished:
            if not next_assignment or (track == 'coding'
                                       and priority_enabled(catalog, core_practice_ids(catalog))):
                return unfinished[-1]
            expected = select_item(state, catalog, track, today, prefer_new=True)
            matching = [assignment for assignment in unfinished
                        if assignment['item_id'] == expected['item_id']]
            if matching:
                return matching[-1]
            # A versioned curriculum change may make an open assignment
            # jump ahead of the active pattern block. Preserve it for history,
            # but remove it from the active workbench instead of calling it done.
            for current in unfinished:
                if track == 'coding' and current['item_id'] not in core_practice_ids(catalog):
                    current['paused'] = True
                else:
                    current['superseded'] = True
    assignment_id = daily_assignment_id(state, track, today)
    selection = (coding_selection if coding_selection is not None else
                 select_review_item(state, catalog, track, today, blind=blind) if review_assignment
                 else select_item(state, catalog, track, today, prefer_new=next_assignment))
    if track == 'coding' and selection['session_type'] == 'review':
        saved = [row for row in track_assignments if not row['completed']
                 and row['session_type'] == 'review' and row['item_id'] == selection['item_id']
                 and bool(row.get('blind')) == bool(selection.get('blind'))]
        if saved:
            if scheduled:
                saved[-1].update(scheduled=True, scheduled_date=today)
            return saved[-1]
    if (navigation_active or scheduled) and selection['session_type'] != 'review':
        # Resume a saved topic problem rather than duplicate it after a topic ends.
        saved = [row for row in coding_assignments(state, catalog, today)
                 if row['item_id'] == selection['item_id'] and not row.get('skipped')]
        if saved:
            saved[-1]['paused'] = False
            if scheduled:
                saved[-1].update(scheduled=True, scheduled_date=today)
            return saved[-1]
    if track == 'coding':
        for slot in catalog['coding_curriculum'] + catalog.get('coding_optional', []):
            if slot.get('problem') == selection['item_id'] and slot.get('pattern_block') and selection['session_type'] != 'review':
                selection.update(pattern_block=slot['pattern_block'],
                                 block_index=slot['block_index'], block_size=slot['block_size'])
                break
    if scheduled:
        selection.update(scheduled=True, scheduled_date=today)
    # Preserve hint/solution exposure if an unfinished exercise is pushed again.
    previous = [a for a in state['assignments'].values()
                if a['track'] == track and a['item_id'] == selection['item_id']
                and a['date'] <= today and not a['completed']]
    assignment = dict(id=assignment_id, track=track, date=today, completed=False,
                      hint_level=max((a['hint_level'] for a in previous), default=0),
                      solution_viewed=any(a['solution_viewed'] for a in previous),
                      **selection)
    state['assignments'][assignment_id] = assignment
    return assignment


def render_message(assignment: dict, catalog: dict) -> str:
    if assignment['track'] == 'coding':
        item = next(p for p in coding_problem_metadata(catalog) if p['id'] == assignment['item_id'])
        slot = next((slot for slot in catalog['coding_curriculum'] + catalog.get('coding_optional', [])
                     if slot.get('problem') == item['id']), {})
        blind = assignment.get('blind')
        drill = ('Company Medium Diagnostic' if assignment.get('company_checkpoint')
                 else 'Unseen Core Diagnostic' if assignment.get('diagnostic')
                 else 'Blind Review' if blind else 'Foundation' if assignment.get('foundation')
                 else 'Core variant' if assignment.get('variant')
                 else assignment['session_type'])
        block = (f"Pattern block: {slot['pattern_block']} · {slot['block_index']}/{slot['block_size']}\n"
                 if slot.get('pattern_block') and assignment['session_type'] == 'new' else '')
        guidance = '' if blind else f"{block}Pattern: {item['pattern']}\n"
        goal = f"🎯 Goal\n{item['goal']}\n\n" if not blind and item.get('goal') else ''
        intro = item.get('concept_intro') if assignment['session_type'] == 'new' and not blind else None
        primer = f"기초 개념\n{intro}\n\n" if intro else ''
        neetcode = f"NeetCode:\n{item['neetcode_url']}\n\n" if not blind and item.get('neetcode_url') else ''
        rule = ("Keep all 35 minutes free of hints and AI for an independent score. "
                "If the problem is familiar, skip it in Jun.\n" if assignment.get('diagnostic') else
                "Read the introduction and trace its example before starting. Ask about the concept if needed.\n"
                if intro else "Rule: Try for 20 minutes without AI first.\nIf stuck, ask me for a hint.\n")
        return (f"💻 Coding Interview — {CODING_TARGET_MINUTES} min\n{guidance}"
                f"Today: {item['name']} ({drill})\n\n{primer}{goal}{neetcode}"
                f"LeetCode:\n{item['leetcode_url']}\n\n"
                f"{rule}"
                "Finish within 35 minutes. Explain your approach aloud in English as you code, "
                "then test edge cases and explain time and space complexity.\n"
                "Open the problem statement and keep topic tags, editorials and videos closed.\n\n"
                "Afterward, reply with minutes, solved independently yes/no, highest hint 0–3, "
                "solution viewed yes/no, confidence 1–5, one lesson/mistake, "
                "and whether you explained in English."
                + (" Also report whether you tested edge cases and explained both time and space complexity."
                   if assignment.get('company_checkpoint') else ''))
    item = next(p for p in catalog['system_design'] if p['id'] == assignment['item_id'])
    if assignment.get('completed'):
        return (f"✅ This week's system-design interview is complete: {item['name']}.\n"
                "Use /review for a short weakness drill or /progress for the current summary. "
                "A new interview opens next week.")
    questions = '\n'.join(f'{index}. {question}' for index, question in
                          enumerate(item['clarification_questions'], 1))
    return (f"🏗 Weekly System Design Interview — 45 min\n"
            f"Today: {item['name']}\n"
            f"Track: {item['track']} · Difficulty: "
            f"{DESIGN_DIFFICULTIES[assignment['difficulty_level']]}\n\n"
            f"Problem\n{item['prompt']}\n\n"
            "Clarification questions an interviewer expects you to consider\n"
            f"{questions}\n\n"
            "Do not look for a solution yet. Ask your clarification questions, then submit "
            "your proposed design with /answer. I will interview you before giving feedback.")


def record_hint(state: dict, assignment_id: str, solution: bool = False) -> dict:
    assignment = state['assignments'][assignment_id]
    if (assignment['track'] != 'coding' or assignment['completed']
            or assignment.get('skipped') or assignment.get('paused')):
        raise ValueError('Hints require an unfinished coding assignment.')
    related = [a for a in state['assignments'].values()
               if a['track'] == 'coding' and a['item_id'] == assignment['item_id']
               and not a['completed']]
    highest = max(a['hint_level'] for a in related)
    if solution:
        if highest < 3:
            raise ValueError('Give hints 1, 2, and 3 before an explicitly requested solution.')
        for other in related:
            other['solution_viewed'] = True
    else:
        highest = min(3, highest + 1)
    for other in related:
        other['hint_level'] = highest
    return assignment


def _integer(value: int, name: str, lower: int, upper: int) -> None:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f'{name} must be an integer from {lower} to {upper}.')


def record_session(state: dict, catalog: dict, assignment_id: str,
                   today: str, feedback: dict, *, seen: frozenset = frozenset()) -> dict:
    date.fromisoformat(today)
    assignment = state['assignments'][assignment_id]
    track = assignment['track']
    if not assignment.get('completed') and (assignment.get('skipped') or assignment.get('paused')):
        raise ValueError('이 문제를 다시 연 뒤 학습 결과를 저장하세요.')
    if today < assignment['date']:
        raise ValueError('Completion cannot precede the assignment date.')
    _integer(feedback['duration'], 'duration in minutes', 1, 1440)
    _integer(feedback['confidence'], 'confidence', 1, 5)
    row = dict(id=assignment_id, date=today, item_id=assignment['item_id'],
               curriculum_slot=assignment['curriculum_slot'], **feedback)
    if track == 'coding':
        _integer(feedback['hint_level'], 'hint level', 0, 3)
        if any(type(feedback[k]) is not bool for k in ('independent', 'solution_viewed')):
            raise ValueError('independent and solution_viewed must be booleans.')
        if not feedback['lesson'].strip():
            raise ValueError('Record one actual lesson/mistake.')
        if 'english_explained' in feedback and type(feedback['english_explained']) is not bool:
            raise ValueError('english_explained must be a boolean.')
        if 'tests_and_complexity' in feedback and (
                not assignment.get('company_checkpoint') or type(feedback['tests_and_complexity']) is not bool):
            raise ValueError('tests_and_complexity requires a boolean for a company diagnostic.')
        related = [a for a in state['assignments'].values()
                   if a['track'] == track and a['item_id'] == assignment['item_id']
                   and a['date'] <= today and (not a['completed'] or a['id'] == assignment_id)]
        row['hint_level'] = max(feedback['hint_level'], *(a['hint_level'] for a in related))
        row['solution_viewed'] = feedback['solution_viewed'] or any(a['solution_viewed'] for a in related)
        row['independent'] = feedback['independent'] and row['hint_level'] == 0 and not row['solution_viewed']
        item = next(p for p in coding_problem_metadata(catalog) if p['id'] == row['item_id'])
        row.update(problem=item['name'], pattern=item['pattern'])
        interval = review_days(row['independent'], row['hint_level'], row['confidence'], row['solution_viewed'])
    else:
        for dimension in DIMENSIONS:
            _integer(feedback[dimension + '_score'], dimension + ' score', 1, 5)
        if not feedback['next_improvement'].strip():
            raise ValueError('Record one concrete next improvement.')
        item = next(p for p in catalog['system_design'] if p['id'] == row['item_id'])
        row['topic'] = item['name']
        row['design_track'] = item.get('track', 'general')
        row['difficulty_level'] = item.get('difficulty_level', 2)
        row['topics'] = item.get('topics', [])
        score = min(row[d + '_score'] for d in DIMENSIONS)
        interval = review_days(score >= 4, 0, min(score, row['confidence']))
    row['next_review_date'] = (date.fromisoformat(today) + timedelta(days=interval)).isoformat()
    prior = [s for s in state[track] if s['id'] != assignment_id]
    row['session_type'] = ('review' if assignment.get('session_type') == 'review'
                           or any(s['item_id'] == row['item_id'] for s in prior) else 'new')
    if assignment.get('blind'):
        row['blind'] = True
    if assignment.get('diagnostic'):
        row['diagnostic'] = True
    if assignment.get('company_checkpoint'):
        row['company_checkpoint'] = assignment['company_checkpoint']
    if assignment.get('variant'):
        row['variant'] = True
    existing = next((s for s in state[track] if s['id'] == assignment_id), None)
    if existing:
        # An assignment ID doubles as the completion idempotency key.
        row['session_type'] = existing['session_type']
        if track == 'coding':
            row.update(problem=existing['problem'], pattern=existing['pattern'])
        # The derived date can change independently of the submitted feedback.
        row['next_review_date'] = existing['next_review_date']
        if row != existing:
            raise ValueError('This assignment is already logged with different feedback.')
        return existing
    if any(s['date'] > today for s in prior):
        raise ValueError('Log sessions chronologically; backdated feedback needs manual reconciliation.')
    if assignment['completed'] and not assignment.get('external_completion'):
        raise ValueError('This exercise was already completed through another daily assignment.')
    if track == 'coding' and row['session_type'] == 'new' and not assignment.get('diagnostic'):
        daily = coding_daily_practice(state, catalog, today, seen)
        if daily and daily['anchor'] == row['item_id']:
            remember_coding_daily_practice(state, daily)
    state[track].append(row)
    if state.get('coding_navigation', {}).get('selected_review') == assignment_id:
        state['coding_navigation'].pop('selected_review')
    # Close earlier copies of the same unfinished exercise as well.
    for other in state['assignments'].values():
        if (other['track'] == track and other['item_id'] == row['item_id']
                and other['date'] <= today and not other['completed']):
            other['completed'] = True
            if track == 'coding':
                other['hint_level'] = row['hint_level']
                other['solution_viewed'] = row['solution_viewed']
    return row


def weekly_report(state: dict, catalog: dict, today: str) -> dict:
    end = date.fromisoformat(today)
    start = (end - timedelta(days=end.weekday())).isoformat()
    sessions = {track: [s for s in state[track] if start <= s['date'] <= today] for track in TRACKS}
    coding, design = sessions['coding'], sessions['system_design']
    latest = latest_sessions(state, 'coding', today)
    core_ids = core_practice_ids(catalog)
    weak_patterns = Counter(s['pattern'] for item_id, s in latest.items()
                            if item_id in core_ids and weakness(s, 'coding')[0] <= 7)
    score_rows = [s.get('scores', {}) for s in design]
    score_names = sorted({name for scores in score_rows for name in scores})
    averages = {
        name: round(sum(scores[name] for scores in score_rows if name in scores)
                    / sum(name in scores for scores in score_rows), 2)
        for name in score_names
    }
    if design and not averages:
        averages = {d: round(sum(s[d + '_score'] for s in design) / len(design), 2)
                    for d in DIMENSIONS}
    weakest = [d for d in averages if averages[d] == min(averages.values())]
    try:
        next_coding = select_item(state, catalog, 'coding', today)
        coding_name = ('Blind Review' if next_coding.get('blind') else
                       next(p['name'] for p in catalog['problems'] if p['id'] == next_coding['item_id']))
    except NoCodingProblems:
        coding_name = 'resume a skipped Core problem'
    next_design = select_item(state, catalog, 'system_design', today)
    design_name = next(p['name'] for p in catalog['system_design'] if p['id'] == next_design['item_id'])
    focus = [f"Coding: {', '.join(weak_patterns) or coding_name}.",
             f"System design: {', '.join(weakest) or design_name}."]
    return {'week_start': start, 'through': today, 'coding_sessions_completed': len(coding),
            'new_problems': sum(s['session_type'] == 'new' for s in coding),
            'review_problems': sum(s['session_type'] == 'review' for s in coding),
            'blind_reviews': sum(bool(s.get('blind')) and s['session_type'] == 'review' for s in coding),
            'unseen_medium_diagnostic': diagnostic_results(state, today),
            'timed_independent': sum(timed_independent(s) for s in coding),
            'english_explanations': sum(s.get('english_explained') is True for s in coding),
            'weak_patterns': dict(weak_patterns),
            'average_solving_minutes': round(sum(s['duration'] for s in coding) / len(coding), 1) if coding else None,
            'hint_usage': {str(level): sum(s['hint_level'] == level for s in coding) for level in range(4)},
            'solutions_viewed': sum(s['solution_viewed'] for s in coding),
            'system_design_topics_covered': list(dict.fromkeys(s['topic'] for s in design)),
            'design_dimension_averages': averages, 'weakest_design_dimensions': weakest,
            'design_progress': design_progress(state, catalog, today),
            'next_week_recommended_focus': focus}


CAREER_FOCUS = (
    ('ML 설계', '목표 지표와 데이터 흐름을 잡고, 오프라인 지표와 온라인 지표가 어긋나는 경우를 검토하세요.',
     '맞는 Staff/Senior MLE 공고를 골라 요구 역량 3개와 내 증거를 매칭하세요.'),
    ('ML 코딩', 'ML 구현이나 디버깅을 직접 연습하세요. 작은 입력으로 검증하고 실패 테스트를 추가하세요.',
     '우선 공고 1개에 맞춰 이력서 bullet을 다듬고 지원 여부를 결정하세요.'),
    ('ML 심층 질문', '이론 질문 하나에 가정, 실패 사례, 대안을 영어로 설명하세요.',
     '네트워킹 메시지나 리크루터 답장 초안 한 건을 작성하세요.'),
    ('실무형 코딩', '기존 코드에 작은 요구사항을 추가하고, 오류 처리와 회귀 테스트를 작성하세요.',
     '프로젝트 한 건을 골라 기술적 결정과 측정 결과를 이력서 또는 포트폴리오에 연결하세요.'),
    ('Staff 행동 면접', '프로젝트 한 건의 모호함, 팀 간 조율, 본인 결정과 결과를 영어로 답하고 추가 질문을 연습하세요.',
     '이번 주 지원과 연락을 확인하고, 다음 후속 조치 하나를 일정에 넣으세요.'),
    ('ML 시스템 비교', '한 가지 설계 문제에서 합리적인 두 접근의 품질·비용·운영 차이를 말해 보세요.',
     '관심 팀 하나를 정하고 리크루터에게 확인할 면접 형식과 질문을 정리하세요.'),
    ('시스템 디자인 모의면접', 'Design Studio의 주간 인터뷰를 45분간 풀고, 영어로 후속 질문에 답한 뒤 피드백을 정리하세요.',
     '지원 현황과 실제 면접/학습 결과를 훑고, 다음 주 지원 목표와 보강할 병목을 하나씩 정하세요.'),
)


def career_plan(state: dict, catalog: dict, today: str, seen: frozenset = frozenset()) -> dict:
    """Plan a three-hour day using saved work and the existing specialist cadence."""
    day = date.fromisoformat(today)
    weekday = day.weekday()
    focus, mletask, searchtask = CAREER_FOCUS[weekday]
    diagnostic = diagnostic_day(day) and (pending_diagnostic(state, catalog, today)
                                          or diagnostic_candidates(state, catalog, today, seen))
    company_check, _ = company_diagnostic_offer(state, catalog, today, seen)
    representative = {slot['problem'] for slot in catalog['coding_curriculum'] if slot.get('problem')}
    practiced = bool(coding_completed_ids(state, today) & core_practice_ids(catalog))
    if company_check.get('available'):
        coding_task = 'Jun에서 기업 기출 Medium을 35분 안에 힌트 없이 풀고, 경계 조건과 시간·공간 복잡도를 확인하세요.'
    elif diagnostic:
        coding_task = 'Jun에서 처음 보는 혼합 Medium을 35분 동안 힌트 없이 풀고 영어로 설명하세요.'
    elif weekday in (1, 3, 5) or not practiced:
        coding_task = 'Jun의 현재 Core 과제를 35분 동안 풀고 접근법과 복잡도를 영어로 설명하세요.'
    else:
        coding_task = 'Jun에서 취약 Core 문제를 복습하고 35분 내 독립 풀이를 시도하세요.'
    diagnosed = diagnostic_results(state, today)
    return {
        'date': today, 'minutes': 180,
        'blocks': [
            {'room': 'coding', 'activity': 'coding', 'minutes': 75, 'title': '코딩 면접',
             'task': coding_task + ' 나머지 시간에는 테스트, 실수 분석, 해당 부분의 재구현을 하세요.'},
            {'room': 'design' if weekday == 6 else 'interview', 'activity': 'technical_practice', 'minutes': 65,
             'title': focus, 'task': mletask},
            {'room': 'interview', 'activity': 'outreach', 'minutes': 40, 'title': '지원·네트워킹', 'task': searchtask},
        ],
        'core_completed': len(coding_completed_ids(state, today) & representative),
        'core_total': len(representative), 'diagnostic_results': diagnosed,
    }


def render_career_plan(agenda: dict) -> str:
    lines = [f"🎯 Staff/Senior MLE 이직 준비 · {agenda['date']} · {agenda['minutes']}분"]
    lines.extend(f"{block['minutes']}분 · {block['title']}\n{block['task']}"
                 for block in agenda['blocks'])
    diagnostic = agenda['diagnostic_results']
    lines.append(f"Core {agenda['core_completed']}/{agenda['core_total']} · "
                 f"최근 미공개 Medium 35분 내 독립 풀이 {diagnostic['timed_independent']}/{diagnostic['attempted']}")
    lines.append('오늘 만든 결과물이나 막힌 지점을 이 채팅에 보내면 다음 연습을 같이 정리합니다.')
    return '\n\n'.join(lines)


def parse_args(argv=None) -> argparse.Namespace:
    home = Path(os.environ.get('HERMES_HOME', '~/.hermes')).expanduser()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, default=home / 'data/interview/coach_state.json')
    parser.add_argument('--catalog', type=Path, default=home / 'skills/career/interview-prep/references/coach_catalog.json')
    parser.add_argument('--date', default=date.today().isoformat(), help='Local date YYYY-MM-DD')
    sub = parser.add_subparsers(dest='command', required=True)
    external = sub.add_parser('import-coding-history')
    external.add_argument('--file', required=True, type=Path)
    external.add_argument('--chatgpt-home', type=Path, default=home / 'data/chatgpt')
    external.add_argument('--leetcode-history', type=Path, default=home / 'data/interview/leetcode_history.json')
    select = sub.add_parser('plan')
    select.add_argument('track', choices=TRACKS)
    follow_up = select.add_mutually_exclusive_group()
    follow_up.add_argument('--next', action='store_true', dest='next_assignment',
                           help='open the next uncompleted curriculum problem')
    follow_up.add_argument('--review', action='store_true', dest='review_assignment',
                           help='open the highest-value completed problem for review')
    follow_up.add_argument('--blind', action='store_true', help='open a review with its pattern hidden')
    follow_up.add_argument('--scheduled', action='store_true', help='open the scheduled Core practice')
    follow_up.add_argument('--diagnostic', action='store_true', help='open an unseen Core Medium diagnostic')
    follow_up.add_argument('--company-diagnostic', action='store_true',
                           help='open the company Medium earned by completing practice sets')
    select.add_argument('--format', choices=('text', 'json'), default='text')
    sub.add_parser('coding-navigation')
    sub.add_parser('refresh-coding-review-dates', help='apply the level-three hint rule to pending legacy reviews')
    sub.add_parser('company-evidence-status')
    company_import = sub.add_parser('import-company-evidence')
    source = company_import.add_mutually_exclusive_group(required=True)
    source.add_argument('--file', type=Path)
    source.add_argument('--stdin', action='store_true')
    company_import.add_argument('--confirmed-premium', action='store_true', required=True)
    exporter = sub.add_parser('import-company-export')
    input_source = exporter.add_mutually_exclusive_group(required=True)
    input_source.add_argument('--file', type=Path)
    input_source.add_argument('--stdin', action='store_true')
    exporter.add_argument('--filename', help='original Chrome Download filename for stdin')
    scan = sub.add_parser('scan-company-exports')
    scan.add_argument('--directory', type=Path, action='append')
    scan.add_argument('--notify', action='store_true')
    top = sub.add_parser('company-top')
    top.add_argument('--company', default='Google')
    top.add_argument('--window', choices=tuple(EXPORT_WINDOWS.values()), default='last_3_months')
    top.add_argument('--limit', type=int, default=10)
    sub.add_parser('company-settings')
    weights = sub.add_parser('coding-priority-weights')
    changes = weights.add_mutually_exclusive_group(required=True)
    changes.add_argument('--stdin', action='store_true')
    changes.add_argument('--reset', action='store_true')
    daily = sub.add_parser('career-plan')
    daily.add_argument('--format', choices=('text', 'json'), default='text')
    for command in ('coding-skip', 'coding-resume', 'coding-topic', 'coding-foundation',
                    'coding-problem', 'coding-current', 'coding-daily'):
        navigation = sub.add_parser(command)
        navigation.add_argument('--expected-assignment', required=True,
                                help='current assignment ID, or an empty string when none is active')
        if command == 'coding-topic':
            navigation.add_argument('--topic', required=True)
        elif command in ('coding-foundation', 'coding-problem', 'coding-daily'):
            navigation.add_argument('--problem', required=True)
        elif command in ('coding-skip', 'coding-resume'):
            navigation.add_argument('--assignment', required=True)
    for command in ('hint', 'solution'):
        assistance = sub.add_parser(command)
        assistance.add_argument('--assignment', required=True)
        if command == 'solution':
            assistance.add_argument('--explicit-request', required=True, action='store_true')
    for command in ('log-coding', 'log-design'):
        log = sub.add_parser(command)
        log.add_argument('--assignment', required=True)
        log.add_argument('--duration', required=True, type=int)
        log.add_argument('--confidence', required=True, type=int)
        if command == 'log-coding':
            log.add_argument('--independent', required=True, choices=('yes', 'no'))
            log.add_argument('--hint-level', required=True, type=int)
            log.add_argument('--solution-viewed', required=True, choices=('yes', 'no'))
            log.add_argument('--lesson', required=True)
            log.add_argument('--english-explained', choices=('yes', 'no'), default=argparse.SUPPRESS)
            log.add_argument('--tests-and-complexity', choices=('yes', 'no'), default=argparse.SUPPRESS)
        else:
            for dimension in DIMENSIONS:
                log.add_argument('--' + dimension.replace('_', '-') + '-score', required=True, type=int)
            log.add_argument('--next-improvement', required=True)
    answer = sub.add_parser('design-answer')
    answer.add_argument('--assignment', required=True)
    answer.add_argument('--answer', required=True)
    followup = sub.add_parser('design-followup')
    followup.add_argument('--assignment', required=True)
    followup.add_argument('--question', required=True)
    followup.add_argument('--answer', default='')
    evaluation = sub.add_parser('design-feedback')
    evaluation.add_argument('--assignment', required=True)
    evaluation.add_argument('--duration', required=True, type=int)
    evaluation.add_argument('--evaluation-json', required=True)
    solution = sub.add_parser('design-solution')
    solution.add_argument('--assignment', required=True)
    for command in ('design-history', 'design-weakness', 'design-progress', 'design-review'):
        sub.add_parser(command)
    sub.add_parser('weekly')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        date.fromisoformat(args.date)
        catalog = json.loads(args.catalog.expanduser().read_text())
        path = args.state.expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        with ExitStack() as stack:
            lock = stack.enter_context(path.with_suffix('.lock').open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = load_state(path)
            before = deepcopy(state)
            company_path = path.with_name('leetcode_company_evidence.json')
            company_write = args.command in ('import-company-evidence', 'coding-priority-weights',
                                             'import-company-export', 'scan-company-exports', 'company-settings')
            company_read = (args.command in ('coding-navigation', 'coding-topic', 'coding-skip', 'coding-daily',
                                            'company-evidence-status', 'weekly', 'career-plan')
                            or args.command == 'company-top' or args.command == 'plan' and args.track == 'coding')
            if company_write:
                company_lock = stack.enter_context(company_path.with_suffix('.lock').open('a'))
                fcntl.flock(company_lock, fcntl.LOCK_EX)
            if (company_write or company_read) and company_policy(catalog):
                company_store = attach_company_priority(catalog, company_path, args.date, strict=company_write)
            elif company_write:
                raise ValueError('코딩 카탈로그에 추천 정책이 없습니다.')
            if args.command == 'import-company-export':
                if args.stdin:
                    if not args.filename:
                        raise ValueError('원본 CSV 파일명이 필요합니다.')
                    filename, raw = args.filename, sys.stdin.buffer.read(EXPORT_LIMIT + 1)
                else:
                    filename, raw = args.file.name, read_export_file(args.file.expanduser())
                result = import_company_export(raw, filename, catalog, company_store, state,
                                               company_path, args.date, datetime.now(timezone.utc))
                if result['added']:
                    save_state(company_path, company_store)
                output = json.dumps(result, ensure_ascii=False)
            elif args.command == 'scan-company-exports':
                # The existing workspace link can receive files from another PC.
                downloads = Path.home() / 'Downloads'
                directories = args.directory or [downloads, downloads / 'Jun', path.parent / 'company-inbox']
                result = scan_company_exports(catalog, company_store, state, company_path, args.date,
                                              datetime.now(timezone.utc), [p.expanduser() for p in directories])
                notice = '[SILENT]'
                failures = sorted(set(result['failed']))
                should_save = bool(result['imported']) or failures != company_store.get('scan_failures', [])
                if should_save:
                    company_store['scan_failures'] = failures
                status = company_export_status(catalog, company_store, args.date)
                if args.notify:
                    imported = result['imported']
                    due = status['refresh_due']
                    days = status['settings']['refresh_days']
                    last_notice = company_store.get('last_refresh_notice')
                    lines = []
                    if imported:
                        labels = sorted({f"{row['company']} ({row['total_questions']}문제)" for row in imported})
                        lines.append('Jun · 기업 자료 등록 완료\n' + ', '.join(labels))
                    if due and (not last_notice or args.date >=
                                (date.fromisoformat(last_notice) + timedelta(days=days)).isoformat()):
                        lines.append('Jun · 기업 자료 갱신 대상\n' + ', '.join(row['company'] for row in due)
                                     + '\nChrome에서 Export하면 다운로드 파일을 가져옵니다.')
                        company_store['last_refresh_notice'] = args.date
                        should_save = True
                    if lines:
                        notice = '\n\n'.join(lines)
                if should_save:
                    save_state(company_path, company_store)
                output = notice if args.notify else json.dumps({**result, 'status': status}, ensure_ascii=False)
            elif args.command == 'company-top':
                _integer(args.limit, 'limit', 1, 50)
                output = json.dumps(company_top(catalog, company_store, args.date, args.company, args.window,
                                               args.limit), ensure_ascii=False)
            elif args.command == 'company-settings':
                supplied = validate_company_settings(json.loads(sys.stdin.read(16384)))
                companies = [canonical_company(name, catalog, company_store) for name in supplied['companies']]
                settings = validate_company_settings({**supplied, 'companies': companies})
                if settings != company_settings(catalog, company_store):
                    company_store['company_settings'] = settings
                    save_state(company_path, company_store)
                output = json.dumps(settings, ensure_ascii=False)
            elif args.command == 'import-company-evidence':
                if args.file and args.file.expanduser().stat().st_size > 2_000_000:
                    raise ValueError('CSV는 최대 2MB입니다.')
                data = (sys.stdin.read(2_000_001) if args.stdin
                        else args.file.expanduser().read_text(encoding='utf-8-sig'))
                if len(data.encode('utf-8')) > 2_000_000:
                    raise ValueError('CSV는 최대 2MB입니다.')
                observations = company_observations(data, catalog, datetime.now(timezone.utc))
                result = merge_company_observations(company_store, observations)
                if result['added']:
                    save_state(company_path, company_store)
                output = json.dumps(result, ensure_ascii=False)
            elif args.command == 'coding-priority-weights':
                defaults = company_policy(catalog)['weights']
                if args.reset:
                    if 'weights' in company_store:
                        del company_store['weights']
                        save_state(company_path, company_store)
                    output = json.dumps(defaults)
                else:
                    weights = validate_priority_weights(json.loads(sys.stdin.read(4096)), defaults)
                    if weights != company_store.get('weights', defaults):
                        company_store['weights'] = weights
                        save_state(company_path, company_store)
                    output = json.dumps(weights)
            elif args.command == 'company-evidence-status':
                output = json.dumps(premium_priority_summary(state, catalog, args.date), ensure_ascii=False)
            elif args.command == 'import-coding-history':
                payload = json.loads(args.file.expanduser().read_text())
                chat_id = payload['chat_id']
                if not isinstance(chat_id, str) or not re.fullmatch(
                        r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', chat_id):
                    raise ValueError('Invalid conversation ID.')
                root = args.chatgpt_home.expanduser()
                result = import_coding_history(
                    state, catalog, args.date, payload,
                    json.loads(args.leetcode_history.expanduser().read_text()),
                    json.loads((root / 'browser-chats' / (chat_id + '.json')).read_text()),
                    json.loads((root / 'browser-project.json').read_text()))
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command == 'plan':
                seen = seen_leetcode_problems(path.with_name('leetcode_history.json'))
                if args.diagnostic or args.company_diagnostic:
                    if args.track != 'coding':
                        raise ValueError('Unseen diagnostics require the coding track.')
                    if args.company_diagnostic:
                        result = plan_company_diagnostic(state, catalog, args.date, seen)
                        if result is None:
                            raise NoCodingProblems('지금 열 수 있는 기업 기출 진단이 없습니다.')
                    else:
                        result = plan_diagnostic(state, catalog, args.date, seen)
                else:
                    result = plan(state, catalog, args.track, args.date, args.next_assignment,
                                  args.review_assignment or args.blind,
                                  scheduled=args.scheduled, blind=args.blind, seen=seen)
                output = render_message(result, catalog) if args.format == 'text' else json.dumps(result, indent=2)
                if (args.format == 'text' and args.scheduled and 'block_index' in result
                        and has_weak_core_review(state, catalog, args.date)):
                    output += '\n\nA weak Core problem is due. Use 복습하기 in Jun for a separate review.'
            elif args.command == 'coding-navigation':
                seen = seen_leetcode_problems(path.with_name('leetcode_history.json'))
                output = json.dumps(coding_navigation_snapshot(state, catalog, args.date, seen),
                                    indent=2, ensure_ascii=False)
            elif args.command == 'refresh-coding-review-dates':
                output = json.dumps(refresh_coding_review_dates(state, args.date), indent=2)
            elif args.command == 'career-plan':
                agenda = career_plan(state, catalog, args.date,
                                     seen_leetcode_problems(path.with_name('leetcode_history.json')))
                output = render_career_plan(agenda) if args.format == 'text' else json.dumps(agenda, ensure_ascii=False)
            elif args.command in ('coding-skip', 'coding-resume', 'coding-topic', 'coding-foundation',
                                  'coding-problem', 'coding-current', 'coding-daily'):
                result = coding_navigation_action(
                    state, catalog, args.date, args.command.removeprefix('coding-'),
                    args.expected_assignment or None,
                    assignment_id=getattr(args, 'assignment', None),
                    topic=getattr(args, 'topic', None), problem=getattr(args, 'problem', None),
                    seen=seen_leetcode_problems(path.with_name('leetcode_history.json')))
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command in ('hint', 'solution'):
                if state['assignments'][args.assignment]['item_id'] in archived_coding_ids(catalog):
                    raise ValueError('이 문제는 코딩 과제에서 보관 처리되었습니다.')
                result = record_hint(state, args.assignment, args.command == 'solution')
                output = json.dumps(result, indent=2)
            elif args.command.startswith('log-'):
                expected = 'coding' if args.command == 'log-coding' else 'system_design'
                if state['assignments'][args.assignment]['track'] != expected:
                    raise ValueError('Assignment does not match the requested track.')
                feedback = {k: v for k, v in vars(args).items() if k in (
                    'duration', 'confidence', 'independent', 'hint_level', 'solution_viewed',
                    'english_explained', 'tests_and_complexity', 'lesson',
                    'next_improvement', *(d + '_score' for d in DIMENSIONS))}
                for key in ('independent', 'solution_viewed', 'english_explained', 'tests_and_complexity'):
                    if key in feedback:
                        feedback[key] = feedback[key] == 'yes'
                seen = seen_leetcode_problems(path.with_name('leetcode_history.json')) if expected == 'coding' else frozenset()
                result = record_session(state, catalog, args.assignment, args.date, feedback, seen=seen)
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command == 'design-answer':
                result = record_design_answer(state, args.assignment, args.answer)
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command == 'design-followup':
                result = record_design_followup(
                    state, args.assignment, args.question, args.answer)
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command == 'design-feedback':
                evaluation = json.loads(args.evaluation_json)
                result = record_design_evaluation(
                    state, catalog, args.assignment, args.date, args.duration, evaluation)
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command == 'design-solution':
                result = reveal_design_solution(state, catalog, args.assignment)
                output = json.dumps(result, indent=2, ensure_ascii=False)
            elif args.command == 'design-history':
                output = json.dumps(state['system_design'], indent=2, ensure_ascii=False)
            elif args.command == 'design-weakness':
                output = json.dumps(recurring_design_weaknesses(state, args.date).most_common(),
                                    indent=2, ensure_ascii=False)
            elif args.command == 'design-progress':
                output = json.dumps(design_progress(state, catalog, args.date),
                                    indent=2, ensure_ascii=False)
            elif args.command == 'design-review':
                output = json.dumps(design_review_exercise(state, args.date),
                                    indent=2, ensure_ascii=False)
            else:
                output = json.dumps(weekly_report(state, catalog, args.date), indent=2, ensure_ascii=False)
            if state != before:
                save_state(path, state)
        print(output)
        return 0
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        print(f'Interview coach error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
