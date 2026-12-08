# __author__ = 'David Choi (bestshoot21@gmail.com)'
"""Validate cron/jobs.yaml and the register_cron command builder."""
from pathlib import Path

import pytest

import register_cron as rc

REPO = Path(__file__).resolve().parent.parent
JOBS = REPO / "cron" / "jobs.yaml"
EXPECTED_JOBS = {
    "papers-digest", "interview-prep", "english-intake", "english-drill",
    "english-weekly-review", "english-podcast-daily", "english-podcast-weekend-review", "weekly-review",
    "leetcode-history-sync",
    "career-rewards-daily",
}


def test_jobs_yaml_loads_and_validates():
    jobs = rc.load_jobs(JOBS)
    names = {j["name"] for j in jobs}
    assert EXPECTED_JOBS <= names, f"missing expected jobs: {EXPECTED_JOBS - names}"


def test_defaults_applied_deliver_telegram():
    jobs = rc.load_jobs(JOBS)
    assert all(j["deliver"] == "telegram" for j in jobs if j["name"] not in
               ('leetcode-history-sync', 'chatgpt-project-sync'))
    assert next(j for j in jobs if j["name"] == "leetcode-history-sync")["deliver"] == 'local'


def test_daily_chatgpt_sync_is_local_script_only_and_registration_is_idempotent():
    job = next(job for job in rc.load_jobs(JOBS) if job['name'] == 'chatgpt-project-sync')
    assert job['schedule'] == '17 3 * * *'
    assert job['enabled'] is False
    assert job['deliver'] == 'local' and job['no_agent'] is True
    assert job['script'] == 'chatgpt_project_sync.sh'
    command = rc.build_create_command(job)
    assert '--no-agent' in command and command[command.index('--script') + 1] == job['script']
    assert command[command.index('--deliver') + 1] == 'local'
    assert '--no-agent' in rc.build_edit_command('existing', job)
    registered = {**job, 'schedule': {'expr': job['schedule']}}
    assert rc.registered_job_matches(registered, job, {})
    assert not rc.registered_job_matches(registered | {'no_agent': False}, job, {})


def test_leetcode_history_sync_is_read_only_and_has_no_delivery():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    sync = jobs["leetcode-history-sync"]
    assert sync["schedule"] == "35 6 * * *"
    assert "leetcode_sync.py sync" in sync["prompt"]
    assert "leetcode_sync.py ask-leet" in sync["prompt"]
    assert "read-only" in sync["prompt"]
    assert sync['script'] == 'leetcode_refresh.sh' and sync['no_agent'] is True
    assert 'leetcode_review.py prepare' in sync['prompt']
    command = rc.build_create_command(sync, environment={})
    assert '--no-agent' in command
    assert command[command.index('--deliver') + 1] == 'local'
    registered = {**sync, 'schedule': {'expr': sync['schedule']}}
    assert rc.registered_job_matches(registered, sync, {})


def test_papers_digest_uses_dedicated_telegram_chat_from_environment():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    papers = jobs["papers-digest"]
    assert papers["deliver_chat_id_env"] == "PAPERS_TELEGRAM_CHAT_ID"

    cmd = rc.build_create_command(
        papers,
        environment={"PAPERS_TELEGRAM_CHAT_ID": "-1001234567890"},
    )
    assert cmd[cmd.index("--deliver") + 1] == "telegram:-1001234567890"


def test_papers_digest_runs_twice_weekly_and_selects_three():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    papers = jobs["papers-digest"]
    assert papers["schedule"] == "50 8 * * 2,5"
    assert "exactly the three hottest high-signal papers" in papers["prompt"]


