# Author: David Choi
"""Check the private MemoMind transport and Codex response mapping."""

import asyncio
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "apps/glass/scripts"))
    import memo_codex
    import memo_tls_ingress

    return memo_codex, memo_tls_ingress


def test_voice_route_enforces_existing_auth_and_streams_codex(bridge):
    _, tls = bridge

    class FakeCodex:
        prompts = []

        async def answer(self, prompt):
            self.prompts.append(prompt)
            yield "four"

        async def close(self):
            pass

    async def exercise():
        phone, token = "100.100.206.4", "memo-test-access-token"
        codex = FakeCodex()
        app = tls.make_app(phone, token, None, codex=codex)
        payload = {"stream": True, "messages": [
            {"role": "user", "content": "previous request"},
            {"role": "assistant", "content": "previous response"},
            {"role": "user", "content": [{"type": "text", "text": "2 + 2?"}]},
        ]}
        async with TestClient(TestServer(app)) as client:
            url = "/v1/chat/completions"
            async with client.post(url, headers={"Authorization": f"Bearer {token}"}, json=payload) as response:
                assert response.status == 403
            async with client.post(url, headers={"X-Forwarded-For": phone}, json=payload) as response:
                assert response.status == 401
            assert codex.prompts == []

            headers = {"X-Forwarded-For": phone, "Authorization": f"Bearer {token}"}
            async with client.post(url, headers=headers, json=payload) as response:
                assert response.status == 200
                assert response.content_type == "text/event-stream"
                lines = [line[6:] for line in (await response.text()).splitlines() if line.startswith("data: ")]
            assert lines.pop() == "[DONE]"
            choices = [json.loads(line)["choices"][0] for line in lines]
            assert [choice["delta"] for choice in choices] == [{"role": "assistant"}, {"content": "four"}, {}]
            assert choices[-1]["finish_reason"] == "stop"
            assert codex.prompts == ["2 + 2?"]

    asyncio.run(exercise())


def test_model_selector_and_chat_commands_share_the_saved_choice(bridge, tmp_path):
    _, tls = bridge
    choice = tls.ModelSelection(tmp_path / "model")

    async def exercise():
        phone = {"X-Forwarded-For": "100.100.206.4"}
        async with TestClient(TestServer(tls.make_app("100.100.206.4", "test", None, selection=choice))) as client:
            async with client.get("/memo-model", headers=phone) as response:
                assert response.status == 200
                html = await response.text()
                assert 'value="codex" aria-pressed="true"' in html
                form = re.search(r'name="form" value="([^\"]+)"', html).group(1)
            data = {"model": "qwen", "form": form}
            async with client.post("/memo-model", headers=phone, data=data, allow_redirects=False) as response:
                assert response.status == 403
            headers = {**phone, "Cookie": f"memo_model_form={form}"}
            async with client.post("/memo-model", headers=headers, data=data, allow_redirects=False) as response:
                assert response.status == 303
            assert choice.current() == "qwen"
            assert choice.command("Should I switch to Codex?") is None
            assert choice.current() == "qwen"
            assert choice.command("Switch to Codex.") == "Switched to Codex."
            assert choice.current() == "codex"

    asyncio.run(exercise())


def test_turn_stream_filters_tool_output_and_avoids_duplicate_text(bridge, tmp_path):
    codex, _ = bridge
    voice = codex.CodexVoice("codex", tmp_path)
    voice.thread_id = "memo-thread"

    def event(method, **payload):
        return {"method": method, "params": {"threadId": "memo-thread", "turnId": "turn", **payload}}

    voice.receive = AsyncMock(side_effect=[
        event("item/commandExecution/outputDelta", delta="tool output"),
        event("item/agentMessage/delta", itemId="first", delta="already streamed"),
        event("item/completed", item={"type": "agentMessage", "id": "first", "text": "already streamed"}),
        event("item/completed", item={"type": "agentMessage", "id": "second", "text": "completion only"}),
        event("turn/completed", turn={"id": "turn", "status": "completed"}),
    ])

    async def exercise():
        assert [value async for value in voice.turn_text("turn")] == ["already streamed", "completion only"]

    asyncio.run(exercise())


