# __author__ = 'David Choi (bestshoot21@gmail.com)'
"""Render topic/skip controls and HQ connection notices with real workbench JS."""
import json
from pathlib import Path
import subprocess


def render(function, data, *arguments):
    source = Path(__file__).resolve().parents[1] / 'browser/observatory/workbench.js'
    script = '''const fs=require('fs'), vm=require('vm');
const arguments_=JSON.parse(fs.readFileSync(0,'utf8'));
const context={$:()=>({}),window:{},setInterval:()=>0,
esc:value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))};
vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),context);
process.stdout.write(context[process.argv[2]](...arguments_));'''
    return subprocess.run(['node', '-e', script, str(source), function], input=json.dumps([data, *arguments]),
                          capture_output=True, text=True, check=True, timeout=10).stdout


def test_topic_lists_show_difficulty_progress_and_saved_problem_actions():
    data = {'pending': [{'id': 'coding:first'}], 'coding_navigation': {
        'selected_topic': 'Two Pointers', 'previous_topic': 'HashMap',
        'topics': [{'name': 'Two Pointers', 'completed_count': 1, 'problems': [
            {'item_id': 'valid-palindrome', 'name': 'Valid Palindrome', 'difficulty': 'Easy', 'status': 'completed'},
            {'item_id': 'trapping-rain-water', 'name': 'Trapping Rain Water <img>', 'difficulty': 'Hard',
             'status': 'skipped', 'assignment': 'coding:first"onclick="bad'},
            {'item_id': 'move-zeroes', 'name': 'Move Zeroes', 'difficulty': 'Easy',
             'status': 'paused', 'assignment': 'coding:second'}]}],
        'skip_history': [{'assignment': 'coding:first', 'item_id': 'trapping-rain-water',
                          'name': 'Trapping Rain Water', 'difficulty': 'Hard', 'topic': 'Two Pointers',
                          'skip_dates': ['2026-10-08', '2026-10-09'], 'status': 'skipped'}]}}
    html = render('codingNavigationCard', data)
    assert '1 / 3 완료' in html and 'Hard · 스킵' in html
    assert 'data-coding-topic="HashMap"' in html
    assert 'data-coding-resume="coding:second"' in html
    assert '스킵 기록 · 1문제' in html and '최근 스킵 2026-10-09 · 2회' in html
    assert '&lt;img&gt;' in html and '<img>' not in html
    assert '"onclick=' not in html


def test_completed_skip_history_retains_record_without_resume_button():
    html = render('codingNavigationCard', {'coding_navigation': {
        'topics': [{'name': 'HashMap', 'completed_count': 1, 'problems': []}],
        'skip_history': [{'assignment': 'coding:old', 'name': 'Contains Duplicate',
                          'skip_dates': ['2026-10-09'], 'status': 'completed'}]}})
    assert 'Contains Duplicate' in html and '완료' in html
    assert 'data-coding-resume' not in html


def test_five_problem_view_uses_pattern_labels_and_shows_review_dates():
    tree = 'Tree / BFS / DFS'
    html = render('codingPracticeSets', {'today': '2026-12-07', 'coding_navigation': {
        'selected_topic': tree, 'topics': [{'name': tree}],
        'practice_sets': [
            {'id': 'tree-bfs', 'topic': tree, 'name': 'Tree · BFS 레벨 순회', 'completed_count': 1,
             'problems': [{'item_id': 'minimum-depth-of-binary-tree', 'name': 'Minimum Depth of Binary Tree',
                           'leetcode_id': 111, 'difficulty': 'Easy', 'kind': 'foundation',
                           'status': 'completed', 'review_date': '2026-12-07'}]},
            {'id': 'tree-dfs', 'topic': tree, 'name': 'Tree · 재귀 DFS 기초', 'completed_count': 0,
             'problems': [{'item_id': 'maximum-depth-of-binary-tree', 'name': 'Maximum Depth of Binary Tree',
                           'leetcode_id': 104, 'difficulty': 'Easy', 'status': 'upcoming'}]},
            {'id': 'array-matrix', 'topic': 'Array / Matrix', 'name': '2D 배열 · 순회와 제자리 변경',
             'completed_count': 0, 'problems': [
                 {'item_id': 'transpose-matrix', 'name': 'Transpose Matrix', 'leetcode_id': 867,
                  'difficulty': 'Easy', 'kind': 'extra', 'status': 'upcoming'}]},
        ]}})
    assert '유형별 5문제' in html and 'Tree / BST' in html
    assert 'BFS 레벨 순회' in html and '재귀 DFS 기초' in html
    assert '복습일 도래 · 2026-12-07' in html and '복습 1개' in html
    assert '111. Minimum Depth of Binary Tree' in html
    assert 'data-coding-problem="minimum-depth-of-binary-tree"' in html
    assert 'href="https://leetcode.com/problems/minimum-depth-of-binary-tree/"' in html
    assert 'Array / Matrix' in html and '867. Transpose Matrix' in html