def test_interview_system_design_and_leetcode_use_separate_topic_chats():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    assert jobs["interview-prep"]["deliver_chat_id_env"] == (
        "INTERVIEW_TELEGRAM_CHAT_ID"
    )
    assert jobs["system-design-coach"]["deliver_chat_id_env"] == (
        "SYSTEM_DESIGN_TELEGRAM_CHAT_ID"
    )
    assert jobs["coding-coach"]["deliver_chat_id_env"] == (
        "LEETCODE_TELEGRAM_CHAT_ID"
    )
    assert "deliver_chat_id_env" not in jobs["weekly-review"]

    environment = {
        "INTERVIEW_TELEGRAM_CHAT_ID": "-1001111111111",
        "LEETCODE_TELEGRAM_CHAT_ID": "-1002222222222",
        "SYSTEM_DESIGN_TELEGRAM_CHAT_ID": "-1003333333333",
    }
    interview_cmd = rc.build_create_command(
        jobs["interview-prep"], environment=environment
    )
    design_cmd = rc.build_create_command(
        jobs["system-design-coach"], environment=environment
    )
    coding_cmd = rc.build_create_command(
        jobs["coding-coach"], environment=environment
    )
    assert interview_cmd[interview_cmd.index("--deliver") + 1] == (
        "telegram:-1001111111111"
    )
    assert design_cmd[design_cmd.index("--deliver") + 1] == (
        "telegram:-1003333333333"
    )
    assert coding_cmd[coding_cmd.index("--deliver") + 1] == (
        "telegram:-1002222222222"
    )


def test_papers_digest_requires_valid_dedicated_chat_id():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    papers = jobs["papers-digest"]
    with pytest.raises(ValueError, match="requires PAPERS_TELEGRAM_CHAT_ID"):
        rc.build_create_command(papers, environment={})
    with pytest.raises(ValueError, match="numeric Telegram chat ID"):
        rc.build_create_command(
            papers,
            environment={"PAPERS_TELEGRAM_CHAT_ID": "papers-room"},
        )


def test_scheduled_coding_covers_dp_and_company_checkpoints_before_consolidation():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    prompt = jobs["coding-coach"]["prompt"]

    assert "plan coding --scheduled" in prompt
    assert "Core variants and Blind Review" in prompt
    assert "via the separate workbench Review button" in prompt
    assert "two completed practice sets" in prompt
    assert "selected DP work" in prompt
    assert "Other Optional and Deferred problems stay off this schedule" in prompt


def test_reward_digest_is_staggered_and_never_claims_real_money_or_offers():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    reward = jobs["career-rewards-daily"]

    assert reward["schedule"] == "25 21 * * *"
    assert reward["deliver"] == "telegram"
    assert "reward_system.py notify" in reward["prompt"]
    assert "no monetary value" in reward["prompt"]


def test_env_file_loader_supports_export_and_quotes(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# local routing\n"
        "export PAPERS_TELEGRAM_CHAT_ID='-1001234567890'\n"
        "INVALID LINE\n"
    )
    assert rc.load_env_file(env_file) == {
        "PAPERS_TELEGRAM_CHAT_ID": "-1001234567890"
    }


def test_english_jobs_use_the_isolated_english_profile():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    assert jobs["english-intake"]["profile"] == "english"
    assert jobs["english-drill"]["profile"] == "english"
    assert jobs["english-weekly-review"]["profile"] == "english"
    assert "english-practice" not in jobs["weekly-review"]["skills"]


def test_english_podcast_job_sends_actual_watch_history_at_1800_in_existing_profile():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    podcast = jobs["english-podcast-daily"]
    assert podcast["schedule"] == "0 18 * * 1-5"
    assert podcast["profile"] == "english"
    assert podcast["deliver_chat_id_env"] == "ENGLISH_PODCAST_TELEGRAM_CHAT_ID"
    assert podcast["skills"] == ["english-podcast-coach"]
    assert "youtube_history.py" in podcast["prompt"]
    assert "notify to refresh the actual watch history" in podcast["prompt"]
    assert "including older days" in podcast["prompt"]
    assert "Daily English Podcast" in podcast["prompt"]
    assert "Podcast in the title (case insensitive)" in podcast["prompt"]
    assert "exactly one title and link" in podcast["prompt"]
    assert "english_podcast.py practice" in podcast["prompt"]
    assert "source_quote" in podcast["prompt"]
    assert "weakness_candidates" in podcast["prompt"]
    assert "never invent or substitute transcript quotations" in podcast["prompt"]
    assert "never read or send an old snapshot" in podcast["prompt"]

    command = rc.build_create_command(
        podcast, environment={"ENGLISH_PODCAST_TELEGRAM_CHAT_ID": "-1001234567894"}
    )
    assert command[command.index("--deliver") + 1] == "telegram:-1001234567894"