@pytest.mark.parametrize(("error_kind", "reason"), [
    ("usageLimitExceeded", "usage-limit"),
    ({"unknown-code": "private-code-metadata"}, "incomplete"),
])
def test_failed_turn_logs_only_a_safe_category(bridge, tmp_path, capsys, error_kind, reason):
    codex, _ = bridge
    voice = codex.CodexVoice("codex", tmp_path)
    voice.thread_id = "memo-thread"
    voice.receive = AsyncMock(return_value={
        "method": "turn/completed",
        "params": {"threadId": "memo-thread", "turn": {
            "id": "turn", "status": "failed",
            "error": {"codexErrorInfo": error_kind, "message": "private application error"},
        }},
    })

    async def chat(request):
        return await codex.chat_response(request, {"stream": True}, "turn", voice.turn_text)

    async def exercise():
        app = web.Application()
        app.router.add_post("/chat", chat)
        async with TestClient(TestServer(app)) as client:
            async with client.post("/chat") as response:
                data = await response.text()
                assert codex.UNAVAILABLE in data
                assert "private application error" not in data
                assert "data: [DONE]" in data

    asyncio.run(exercise())
    assert capsys.readouterr().out == f"MemoMind Codex turn failed (stage=complete-turn reason={reason})\n"


def test_android_followup_uses_its_own_token_and_reopens_the_microphone(bridge, tmp_path, monkeypatch):
    _, tls = bridge
    transcribe = AsyncMock(return_value="그럼 내일은?")
    monkeypatch.setattr(tls, "transcribe_pcm", transcribe)

    class FakeVoice:
        asked = []

        async def answer(self, prompt):
            assert prompt == "그럼 내일은?"
            self.asked.append(prompt)
            yield "내일은 월요일이에요."

        async def close(self):
            pass

    async def exercise():
        phone = {"X-Forwarded-For": "100.100.206.4"}
        voice = FakeVoice()
        app = tls.make_app(phone["X-Forwarded-For"], "memo", None, codex=voice,
                           selection=tls.ModelSelection(tmp_path / "mode"), audio_token="android", asr_python="python")
        async with TestClient(TestServer(app)) as client:
            async with client.get(tls.DEVICE_REPLIES_PATH, headers={**phone, "Authorization": "Bearer memo"}) as denied:
                assert denied.status == 401
            audio_header = {**phone, "Authorization": "Bearer android"}
            async with client.get(tls.DEVICE_REPLIES_PATH, headers=audio_header) as feed:
                assert await feed.content.readline() == b": ready\n"
                assert await feed.content.readline() == b"\n"
                async with client.post(tls.DEVICE_CHAT_PATH, data=b"pcm", headers={**audio_header, "Content-Type": "audio/pcm"}) as reply:
                    assert reply.status == 200
                    content = (await reply.json())["choices"][0]["message"]["content"]
                delivery = json.loads((await feed.content.readline())[6:])
                assert delivery == {"text": content, "listen": True, "hud": True}
                assert await feed.content.readline() == b"\n"
                async with client.post("/v1/chat/completions", headers={**phone, "Authorization": "Bearer memo"},
                                       json={"messages": [{"role": "user", "content": "그럼 내일은?"}]}) as native:
                    assert native.status == 200
                assert json.loads((await feed.content.readline())[6:]) == {"cancel_listening": True}
                async with client.post(tls.DEVICE_CHAT_PATH, headers=audio_header,
                                       json={"messages": [{"role": "user", "content": "그럼 내일은."}]}) as duplicate:
                    assert await duplicate.json() == {"duplicate": True}
                assert len(voice.asked) == 2
            transcribe.assert_awaited_once_with(b"pcm", "python")

    asyncio.run(exercise())


def test_punctuation_only_audio_transcript_does_not_start_a_turn(bridge, monkeypatch):
    _, tls = bridge

    class Worker:
        returncode = 0

        async def communicate(self, audio):
            return b'{"language":"en","text":" . "}', b""

    monkeypatch.setattr(tls.asyncio, "create_subprocess_exec", AsyncMock(return_value=Worker()))

    async def exercise():
        with pytest.raises(web.HTTPUnprocessableEntity):
            await tls.transcribe_pcm(b"\x00" * 4000, "python")

    asyncio.run(exercise())