def test_curriculum_opens_only_the_set_for_the_problem_shown_today():
    tree = 'Tree / BFS / DFS'
    groups = [
        {'id': 'tree-bfs', 'topic': tree, 'name': 'BFS', 'completed_count': 1, 'problems': [
            {'item_id': 'binary-tree-level-order-traversal', 'status': 'completed'},
            {'item_id': 'average-of-levels-in-binary-tree', 'status': 'upcoming'}]},
        {'id': 'tree-bst', 'topic': tree, 'name': 'BST', 'completed_count': 0, 'problems': [
            {'item_id': 'kth-smallest-element-in-a-bst', 'status': 'active'}]},
        {'id': 'hash-lookup', 'topic': 'HashMap', 'name': 'HashMap', 'completed_count': 1, 'problems': [
            {'item_id': 'two-sum', 'status': 'completed'}]},
    ]
    data = {'pending': [{'id': 'active', 'item_id': 'kth-smallest-element-in-a-bst'}],
            'pending_reviews': [{'id': 'review', 'item_id': 'two-sum'}],
            'coding_navigation': {'topics': [], 'practice_sets': groups,
                                  'selected_topic': tree, 'active_assignment': 'active'}}
    html = render('codingPracticeSets', data)
    assert 'data-practice-panel="topic-Tree / BFS / DFS" data-current-practice="topic" open>' in html
    assert 'data-practice-panel="set-tree-bst" data-current-practice="set" open>' in html
    assert 'data-practice-panel="set-tree-bfs">' in html
    data['coding_navigation']['selected_review'] = 'review'
    html = render('codingPracticeSets', data)
    assert 'data-practice-panel="topic-HashMap" data-current-practice="topic" open>' in html
    assert 'data-practice-panel="set-hash-lookup" data-current-practice="set" open>' in html
    assert 'data-practice-panel="topic-Tree / BFS / DFS">' in html
    assert 'data-practice-panel="set-tree-bst">' in html


def test_jun_header_combines_supplemental_tiers_and_preserves_zero_progress():
    progress = {key: {'completed': done, 'total': total} for key, done, total in (
        ('overall', 33, 150), ('core', 25, 54), ('foundation', 2, 15), ('variant', 0, 22),
        ('dp', 1, 5), ('optional', 2, 8), ('extra', 3, 46))}
    html = render('codingProgressSummary', {'practice_progress': progress})
    assert 'aria-label="전체 진행률" value="33" max="150"' in html
    assert html.count('data-coding-tier=') == 4
    for key, label, done, total in (
            ('core', 'Core', 25, 54), ('foundation', '기초', 2, 15), ('variant', '핵심 변형', 0, 22),
            ('extra', '추가 학습', 6, 59)):
        assert f'data-coding-tier="{key}"' in html
        assert f'>{label} <span aria-hidden="true">›</span></button></dt><dd>{done} / {total}</dd>' in html
    assert 'data-coding-tier' not in render('codingProgressSummary', {'practice_progress': progress}, False)
    assert 'aria-label="Core 진행률" value="25" max="54"' in render(
        'codingProgressSummary', {'core_completed': 25, 'core_total': 54})