def test_podcast_weekend_reviews_share_route_and_only_use_archived_weekday_sources():
    jobs = {job['name']: job for job in rc.load_jobs(JOBS)}
    review = jobs['english-podcast-weekend-review']
    assert review['schedule'] == '0 18 * * 6,0'
    assert review['profile'] == 'english'
    assert review['deliver_chat_id_env'] == jobs['english-podcast-daily']['deliver_chat_id_env']
    assert 'english_podcast.py review' in review['prompt']
    assert 'never refresh YouTube history, download captions or recommend a new video' in review['prompt']


def test_calendar_brief_is_not_scheduled_while_integration_is_deferred():
    jobs = rc.load_jobs(JOBS)
    assert "morning-brief" not in {job["name"] for job in jobs}


def test_english_intake_coaches_without_feedback_on_weekdays():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    prompt = jobs["english-intake"]["prompt"]
    assert "Do not stay silent" in prompt
    assert "weaknesses" in prompt
    assert jobs["english-intake"]["schedule"] == "5 20 * * 1-6"
    assert "[SILENT]" not in prompt


def test_english_weekly_review_is_a_dedicated_sunday_job():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    review = jobs["english-weekly-review"]
    assert review["schedule"] == "15 20 * * 0"
    assert "Procedure E" in review["prompt"]
    assert "standalone weekly review" in review["prompt"]


def test_english_drill_always_includes_inline_answers():
    jobs = {job["name"]: job for job in rc.load_jobs(JOBS)}
    prompt = jobs["english-drill"]["prompt"]
    assert "each answer immediately below" in prompt
    assert "Never send a drill without answers" in prompt
    assert "separate answer key" in prompt


def test_build_create_command_shape():
    job = {
        "name": "papers-digest",
        "schedule": "30 8 * * 1-5",
        "prompt": "Send   my   digest",   # collapsed whitespace expected
        "skills": ["papers-digest"],
        "deliver": "whatsapp",
        "profile": "research",
    }
    cmd = rc.build_create_command(job)
    assert cmd[:3] == ["hermes", "cron", "create"]
    assert cmd[3] == "30 8 * * 1-5"
    assert "Send my digest" in cmd        # whitespace collapsed
    assert "--name" in cmd and "papers-digest" in cmd
    assert cmd[cmd.index("--skill") + 1] == "papers-digest"
    assert cmd[cmd.index("--deliver") + 1] == "whatsapp"
    assert cmd[cmd.index("--profile") + 1] == "research"


def test_build_remove_command_targets_the_same_profile():
    assert rc.build_remove_command("english-drill", "english") == [
        "hermes", "-p", "english", "cron", "remove", "english-drill"
    ]
    assert rc.build_remove_command("papers-digest") == [
        "hermes", "cron", "remove", "papers-digest"
    ]


def test_build_edit_command_preserves_the_existing_job_id():
    job = {
        "name": "papers-digest",
        "schedule": "30 8 * * 2,5",
        "prompt": "Send  my digest",
        "skills": ["papers-digest"],
        "deliver": "telegram",
    }
    command = rc.build_edit_command("job-123", job)
    assert command[:4] == ["hermes", "cron", "edit", "job-123"]
    assert command[command.index("--prompt") + 1] == "Send my digest"
    assert command[command.index("--skill") + 1] == "papers-digest"