def test_korean_audio_is_delivered_once_to_the_paired_companion(bridge, tmp_path):
    _, tls = bridge

    class FakeTts:
        wav = AsyncMock(return_value=b"RIFF")
        close = AsyncMock()

    async def exercise():
        phone = "100.100.206.4"
        paired = {"X-Forwarded-For": phone, "Authorization": "Bearer android"}
        speech = FakeTts()
        app = tls.make_app(phone, "memo", None, selection=tls.ModelSelection(tmp_path / "mode"),
                           audio_token="android", tts=speech)
        async with TestClient(TestServer(app)) as client:
            async with client.get(tls.DEVICE_REPLIES_PATH, headers=paired) as feed:
                await feed.content.readline()
                await feed.content.readline()
                async with client.post(tls.DEVICE_CHAT_PATH, headers=paired,
                                       json={"messages": [{"role": "user", "content": "대화 끝"}]}) as reply:
                    assert reply.status == 200
                event = json.loads((await feed.content.readline())[6:])
                assert event["listen"] is False
                assert event["hud"] is True
                url = tls.DEVICE_AUDIO_PATH.format(audio_id=event["audio_id"])
                async with client.get(url, headers={"X-Forwarded-For": phone}) as denied:
                    assert denied.status == 401
                async with client.get(url, headers=paired) as audio:
                    assert audio.content_type == "audio/wav"
                    assert await audio.read() == b"RIFF"
                async with client.get(url, headers=paired) as consumed:
                    assert consumed.status == 404
        speech.wav.assert_awaited_once_with("대화를 마쳤어요.")

    asyncio.run(exercise())


@pytest.mark.parametrize("model", ["codex", "qwen"])
def test_native_chat_finishes_each_turn_after_companion_playback(bridge, tmp_path, model):
    _, tls = bridge
    answer = "안녕하세요."

    class FakeVoice:
        async def answer(self, prompt):
            assert model == "codex"
            yield answer

        async def close(self):
            pass

    async def study_turn(messages):
        assert model == "qwen"
        assert messages == [{"role": "user", "content": "너 이름이 뭐야?"}]
        return {"text": answer, "mode": None}

    async def read_event(feed):
        while line := await feed.content.readline():
            if line.startswith(b"data: "):
                return json.loads(line[6:])
        raise AssertionError("Missing playback event")

    async def exercise():
        phone = "100.100.206.4"
        device = {"X-Forwarded-For": phone, "Authorization": "Bearer android"}
        native = {"X-Forwarded-For": phone, "Authorization": "Bearer memo"}
        selection = tls.ModelSelection(tmp_path / "mode")
        selection.set(model)
        app = tls.make_app(phone, "memo", None, codex=FakeVoice(), selection=selection,
                           audio_token="android", asr_python="python", native_followups=True,
                           study_turn=study_turn)
        async with TestClient(TestServer(app)) as client:
            async with client.get(tls.DEVICE_REPLIES_PATH, headers=device) as feed:
                payload = {"stream": True, "messages": [{"role": "user", "content": "너 이름이 뭐야?"}]}
                for _ in range(4):
                    async with client.post("/v1/chat/completions", headers=native, json=payload) as chat:
                        assert (await read_event(chat))["choices"][0]["delta"]["role"] == "assistant"
                        assert (await read_event(chat))["choices"][0]["delta"]["content"] == answer
                        assert await read_event(feed) == {"cancel_listening": True}
                        audio = await read_event(feed)
                        assert audio["text"] == answer
                        assert audio["listen"] is False
                        assert audio["hud"] is False
                        finish_event = asyncio.create_task(read_event(chat))
                        assert not (await asyncio.wait({finish_event}, timeout=0.01))[0]
                        async with client.post(tls.DEVICE_PLAYED_PATH.format(receipt=audio["receipt"]), headers=device) as ack:
                            assert ack.status == 204
                        assert (await asyncio.wait_for(finish_event, 2))["choices"][0]["finish_reason"] == "stop"
                        assert "[DONE]" in await chat.text()

    asyncio.run(exercise())