def test_interview_tips_render_both_languages_and_escape_content():
    tip = {key: {'ko': '한국어 설명 <script>', 'en': 'English explanation & examples'}
           for key in ('signal', 'approach', 'time', 'space', 'phrase')}
    html = render('codingInterviewTip', {'id': 'tree-bfs', 'interview_tip': tip})
    assert '<details class="coding-interview-tip" data-practice-panel="tip-tree-bfs">' in html
    for label in ('유형 판단', '풀이 접근', '시간복잡도', '공간복잡도', '면접에서 이렇게 말해요'):
        assert label in html
    assert html.count('<p lang="ko">한국어 설명 &lt;script&gt;</p>') == 5
    assert html.count('<p lang="en">English explanation &amp; examples</p>') == 5
    assert render('codingInterviewTip', {'id': 'tree-bfs'}) == ''


def test_today_problem_shows_two_companion_links_in_its_heading():
    rows = [
        {'item_id': 'binary-tree-paths', 'name': 'Binary Tree Paths', 'leetcode_id': 257,
         'difficulty': 'Easy', 'completed': True},
        {'item_id': 'path-sum-ii', 'name': 'Path Sum II', 'leetcode_id': 113, 'difficulty': 'Medium'},
        {'item_id': 'smallest-string-starting-from-leaf', 'name': 'Smallest String Starting From Leaf',
         'leetcode_id': 988, 'difficulty': 'Medium'},
    ]
    data = {'coding_navigation': {'daily_practice': {'anchor': 'path-sum-ii', 'problems': rows}}}
    assignment = {'item_id': 'path-sum-ii', 'item': {'name': 'Path Sum II'}}
    for current in (assignment, None):
        html = render('codingStudyDesk', data, current)
        heading = html[html.index('class="jun-session-heading"'):html.index('class="desk-actions')]
        assert heading.index('<h2>Path Sum II</h2>') < heading.index('같은 유형 복습')
        assert heading.count('data-coding-daily=') == 2
        assert 'href="https://leetcode.com/problems/binary-tree-paths/"' in heading
        assert 'href="https://leetcode.com/problems/smallest-string-starting-from-leaf/"' in heading
        assert 'data-coding-daily="path-sum-ii"' not in html

    for current in ({**assignment, 'diagnostic': True}, {**assignment, 'blind': True},
                    {**assignment, 'item_id': 'different-problem'}):
        assert 'data-coding-daily' not in render('codingStudyDesk', data, current)


def test_jun_curriculum_filters_by_progress_tier_and_shows_tags():
    problems = [
        {'item_id': 'validate-binary-search-tree', 'name': 'Validate Binary Search Tree', 'leetcode_id': 98,
         'difficulty': 'Medium', 'tier': 'core', 'status': 'completed'},
        {'item_id': 'lowest-common-ancestor-of-a-binary-search-tree', 'name': 'Lowest Common Ancestor',
         'leetcode_id': 235, 'difficulty': 'Medium', 'tier': 'extra', 'status': 'upcoming'},
        {'item_id': 'climbing-stairs', 'name': 'Climbing Stairs', 'leetcode_id': 70,
         'difficulty': 'Easy', 'tier': 'dp', 'status': 'completed'},
        {'item_id': 'merge-intervals', 'name': 'Merge Intervals', 'leetcode_id': 56,
         'difficulty': 'Medium', 'tier': 'optional', 'status': 'accepted'},
    ]
    data = {'coding_navigation': {'topics': [], 'practice_sets': [
        {'id': 'tree-bst', 'topic': 'Tree / BFS / DFS', 'name': 'BST', 'completed_count': 3, 'problems': problems}
    ]}}
    all_rows = render('codingPracticeSets', data)
    assert 'class="coding-tier-tag">Core' in all_rows and all_rows.count('class="coding-tier-tag">추가 학습') == 3
    extras = render('codingPracticeSets', data, 'extra')
    assert '추가 학습 문제' in extras and '선택 문제는 배정 순서에서 주제를 고르면' in extras
    assert all(name in extras for name in ('235. Lowest Common Ancestor', '70. Climbing Stairs', '56. Merge Intervals'))
    assert '2 / 3 완료' in extras
    assert '98. Validate Binary Search Tree' not in extras and '전체 보기' in extras