def test_register_keeps_an_unchanged_job_and_its_runtime_state(tmp_path, monkeypatch, capsys):
    job = {
        "name": "papers-digest",
        "schedule": "30 8 * * 2,5",
        "prompt": "Send my digest",
        "skills": ["papers-digest"],
        "deliver": "telegram",
    }
    jobs_path = tmp_path / "cron" / "jobs.json"
    jobs_path.parent.mkdir()
    jobs_path.write_text(
        '{"jobs": [{"id": "existing", "name": "papers-digest", '
        '"schedule": {"expr": "30 8 * * 2,5"}, "prompt": "Send my digest", '
        '"skills": ["papers-digest"], "deliver": "telegram", '
        '"last_run_at": "2026-09-13T08:30:00-07:00"}]}',
        encoding="utf-8",
    )
    monkeypatch.setattr(rc.shutil, "which", lambda _name: "/usr/bin/hermes")
    monkeypatch.setattr(
        rc.subprocess, "run", lambda *_args, **_kwargs: pytest.fail("unchanged job must not be recreated"),
    )

    rc.register([job], environment={}, hermes_home=tmp_path)

    assert "papers-digest: unchanged" in capsys.readouterr().out


def test_register_edits_changed_job_in_place(tmp_path, monkeypatch):
    job = {
        "name": "papers-digest",
        "schedule": "30 8 * * 2,5",
        "prompt": "Send updated digest",
        "skills": ["papers-digest"],
        "deliver": "telegram",
    }
    jobs_path = tmp_path / "cron" / "jobs.json"
    jobs_path.parent.mkdir()
    jobs_path.write_text(
        '{"jobs": [{"id": "existing", "name": "papers-digest", '
        '"schedule": {"expr": "30 8 * * 2,5"}, "prompt": "Old digest", '
        '"skills": ["papers-digest"], "deliver": "telegram"}]}',
        encoding="utf-8",
    )
    commands = []
    monkeypatch.setattr(rc.shutil, "which", lambda _name: "/usr/bin/hermes")
    monkeypatch.setattr(
        rc.subprocess,
        "run",
        lambda command, **_kwargs: (commands.append(command) or type("Result", (), {"returncode": 0, "stderr": ""})()),
    )

    rc.register([job], environment={}, hermes_home=tmp_path)

    assert commands[0][:4] == ["hermes", "cron", "edit", "existing"]


