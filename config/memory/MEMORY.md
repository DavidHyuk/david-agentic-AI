Host: DGX Spark workstation (Linux). David's code lives under /home/david/workspace.
§
Paper ingestion: independent systemd timer at 08:00 collects arXiv cs.AI/cs.CL/cs.LG/cs.CV + Hugging Face metadata into ~/.hermes/data/papers/papers.db. Existing Subscribe-Papers DB/PDFs are preserved as the one-time migration source.
§
Local LLM: Qwen3.8-Flash-Next-UD-IQ4_XS via llama.cpp at http://localhost:8003/v1 (run local-model/run_flash_next.sh). 64K context. Paper metadata ingestion uses no LLM.
§
Staged helper scripts in ~/.hermes/scripts/: papers_ingest.py, papers_digest.py, english_intake.py, english_srs.py, agenda.py. English profile stages its own copies of the English helpers.
§
English lessons folder: ~/english-lessons (audio + correction files). Intake state: ~/.hermes/data/english/processed.json. SRS deck: ~/.hermes/data/english/srs_deck.json.
§
Google Calendar agentic integration is intentionally deferred: no active Calendar MCP or morning brief. The read-only setup is retained in the repo for later.
§
Active David skills: papers-digest and interview-prep; calendar-assistant is staged but disabled. English tutor and podcast automation are paused. Their history stays in the English profile. Daily interview prep uses Interview Lab and the existing coding/design coaches. English is practiced in those interviews.
§
Cron watchdog checks every 5 minutes. A tick lock held over 20 minutes triggers a bounded hermes-gateway restart; gateway shutdown is capped at 45 seconds.
§