def test_jun_explains_fixed_curriculum_order_without_disclosing_blind_evidence():
    topic = 'Tree / BFS / DFS'
    nav = {'fixed_order_topics': [topic], 'topics': [{
        'name': topic, 'label': 'Tree / BST', 'problems': [
            {'name': 'Kth Smallest Element in a BST', 'status': 'skipped'},
            {'name': 'Path Sum II', 'status': 'active'},
        ],
    }]}
    assignment = {'id': 'coding:today', 'item': {'name': 'Path Sum II'}, 'session_type': 'new',
                  'pattern_block': topic, 'block_index': 2, 'block_size': 10,
                  'priority': {'companies': ['Amazon', 'Google', 'Salesforce']}}
    html = render('codingStudyDesk', {'coding_navigation': nav}, assignment)
    assert '왜 이 문제인가요?' in html and 'Tree / BST Core 2/10 순서' in html
    assert '(Kth Smallest Element in a BST)를 스킵해서' in html
    assert 'Amazon, Google, Salesforce' in html
    blind = render('codingStudyDesk', {'coding_navigation': nav},
                   {**assignment, 'blind': True, 'diagnostic': True, 'company_checkpoint': 1})
    assert '5문제 묶음 두 개를 마쳐' in blind
    assert 'Tree / BST' not in blind and 'Salesforce' not in blind


def test_mission_shows_skip_only_for_new_problem_and_keeps_topic_controls():
    item = {'name': 'Hard Problem', 'goal': 'Try it', 'pattern': 'Two Pointers'}
    assignment = {'id': 'coding:first', 'date': '2026-10-09', 'session_type': 'new', 'item': item}
    data = {'room': 'coding', 'track': 'coding', 'pending': [assignment], 'completed': [],
            'coding_reviews': {'items': [], 'ready_count': 0}, 'coding_navigation': {
                'topics': [{'name': 'Two Pointers', 'completed_count': 0, 'problems': []}]}}
    assert '잠시 스킵 · 다음 문제' in render('junDesk', data)
    assignment['session_type'] = 'review'
    assert '잠시 스킵 · 다음 문제' not in render('junDesk', data)
    assert '최신 문제로 돌아가기' in render('junDesk', data)


def test_curricula_and_scheduled_blind_review_hide_revealing_material():
    item = {'name': 'A specific problem', 'goal': 'A revealing objective',
            'pattern': 'Specific pattern', 'leetcode_url': 'https://leetcode.com/problems/two-sum/',
            'neetcode_url': 'https://neetcode.io/problems/two-integer-sum/question'}
    review = {'id': 'coding:review', 'date': '2026-10-09', 'session_type': 'review',
              'scheduled': True, 'blind': True, 'item': item}
    data = {'room': 'coding', 'track': 'coding', 'pending': [], 'pending_reviews': [review],
            'coding_navigation': {'core_completed': 23, 'core_total': 54, 'variant_completed': 2,
                                  'topics': [{'name': 'HashMap', 'problems': [], 'completed_count': 6}],
                                  'optional_topics': [{'name': 'Backtracking', 'problems': [], 'completed_count': 0}],
                                  'deferred_topics': [{'name': 'Dynamic Programming', 'status': 'disabled'},
                                                      {'name': 'Practical Coding', 'status': 'separate_track'}]}}
    tiers = render('codingNavigationCard', data)
    assert all(tier in tiers for tier in ('Core Curriculum', 'Optional Curriculum', 'Deferred Curriculum'))
    assert '23 / 54' in tiers and 'Dynamic Programming · 비활성' in tiers
    assert 'Practical Coding · 별도 실무형 코딩 트랙' in tiers
    html = render('junDesk', data)
    assert 'Blind Review' in html and 'A specific problem' in html and 'leetcode.com' in html
    assert all(value not in html for value in
               ('Specific pattern', 'A revealing objective', 'neetcode.io', 'Core Curriculum', '풀이 기록', 'role="tab"'))