def test_missing_required_field_raises(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("jobs:\n  - name: x\n    schedule: '* * * * *'\n")  # no prompt
    with pytest.raises(ValueError):
        rc.load_jobs(bad)


def test_duplicate_names_raise(tmp_path):
    bad = tmp_path / "dup.yaml"
    bad.write_text(
        "defaults: {deliver: whatsapp}\n"
        "jobs:\n"
        "  - {name: a, schedule: '* * * * *', prompt: p}\n"
        "  - {name: a, schedule: '* * * * *', prompt: q}\n"
    )
    with pytest.raises(ValueError):
        rc.load_jobs(bad)


def test_register_dry_run_smoke(capsys):
    jobs = rc.load_jobs(JOBS)
    rc.register(jobs, dry_run=True, environment={})
    out = capsys.readouterr().out
    assert "hermes cron create" in out
    assert "telegram:<PAPERS_TELEGRAM_CHAT_ID>" in out
    assert "telegram:<INTERVIEW_TELEGRAM_CHAT_ID>" in out
    assert "telegram:<LEETCODE_TELEGRAM_CHAT_ID>" in out
    assert "telegram:<SYSTEM_DESIGN_TELEGRAM_CHAT_ID>" in out


def test_main_can_register_one_named_job(monkeypatch, capsys):
    captured = []
    monkeypatch.setattr(rc, "register", lambda jobs, dry_run=False: captured.extend(jobs))
    assert rc.main(["--jobs", str(JOBS), "--name", "english-podcast-daily"]) == 0
    assert [job["name"] for job in captured] == ["english-podcast-daily"]
    assert "Loaded 1 cron jobs" in capsys.readouterr().out


def test_interview_coaches_fill_noon_without_replacing_mle_drills():
    jobs = {j['name']: j for j in rc.load_jobs(JOBS)}
    for name, schedule in {'interview-prep': '0 7 * * *',
                           'coding-coach': '10 12 * * 2,4,6',
                           'system-design-coach': '15 12 * * 0'}.items():
        assert jobs[name]['schedule'] == schedule
        assert jobs[name]['skills'] == ['interview-prep']
        assert not jobs[name].get('profile')
        assert jobs[name]['deliver'] == 'telegram'
    assert 'interview_trends.py' in jobs['interview-prep']['prompt']
    assert 'career-plan' in jobs['interview-prep']['prompt'] and '180 minutes' in jobs['interview-prep']['prompt']
    assert jobs['papers-digest']['schedule'] == '50 8 * * 2,5'
    assert jobs['english-drill']['schedule'] == '10 21 * * *'


def test_coach_cron_requires_material_canonical_links_and_real_feedback():
    jobs = {j['name']: j for j in rc.load_jobs(JOBS)}
    coding = jobs['coding-coach']['prompt']
    assert 'leetcode_sync.py sync' in coding
    assert 'history snapshot' in coding
    assert 'python3 ~/.hermes/scripts/interview_progress.py plan coding' in coding
    assert 'canonical LeetCode link, with NeetCode when provided' in coding
    assert '35-minute' in coding and 'follow the returned independence rule' in coding
    assert 'never a solution first' in coding
    assert 'until I report results' in coding
    design = jobs['system-design-coach']['prompt']
    assert 'plan system_design' in design and 'exactly one 45-minute' in design
    assert 'General, ML, or LLM/Agent' in design and '3–5 clarification questions' in design
    assert 'no solution' in design and 'same ISO week' in design
    assert 'Do not record completion until I submit a design' in design


def test_sunday_weekly_review_keeps_papers_and_adds_coach_metrics():
    jobs = {j['name']: j for j in rc.load_jobs(JOBS)}
    job = jobs['weekly-review']
    assert job['schedule'] == '5 18 * * 0'
    assert job['skills'] == ['papers-digest', 'interview-prep']
    for phrase in ('LLM/LVM paper', 'interview_progress.py weekly', 'new vs review',
                   'independence and hints', 'unseen Medium', 'weakest scored area',
                   'applications', 'job-search next step'):
        assert phrase in job['prompt']



def test_disabled_english_crons_pause_in_place_and_do_not_create(tmp_path, monkeypatch, capsys):
    import json
    from types import SimpleNamespace

    jobs = [job for job in rc.load_jobs(JOBS) if job.get('profile') == 'english']
    assert len(jobs) == 5 and all(job['enabled'] is False for job in jobs)
    store = tmp_path / 'profiles/english/cron/jobs.json'
    store.parent.mkdir(parents=True)
    store.write_text(json.dumps({'jobs': [
        {'id': 'active', 'name': 'english-intake', 'enabled': True},
        {'id': 'paused', 'name': 'english-drill', 'enabled': False},
    ]}))
    commands = []
    monkeypatch.setattr(rc.shutil, 'which', lambda name: name)
    monkeypatch.setattr(rc.subprocess, 'run',
                        lambda command, **kw: commands.append(command) or SimpleNamespace(returncode=0))
    rc.register(jobs, environment={}, hermes_home=tmp_path)
    assert commands == [['hermes', '-p', 'english', 'cron', 'pause', 'active']]
    assert 'english-podcast-daily: disabled' in capsys.readouterr().out


def test_company_export_scan_uses_local_files_and_existing_coding_group():
    jobs = {job['name']: job for job in rc.load_jobs(JOBS)}
    job = jobs['leetcode-company-import']
    assert job['schedule'] == '7,22,37,52 * * * *'
    assert job['no_agent'] and job['script'] == 'leetcode_company_import.sh'
    assert job['deliver_chat_id_env'] == jobs['coding-coach']['deliver_chat_id_env']
    assert (REPO / 'scripts' / job['script']).is_file()
