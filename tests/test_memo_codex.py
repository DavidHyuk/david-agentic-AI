# Author: David Choi
"""Check the private MemoMind transport and Codex response mapping."""

import asyncio
import json
from pathlib import Path
import re
from unittest.mock import AsyncMock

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