def test_jun_study_default_keeps_feedback_compact_and_other_views_available():
    problem = {'name': 'Sample problem', 'difficulty': 'Medium', 'pattern': 'Stack',
               'leetcode_url': 'https://leetcode.com/problems/daily-temperatures/'}
    data = {'room': 'coding', 'pending': [{'id': 'coding:today', 'item': problem, 'session_type': 'new'}],
            'coding_navigation': {'review_available': True, 'diagnostic_available': True}, 'completed': []}
    html = render('junDesk', data)
    assert 'id="jun-tab-study" aria-controls="jun-panel-study" data-jun-view="study" aria-selected="true"' in html
    for view in ('curriculum', 'records', 'settings'):
        assert f'aria-labelledby="jun-tab-{view}" tabindex="0" hidden' in html
    assert 'data-assignment="coding:today">\n    <summary>풀이 결과 기록' in html
    assert 'class="primary desk-link" href="https://leetcode.com/problems/daily-temperatures/"' in html
    assert '복습·실전 연습' in html and '처음 보는 문제 진단' in html


def test_company_checkpoint_shows_start_and_feedback_without_giving_away_pattern():
    check = {'next_at': 2, 'due': True, 'available': True, 'pending': False, 'attempted': 0}
    data = {'room': 'coding', 'coding_navigation': {'company_diagnostic': check}}
    ready = render('junDesk', data)
    assert '기업 기출 Medium 진단' in ready and 'id="desk-company-diagnostic"' in ready
    data['pending_diagnostics'] = [{
        'id': 'coding:checkpoint', 'session_type': 'new', 'diagnostic': True, 'blind': True,
        'company_checkpoint': 1,
        'item': {'name': 'Unseen Medium', 'pattern': 'Hidden Pattern', 'goal': 'Hidden Goal',
                 'leetcode_url': 'https://leetcode.com/problems/4sum-ii/'},
    }]
    opened = render('junDesk', data)
    assert 'Unseen Medium' in opened and '이미 본 문제 · 제외' in opened
    assert 'name="tests_and_complexity"' in opened and '시간·공간 복잡도' in opened
    assert 'Hidden Pattern' not in opened and 'Hidden Goal' not in opened


def test_hq_connection_card_distinguishes_delivery_failure_and_unverified_recovery():
    html = render('connectionHealthCard', {'checked_at': '2026-10-09', 'last_delivery_ok': False,
        'pending_count': 1, 'services': [{'service': 'chatgpt_sync', 'status': 'failed', 'reason': 'sync_failed'},
            {'service': 'kakao', 'status': 'unknown', 'incident_open': True}],
        'events': [{'service': 'chatgpt_sync', 'kind': 'failed', 'time': '2026-10-09', 'reason': 'sync_failed'}]})
    assert '전송 대기 알림' in html and '다음 검사에서 다시 전송' in html
    assert '자료 갱신 실패' in html and '기존 장애 · 복구 미확인' in html
    assert 'Hermes Telegram 채팅룸' in html and '최근 장애·복구 기록 1건' in html