def test_native_chat_bounds_answer_and_cancels_expired_playback(bridge, monkeypatch):
    _, tls = bridge
    monkeypatch.setattr(tls, "NATIVE_ANSWER_SECONDS", 0.01)

    async def slow_answer(_):
        await asyncio.Event().wait()
        yield "This stale answer should never be shown or spoken."

    async def long_answer(_):
        yield "A long answer with many words. " * 30

    async def exercise():
        timeout_reply = [part async for part in tls.native_voice_answer(slow_answer, "지금 뭐해?")]
        assert timeout_reply == ["답변이 늦어지고 있어요."]
        brief_reply, = [part async for part in tls.native_voice_answer(long_answer, "Explain it.")]
        assert len(brief_reply) <= tls.NATIVE_MAX_CHARACTERS and brief_reply.endswith("…")

        playback = tls.ReplyPlayback()
        device = asyncio.Queue(maxsize=2)
        playback.device_streams.add(device)
        await playback.publish(brief_reply, wait_for_audio=True, playback_timeout=0.01)
        spoken = device.get_nowait()
        assert spoken["text"] == brief_reply
        assert device.get_nowait() == {"cancel_playback": spoken["receipt"]}

    asyncio.run(exercise())


@pytest.mark.parametrize("event_stream", [True, False])
def test_voice_playback_error_preserves_qwen_response(bridge, tmp_path, monkeypatch, event_stream):
    _, tls = bridge
    publish = AsyncMock(side_effect=OSError("Audio unavailable"))
    monkeypatch.setattr(tls.ReplyPlayback, "publish", publish)

    async def study_turn(messages):
        return {"text": "교정\nWhat was it about?", "speech": "What was it about?", "mode": "conversation"}

    async def exercise():
        phone = "100.100.206.4"
        headers = {"X-Forwarded-For": phone, "Authorization": "Bearer memo"}
        selection = tls.ModelSelection(tmp_path / "mode", default="qwen")
        app = tls.make_app(phone, "memo", None, selection=selection, study_turn=study_turn)
        async with TestClient(TestServer(app)) as client:
            payload = {"stream": event_stream, "messages": [{"role": "user", "content": "I read a book."}]}
            async with client.post(tls.CHAT_PATH, headers=headers, json=payload) as chat:
                assert chat.status == 200
                if event_stream:
                    events = [json.loads(line[6:]) for line in (await chat.text()).splitlines()
                              if line.startswith("data: ") and line != "data: [DONE]"]
                    assert events[1]["choices"][0]["delta"]["content"] == "교정\nWhat was it about?"
                    assert events[-1]["choices"][0]["finish_reason"] == "stop"
                else:
                    assert (await chat.json())["choices"][0]["message"]["content"] == "교정\nWhat was it about?"

    asyncio.run(exercise())
    publish.assert_awaited_once_with("What was it about?", listen=False, hud=False, wait_for_audio=False)


def test_david_hermes_chat_rearms_companion(bridge, tmp_path, monkeypatch):
    _, tls = bridge
    answer = AsyncMock(side_effect=["기억할게요.", "파란우산"])
    monkeypatch.setattr(tls, "ask_hermes", answer)
    study_turn = AsyncMock(return_value={"route": "chat"})

    async def exercise():
        phone = "100.100.206.4"
        memo = {"X-Forwarded-For": phone, "Authorization": "Bearer memo"}
        device = {**memo, "Authorization": "Bearer audio"}
        app = tls.make_app(
            phone, "memo", "hermes", selection=tls.ModelSelection(tmp_path / "mode", default="qwen"),
            audio_token="audio", asr_python=tmp_path / "python", study_turn=study_turn,
        )
        async with TestClient(TestServer(app)) as client:
            async with client.get(tls.DEVICE_REPLIES_PATH, headers=device) as feed:
                assert (await feed.content.readline()).startswith(b": ready")
                for path, headers, question, expected in (
                    (tls.CHAT_PATH, memo, "파란우산을 기억해 줘.", "기억할게요."),
                    (tls.DEVICE_CHAT_PATH, device, "방금 단어가 뭐였지?", "파란우산"),
                ):
                    async with client.post(path, headers=headers, json={
                        "messages": [{"role": "user", "content": question}],
                    }) as reply:
                        assert (await reply.json())["choices"][0]["message"]["content"] == expected
                    while True:
                        line = await asyncio.wait_for(feed.content.readline(), timeout=2)
                        if line.startswith(b"data: "):
                            event = json.loads(line[6:])
                            if "text" in event:
                                assert event["text"] == expected
                                assert event["listen"] is True
                                break

    asyncio.run(exercise())
    assert [invocation.args for invocation in answer.await_args_list] == [
        ("파란우산을 기억해 줘.", "hermes"), ("방금 단어가 뭐였지?", "hermes"),
    ]