def test_ask_leet_transcripts_render_by_speaker_as_plain_text():
    html = render('codingReviewCard', {'coding_reviews': {'ready_count': 0, 'items': [
        {'slug': 'min-stack', 'title': 'Min Stack', 'ask_leet': [
            {'title': 'Stack <help>', 'messages': [{'role': 'user', 'text': 'Why <here>?'},
                                                  {'role': 'assistant', 'text': 'Use two stacks.'}]}]}]}})
    assert 'Ask Leet · Stack &lt;help&gt; · 2개 메시지' in html
    assert '<b>내 메시지</b><br>Why &lt;here&gt;?' in html
    assert '<b>Ask Leet 답변</b><br>Use two stacks.' in html
    assert '<here>' not in html


def test_practice_room_plan_shows_timed_blocks_links_and_diagnostic_progress():
    html = render('careerPlanCard', {'date': '2026-12-06', 'minutes': 180,
        'core_completed': 15, 'core_total': 54, 'diagnostic_results': {
            'attempted': 3, 'timed_independent': 2}, 'blocks': [
            {'activity': 'coding', 'title': '코딩 면접', 'minutes': 75, 'task': '문제 풀기', 'room': 'coding'},
            {'activity': 'technical_practice', 'title': '시스템 디자인', 'minutes': 65, 'task': '면접 연습', 'room': 'design'},
            {'activity': 'outreach', 'title': '지원·네트워킹', 'minutes': 40, 'task': '지원서 준비', 'room': 'interview'}]})
    assert 'Today’s Plan' in html and '180 min' in html and '15/54' in html and '2/3' in html
    assert '<details data-theo-panel="coding"><summary lang="en"><b>LeetCode</b><span>75 min</span>' in html
    assert '<summary lang="en"><b>System Design</b><span>65 min</span>' in html
    assert '<summary lang="en"><b>Outreach</b><span>40 min</span></summary><h3>지원·네트워킹</h3>' in html
    assert 'data-open-desk="coding"' in html and 'data-open-desk="design"' in html


def test_premium_card_discloses_missing_evidence_and_escapes_observation_labels():
    weights = {'frequency_recency': 30, 'cross_company': 20, 'pattern': 20,
               'learner_need': 25, 'level_fit': 5}
    html = render('premiumCompanyCard', {
        'status': 'ready', 'weights': weights, 'observation_count': 10, 'matched_problems': 2, 'companies': 3,
        'csv_header': 'problem_id,company,window,collected_at',
        'recommendations': {'new': {'title': 'A new problem', 'score': 42.3,
            'components': {'frequency_recency': None, 'cross_company': .25},
            'evidence': [{'company': 'Meta', 'window_label': '<tag>', 'frequency': None,
                          'collected_at': '2026-12-01T01:00:00+00:00'}]}}})
    assert 'CSV 파일' in html and '추천 가중치 설정' in html
    assert '근거 없음' in html and '빈도 미표시' in html
    assert '42.3점' in html and 'Meta' in html and '&lt;tag&gt;' in html and '<tag>' not in html


def test_export_dashboard_shows_scope_change_and_ranks_without_report_counts():
    html = render('companyExportsCard', {'settings': {'companies': ['Google', 'tiktok', 'NVIDIA'], 'refresh_days': 14},
        'available_in_extension': ['Google', 'TikTok'], 'companies': ['Google'],
        'refresh_due': [{'company': 'Google'}], 'company_count': 1,
        'question_count': 20, 'total_imports': 1, 'latest_imports': [{'company': 'Google',
             'window': 'last_3_months', 'total_questions': 20, 'outdated_count': 1,
             'filename': 'leetcode_google-three-months_12012026.csv', 'exported_on': '2026-12-01',
             'imported_at': '2026-12-01T20:00:00+00:00', 'comparison': {
                'before': {'new': {'title': 'Original'}}, 'after': {'new': {'title': 'From Export'}}}}]})
    assert '활성 목록 1개 회사 · 20개 문제' in html
    assert 'Original → From Export' in html
    assert '아직 등록된 CSV 없음 · tiktok' in html
    assert '아직 등록된 CSV 없음 · Google' not in html
    assert '선택할 수 없는 대상 기업 · NVIDIA' in html
    assert '다운로드한 원본 CSV 선택' in html and '갱신 간격' in html
