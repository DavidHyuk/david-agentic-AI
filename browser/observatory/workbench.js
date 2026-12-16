// Author: David Choi. Purpose: resumable study desks and explicit progress actions.
"use strict";
let bench = {
  room: "hq",
  data: null,
  request: 0,
  busy: false,
  focusAssignment: null,
  junView: "study",
};
const deskTitles = {
  papers: "Frontier Radar",
  interview: "Practice Room",
  coding: "LeetCode Gym",
  design: "Design Studio",
  english: "English Lab",
  podcast: "Morning Echo",
  hq: "Hermes HQ",
};
const deskSubtitles = {
  papers: "관심 논문을 모으고, 읽은 내용을 나만의 지식으로.",
  interview: "Today’s exercises and reflections.",
  coding: "풀던 문제를 이어서. 실제 풀이 결과로 다음 과제를 준비합니다.",
  design: "요구사항부터 실패 시나리오까지, 설명할 수 있는 설계로.",
  english: "실제 교정 문장을 복습하고 다음 복습 날짜를 정합니다.",
  podcast: "유튜브에서 직접 본 팟캐스트 링크를 매일 18시에 확인합니다.",
  hq: "내가 확인할 일과 다음 행동을 한곳에서.",
};
const draftKey = (room) => `hermes-draft:${room}`;
function localRead(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}
function localWrite(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {}
}
function safeLink(url, label, style = "outline") {
  return /^https?:\/\//i.test(url || "")
    ? `<a class="${style} desk-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`
    : "";
}
async function openWorkbench(room, historyMode = "push") {
  localWrite("hermes-last-room", room);
  bench.room = room;
  bench.data = null;
  bench.focusAssignment = null;
  bench.junView = "study";
  bench.junTier = null;
  setWorkbenchChatOpen(false);
  $("workbench-view").classList.toggle("jun-workbench", room === "coding");
  view("workbench", historyMode, { room });
  $("bench-title").textContent = deskTitles[room] || roomName(room);
  $("bench-subtitle").textContent =
    deskSubtitles[room] || "프로필 활동과 기록을 살펴보세요.";
  $("bench-status").textContent = "";
  window.sharedOffice?.workbench(room);
  $("bench-content").innerHTML =
    '<div class="empty">작업실을 준비하는 중…</div>';
  await loadWorkbench();
}
function setWorkbenchChatOpen(open) {
  const panel = $("bench-character"), button = $("bench-chat-toggle");
  const restoreFocus = !open && panel.contains(document.activeElement);
  panel.hidden = !open;
  $("workbench-view").classList.toggle("bench-chat-open", open);
  button.setAttribute("aria-expanded", String(open));
  button.textContent = open ? "LLM 채팅 숨기기" : "LLM 채팅 열기";
  if (open) $("office-message")?.focus({ preventScroll: true });
  else if (restoreFocus) button.focus({ preventScroll: true });
}
async function loadWorkbench() {
  const room = bench.room,
    request = ++bench.request;
  try {
    const data = await api("workbench", { room });
    if (request !== bench.request) return;
    bench.data = data;
    renderWorkbench(data);
  } catch (e) {
    if (request === bench.request) $("bench-status").textContent = e.message;
  }
}
async function deskAction(body, success = "저장했습니다.") {
  if (bench.busy) return false;
  const room = bench.room;
  bench.busy = true;
  $("bench-status").textContent = "저장 중…";
  const buttons = Array.from(
    document.querySelectorAll("#bench-content button"),
    (button) => ({ button, disabled: button.disabled }),
  );
  buttons.forEach(({ button }) => (button.disabled = true));
  try {
    const response = await fetch("api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Hermes-Action": "1" },
      body: JSON.stringify(body),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "저장하지 못했습니다.");
    if (body.action === "note") localWrite(draftKey(room), null);
    if (body.action === "plan")
      bench.focusAssignment = result.result?.id || null;
    if (body.action === "feedback") bench.focusAssignment = null;
    if (["coding_skip", "coding_resume", "coding_topic", "coding_foundation", "coding_problem", "coding_current", "coding_daily"].includes(body.action)) {
      const previous = activeCoachAssignment(bench.data);
      const following = result.result?.assignment;
      if (previous && previous.id !== following?.id) {
        const key = "hermes-timer:" + previous.id;
        const timer = localRead(key, {elapsed: 0, started: null});
        if (timer.started) localWrite(key, {elapsed: timer.elapsed + Date.now() - timer.started, started: null});
      }
      bench.focusAssignment = following?.id || (previous?.diagnostic || body.action === "coding_current" ? "" : null);
      if (!following && !previous?.diagnostic && body.action !== "coding_current")
        success += " 이어갈 새 문제가 없습니다. 주제 목록이나 스킵 기록에서 선택하세요.";
    }
    if (result.reward?.earned)
      success = `Career Cash +$${result.reward.earned} · 잔액 $${result.reward.balance}`;
    if (room === bench.room) {
      if (["coding_resume", "coding_topic", "coding_foundation", "coding_problem", "coding_current", "coding_daily"].includes(body.action)) bench.junView = "study";
      await loadWorkbench();
      $("bench-status").textContent = success;
    }
    return true;
  } catch (e) {
    if (room === bench.room) $("bench-status").textContent = e.message;
    return false;
  } finally {
    bench.busy = false;
    buttons.forEach(({ button, disabled }) => (button.disabled = disabled));
  }
}
function field(label, name, kind = "number", extra = "") {
  return `<label class="desk-field">${esc(label)}<input name="${name}" type="${kind}" required ${extra}></label>`;
}
function selectField(label, name, options) {
  return `<label class="desk-field">${esc(label)}<select name="${name}" required><option value="">선택하세요</option>${options.map(([v, t]) => `<option value="${v}">${esc(t)}</option>`).join("")}</select></label>`;
}
const yesNo = [
  ["true", "예"],
  ["false", "아니오"],
];
function telegramComposer(d, suggested = "") {
  const chat = d.telegram_chat;
  if (!chat?.available) return "";
  const key = `hermes-chat-draft:${d.room}`;
  const draft = localRead(key, suggested);
  const history = chat.history
    .map(
      (message) =>
        `<div class="chat-bubble ${message.role}"><small>${message.role === "user" ? "나 · HQ" : "Hermes"}</small><p>${linkedText(message.content)}</p></div>`,
    )
    .join("");
  return `<article class="desk-card telegram-chat"><span class="tag">DASHBOARD ↔ TELEGRAM</span><h2>Hermes에게 바로 질문하기</h2><p class="muted">여기서 질문하면 Hermes가 이 작업실 기록을 이어서 답하고, 질문과 답변이 해당 Telegram 그룹에도 표시됩니다.</p><div class="chat-history">${history || '<p class="muted">대시보드에서 시작한 대화가 아직 없습니다.</p>'}</div><form id="telegram-chat-form"><label class="desk-field">질문<textarea id="telegram-chat-message" rows="5" maxlength="4000" required placeholder="Hermes에게 물어볼 내용을 입력하세요.">${esc(draft || "")}</textarea></label><button class="primary">Hermes에게 보내기</button></form></article>`;
}
function activeCoachAssignment(d) {
  const diagnostics = d.pending_diagnostics || [];
  const assignments = [...(d.pending || []), ...(d.pending_reviews || []), ...diagnostics];
  const navigation = d.coding_navigation;
  const active = d.pending?.find((assignment) => assignment.id === navigation?.active_assignment);
  const selectedReview = d.pending_reviews?.find((assignment) => assignment.id === navigation?.selected_review);
  return (
    assignments.find((assignment) => assignment.id === bench.focusAssignment) ||
    (bench.focusAssignment !== "" ? selectedReview || (active?.chosen_problem ? active : null) : null) ||
    (bench.focusAssignment !== "" ? diagnostics.find((a) => a.company_checkpoint) : null) ||
    (bench.focusAssignment !== "" ? diagnostics.find((a) => a.scheduled_date === d.today) : null) ||
    (bench.focusAssignment !== "" ? d.pending_reviews?.find((a) => a.scheduled) : null) ||
    active ||
    d.pending?.[0]
  );
}
function leetcodeSessionForm() {
  return `<details class="desk-help"><summary>Google 로그인 거부 시 · PC 브라우저 세션 연결</summary><p>평소 쓰는 Windows/Mac Chrome에서 <a href="https://leetcode.com/accounts/login/" target="_blank" rel="noopener noreferrer">LeetCode에 로그인</a>하세요. 이 대시보드의 원격 로그인 창이 아닌 PC 브라우저에서 로그인합니다.</p><p>로그인된 LeetCode 페이지에서 개발자 도구(F12 또는 ⌥⌘I) → Application → Storage → Cookies → https://leetcode.com → LEETCODE_SESSION의 Value를 복사하세요.</p><form id="leetcode-session-form" autocomplete="off"><label class="desk-field">LeetCode 세션 쿠키<input id="leetcode-session" type="password" autocomplete="off" required minlength="20" maxlength="8192" placeholder="LEETCODE_SESSION의 Value만 붙여넣기"></label><p class="muted">연결된 LeetCode 계정과 일치하는지 확인한 후 DGX에 저장합니다. 입력값은 브라우저에 저장하지 않습니다.</p><button class="primary">세션 연결하고 풀이 갱신</button></form></details>`;
}
async function loadAccountSettings(room) {
  clearTimeout(bench.accountTimer);
  if (bench.room !== room || state.view !== "workbench") return;
  const panel = $("account-settings"), field = $("leetcode-session");
  if ((panel?.contains(document.activeElement) && ["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)) || field?.value) {
    bench.accountTimer = setTimeout(() => loadAccountSettings(room), 5000);
    return;
  }
  const request = bench.request;
  try {
    const data = await api("accounts", { room });
    if (bench.room !== room || bench.request !== request || !$("account-settings")) return;
    const names = { leetcode: "LeetCode", chatgpt: "ChatGPT", youtube: "Google · YouTube", kakao: "카카오톡 챗봇" };
    const statuses = { starting: "로그인 창 준비 중…", awaiting_login: "로그인 대기", verifying: "연결 확인·자료 갱신 중", verified: "최근 연결 확인", reconnect: "재연결 필요", sync_error: "최근 자료 갱신 실패", not_connected: "연결 확인 필요" };
    const leetcodeReconnected = data.accounts.some(account => account.service === "leetcode" && account.status === "verified" && ["starting", "awaiting_login", "verifying"].includes(bench.accountStatuses?.leetcode));
    for (const account of data.accounts) {
      if (account.status === "verified" && ["starting", "awaiting_login", "verifying"].includes(bench.accountStatuses?.[account.service])) $("bench-status").textContent = `${names[account.service]} 연결 확인 완료`;
    }
    bench.accountStatuses = Object.fromEntries(data.accounts.map(account => [account.service, account.status]));
    if (leetcodeReconnected) {
      await loadWorkbench();
      return;
    }
    $("account-settings").innerHTML = (room === "coding" ? "" : '<h2>계정·연결 설정</h2>') + data.accounts.map(account => {
      if (account.service === "kakao") return `<section class="account-row"><div><b>카카오톡 챗봇</b><p class="muted">수집 서버 ${account.webhook_running ? "실행 중" : "중지"} · 공개 연결 ${account.fixed_origin_configured ? "고정 주소 설정됨" : account.tunnel_running ? "임시 터널 실행 중" : "중지"}</p></div><div class="desk-actions">${safeLink(account.manager_url, "챗봇 관리자센터 열기")}${safeLink(account.channel_url, "카카오톡 채널 관리")}<button class="outline" id="kakao-setup-copy" ${account.skill_url_available ? "" : "disabled"}>스킬 URL 복사</button></div><details class="desk-help"><summary>챗봇 설정 순서</summary><p>관리자센터에서 English Feedback Intake 스킬의 URL에 복사한 값을 넣고 저장하세요. 폴백 블록에서 이 스킬을 선택하고 봇 응답을 ‘스킬데이터로 사용’으로 설정한 뒤, David English Feed 운영 채널에 연결하고 배포합니다.</p><p class="muted">카카오 쪽 배포·채널 연결은 관리자센터에서 확인하세요. 여기에 표시되는 상태는 DGX 수집 서버 상태입니다.</p></details></section>`;
      const waiting = ["starting", "awaiting_login", "verifying"].includes(account.status);
      const link = account.status === "awaiting_login" ? `<a class="outline desk-link" href="${esc(account.url)}" target="_blank" rel="noopener noreferrer">로그인 창 열기 ↗</a>` : "";
      const button = account.service === "leetcode" ? '<button class="outline" id="leetcode-login-start">LeetCode 다시 연결</button>' : `<button class="outline" data-account-start="${esc(account.service)}">${esc(names[account.service])} 다시 연결</button>`;
      return `<section class="account-row"><div><b>${esc(names[account.service])}</b><p class="muted">${esc(statuses[account.status] || "연결 확인 필요")}</p></div><div class="desk-actions">${waiting ? link : button}${waiting && account.service !== "leetcode" ? `<button class="text-button" data-account-stop="${esc(account.service)}">로그인 창 닫기</button>` : ""}</div>${account.service === "leetcode" ? leetcodeSessionForm() : ""}${account.service === "chatgpt" ? '<p class="muted">Jun과 Hermes HQ가 같은 ChatGPT 연결을 사용합니다.</p>' : ""}</section>`;
    }).join("");
    if ($("leetcode-login-start")) $("leetcode-login-start").onclick = () => deskAction({action: "leetcode_login", room: "coding"}, "로그인 창을 준비했습니다.");
    if ($("leetcode-session-form")) $("leetcode-session-form").onsubmit = async event => {
      event.preventDefault();
      const field = $("leetcode-session"), session = field.value.trim();
      field.value = "";
      await deskAction({action: "leetcode_connect", room: "coding", session}, "계정 연결 완료 · 실제 제출 코드와 요약을 갱신 중입니다.");
    };
    document.querySelectorAll("[data-account-start]").forEach(button => button.onclick = () => deskAction({action: "account_login", room, service: button.dataset.accountStart}, "로그인 창을 준비하고 있습니다."));
    document.querySelectorAll("[data-account-stop]").forEach(button => button.onclick = () => deskAction({action: "account_login_stop", room, service: button.dataset.accountStop}, "로그인 창을 닫았습니다."));
    if ($("kakao-setup-copy")) $("kakao-setup-copy").onclick = copyKakaoSetupUrl;
    if (data.accounts.some(account => ["starting", "awaiting_login", "verifying"].includes(account.status))) bench.accountTimer = setTimeout(() => loadAccountSettings(room), 5000);
  } catch (error) {
    if (bench.room === room && $("account-settings")) $("account-settings").innerHTML = `${room === "coding" ? "" : '<h2>계정·연결 설정</h2>'}<p>${esc(error.message)}</p>`;
  }
}
async function copyKakaoSetupUrl() {
  const button = $("kakao-setup-copy");
  button.disabled = true;
  try {
    const response = await fetch("api/action", {method: "POST", headers: {"Content-Type": "application/json", "X-Hermes-Action": "1"}, body: JSON.stringify({action: "kakao_setup_url", room: "english"})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "스킬 URL을 읽지 못했습니다.");
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(data.result.url);
    else {
      const transfer = document.createElement("textarea");
      transfer.value = data.result.url;
      transfer.className = "clipboard-transfer";
      document.body.append(transfer);
      try {
        transfer.select();
        if (!document.execCommand("copy")) throw new Error("이 브라우저에서 복사를 허용하지 않았습니다.");
      } finally { transfer.value = ""; transfer.remove(); }
    }
    $("bench-status").textContent = "스킬 URL을 복사했습니다. 챗봇 관리자센터의 스킬 URL에 붙여넣으세요.";
  } catch (error) { $("bench-status").textContent = error.message; }
  finally { button.disabled = false; }
}
function reviewCodeBlock(source, language = "python3") {
  const python = /^(python3?|py)$/i.test(language);
  let content = esc(source);
  if (python) {
    const tokens = /("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#[^\r\n]*|\b(?:class|def|if|elif|else|while|for|in|return|import|from|as|and|or|not|True|False|None|async|await|break|continue|pass|with|try|except|finally|raise|yield|lambda|is|global|nonlocal|del|assert)\b|\b\d+(?:\.\d+)?\b)/g;
    let offset = 0;
    content = "";
    for (const match of source.matchAll(tokens)) {
      const token = match[0];
      const kind = token.startsWith("#") ? "comment" : /^["']/.test(token) ? "string" : /^\d/.test(token) ? "number" : "keyword";
      content += esc(source.slice(offset, match.index)) + `<span class="code-${kind}">${esc(token)}</span>`;
      offset = match.index + token.length;
    }
    content += esc(source.slice(offset));
  }
  return `<figure class="review-source"><figcaption>${esc(python ? "Python" : language || "Code")}</figcaption><pre class="review-code"><code>${content}</code></pre></figure>`;
}
function reviewAnswer(text, language) {
  const fenced = /```([\w+-]*)[ \t]*\r?\n([\s\S]*?)```/g;
  let html = "", offset = 0;
  for (const match of text.matchAll(fenced)) {
    if (match.index > offset) html += `<p class="completion-lesson">${esc(text.slice(offset, match.index))}</p>`;
    html += reviewCodeBlock(match[2], match[1] || language);
    offset = match.index + match[0].length;
  }
  if (html) return html + (offset < text.length ? `<p class="completion-lesson">${esc(text.slice(offset))}</p>` : "");
  const pythonSource = /^\s*(?:class\s+\w+(?:\([^\n]*\))?\s*:|(?:async\s+)?def\s+\w+\s*\(|from\s+\S+\s+import\s+|import\s+\w+)/.test(text);
  return pythonSource ? reviewCodeBlock(text, language || "python3") : `<p class="completion-lesson">${esc(text)}</p>`;
}
function interviewScript(summary) {
  if (!summary.interview_script) return '<p class="muted">영어 면접 스크립트 준비 중 · 잠시 후 새로고침해 주세요.</p>';
  const sections = [["restatement", "1. 문제 확인"], ["approach", "2. 접근법과 선택 이유"],
    ["walkthrough", "3. 코드와 예제로 설명"], ["correctness", "4. 정당성과 경계 조건"],
    ["complexity", "5. 시간·공간 복잡도"], ["follow_up", "6. 후속 질문 답변 · 개선점과 트레이드오프"]];
  return `<section class="interview-script"><h3>영어 면접 스크립트 · 그대로 말하기</h3><p class="muted">1~5를 순서대로 소리 내어 읽고 외워 보세요. 6은 개선점이나 다른 방법을 질문받았을 때 쓰는 답변입니다.</p>${sections.map(([key, label]) => `<h4>${label}</h4><p lang="en" class="interview-speech">${esc(summary.interview_script[key])}</p>`).join("")}<h4>외워 쓸 표현</h4><ul class="interview-phrases">${(summary.interview_phrases || []).map((phrase) => `<li><span lang="en">${esc(phrase.english)}</span><small>${esc(phrase.korean)}</small></li>`).join("")}</ul></section>`;
}
function codingReviewBody(r, needsLogin) {
  const summary = r.summary;
  const bullets = (rows) => `<ul class="desk-focus">${rows.map((text) => `<li>${esc(text)}</li>`).join("")}</ul>`;
  let body = summary
    ? `<h3>접근법</h3><p class="completion-lesson">${esc(summary.approach)}</p>`
    : `<p class="muted">${r.code ? "실제 제출 코드를 바탕으로 요약을 준비하고 있습니다. 잠시 후 새로고침해 주세요." : needsLogin ? "LeetCode 로그인 연결이 해제되어 실제 제출 코드를 가져오지 못했습니다. 계정을 재연결하면 Accepted 코드로 요약을 준비합니다." : "완료는 확인됐지만 실제 제출 코드가 아직 확보되지 않았습니다. LeetCode 코드를 가져온 뒤 요약을 준비합니다."}</p>`;
  body += `<h3>정답과 풀이</h3>${r.code
    ? `<p class="muted">LeetCode에서 가져온 내 Accepted 제출 코드 · ${esc(r.language)}</p>${reviewCodeBlock(r.code, r.language)}`
    : '<p class="muted">Accepted 제출 코드 미확보</p>'}`;
  if (summary) {
    const explanation = reviewAnswer(summary.answer, r.language);
    // Older model summaries can repeat or rewrite source. Only the fetched
    // submission above is displayed as code; keep prose explanations below it.
    if (!explanation.includes('<pre class="review-code">')) body += explanation;
    body += `<h3>복잡도</h3><p class="completion-lesson">${esc(summary.complexity)}</p><h3>복습용 힌트</h3>${bullets(summary.hints)}<h3>확인할 경계 조건</h3>${bullets(summary.pitfalls)}<p class="muted">Jun이 실제 제출 코드를 바탕으로 미리 정리한 요약 · ${esc(r.prepared_at || "")}</p>`;
    body += interviewScript(summary);
  }
  return body;
}
function codingReviewCard(d) {
  const lc = d.leetcode_history;
  const reviews = d.coding_reviews || {items: [], ready_count: 0};
  const needsLogin = lc?.solution_sync_status === "reauth_required";
  const list = reviews.items.map((r) => {
    const summary = r.summary;
    const askLeet = (r.ask_leet || []).map((chat) => {
      const messages = chat.messages.map((message) => {
        const speaker = message.role === "user" ? "내 메시지" : "Ask Leet 답변";
        return `<p class="completion-lesson"><b>${speaker}</b><br>${esc(message.text)}</p>`;
      }).join("");
      return `<details class="desk-help"><summary>Ask Leet · ${esc(chat.title)} · ${chat.messages.length}개 메시지</summary>${messages}</details>`;
    }).join("");
    return `<details class="solution-review" name="jun-solution-reviews"><summary><span><b>${esc(r.title)}</b><small>${r.accepted_at ? when(new Date(r.accepted_at).getTime() / 1000) : esc(r.date || "완료 기록")} · ${r.code ? "Accepted 코드" : "제출 코드 미확보"}</small></span><span class="review-status">${summary ? "요약 보기" : needsLogin && !r.code ? "LeetCode 재연결 필요" : "요약 준비 중"}</span></summary><div class="review-body">${codingReviewBody(r, needsLogin)}${askLeet}${(r.notes || []).map((n) => `<details class="desk-help"><summary>기록된 배움과 실제 힌트 · ${esc(n.date || "")}</summary>${n.lesson ? `<p class="completion-lesson">${esc(n.lesson)}</p>` : ""}${n.hint_notes ? `<p class="completion-lesson">${esc(n.hint_notes)}</p>` : ""}${n.source?.url ? safeLink(n.source.url, n.source.title || "근거 대화") : ""}</details>`).join("")}${safeLink(`https://leetcode.com/problems/${encodeURIComponent(r.slug)}/`, "LeetCode 문제")}</div></details>`;
  }).join("");
  const accountIssue = needsLogin || lc?.solution_sync_error || !lc;
  const difficulty = lc?.solved_by_difficulty;
  return `<article class="desk-card coding-reviews"><h2>풀이 기록</h2>
    <p class="muted">${lc ? `LeetCode ${Number(lc.total_solved || 0)}문제 해결 · ` : ""}요약 ${Number(reviews.ready_count)}개 준비됨${difficulty ? ` · Easy ${Number(difficulty.easy || 0)} / Medium ${Number(difficulty.medium || 0)} / Hard ${Number(difficulty.hard || 0)}` : ""}</p>
    ${accountIssue ? `<div class="review-connection"><p>${needsLogin ? "LeetCode 재로그인 필요" : lc ? "제출 코드 갱신 실패" : "LeetCode를 연결하면 Accepted 코드를 가져올 수 있어요."}</p><button class="outline" id="leetcode-reconnect-settings">계정 연결 설정으로 이동</button></div>` : ""}
    ${reviews.unavailable ? '<p class="muted">풀이 요약을 불러오지 못했어요. 새로고침해 주세요.</p>' : list || '<p class="muted">저장된 풀이가 아직 없어요.</p>'}</article>`;
}
function codingProblemTitle(problem, title) {
  return `<button type="button" class="coding-problem-title" data-coding-problem="${esc(problem.item_id)}" title="오늘 학습에서 열기">${esc(title)}</button>`;
}

function codingProblemLink(problem) {
  return safeLink(`https://leetcode.com/problems/${encodeURIComponent(problem.item_id)}/`, "LeetCode", "coding-source-link");
}

function codingNavigationCard(d) {
  const navigation = d.coding_navigation;
  if (!navigation?.topics?.length) return "";
  const labels = {completed: "완료", skipped: "스킵", paused: "이어풀기", active: "현재 문제", upcoming: "미시작", archived: "보관", blocked: "기초 완료 후"};
  const problemRow = (problem, foundation = false) => {
    const resume = ["skipped", "paused"].includes(problem.status) && problem.assignment;
    const start = foundation && problem.status === "upcoming";
    const action = resume ? `<button class="outline" data-coding-resume="${esc(problem.assignment)}">다시 풀기</button>`
      : start ? `<button class="outline" data-coding-foundation="${esc(problem.item_id)}">기초 시작</button>` : "";
    return `<li class="coding-problem ${esc(problem.status)}"><div>${codingProblemTitle(problem, problem.name)}<small>${foundation ? "기초 · " : ""}${esc(problem.difficulty)} · ${labels[problem.status]}</small></div><div class="coding-problem-links">${action}${codingProblemLink(problem)}</div></li>`;
  };
  const renderTopics = (topics) => topics.map(topic => {
    const selected = topic.name === navigation.selected_topic;
    const saved = topic.problems.some(problem => [problem, ...(problem.foundations || [])]
      .some(step => ["active", "paused"].includes(step.status)));
    const mastery = topic.mastery;
    const evidence = mastery?.assessed_count
      ? `독립 풀이 ${Math.round(mastery.independent_rate * 100)}% · 평균 힌트 ${Number(mastery.mean_hint_level).toFixed(1)}/3 · 35분 내 독립 풀이 ${Number(mastery.timed_independent_count)}문제 · 변형 검증 ${Number(mastery.timed_variant_count)}문제${mastery.mastered ? " · 숙련 기준 충족" : ""}`
      : "평가 기록 없음";
    const problems = topic.problems.map(problem =>
      (problem.foundations || []).map(step => problemRow(step, true)).join("") + problemRow(problem)).join("");
    return `<details class="coding-topic" ${selected ? "open" : ""}><summary><b>${esc(topic.label || topic.name)}</b><span>${Number(topic.completed_count)} / ${topic.problems.length} 완료${selected ? " · 현재 주제" : ""}</span></summary><div class="coding-topic-body">${mastery ? `<p class="muted">${evidence} · 초기 복습 가중치 ${Number(topic.review_weight)}%</p>` : ""}<div class="desk-actions"><button class="${selected ? "outline" : "primary"}" data-coding-topic="${esc(topic.name)}">${saved ? "이 주제 이어가기" : "이 주제 시작하기"}</button></div><ol class="coding-problems">${problems}</ol></div></details>`;
  }).join("");
  const history = navigation.skip_history || [];
  const optional = navigation.optional_topics || [];
  const optionalTotal = optional.reduce((sum, topic) => sum + topic.problems.length, 0);
  const optionalDone = optional.reduce((sum, topic) => sum + topic.completed_count, 0);
  const deferred = navigation.deferred_topics || [];
  const total = navigation.core_total ?? navigation.topics.reduce((sum, topic) => sum + topic.problems.length, 0);
  const done = navigation.core_completed ?? navigation.topics.reduce((sum, topic) => sum + topic.completed_count, 0);
  const foundationProgress = navigation.foundation_total
    ? ` · 기초 ${Number(navigation.foundation_completed)} / ${Number(navigation.foundation_total)} 완료` : "";
  return `<article class="desk-card coding-navigation"><h2>Core Curriculum</h2><p><b>${Number(done)} / ${Number(total)}</b> 대표 문제 완료${foundationProgress} · 핵심 변형 ${Number(navigation.variant_completed || 0)}문제 완료</p>${navigation.previous_topic && navigation.previous_topic !== navigation.selected_topic ? `<div class="desk-actions"><button class="outline" data-coding-topic="${esc(navigation.previous_topic)}">이전 주제 · ${esc(navigation.previous_topic)}로 돌아가기</button></div>` : ""}<div class="coding-topics">${renderTopics(navigation.topics)}</div>
  ${optional.length ? `<details class="coding-skip-history"><summary><b>Optional Curriculum</b><span>${optionalDone} / ${optionalTotal} 완료</span></summary>${navigation.optional_ready ? '<p class="muted">핵심 유형의 숙련 기준을 충족했어요.</p>' : ""}<div class="coding-topics">${renderTopics(optional)}</div></details>` : ""}
  ${deferred.length ? `<details class="coding-skip-history"><summary><b>Deferred Curriculum</b></summary><ul>${deferred.map(topic => `<li>${esc(topic.name)} · ${topic.status === "disabled" ? "비활성" : "별도 실무형 코딩 트랙"}</li>`).join("")}</ul></details>` : ""}
  ${navigation.paused_variants?.length ? `<details class="coding-skip-history"><summary>보관된 핵심 변형 문제</summary>${navigation.paused_variants.map(row => `<div class="coding-problem"><b>${esc(row.name)}</b><button class="outline" data-coding-resume="${esc(row.assignment)}">다시 풀기</button></div>`).join("")}</details>` : ""}
  ${history.length ? `<details class="coding-skip-history" ${!d.pending?.length && history.some(row => row.status === "skipped") ? "open" : ""}><summary><b>스킵 기록 · ${history.length}문제</b><span>나중에 다시 풀기</span></summary>${history.map(row => `<div class="coding-problem"><div><b>${esc(row.name)}</b><small>${esc(row.topic || "")} · ${esc(row.difficulty)} · ${labels[row.status]}<br>최근 스킵 ${esc(row.skip_dates.at(-1))} · ${row.skip_dates.length}회</small></div>${!row.diagnostic && ["skipped", "paused"].includes(row.status) ? `<button class="outline" data-coding-resume="${esc(row.assignment)}">다시 풀기</button>` : ""}</div>`).join("")}</details>` : ""}</article>`;
}
const codingTiers = {
  core: {label: "Core", description: "Jun이 기본 학습으로 배정하는 유형별 대표 문제"},
  foundation: {label: "기초", description: "새 풀이 패턴을 배우는 Easy 입문 문제"},
  variant: {label: "핵심 변형", description: "배운 핵심 패턴을 새로운 조건에서 적용하는 문제"},
  extra: {label: "추가 학습", description: "동적 계획법(DP)은 순서대로 풀고, 선택 문제는 배정 순서에서 주제를 고르면 돼요. 보충 연습은 문제 링크로 열어 풀 수 있어요."},
};

function codingDisplayTier(tier) {
  return tier === "dp" || tier === "optional" ? "extra" : tier;
}

function codingInterviewTip(group) {
  const tip = group.interview_tip;
  if (!tip) return "";
  const sections = [
    ["signal", "유형 판단", "Pattern cue"],
    ["approach", "풀이 접근", "Approach"],
    ["time", "시간복잡도", "Time complexity"],
    ["space", "공간복잡도", "Space complexity"],
    ["phrase", "면접에서 이렇게 말해요", "What to say"],
  ];
  const rows = sections.filter(([key]) => tip[key]?.ko && tip[key]?.en)
    .map(([key, label, english]) => `<div class="coding-tip-row"><dt>${label} <span lang="en">${english}</span></dt><dd><p lang="ko">${esc(tip[key].ko)}</p><p lang="en">${esc(tip[key].en)}</p></dd></div>`).join("");
  return `<details class="coding-interview-tip" data-practice-panel="tip-${esc(group.id)}"><summary>면접 팁 · 한국어 / English</summary><dl>${rows}</dl></details>`;
}

function codingPracticeSets(d, tier = null) {
  const nav = d.coding_navigation;
  if (!nav?.practice_sets?.length) return "";
  const filter = codingTiers[tier];
  const groups = filter ? nav.practice_sets.map(group => {
    const problems = group.problems.filter(problem => codingDisplayTier(problem.tier ?? problem.kind) === tier);
    const completed_count = problems.filter(problem => ["completed", "accepted"].includes(problem.status)).length;
    return {...group, problems, completed_count};
  }).filter(group => group.problems.length) : nav.practice_sets;
  const currentProblem = activeCoachAssignment(d)?.item_id;
  const currentGroup = currentProblem && groups.find(group =>
    group.problems.some(problem => problem.item_id === currentProblem));
  const labels = {completed: "완료", accepted: "LeetCode 완료", active: "현재 문제", paused: "이어풀기",
    skipped: "스킵", upcoming: "미시작", blocked: "기초 먼저 권장"};
  const topicLabels = new Map([...nav.topics, ...(nav.optional_topics || [])].map(topic => [topic.name, topic.label]));
  const problemRow = (problem) => {
    const due = problem.review_date && problem.review_date <= d.today;
    const category = codingTiers[codingDisplayTier(problem.tier ?? problem.kind)];
    const tag = category ? `<span class="coding-tier-tag">${esc(category.label)}</span>` : "";
    const metadata = [problem.difficulty, labels[problem.status],
      problem.review_date && (due ? `복습일 도래 · ${problem.review_date}` : `다음 복습 ${problem.review_date}`)];
    const title = `${problem.leetcode_id}. ${problem.name}`;
    return `<li class="coding-problem ${esc(problem.status)}"><div>${codingProblemTitle(problem, title)}<small>${tag}${esc(metadata.filter(Boolean).join(" · "))}</small></div>${codingProblemLink(problem)}</li>`;
  };
  const renderSet = (group) => {
    const active = group.problems.some(problem => problem.status === "active");
    const current = group === currentGroup;
    const due = group.problems.filter(problem => problem.review_date && problem.review_date <= d.today).length;
    const count = `${group.completed_count} / ${group.problems.length} 완료${due ? ` · 복습 ${due}개` : ""}`;
    const start = group.startable && group.completed_count < group.problems.length
      ? `<div class="desk-actions"><button class="outline" data-coding-topic="${esc(group.topic)}">${active || group.completed_count ? "이어서 풀기" : "이 유형 시작"}</button></div>` : "";
    return `<details class="coding-topic" data-practice-panel="set-${esc(group.id)}"${current ? ' data-current-practice="set"' : ""}${filter || current ? " open" : ""}><summary><b>${esc(group.name)}</b><span>${esc(count)}</span></summary>${codingInterviewTip(group)}<ol class="coding-problems">${group.problems.map(problemRow).join("")}</ol>${start}</details>`;
  };
  const families = [...new Set(groups.map(group => group.topic))].map(topic => {
    const sets = groups.filter(group => group.topic === topic);
    const current = currentGroup?.topic === topic;
    const title = topic === "Tree / BFS / DFS" ? "Tree / BST" : topicLabels.get(topic) || topic;
    return `<details class="coding-topic" data-practice-panel="topic-${esc(topic)}"${current ? ' data-current-practice="topic"' : ""}${filter || current ? " open" : ""}><summary><b>${esc(title)}</b><span>${sets.length}개 유형</span></summary><div class="coding-practice-grid">${sets.map(renderSet).join("")}</div></details>`;
  }).join("");
  const heading = filter ? `<div class="coding-filter-heading"><div><h2>${esc(filter.label)} 문제</h2><p class="muted">${esc(filter.description)}</p></div><button class="outline" data-coding-tier="">전체 보기</button></div>` : "<h2>유형별 5문제</h2>";
  return `<article class="desk-card">${heading}<div class="coding-topics">${families}</div></article>`;
}
function codingReviewButtons(d) {
  const review = d.coding_navigation?.review_available ?? Boolean(d.completed?.length);
  const diagnostic = d.coding_navigation?.diagnostic_available;
  return (review ? '<button id="desk-review" class="outline">복습하기</button><button id="desk-blind" class="outline">Blind Review</button>' : "")
    + (diagnostic ? '<button id="desk-diagnostic" class="outline">처음 보는 문제 진단</button>' : "");
}
function companyDiagnosticCard(d) {
  const check = d.coding_navigation?.company_diagnostic;
  if (!check?.next_at && !check?.attempted) return "";
  const progress = check.next_at
    ? (check.due ? (check.available ? "새 기업 기출을 풀 수 있어요." : "완료한 유형의 미풀이 기출을 기다리고 있어요.")
      : `묶음 ${Number(check.completed_sets)}개 완료 · 다음 진단은 ${Number(check.next_at)}개 완료 후`)
    : "묶음별 진단 완료";
  const action = check.available
    ? `<div class="desk-actions"><button id="desk-company-diagnostic" class="primary">${check.pending ? "진단 이어서 풀기" : "35분 진단 시작"}</button></div>` : "";
  const results = check.attempted ? `<p>기준 충족 ${Number(check.passed)} / ${Number(check.attempted)}회</p>` : "";
  return `<article class="desk-card"><h2>기업 기출 Medium 진단</h2><p>${progress}</p>${results}${action}</article>`;
}
const priorityLabels = {
  frequency_recency: "최근 출제 빈도",
  cross_company: "기업 간 중복 출제",
  pattern: "유형 중요도·대표성",
  learner_need: "취약점·복습 필요",
  level_fit: "난이도 적합성",
};

const companyExportFilename = /^leetcode_[a-z0-9-]+-(?:thirty-days|three-months|six-months)_\d{8}(?: \(\d+\))?\.csv$/;
const companyWindowLabels = {last_30_days: "최근 30일", last_3_months: "최근 3개월", last_6_months: "최근 6개월"};
let companyDownloadFolder;
let companyFolderBusy = false;
const observedCompanyFiles = new Set();

function companyExportsCard(exports) {
  if (!exports) return "";
  const settings = exports.settings;
  const available = new Set(exports.available_in_extension.map(company => company.toLowerCase()));
  const imported = new Set(exports.companies.map(company => company.toLowerCase()));
  const unsupported = settings.companies.filter(company => !available.has(company.toLowerCase()));
  const missingExports = settings.companies.filter(company =>
    available.has(company.toLowerCase()) && !imported.has(company.toLowerCase()));
  const overdue = exports.refresh_due.map(row => row.company);
  const defaultWindow = exports.latest_lists?.find(row => row.company === settings.companies[0])?.window || "last_3_months";
  const changes = snapshot => ["new", "review"].map(kind => {
    const before = snapshot.comparison?.before?.[kind]?.title || "없음";
    const after = snapshot.comparison?.after?.[kind]?.title || "없음";
    return `<li>${kind === "new" ? "신규 후보" : "복습 후보"} · ${esc(before)} → ${esc(after)}</li>`;
  }).join("");
  return `<section class="curriculum-tier">
    <h3>Chrome Export 가져오기</h3>
    <p>활성 목록 ${Number(exports.company_count)}개 회사 · ${Number(exports.question_count)}개 문제 · 등록 ${Number(exports.total_imports)}건</p>
    <p class="muted">Chrome에서 설치하고 로그인된 상태로 회사와 기간을 선택해 Export하세요. DGX Downloads나 지정된 수신 폴더는 자동 확인됩니다. 다른 PC에서는 다운로드 폴더를 연결하거나 원본 파일을 선택하세요.</p>
    <p><a href="https://chromewebstore.google.com/detail/leetcode-company-lists-ex/kfipolhfcgdkblcjgemkaejmecgnmien" target="_blank" rel="noopener noreferrer">Chrome Web Store에서 Extension 열기</a></p>
    ${overdue.length ? `<p class="muted">기업 자료 갱신 대상 · ${esc(overdue.join(", "))}</p>` : ""}
    ${exports.scan_failures?.length ? `<p class="muted">확인 필요 · ${esc(exports.scan_failures.join(", "))}</p>` : ""}
    <form id="company-export-upload"><label class="desk-field">다운로드한 원본 CSV 선택<input name="export_file" type="file" accept=".csv,text/csv" required></label>
      <div class="desk-actions"><button class="primary">원본 CSV 가져오기</button><button id="company-export-scan" type="button" class="outline">DGX 다운로드 확인</button>
      ${window.showDirectoryPicker ? '<button id="company-folder-select" type="button" class="outline">이 PC의 다운로드 폴더 연결</button>' : ""}</div>
    </form>
    <div id="company-export-status" role="status"></div>
    <details class="desk-help"><summary>최근 Import 결과</summary>
      ${exports.latest_imports.map(row => `<details class="desk-help"><summary>${esc(row.company)} · ${esc(companyWindowLabels[row.window])} · ${Number(row.total_questions)}문제</summary>
        <p class="muted">${esc(row.filename)} · Export ${esc(row.exported_on)} · Import ${esc(row.imported_at)} · 제외 ${Number(row.outdated_count)}문제</p><ul>${changes(row)}</ul></details>`).join("") || '<p class="muted">등록된 Export가 없습니다.</p>'}
    </details>
    <details class="desk-help"><summary>회사별 Top 문제</summary>
      <form id="company-export-top"><div class="feedback-grid">
        <label class="desk-field">회사<select name="company">${settings.companies.map(name => `<option>${esc(name)}</option>`).join("")}</select></label>
        <label class="desk-field">기간<select name="window">${Object.entries(companyWindowLabels).map(([key, label]) => `<option value="${key}" ${key === defaultWindow ? "selected" : ""}>${esc(label)}</option>`).join("")}</select></label>
      </div><button class="outline">순위 보기</button></form><div id="company-top-results" aria-live="polite"></div>
    </details>
    <details class="desk-help"><summary>대상 기업과 갱신 간격</summary>
      ${missingExports.length ? `<p class="muted">Export 가능 · 아직 등록된 CSV 없음 · ${esc(missingExports.join(", "))}</p>` : ""}
      ${unsupported.length ? `<p class="muted">이 Extension에서 선택할 수 없는 대상 기업 · ${esc(unsupported.join(", "))}</p>` : ""}
      <form id="company-export-settings"><label class="desk-field">회사 목록 (쉼표 구분)<textarea name="companies" rows="3" required>${esc(settings.companies.join(", "))}</textarea></label>
        <label class="desk-field">갱신 간격 (일)<input name="refresh_days" type="number" min="1" max="365" value="${Number(settings.refresh_days)}" required></label>
        <button class="outline">설정 저장</button></form>
    </details>
  </section>`;
}

function companyFolderStorage(mode, handle) {
  if (!window.indexedDB) return Promise.resolve(undefined);
  return new Promise((resolve, reject) => {
    const request = window.indexedDB.open("hermes-jun-downloads", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("handles");
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction("handles", mode);
      const table = tx.objectStore("handles");
      const operation = mode === "readwrite" ? table.put(handle, "company-csv") : table.get("company-csv");
      tx.oncomplete = () => { db.close(); resolve(operation.result); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    };
  });
}

async function uploadCompanyExport(file) {
  if (!companyExportFilename.test(file.name)) throw new Error("Chrome에서 다운로드한 원본 CSV를 선택하세요.");
  if (!file.size || file.size > 2000000) throw new Error("2MB 이하의 원본 CSV가 필요합니다.");
  const response = await fetch("api/company-export", {method: "POST", headers: {
    "Content-Type": "application/octet-stream", "X-Hermes-Action": "1", "X-Export-Filename": file.name,
  }, body: file});
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "CSV를 가져오지 못했습니다.");
    error.invalidExport = response.status === 400;
    throw error;
  }
  return result;
}

function companyExportMessage(result) {
  const identity = `${result.company} · ${companyWindowLabels[result.window]} · ${result.total_questions}문제`;
  return result.added ? `등록 완료 · ${identity}` : `이미 등록됨 · ${identity}`;
}

async function scanBrowserCompanyFolder() {
  if (!companyDownloadFolder || companyFolderBusy || bench.busy) return;
  companyFolderBusy = true;
  const message = [];
  let updated = false;
  try {
    if (await companyDownloadFolder.queryPermission({mode: "read"}) !== "granted") return;
    for await (const handle of companyDownloadFolder.values()) {
      if (handle.kind !== "file" || !companyExportFilename.test(handle.name)) continue;
      const file = await handle.getFile();
      const identity = JSON.stringify([file.name, file.size, file.lastModified]);
      if (observedCompanyFiles.has(identity)) continue;
      try {
        const result = await uploadCompanyExport(file);
        observedCompanyFiles.add(identity);
        if (result.added) {
          updated = true;
          message.push(companyExportMessage(result));
        }
      } catch (error) {
        if (error.invalidExport) observedCompanyFiles.add(identity);
        message.push(`${file.name} · ${error.message}`);
      }
    }
    if (updated && bench.room === "coding" && !bench.busy) await loadWorkbench();
    if (message.length && $("company-export-status")) $("company-export-status").textContent = message.join(" / ");
  } finally {
    companyFolderBusy = false;
  }
}

function wireCompanyExports() {
  const form = $("company-export-upload");
  if (!form) return;
  form.onsubmit = async event => {
    event.preventDefault();
    const status = $("company-export-status");
    if (bench.busy) return;
    bench.busy = true;
    try {
      status.textContent = "원본 CSV 확인 중…";
      const result = await uploadCompanyExport(form.elements.export_file.files[0]);
      if (bench.room === "coding") {
        await loadWorkbench();
        $("company-export-status").textContent = companyExportMessage(result);
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      bench.busy = false;
    }
  };
  $("company-export-scan").onclick = () =>
    deskAction({action: "leetcode_company_scan", room: "coding"}, "DGX 다운로드를 확인했습니다.");
  $("company-export-settings").onsubmit = event => {
    event.preventDefault();
    const values = event.currentTarget.elements;
    const companies = values.companies.value.split(",").map(name => name.trim()).filter(Boolean);
    deskAction({action: "leetcode_company_settings", room: "coding", settings: {
      companies, refresh_days: Number(values.refresh_days.value),
    }}, "대상 기업과 갱신 간격을 저장했습니다.");
  };
  $("company-export-top").onsubmit = async event => {
    event.preventDefault();
    const fields = event.currentTarget.elements;
    const output = $("company-top-results");
    try {
      const res = await fetch("api/action", {method: "POST", headers: {
        "Content-Type": "application/json", "X-Hermes-Action": "1",
      }, body: JSON.stringify({action: "leetcode_company_top", room: "coding",
        company: fields.company.value, window: fields.window.value})});
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      const rows = data.result.problems;
      output.innerHTML = rows.length
        ? `<ol>${rows.map(row => `<li>${safeLink(row.url, row.title)} · ${Number(row.company_rank)}/${Number(data.result.total_questions)}</li>`).join("")}</ol>`
        : '<p class="muted">이 회사와 기간에 등록된 Export가 없습니다.</p>';
    } catch (error) {
      output.textContent = error.message;
    }
  };
  if (!window.showDirectoryPicker) return;
  const folderButton = $("company-folder-select");
  folderButton.onclick = async () => {
    try {
      companyDownloadFolder = await window.showDirectoryPicker({mode: "read", id: "jun-company-exports", startIn: "downloads"});
      await companyFolderStorage("readwrite", companyDownloadFolder).catch(() => {});
      $("company-export-status").textContent = "다운로드 폴더를 연결했습니다.";
      await scanBrowserCompanyFolder();
    } catch (error) {
      if (error.name !== "AbortError") $("company-export-status").textContent = error.message;
    }
  };
  if (!window.junCompanyScan) {
    companyFolderStorage("readonly").then(handle => {
      if (!companyDownloadFolder) companyDownloadFolder = handle;
      return scanBrowserCompanyFolder();
    }).catch(() => {});
    window.junCompanyScan = setInterval(() => scanBrowserCompanyFolder().catch(() => {}), 45000);
  }
}

function premiumCompanyCard(data) {
  if (!data || !Object.keys(data.weights || {}).length) return "";
  const statuses = {
    empty: "등록된 제보가 없습니다. 기존 Core 순서와 복습 기록으로 추천합니다.",
    inactive: "추천에 쓸 최신 근거가 없습니다. 기존 Core 순서와 복습 기록으로 추천합니다.",
    unavailable: "저장된 Premium 자료를 읽지 못했습니다. 기존 Core 순서와 복습 기록으로 추천합니다.",
  };
  const summary = statuses[data.status] || `관측 ${Number(data.observation_count)}건 · 최근 유효 근거 ${Number(data.matched_problems)}문제, ${Number(data.companies)}개 회사`;
  const recommendations = Object.entries(data.recommendations || {}).map(([kind, row]) => {
    const signals = Object.entries(priorityLabels).map(([key, label]) => {
      const value = row.components[key];
      const score = value == null ? "근거 없음" : `${(value * Number(data.weights[key])).toFixed(1)}/${Number(data.weights[key])}점`;
      return `<li>${esc(label)} · ${score}</li>`;
    }).join("");
    const units = {reports: "제보", score: "표시 점수", rank: "순위"};
    const evidence = (row.evidence || []).map((item) =>
      `<li>${esc(item.company)} · ${esc(item.window_label)} · ${item.company_rank ? `순위 ${Number(item.company_rank)}/${Number(item.total_questions)}` : item.frequency == null ? "빈도 미표시" : `${Number(item.frequency)} ${esc(units[item.frequency_unit])}`} · ${item.exported_on ? `Export ${esc(item.exported_on)}` : `수집 ${esc(item.collected_at.slice(0, 10))} UTC`}</li>`
    ).join("");
    return `<details class="desk-help"><summary>${kind === "new" ? "다음 신규 후보" : "복습 후보"} · ${esc(row.title)} · ${Number(row.score).toFixed(1)}점</summary><ul>${signals}</ul>${evidence ? `<ul>${evidence}</ul>` : ""}</details>`;
  }).join("");
  return `<article class="desk-card premium-priority"><h2>LeetCode Premium 출제 제보</h2><p>${esc(summary)}</p>
    ${data.latest_collected_at ? `<small class="muted">최근 자료 ${esc(data.latest_collected_at.slice(0, 10))} UTC${data.unmatched_problems ? ` · 현재 학습 목록 밖 ${Number(data.unmatched_problems)}문제` : ""}</small>` : ""}
    <p class="muted">사용자 제보 기반의 추천 점수입니다. 같은 문제의 겹치는 기간은 회사별로 한 번만 반영합니다.</p>
    ${recommendations}
    ${companyExportsCard(data.exports)}
    <details class="desk-help"><summary>관측값 CSV 직접 입력</summary>
      <p><a href="https://leetcode.com/problemset/" target="_blank" rel="noopener noreferrer">LeetCode 문제 목록 열기</a></p>
      <p>로그인한 LeetCode Companies 화면에서 확인한 값으로 CSV 파일을 만들거나 아래에 붙여넣으세요. 회사·기간·수집 시각이 필요합니다. 기존 문제의 ID 또는 URL을 넣으면 제목과 난이도를 채웁니다. 빈도가 표시되지 않으면 빈도와 단위를 비워 두세요.</p>
      <form id="company-evidence-import">
        <label class="desk-field">CSV 파일<input name="file" type="file" accept=".csv,text/csv"></label>
        <label class="desk-field">CSV 직접 입력<textarea name="csv" rows="4" maxlength="48000" spellcheck="false"></textarea></label>
        <button type="button" class="text-button" id="company-csv-header" data-header="${esc(data.csv_header)}">CSV 헤더 넣기</button>
        <p class="muted">기간 예시 <code>last_30_days</code>, <code>last_3_months</code>, <code>last_6_months</code>. 태그는 <code>|</code>로 구분하세요.</p>
        <label><input name="confirmed" type="checkbox" required> Premium 화면에서 직접 확인한 값입니다.</label>
        <div class="desk-actions"><button class="outline" type="submit">자료 가져오기</button></div>
      </form>
    </details>
    <details class="desk-help"><summary>추천 가중치 설정</summary>
      <form id="coding-priority-weights"><div class="feedback-grid">${Object.entries(priorityLabels).map(([key, label]) => `<label class="desk-field">${esc(label)} (%)<input name="${key}" type="number" value="${Number(data.weights[key])}" required min="0" max="100" step="1"></label>`).join("")}</div>
      <p class="muted">합계 100%. 새 과제와 복습을 고를 때 적용합니다.</p>
      <div class="desk-actions"><button class="outline" type="submit">가중치 저장</button><button class="text-button" type="button" id="coding-priority-reset">기본 가중치</button></div></form>
    </details></article>`;
}

function wirePremiumPriority() {
  const importer = $("company-evidence-import");
  if (!importer) return;
  const header = $("company-csv-header");
  header.onclick = () => {
    if (!importer.elements.csv.value.trim()) importer.elements.csv.value = header.dataset.header + "\n";
    importer.elements.csv.focus();
  };
  importer.onsubmit = async (event) => {
    event.preventDefault();
    try {
      const file = importer.elements.file.files[0];
      if (file && file.size > 48_000) throw new Error("48KB 이하의 CSV를 올려주세요. 큰 파일은 나누어 가져올 수 있습니다.");
      const csv = file ? await file.text() : importer.elements.csv.value;
      await deskAction({action: "leetcode_company_import", room: "coding", csv,
        confirmed: importer.elements.confirmed.checked}, "관측 자료를 저장했습니다.");
    } catch (error) {
      $("bench-status").textContent = error.message;
    }
  };
  $("coding-priority-weights").onsubmit = (event) => {
    event.preventDefault();
    const weights = Object.fromEntries([...new FormData(event.currentTarget)]
      .map(([key, value]) => [key, Number(value)]));
    deskAction({action: "leetcode_priority_weights", room: "coding", weights}, "추천 가중치를 저장했습니다.");
  };
  $("coding-priority-reset").onclick = () =>
    deskAction({action: "leetcode_priority_weights", room: "coding", reset: true}, "기본 가중치를 적용했습니다.");
}

function studyTimer(compact = false) {
  return `<div class="study-timer"><span id="study-time" aria-label="경과 시간">00:00:00</span><div><button class="outline" id="timer-toggle">타이머 시작</button><button class="text-button" id="timer-reset">초기화</button></div>${compact ? "" : "<small>이 브라우저에서 이어집니다 · 타이머 종료는 완료 처리되지 않습니다</small>"}</div>`;
}

function codingFeedback(assignment) {
  return `<details class="desk-card jun-disclosure" id="jun-feedback" data-assignment="${esc(assignment.id)}">
    <summary>풀이 결과 기록</summary>
    <form id="coach-feedback"><div class="feedback-grid">
      ${field("걸린 시간 (분)", "duration", "number", 'min="1" max="1440"')}
      ${selectField("자신감", "confidence", [1, 2, 3, 4, 5].map(n => [n, n + " / 5"]))}
      ${selectField(assignment.diagnostic ? "힌트·AI 없이 풀었나요?" : "독립적으로 풀었나요?", "independent", yesNo)}
      ${selectField("정답·해설을 봤나요?", "solution_viewed", yesNo)}
      ${selectField("사용한 힌트 단계", "hint_level", [0, 1, 2, 3].map(n => [n, String(n)]))}
      ${assignment.company_checkpoint ? selectField("경계 조건을 테스트하고 시간·공간 복잡도를 설명했나요?", "tests_and_complexity", yesNo) : ""}
      <label class="desk-field">영어로 설명했나요?<select name="english_explained"><option value="">기록 안 함</option><option value="true">예</option><option value="false">아니오</option></select></label>
    </div><label class="desk-field">배운 점 또는 실수<textarea name="lesson" required maxlength="16000" rows="2"></textarea></label>
    <button class="primary">결과 저장</button></form></details>`;
}

function codingAssignmentReason(navigation, assignment) {
  const {blind, diagnostic, foundation, pattern_block: block, reason} = assignment;
  const topic = navigation?.topics?.find(entry => entry.name === block);
  const fixedOrder = navigation?.fixed_order_topics?.includes(block);
  let explanation = "이어갈 수 있는 미완료 학습 과제예요.";
  if (assignment.company_checkpoint) {
    explanation = "5문제 묶음 두 개를 마쳐 기업 기출 Medium 진단이 열렸어요.";
  } else if (diagnostic) {
    explanation = "익힌 풀이를 처음 보는 Medium에서도 적용할 수 있는지 확인하는 진단이에요.";
  } else if (reason === "chosen curriculum review") {
    explanation = "커리큘럼에서 직접 고른 문제를 복습으로 열었어요.";
  } else if (assignment.session_type === "review") {
    explanation = "복습일과 이전 풀이의 독립 해결 여부, 힌트 사용을 바탕으로 골랐어요.";
  } else if (!blind && assignment.chosen_problem) {
    explanation = "커리큘럼에서 직접 고른 문제예요.";
  } else if (!blind && foundation) {
    explanation = "이 유형의 첫 연습에 필요한 개념을 익히는 기초 문제예요.";
  } else if (!blind && reason === "prerequisite practice") {
    explanation = "다음 대표 문제에 필요한 선행 연습이에요.";
  } else if (!blind && fixedOrder && assignment.block_index) {
    const previous = topic?.problems?.[assignment.block_index - 2];
    const next = previous?.status === "skipped" ? `앞 문제(${previous.name})를 스킵해서 넘어왔어요.` : "이 주제의 다음 미완료 문제예요.";
    explanation = `${topic?.label || block} Core ${assignment.block_index}/${assignment.block_size} 순서예요. ${next}`;
  } else if (!blind && assignment.priority) {
    explanation = "배정 가능한 후보에 최근 기업 기출, 여러 기업에서의 등장, 패턴 대표성, 내 풀이 기록과 난이도를 반영했어요.";
  } else if (!blind && assignment.variant) {
    explanation = "학습한 핵심 패턴을 다른 조건에 적용해 보는 변형 문제예요.";
  } else if (!blind && block) {
    explanation = `${topic?.label || block}의 다음 커리큘럼 문제예요.`;
  }
  const companies = blind ? [] : assignment.priority?.companies || [];
  const evidence = companies.length ? `<p class="muted">저장된 기출 목록에 포함된 기업 · ${esc(companies.join(", "))}</p>` : "";
  return `<details class="desk-help"><summary>왜 이 문제인가요?</summary><p>${esc(explanation)}</p>${evidence}</details>`;
}

function codingDailyPractice(practice, current) {
  if (!practice?.problems?.some(problem => problem.item_id === current)) return "";
  const links = practice.problems.filter(problem => problem.item_id !== current).map(problem => {
    const title = `${problem.leetcode_id}. ${problem.name}`;
    const url = `https://leetcode.com/problems/${encodeURIComponent(problem.item_id)}/`;
    return `<li><a href="${esc(url)}" data-coding-daily="${esc(problem.item_id)}">${esc(title)}</a></li>`;
  }).join("");
  return links ? `<div class="jun-companions"><h3>같은 유형 복습</h3><ul>${links}</ul></div>` : "";
}

function codingStudyDesk(d, a) {
  const daily = d.coding_navigation?.daily_practice;
  if (!a) {
    const next = daily?.problems.find(problem => problem.item_id === daily.anchor);
    const practice = d.catalog_available ? codingReviewButtons(d) : "";
    return `<article class="desk-card jun-session"><div class="jun-session-heading"><h2>${next ? esc(next.name) : "다음 문제"}</h2>${codingDailyPractice(daily, next?.item_id)}</div><div class="desk-actions"><button id="desk-plan" class="primary" ${!d.catalog_available ? "disabled" : ""}>새 문제 열기</button></div>${!d.catalog_available ? "<p>커리큘럼을 불러올 수 없어요.</p>" : ""}</article>${practice ? `<details class="desk-card jun-disclosure"><summary>복습·실전 연습</summary><div class="desk-actions">${practice}</div></details>` : ""}`;
  }
  const {item, blind, diagnostic} = a;
  const review = a.session_type === "review";
  const mode = a.company_checkpoint ? "기업 기출 Medium 진단"
    : diagnostic ? "처음 보는 Medium 진단" : blind ? "Blind Review" : review ? "복습"
    : a.foundation ? "기초 연습" : a.variant ? "핵심 변형" : "현재 문제";
  const practice = review || diagnostic ? "" : codingReviewButtons(d);
  const intro = !review && !blind && !diagnostic && item.concept_intro;
  const guidance = a.company_checkpoint
    ? "35분 안에 힌트나 AI 없이 구현하고 경계 조건을 테스트하세요. 접근법과 시간·공간 복잡도를 영어로 설명해 보세요."
    : blind || diagnostic ? "35분 안에 힌트 없이 풀고, 접근법과 복잡도를 영어로 설명해 보세요." : "접근법, 경계 조건, 시간·공간 복잡도를 영어로 설명해 보세요.";
  const metadata = [...(blind ? [] : [item.difficulty, item.pattern]), "목표 35분",
    a.hint_level > 0 ? `힌트 ${Number(a.hint_level)}/3` : ""].filter(Boolean).join(" · ");
  return `<article class="desk-card jun-session">
    <p class="jun-session-mode">${mode}</p>
    <div class="jun-session-heading">
      <div><h2>${esc(item.name || a.item_id)}</h2><p class="jun-session-meta">${esc(metadata)}</p></div>
      ${blind || diagnostic ? "" : codingDailyPractice(daily, a.item_id)}
    </div>
    ${intro ? `<p class="jun-guidance">${esc(intro)}</p>` : ""}
    <div class="desk-actions jun-start">${safeLink(item.leetcode_url, "LeetCode 문제 열기", "primary")}${studyTimer(true)}</div>
    <p class="muted jun-guidance">${guidance}</p>
    ${codingAssignmentReason(d.coding_navigation, a)}
    ${!blind && (item.goal || item.neetcode_url) ? `<details class="desk-help"><summary>문제 정보·참고 링크</summary>${item.goal ? `<p>${esc(item.goal)}</p>` : ""}${safeLink(item.neetcode_url, "NeetCode 문제")}</details>` : ""}
    ${diagnostic || !review ? `<button id="desk-skip" class="text-button">${diagnostic ? "이미 본 문제 · 제외" : "잠시 스킵 · 다음 문제"}</button>` : ""}
    ${review || diagnostic ? '<button id="desk-current" class="text-button">최신 문제로 돌아가기</button>' : ""}
    </article>${codingFeedback(a)}${practice ? `<details class="desk-card jun-disclosure"><summary>복습·실전 연습</summary><div class="desk-actions">${practice}</div></details>` : ""}`;
}

const junViews = {study: "오늘 학습", curriculum: "커리큘럼", records: "풀이 기록", settings: "기업 자료 · 설정"};

function junDesk(d, accountSettings = "") {
  const assignment = activeCoachAssignment(d);
  if (assignment?.blind) return `<div class="jun-panel">${codingStudyDesk(d, assignment)}</div>`;
  const practice = codingPracticeSets(d, bench.junTier);
  const curriculum = codingNavigationCard(d) || '<article class="desk-card"><p>커리큘럼을 불러올 수 없어요.</p></article>';
  const views = {
    study: companyDiagnosticCard(d) + codingStudyDesk(d, assignment),
    curriculum: practice
      ? practice + `<details class="desk-help jun-assignment-order"><summary>배정 순서 · 스킵 기록</summary>${curriculum}</details>`
      : curriculum,
    records: codingReviewCard(d) + `<details class="desk-card jun-disclosure"><summary>학습 완료 기록</summary>${learningHistory(d, false)}</details>`,
    settings: premiumCompanyCard(d.coding_navigation?.premium_priority) +
      `<details class="desk-card jun-disclosure" id="jun-account"><summary>계정·연결 설정</summary>${accountSettings}</details>`,
  };
  return `<div class="jun-tabs" role="tablist" aria-label="Jun 학습 화면">${Object.entries(junViews).map(([id, label]) =>
    `<button role="tab" id="jun-tab-${id}" aria-controls="jun-panel-${id}" data-jun-view="${id}" aria-selected="${bench.junView === id}" tabindex="${bench.junView === id ? 0 : -1}">${label}</button>`).join("")}</div>
    ${Object.entries(views).map(([id, body]) => `<section class="jun-panel" id="jun-panel-${id}" role="tabpanel" aria-labelledby="jun-tab-${id}" tabindex="0" ${bench.junView === id ? "" : "hidden"}>${body}</section>`).join("")}`;
}

function setJunView(id, focus = false) {
  if (id === "curriculum" && bench.junView !== id && !bench.junTier) {
    for (const panel of document.querySelectorAll("#jun-panel-curriculum .coding-topic[data-practice-panel]"))
      panel.open = panel.hasAttribute("data-current-practice");
  }
  bench.junView = id;
  for (const tab of document.querySelectorAll("[data-jun-view]")) {
    const selected = tab.dataset.junView === id;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !selected;
    if (selected && focus) tab.focus();
  }
}

function wireJunTabs() {
  const ids = Object.keys(junViews);
  for (const tab of document.querySelectorAll("[data-jun-view]")) {
    const id = tab.dataset.junView;
    tab.onclick = () => setJunView(id);
    tab.onkeydown = event => {
      const index = ids.indexOf(id);
      const destinations = {Home: 0, End: ids.length - 1,
        ArrowLeft: (index + ids.length - 1) % ids.length, ArrowRight: (index + 1) % ids.length};
      if (!Object.hasOwn(destinations, event.key) || event.altKey || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      setJunView(ids[destinations[event.key]], true);
    };
  }
}

function designDesk(d) {
  const a = activeCoachAssignment(d);
  if (!a) return `<article class="desk-card"><span class="tag">TODAY</span><h2>${d.today_assignment?.completed ? "이번 주 인터뷰를 완료했습니다" : "이어갈 미완료 과제가 없습니다"}</h2><p>새 인터뷰는 ISO 주당 하나만 열립니다. 추가 연습은 채팅의 /review로 짧게 진행하세요. 과제 배정은 학습 완료로 기록되지 않습니다.</p><div class="desk-actions"><button id="desk-plan" class="primary" ${!d.catalog_available ? "disabled" : ""}>주간 인터뷰 열기</button></div>${!d.catalog_available ? "<p>커리큘럼 카탈로그가 아직 설치되지 않았습니다.</p>" : ""}</article>`;
  const item = a.item;
  return `<article class="desk-card mission"><span class="tag">이어하기 · ${esc(a.date)} 배정 · ${esc(a.phase || "problem")}</span><h2>${esc(item.name || a.item_id)}</h2><p>${esc(item.prompt)}</p><div class="desk-tags"><span>${esc(item.pattern || item.track || "System design")}</span><span>목표 ${item.target_minutes}분</span><span>결과 미입력</span><span>난이도 ${Number(a.difficulty_level || 2)} / 4</span></div>
    <h3>먼저 생각할 명확화 질문</h3><ul class="desk-focus">${(item.clarification_questions || []).map(q => `<li>${esc(q)}</li>`).join("")}</ul><p class="muted">솔루션은 피드백 저장 후에만 열립니다.</p>
    ${studyTimer()}</article>${telegramComposer(d, `현재 ${item.name || a.item_id} 과제를 공부 중이야. 과제 ID는 ${a.id}야. 명확화 질문부터 시작할게. 내 설계를 /answer로 보내면 면접관 추가 질문을 하나씩 줘. /feedback 전에는 솔루션을 보여주지 마.`)}
    <article class="desk-card"><h2>면접 진행</h2><p><code>/answer</code>로 설계를 제출하고, 추가 질문에 답한 뒤 <code>/feedback</code>을 요청하세요. 피드백이 저장되면 <code>/solution</code>이 열립니다.</p><p class="muted">현재 단계: ${esc(a.phase || "problem")} · 저장된 추가 질문 ${(a.followups || []).length}개</p></article>`;
}
function englishDesk(d) {
  return `<div class="desk-metrics"><div><b>${d.due_count}</b><span>오늘 복습할 카드</span></div><div><b>${d.total_cards}</b><span>전체 교정 카드</span></div></div><article class="desk-card"><h2>오늘의 영어 복습</h2><p class="muted">먼저 문장을 고쳐 말해보세요. 정답은 각 문장 바로 아래에 있습니다. 자기 채점 결과를 저장하면 다음 복습일이 바뀝니다.</p>${d.due.length ? d.due.map((c, i) => `<section class="srs-card"><span class="tag">${i + 1} · Box ${c.box} · ${esc(c.due)}</span><h3>${esc(c.wrong)}</h3><p class="srs-answer"><b>정답</b> ${esc(c.correct)}</p>${englishExplanation(c)}<div class="desk-actions"><button class="outline" data-srs="${i}" data-result="wrong">다시 연습할래요</button><button class="primary" data-srs="${i}" data-result="correct">맞혔어요</button></div></section>`).join("") : '<div class="empty">오늘 복습할 카드를 모두 마쳤습니다.</div>'}${d.due_count > 30 ? "<p>한 번에 30개씩 표시합니다. 복습하면 다음 카드가 나타납니다.</p>" : ""}</article>`;
}
function englishExplanation(card) {
  return `${card.note ? `<p class="srs-explanation" lang="ko"><b>설명</b> ${esc(card.note)}</p>` : ""}${card.note_en ? `<p class="muted srs-reference" lang="en"><b lang="ko">영어 참고</b> ${esc(card.note_en)}</p>` : ""}`;
}
function podcastSentenceCards(items) {
  return (items || []).map(item => `<section class="srs-card"><span class="tag">${esc(item.timestamp || "")} · ${Number(item.word_count || 0)} words</span><p lang="en" class="podcast-quote">${esc(item.source_quote)}</p><p class="muted">${(item.patterns || []).map(pattern => esc(pattern.marker) + " · " + esc(pattern.meaning)).join(" / ")}</p><p class="muted">문장을 듣고 의미 단위로 끊어 읽은 뒤, 화면을 보지 않고 다시 말해보세요.</p>${safeLink(item.url, "이 문장 듣기")}</section>`).join("");
}
function podcastDesk(d) {
  const history = d.watch_history || {};
  const videos = history.videos || [];
  const connection = history.interactive_login_status === "awaiting_login" ? "DGX Chromium에서 직접 로그인 대기" : history.interactive_login_status === "verifying" ? "로그인 세션 재실행 검증 중" : history.connected ? "계정 연결 확인됨" : history.authenticated ? "로그인 확인됨 · 기록 수집 대기" : history.session_saved ? "세션 전달됨 · 연결 확인 대기" : "위의 계정·연결 설정에서 Google 계정을 연결하세요.";
  const state = d.podcast_review?.status === "ready" ? "주중 팟캐스트 복습" : history.is_today ? "가장 최근에 본 팟캐스트" : history.date ? "이전 수집 결과 · 갱신 대기" : "계정 연결 후 첫 수집 대기";
  const review = d.podcast_review;
  const reviewCard = review ? `<article class="desk-card"><h2>주말 복습 · ${esc(review.week_start)} ~ ${esc(review.week_end)}</h2>${review.status === "ready" ? (review.episodes || []).map(item => `<div class="reading-row"><div><strong>${esc(item.title)}</strong><small>${(item.source_dates || []).map(esc).join(" · ")}</small></div><div>${safeLink(item.url, "주중 영상 다시 듣기")}</div></div>${podcastSentenceCards(item.sentences?.length ? item.sentences : (item.weakness_candidates || []).slice(0, 2))}`).join("") : `<p>${esc(review.reason || "이번 주 복습 자료가 없습니다.")}</p>`}</article>` : "";
  const practice = d.long_sentence_practice?.status === "ready" ? d.long_sentence_practice : d.saved_sentence_practice || d.long_sentence_practice;
  const currentPractice = practice && practice === d.long_sentence_practice;
  const longQuotes = new Set((practice?.sentences || []).map(item => item.source_quote));
  const shortSentences = (practice?.weakness_candidates || []).filter(item => !longQuotes.has(item.source_quote)).slice(0, 4);
  const practiceCard = practice ? `<article class="desk-card podcast-practice"><h2>${currentPractice ? "오늘의 문장 연습" : "최신 저장 문장 연습"} · ${esc(practice.lesson_date)}</h2><p>${esc(practice.title || "")}</p>${!currentPractice ? '<p class="muted">오늘 자료가 준비되기 전에도 이 문장으로 연습할 수 있습니다. 아래 문장은 표시된 날짜에 저장된 자료입니다.</p>' : ""}${practice.status === "ready" ? `${practice.caption_kind === "automatic" ? '<p class="muted">자동 자막 기반 · 인식 오류가 있을 수 있습니다.</p>' : ""}${practice.sentences?.length ? `<h3>긴 문장 연습 · 대본 원문</h3>${podcastSentenceCards(practice.sentences)}` : ""}${shortSentences.length ? `<h3>짧은 문장·표현 연습 · 대본 원문</h3>${podcastSentenceCards(shortSentences)}` : ""}<p class="muted">저장된 문장과 작업실 회고를 함께 확인할 수 있습니다.</p>` : `<p>${esc(practice.reason || "선택한 영상의 대본을 확인하지 못했습니다.")}</p>`}</article>` : '<article class="desk-card podcast-practice"><h2>문장 연습</h2><p class="muted">저장된 대본 연습 문장이 아직 없습니다.</p></article>';
  return `<article class="desk-card"><span class="tag">WATCHED ECHO · 18:00</span><h2>${esc(state)}</h2><p class="muted">${esc(history.date || "")} · ${esc(history.channel_filter || "English Goal Podcast, Daily English Podcast")}</p>${history.title_keyword ? `<p class="muted">위 채널 또는 제목에 ${esc(history.title_keyword)} 포함</p>` : ""}${videos.length ? videos.map(item => `<div class="reading-row"><div><strong>${esc(item.title)}</strong></div><div>${safeLink(item.url, "다시 보기")}</div></div>`).join("") : '<p>확인된 시청 영상이 없습니다. 계정을 연결하면 가장 최근에 본 팟캐스트 링크를 이곳에서 확인할 수 있습니다.</p>'}<p class="muted">${esc(connection)}${history.synced_at ? " · 마지막 수집: " + esc(history.synced_at) : ""}</p></article>${practiceCard}${reviewCard}`;
}
function papersDesk(d) {
  return `<article class="desk-card"><h2>내 읽기 목록</h2>${d.reading_list.length ? d.reading_list.map((p, i) => `<div class="reading-row"><div><strong>${esc(p.title)}</strong><span>${p.read ? "읽음" : "읽기 대기"}</span></div><div>${safeLink(p.url, "원문")}<button class="outline" data-paper-read="${i}">${p.read ? "다시 읽기" : "읽음으로 표시"}</button></div></div>`).join("") : "<p>아래 논문에서 읽고 싶은 항목을 추가하세요.</p>"}</article><article class="desk-card"><h2>최신 논문에서 고르기</h2><p class="muted">현재 카탈로그의 최신 12편입니다. 전체 논문은 기록 보관소에서 검색할 수 있습니다.</p>${d.papers.map((p, i) => `<div class="reading-row"><div><strong>${esc(p.title)}</strong><p class="paper-excerpt">${esc(p.content)}</p></div><div>${safeLink(p.url, "원문")}<button class="outline" data-bookmark="${i}">${d.reading_list.some((x) => x.id === p.id) ? "목록에 있음" : "읽기 목록에 추가"}</button></div></div>`).join("")}</article>`;
}
const missionStatuses = {
  triage: ["접수", "HQ가 작업을 나누는 중"],
  todo: ["계획됨", "선행 작업 대기"],
  ready: ["실행 대기", "담당 에이전트 호출 대기"],
  running: ["작업 중", "에이전트가 실행 중"],
  review: ["검토", "결과 검토 필요"],
  blocked: ["막힘", "확인 또는 재시도 필요"],
  scheduled: ["예약", "지정 시점까지 대기"],
  done: ["완료", "결과 저장됨"],
};
function missionId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  return [...bytes]
    .map((byte, i) =>
      [4, 6, 8, 10].includes(i)
        ? `-${byte.toString(16).padStart(2, "0")}`
        : byte.toString(16).padStart(2, "0"),
    )
    .join("");
}
function missionCard(task) {
  const status = missionStatuses[task.status] || [task.status, ""];
  return `<button class="mission-card" data-mission="${esc(task.id)}"><span class="mission-agent">${esc(roomIcon(task.room))} ${esc(deskTitles[task.room] || task.assignee || "HQ")}</span><strong>${esc(task.title)}</strong><small>${esc(task.id)} · ${when(task.created_at)}</small><span class="mission-state state-${esc(task.status)}">${esc(status[0])}</span>${task.result ? `<p>${esc(task.result.slice(0, 130))}</p>` : ""}</button>`;
}
function connectionHealthCard(health) {
  const labels = {chatgpt_sync: "ChatGPT 채팅룸 동기화", chatgpt_account: "ChatGPT 계정 연결", youtube: "YouTube 계정·시청 기록", leetcode: "LeetCode 계정·제출 코드", kakao: "카카오톡 영어 피드백 수신"};
  const reasons = {sync_failed: "자료 갱신 실패", reauth_required: "재인증 필요", login_failed: "로그인 검증 실패", collector_down: "수신 서비스 중단", public_unreachable: "공개 수신 경로 확인 실패", probe_failed: "공개 연결 검사 실패", state_unreadable: "상태 조회 실패", sync_stalled: "갱신 지연"};
  return `<article class="desk-card connection-health"><span class="tag">HERMES · CONNECTIONS</span><h2>외부 연결 상태와 알림</h2><p class="muted">5분마다 확인해 장애와 복구를 Hermes Telegram 채팅룸으로 알립니다. 같은 장애는 반복 알리지 않습니다.</p>${health?.checked_at ? `<small>최근 확인 ${esc(health.checked_at)}</small>` : '<p class="muted">첫 연결 검사 대기 중입니다.</p>'}${health?.last_delivery_ok === false || health?.pending_count ? '<p role="status">전송 대기 알림이 있습니다. 다음 검사에서 다시 전송합니다.</p>' : ""}${(health?.services || []).map(row => `<div class="reading-row"><div><strong>${esc(row.label || labels[row.service] || "외부 연동 작업")}</strong><small>${row.status === "paused" ? "일시 중지" : row.status === "healthy" ? "✅ 최근 검사 정상" : row.status === "failed" ? "⚠️ " + esc(reasons[row.reason] || "연결 확인 필요") : row.incident_open ? "기존 장애 · 복구 미확인" : "확인된 연결 근거 없음"}</small></div></div>`).join("")}<details class="desk-help"><summary>최근 장애·복구 기록 ${(health?.events || []).length}건</summary>${(health?.events || []).map(event => `<p><b>${event.kind === "recovered" ? "✅ 복구" : "⚠️ 장애"} · ${esc(event.label || labels[event.service] || "외부 연동 작업")}</b><br><small>${esc(event.time)}${event.reason ? " · " + esc(reasons[event.reason] || "연결 확인 필요") : ""}</small></p>`).join("") || '<p class="muted">감지된 장애 기록이 없습니다.</p>'}</details><p class="muted">카카오는 공개 수신 경로 기준입니다. 관리자센터 배포와 실제 메시지 전달 상태는 별도 확인이 필요합니다.</p></article>`;
}
function hqDesk(d) {
  const o = d.orchestration;
  const archive = d.chatgpt_archive || {};
  const dailySync = archive.daily_sync;
  const dailySyncLabel = dailySync?.status === "paused"
    ? "프로젝트 자동 갱신 일시 중지"
    : `프로젝트 자동 갱신: ${esc(dailySync?.schedule)} · ${{pending: "첫 실행 대기", running: "갱신 중", ok: "최근 갱신 완료", error: "갱신 실패 · 기존 자료 보존"}[dailySync?.status] || "상태 확인 중"}`;
  const rag = d.chatgpt_project_rag || {};
  const archiveStates = {not_started: "연결 전", starting: "브라우저 준비 중", awaiting_login: "직접 로그인 대기", authenticated: "브라우저 로그인 확인", closed: "브라우저 닫힘"};
  const exportStates = {not_requested: "", requesting: "내보내기 요청 중", requested: "내보내기 요청 확인 · 이메일/SMS 대기", needs_browser_review: "브라우저에서 내보내기 상태 확인 필요", awaiting_verification: "ChatGPT 앱 또는 이메일 본인 인증 대기", verification_loop: "내보내기 인증 반복 · 요청 중단"};
  const sidebarSummary = archive.sidebar_conversation_count ? `<p>화면에서 읽은 제목·링크 ${Number(archive.sidebar_conversation_count)}개 · 전체 계정 백업은 아닙니다.</p><small>목록 확인: ${when(archive.sidebar_captured_at)}</small>` : "";
  const ragSummary = rag.project_name ? `<p><b>${esc(rag.project_name)}</b></p><p>${rag.ready ? "로컬 의미 검색 준비됨" : rag.stale ? "프로젝트 자료 변경 · 색인 갱신 필요" : "프로젝트 색인 준비 필요"} · ${Number(rag.conversation_count || 0)}개 대화 · ${Number(rag.message_count || 0)}개 메시지 · ${Number(rag.chunk_count || 0)}개 검색 구간</p><small>화면에서 읽은 본문 기준 · 전체 계정 백업은 아닙니다.${rag.indexed_at ? ` 색인: ${when(rag.indexed_at)}` : ""}</small>` : "";
  const archiveCard = `<article class="desk-card"><span class="tag">CHATGPT</span><h2>이전 대화 참고 자료</h2>${dailySync ? `<p class="muted">${dailySyncLabel}${dailySync.last_success_at ? " · 마지막 성공 " + when(dailySync.last_success_at) : ""}</p>` : ""}${ragSummary}<p>내보내기 파일: ${Number(archive.conversation_count || 0)}개 대화 · ${Number(archive.message_count || 0)}개 메시지</p>${sidebarSummary}<p class="muted">${esc(archiveStates[archive.browser_status] || "상태 확인 필요")}${exportStates[archive.export_status] ? " · " + esc(exportStates[archive.export_status]) : ""}</p>${archive.imported_at ? `<small>가져온 시각: ${when(archive.imported_at)}</small>` : ""}${archive.error || rag.error ? '<p class="muted">참고 자료 상태를 확인하지 못했습니다.</p>' : ""}</article>`;
  const rewards = d.rewards || {};
  const weekly = rewards.weekly || { counts: {}, goals: {} };
  const rewardCard = rewards.available === false
    ? '<article class="desk-card reward-card"><span class="tag">CAREER CASH</span><h2>보상 기록을 준비하지 못했습니다</h2></article>'
    : `<article class="desk-card reward-card"><div><span class="tag">CAREER CASH · GAME REWARD</span><h2>$${Number(rewards.balance || 0).toLocaleString()}</h2><p>🔥 연속 ${Number(rewards.streak || 0)}일 · ${rewards.today?.cleared ? "오늘 미션 완료" : "오늘 첫 미션 대기"}</p></div><div class="reward-week"><b>이번 주 미션</b>${Object.entries(weekly.goals).map(([key, goal]) => `<span>${esc({coding:"코딩",design:"설계",english:"영어",paper:"논문"}[key] || key)} <strong>${Math.min(Number(weekly.counts[key] || 0), goal)}/${goal}</strong></span>`).join("")}</div><div class="reward-next">${rewards.unlocks?.length ? `<small>최근 해금한 가상 오퍼</small><b>🏆 ${esc(rewards.unlocks.at(-1).label)}</b>` : rewards.next_offer ? `<small>다음 가상 오퍼</small><b>🔒 ${esc(rewards.next_offer.label)}</b>` : ""}${rewards.next_offer ? `<span>$${Number(rewards.next_offer.remaining)} 남음</span>` : ""}</div><small class="reward-disclaimer">실제 현금이나 채용 제안이 아닌 동기부여용 게임 보상입니다.</small></article>`;
  if (!o.available)
    return connectionHealthCard(d.connection_health) + archiveCard + rewardCard + `<article class="desk-card mission-command"><span class="tag">COMMAND CENTER</span><h2>오케스트레이션을 준비할 수 없습니다</h2><p>${esc(o.error)}</p></article>`;
  const columns = [
    ["triage", "접수"],
    ["todo,ready,scheduled", "계획 · 대기"],
    ["running,review", "작업 · 검토"],
    ["blocked", "막힘"],
    ["done", "완료"],
  ];
  const draft = localRead("hermes-mission-draft", {});
  return connectionHealthCard(d.connection_health) + archiveCard + rewardCard + `<article class="desk-card mission-command"><span class="tag">COMMAND CENTER · ${esc(o.board)}</span><h2>HQ에 목표 맡기기</h2><p>목표를 접수하면 HQ가 전문 에이전트별 작업과 의존관계로 나누고 결과를 다시 종합합니다. 제출 즉시 실제 에이전트 실행 대기열에 들어갑니다.</p><form id="mission-form"><label class="desk-field">달성할 목표<input name="goal" maxlength="200" required placeholder="예: 이번 주 Anthropic MLE 면접 준비 계획과 연습 자료를 만들어줘" value="${esc(draft.goal || "")}"></label><label class="desk-field">배경·제약·원하는 결과<textarea name="context" maxlength="4000" rows="5" placeholder="마감, 지원 회사, 산출물 형태, 이미 시도한 내용 등을 적어주세요.">${esc(draft.context || "")}</textarea></label><label class="desk-field compact-field">우선순위<select name="priority"><option value="80" ${draft.priority === "80" ? "selected" : ""}>높음</option><option value="50" ${!draft.priority || draft.priority === "50" ? "selected" : ""}>보통</option><option value="20" ${draft.priority === "20" ? "selected" : ""}>낮음</option></select></label><button class="primary">계획 · 실행 시작</button></form></article>
    <article class="desk-card"><div class="mission-heading"><div><span class="tag">LIVE MISSION BOARD</span><h2>에이전트 작업 흐름</h2></div><span class="dispatcher ${o.dispatcher_alive ? "on" : ""}">● ${o.dispatcher_alive ? "Dispatcher online" : "Dispatcher offline"}</span></div><div class="agent-roster">${o.assignees.map((a) => `<span>${esc(roomIcon(a.room))} ${esc(a.name)} <small>${Object.values(a.counts || {}).reduce((sum, n) => sum + n, 0)}</small></span>`).join("")}</div><div class="mission-board">${columns
      .map(([keys, title]) => {
        const statuses = keys.split(","),
          tasks = o.tasks.filter((task) => statuses.includes(task.status));
        return `<section class="mission-column"><header><b>${esc(title)}</b><span>${tasks.length}</span></header>${tasks.map(missionCard).join("") || '<div class="mission-empty">비어 있음</div>'}</section>`;
      })
      .join("")}</div></article><section id="mission-detail"></section>
    <article class="desk-card"><span class="tag">YOUR NEXT MOVE</span><h2>직접 확인할 학습</h2><div class="pending-list">${d.pending.map((a) => `<button data-open-desk="${a.track === "coding" ? "coding" : "design"}"><span>${a.track === "coding" ? "⌨" : "🏗"} ${esc(a.item_id)}</span><small>${esc(a.date)} · 결과 미입력 →</small></button>`).join("")}<button data-open-desk="english"><span>💬 영어 복습 ${d.due_count}개</span><small>교정 문장 연습 →</small></button><button data-open-desk="papers"><span>🔭 읽기 대기 ${d.reading_count}편</span><small>논문 읽기 목록 →</small></button></div></article>`;
}
function learningHistory(d, showHeading = true) {
  if (!d.completed) return "";
  const records = d.completed.map((r) => ({ ...r }));
  const askLeetProblems = new Set((d.coding_reviews?.items || []).filter((r) => r.ask_leet?.length).map((r) => r.slug));
  for (const imported of d.external_learning || []) {
    const existing = records.find((r) => r.item_id === imported.item_id && r.date === imported.date);
    if (existing) {
      existing.hint_notes = imported.hint_notes;
      existing.source = imported.source;
      existing.imported_lesson = imported.lesson;
    } else records.push({ ...imported });
  }
  for (const accepted of d.leetcode_history?.recent_accepted || []) {
    if (!accepted.slug || records.some((r) => r.item_id === accepted.slug)) continue;
    const instant = new Date(accepted.accepted_at);
    if (!Number.isFinite(instant.getTime())) continue;
    const parts = new Intl.DateTimeFormat("en", {timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit"}).formatToParts(instant);
    const part = (name) => parts.find((p) => p.type === name)?.value;
    const lesson = askLeetProblems.has(accepted.slug)
      ? "풀이 기록에서 이 문제의 Ask Leet 대화를 볼 수 있습니다."
      : "완료는 확인됐지만 풀이 과정과 배운 점은 아직 기록되지 않았습니다.";
    records.push({item_id: accepted.slug, problem: accepted.title, date: `${part("year")}-${part("month")}-${part("day")}`, lesson});
  }
  records.sort((a, b) => b.date.localeCompare(a.date));
  const entries = records.map((r) => `<details class="desk-help"><summary>${esc(r.problem || r.topic)} · ${esc(r.date)}</summary><p class="completion-lesson">${esc(r.lesson || r.next_improvement)}</p>${r.imported_lesson && r.imported_lesson !== r.lesson ? `<p class="completion-lesson">${esc(r.imported_lesson)}</p>` : ""}${r.hint_notes ? `<h3>힌트와 배운 점</h3><p class="completion-lesson">${esc(r.hint_notes)}</p>` : ""}${r.duration != null ? `<p>${Number(r.duration)}분 · 자신감 ${Number(r.confidence)}/5 · 다음 복습 ${esc(r.next_review_date)}</p>` : '<p class="muted">LeetCode Accepted로 완료 확인 · 시간과 자신감은 기록 없음</p>'}${r.source ? safeLink(r.source.url, r.source.title || "대화 원문") + `<details><summary>근거 대화 보기</summary>${(r.source.messages || []).map((m) => `<p class="completion-lesson"><b>${m.role === "user" ? "내 질문" : "받은 힌트"}</b><br>${esc(m.text)}</p>`).join("")}</details>` : ""}</details>`).join("") || '<p class="muted">완료한 문제의 배움이 여기에 쌓입니다.</p>';
  return showHeading ? `<article class="desk-card"><h2>학습 완료 기록 ${records.length}개</h2>${entries}</article>` : entries;
}
function careerPlanCard(plan) {
  if (!plan) return "";
  const diagnostic = plan.diagnostic_results;
  const labels = {coding: "LeetCode", technical_practice: "Technical Practice", outreach: "Outreach"};
  const progress = [esc(plan.date), `${Number(plan.minutes)} min`, `Core ${Number(plan.core_completed)}/${Number(plan.core_total)}`];
  if (diagnostic?.attempted) progress.push(`Timed Medium ${Number(diagnostic.timed_independent)}/${Number(diagnostic.attempted)}`);
  return `<article class="desk-card theo-plan"><h2 lang="en">Today’s Plan</h2>
    <p class="muted" lang="en">${progress.join(" · ")}</p>
    ${plan.blocks.map(block => {
      const title = block.room === "design" ? "System Design" : labels[block.activity] || "Practice";
      const link = {coding: "Open LeetCode", design: "Open System Design"}[block.room];
      return `<div class="theo-plan-row"><details data-theo-panel="${esc(block.activity || block.room)}"><summary lang="en"><b>${title}</b><span>${Number(block.minutes)} min</span></summary><h3>${esc(block.title)}</h3><p>${esc(block.task)}</p></details>${link ? `<button class="outline" lang="en" data-open-desk="${esc(block.room)}">${link}</button>` : ""}</div>`;
    }).join("")}
  </article>`;
}

function theoDisclosure(label, content) {
  return `<details class="desk-card theo-disclosure" data-theo-panel="${esc(label)}"><summary lang="en">${esc(label)}</summary>${content}</details>`;
}

function theoPracticeDesk(d) {
  const materials = d.drill ? `${d.drill_session ? `<p class="muted">${when(d.drill_session.started_at)}</p>` : ""}<div class="drill-body">${linkedText(d.drill)}</div>`
    : '<p class="muted" lang="en">No saved exercises yet.</p>';
  return careerPlanCard(d.career_plan) + theoDisclosure("Practice Materials", materials)
    + (d.telegram_chat?.available ? theoDisclosure("Practice Chat", telegramComposer(d)) : "");
}

function workbenchSidebar(d, draft, editable) {
  const theo = d.room === "interview";
  const note = editable ? `<form id="desk-note-form"><textarea id="desk-note" rows="10" maxlength="16000" required aria-label="${theo ? "Practice notes" : "작업실 노트"}" ${theo ? 'lang="en"' : 'placeholder="오늘의 생각, 다음에 이어갈 내용을 남겨주세요."'}>${esc(draft ?? d.note)}</textarea>${theo ? "" : '<p class="muted">초안은 이 브라우저에 보관됩니다. 저장한 노트는 다른 기기에서도 이어볼 수 있습니다.</p>'}<button class="primary" ${theo ? 'lang="en"' : ""}>${theo ? "Save note" : "노트 저장"}</button></form>` : "";
  const recent = d.recent.map((s, i) => `<button class="desk-history" data-desk-session="${i}"><b>${esc(s.title)}</b><small>${when(s.started_at)}</small></button>`).join("");
  const activity = d.events.map((e) => `<div class="desk-event"><b>${esc({ note: "노트 저장", bookmark: "읽기 목록 추가", paper_read: "읽기 상태 변경" }[e.action] || e.action)}</b><small>${when(e.time)}</small>${e.note ? `<details><summary>이 버전 보기</summary><p class="saved-note">${esc(e.note)}</p></details>` : ""}</div>`).join("");
  if (theo) return theoDisclosure("Notes", note) + theoDisclosure("Activity History", recent + activity || '<p lang="en">No saved activity yet.</p>');
  return (note ? `<article class="desk-card"><h2>작업실 노트</h2>${note}</article>` : "")
    + `<article class="desk-card"><h2>최근 기록</h2>${recent || '<p class="muted">저장된 세션이 없습니다.</p>'}</article>${learningHistory(d)}<article class="desk-card"><h2>작업실 활동</h2>${activity || '<p class="muted">노트와 읽기 목록 변경이 여기에 남습니다.</p>'}</article>`;
}

function codingProgressSummary(navigation, filterable = true) {
  const progress = navigation?.practice_progress ?? {};
  const overall = progress.overall;
  const total = overall?.total ?? navigation?.core_total;
  if (!total) return "";
  const done = overall?.completed ?? navigation.core_completed;
  const label = overall ? "전체 진행률" : "Core 진행률";
  const displayProgress = {};
  for (const [tier, counts] of Object.entries(progress)) {
    const key = codingDisplayTier(tier);
    if (!Object.hasOwn(codingTiers, key)) continue;
    const metric = (displayProgress[key] ??= {completed: 0, total: 0});
    metric.completed += Number(counts.completed);
    metric.total += Number(counts.total);
  }
  const breakdown = Object.entries(codingTiers).filter(([tier]) => displayProgress[tier]?.total)
    .map(([tier, {label: title, description}]) => {
      const name = filterable
        ? `<button type="button" data-coding-tier="${tier}" aria-controls="jun-panel-curriculum" aria-pressed="${bench.junTier === tier}" title="${esc(description)}">${esc(title)} <span aria-hidden="true">›</span></button>` : esc(title);
      return `<div><dt>${name}</dt><dd>${displayProgress[tier].completed} / ${displayProgress[tier].total}</dd></div>`;
    }).join("");
  return `<div class="jun-progress"><span>${label}</span><b>${Number(done)} / ${Number(total)}</b><progress aria-label="${label}" value="${Number(done)}" max="${Number(total)}"></progress></div>${breakdown ? `<dl class="jun-progress-breakdown">${breakdown}</dl>` : ""}`;
}

function renderWorkbench(d, preservePracticePanels = true) {
  const coding = d.room === "coding";
  const practicePanels = coding && preservePracticePanels ? [...document.querySelectorAll("[data-practice-panel], .jun-assignment-order")] : [];
  const openPracticePanels = new Set(practicePanels.filter(panel => panel.open).map(panel => panel.dataset.practicePanel));
  const previousCurrentSet = practicePanels.find(panel => panel.dataset.currentPractice === "set")?.dataset.practicePanel;
  const theo = d.room === "interview";
  const openTheoPanels = theo && new Set(Array.from(document.querySelectorAll("[data-theo-panel][open]"),
    panel => panel.dataset.theoPanel));
  const feedback = $("jun-feedback");
  const openFeedback = feedback?.open ? feedback.dataset.assignment : null;
  const openAccount = coding && $("jun-account")?.open;
  let body;
  const summary = $("bench-summary");
  const progress = coding ? codingProgressSummary(d.coding_navigation, !activeCoachAssignment(d)?.blind) : "";
  summary.hidden = !progress;
  summary.innerHTML = progress;
  if (d.room === "design") body = designDesk(d);
  else if (d.room === "english") body = englishDesk(d);
  else if (d.room === "podcast") body = podcastDesk(d);
  else if (d.room === "papers") body = papersDesk(d);
  else if (d.room === "hq") body = hqDesk(d);
  else if (theo) body = theoPracticeDesk(d);
  else if (!coding)
    body =
      '<article class="desk-card"><h2>프로필 활동</h2><p>이 독립 프로필의 대화·작업 기록을 확인할 수 있습니다.</p></article>';
  if (d.automation_paused)
    body = '<article class="desk-card"><h2>정기 알림 일시 중지</h2><p>저장된 학습 자료를 여기에서 볼 수 있습니다.</p></article>' + body;
  if (!theo && !["coding", "design"].includes(d.room) && d.telegram_chat?.available)
    body += telegramComposer(d);
  const accountSettings = coding ? '<div class="account-settings" id="account-settings"><p class="muted">연결 상태 확인 중…</p></div>'
    : ["hq", "podcast", "english"].includes(d.room) ? '<article class="desk-card account-settings" id="account-settings"><h2>계정·연결 설정</h2><p class="muted">연결 상태를 확인하고 있어요…</p></article>' : "";
  const editable = !coding && Boolean(deskTitles[d.room]);
  const draft = localRead(draftKey(d.room), null);
  $("bench-content").innerHTML = coding ? junDesk(d, accountSettings) :
    `<div class="workbench-grid"><div class="desk-main">${accountSettings}${body}</div><aside class="desk-side">${workbenchSidebar(d, draft, editable)}</aside></div>`;
  if (coding) {
    const currentSet = document.querySelector('[data-current-practice="set"]')?.dataset.practicePanel;
    if (practicePanels.length && previousCurrentSet === currentSet) {
      for (const panel of document.querySelectorAll("[data-practice-panel], .jun-assignment-order")) {
        panel.open = openPracticePanels.has(panel.dataset.practicePanel);
      }
    }
    if (openFeedback && $("jun-feedback")?.dataset.assignment === openFeedback) $("jun-feedback").open = true;
    if (openAccount && $("jun-account")) $("jun-account").open = true;
    wireJunTabs();
    for (const button of document.querySelectorAll("[data-coding-tier]")) {
      button.onclick = () => {
        bench.junTier = button.dataset.codingTier || null;
        bench.junView = "curriculum";
        renderWorkbench(d, false);
        $("jun-panel-curriculum").focus();
      };
    }
  }
  if (openTheoPanels?.size) {
    for (const panel of document.querySelectorAll("[data-theo-panel]")) {
      panel.open = openTheoPanels.has(panel.dataset.theoPanel);
    }
  }
  if ($("account-settings")) loadAccountSettings(d.room);
  wirePremiumPriority();
  wireCompanyExports();
  if ($("leetcode-reconnect-settings")) $("leetcode-reconnect-settings").onclick = () => {
    setJunView("settings");
    const settings = $("jun-account");
    settings.open = true;
    settings.querySelector("summary").focus();
  };
  if (editable) {
    $("desk-note").oninput = () =>
      localWrite(draftKey(d.room), $("desk-note").value);
    $("desk-note-form").onsubmit = (e) => {
      e.preventDefault();
      deskAction(
        {
          action: "note",
          room: d.room,
          revision: d.revision,
          note: $("desk-note").value,
        },
        "노트를 저장했습니다.",
      );
    };
  }
  document
    .querySelectorAll("[data-desk-session]")
    .forEach(
      (b) =>
        (b.onclick = () =>
          openSession(d.recent[Number(b.dataset.deskSession)])),
    );
  document
    .querySelectorAll("[data-open-desk]")
    .forEach((b) => (b.onclick = () => openWorkbench(b.dataset.openDesk)));
  if (d.room === "hq" && d.orchestration?.available) wireHq(d);
  document.querySelectorAll("[data-srs]").forEach(
    (b) =>
      (b.onclick = () => {
        const card = d.due[Number(b.dataset.srs)];
        deskAction(
          {
            action: "srs_review",
            card: card.id,
            result: b.dataset.result,
            expected_reviews: card.reviews || 0,
          },
          "복습 결과와 다음 복습일을 저장했습니다.",
        );
      }),
  );
  document.querySelectorAll("[data-bookmark]").forEach(
    (b) =>
      (b.onclick = () =>
        deskAction(
          {
            action: "bookmark",
            room: "papers",
            paper: d.papers[Number(b.dataset.bookmark)].id,
            revision: d.revision,
          },
          "읽기 목록에 추가했습니다.",
        )),
  );
  document.querySelectorAll("[data-paper-read]").forEach(
    (b) =>
      (b.onclick = () => {
        const p = d.reading_list[Number(b.dataset.paperRead)];
        deskAction(
          {
            action: "paper_read",
            room: "papers",
            paper: p.id,
            read: !p.read,
            revision: d.revision,
          },
          "읽기 상태를 저장했습니다.",
        );
      }),
  );
  if ($("desk-plan"))
    $("desk-plan").onclick = () =>
      deskAction(
        { action: "plan", track: d.track, mode: "next" },
        "다음 학습 과제를 열었습니다.",
      );
  if ($("desk-review"))
    $("desk-review").onclick = () =>
      deskAction(
        { action: "plan", track: d.track, mode: "review" },
        "복습 문제를 배정했습니다.",
      );
  if ($("desk-blind"))
    $("desk-blind").onclick = () =>
      deskAction(
        { action: "plan", track: "coding", mode: "blind" },
        "Blind Review를 열었습니다.",
      );
  if ($("desk-diagnostic"))
    $("desk-diagnostic").onclick = () =>
      deskAction({ action: "plan", track: "coding", mode: "diagnostic" }, "처음 보는 문제 진단을 열었습니다.");
  if ($("desk-company-diagnostic"))
    $("desk-company-diagnostic").onclick = () =>
      deskAction({ action: "plan", track: "coding", mode: "company-diagnostic" }, "기업 기출 Medium 진단을 열었습니다.");
  const navigateCoding = (action, fields, message) => deskAction({
    action, room: "coding", expected_assignment: d.coding_navigation?.active_assignment ?? null,
    ...fields,
  }, message);
  if ($("desk-current"))
    $("desk-current").onclick = () => {
      if (d.coding_navigation?.selected_review &&
          d.coding_navigation.selected_review === activeCoachAssignment(d)?.id)
        return navigateCoding("coding_current", {}, "최신 미완료 문제로 돌아왔습니다.");
      bench.focusAssignment = "";
      renderWorkbench(bench.data);
      $("bench-status").textContent = "최신 미완료 문제로 돌아왔습니다.";
    };
  if ($("desk-skip")) $("desk-skip").onclick = () => navigateCoding(
    "coding_skip", {assignment: activeCoachAssignment(d).id}, "스킵 기록에 저장하고 다음 문제를 열었습니다.");
  document.querySelectorAll("[data-coding-topic]").forEach(button => button.onclick = () => navigateCoding(
    "coding_topic", {topic: button.dataset.codingTopic}, "선택한 주제의 문제를 열었습니다."));
  document.querySelectorAll("[data-coding-resume]").forEach(button => button.onclick = () => navigateCoding(
    "coding_resume", {assignment: button.dataset.codingResume}, "저장된 문제를 다시 열었습니다."));
  document.querySelectorAll("[data-coding-foundation]").forEach(button => button.onclick = () => navigateCoding(
    "coding_foundation", {problem: button.dataset.codingFoundation}, "기초 문제를 열었습니다."));
  document.querySelectorAll("[data-coding-problem]").forEach(button => button.onclick = () => navigateCoding(
    "coding_problem", {problem: button.dataset.codingProblem}, "선택한 문제를 오늘 학습으로 열었습니다."));
  document.querySelectorAll("[data-coding-daily]").forEach(link => link.onclick = event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigateCoding("coding_daily", {problem: link.dataset.codingDaily}, "오늘 묶음의 문제를 열었습니다.");
  });
  if ($("coach-feedback")) wireCoach(d);
  if ($("telegram-chat-form")) wireTelegramChat(d);
}
function wireHq(d) {
  const form = $("mission-form");
  form.oninput = () => {
    const saved = Object.fromEntries(new FormData(form));
    saved.request_id = localRead("hermes-mission-draft", {}).request_id;
    localWrite("hermes-mission-draft", saved);
  };
  form.onsubmit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    const saved = localRead("hermes-mission-draft", {});
    values.request_id = saved.request_id || missionId();
    localWrite("hermes-mission-draft", values);
    const ok = await deskAction(
      {
        action: "mission_create",
        goal: values.goal,
        context: values.context,
        priority: Number(values.priority),
        request_id: values.request_id,
      },
      "목표를 접수했습니다. HQ가 작업을 나누기 시작합니다.",
    );
    if (ok) {
      localWrite("hermes-mission-draft", null);
      await loadWorkbench();
    }
  };
  document
    .querySelectorAll("[data-mission]")
    .forEach((button) =>
      button.addEventListener("click", () =>
        showMission(button.dataset.mission),
      ),
    );
}
async function showMission(taskId) {
  const target = $("mission-detail");
  if (!target) return;
  target.innerHTML =
    '<article class="desk-card">실행 기록을 불러오는 중…</article>';
  try {
    const detail = await api("mission", { task: taskId }),
      task = detail.task,
      status = missionStatuses[task.status] || [task.status, task.status],
      assignees = bench.data.orchestration.assignees;
    target.innerHTML = `<article class="desk-card mission-detail-card"><div class="mission-heading"><div><span class="mission-state state-${esc(task.status)}">${esc(status[0])}</span><h2>${esc(task.title)}</h2></div><button class="text-button" id="mission-close">닫기</button></div><p class="mission-meta">${esc(task.id)} · ${esc(task.assignee || "미배정")} · ${when(task.created_at)}</p><div class="mission-body">${linkedText(task.body || "설명 없음")}</div>${detail.latest_summary || task.result ? `<section class="mission-result"><b>현재 결과</b><div>${linkedText(detail.latest_summary || task.result)}</div></section>` : ""}<div class="mission-relations">${detail.parents.length ? `<div><b>선행 작업</b>${detail.parents.map((id) => `<button data-related-mission="${esc(id)}">${esc(id)}</button>`).join("")}</div>` : ""}${detail.children.length ? `<div><b>하위 작업</b>${detail.children.map((id) => `<button data-related-mission="${esc(id)}">${esc(id)}</button>`).join("")}</div>` : ""}</div><details class="desk-help" ${detail.runs.length ? "open" : ""}><summary>실행 시도 ${detail.runs.length}개</summary>${detail.runs.map((run) => `<div class="mission-run"><b>${esc(run.profile)} · ${esc(run.outcome || run.status)}</b><small>${when(run.started_at)}${run.ended_at ? " → " + when(run.ended_at) : ""}</small>${run.summary ? `<p>${linkedText(run.summary)}</p>` : ""}${run.error ? `<p class="mission-error">${esc(run.error)}</p>` : ""}</div>`).join("") || '<p class="muted">아직 실행되지 않았습니다.</p>'}</details><details class="desk-help"><summary>댓글·이벤트 ${detail.comments.length + detail.events.length}개</summary>${detail.comments.map((comment) => `<div class="mission-run"><b>${esc(comment.author)}</b><small>${when(comment.created_at)}</small><p>${linkedText(comment.body)}</p></div>`).join("")}${detail.events
      .slice()
      .reverse()
      .map(
        (item) =>
          `<div class="mission-event"><span>${esc(item.kind)}</span><small>${when(item.created_at)}</small></div>`,
      )
      .join(
        "",
      )}</details><form id="mission-comment-form" class="mission-inline"><input name="comment" maxlength="2000" required placeholder="방향 수정이나 추가 정보를 남기세요"><button class="outline">댓글 추가</button></form>${!["running", "done", "archived"].includes(task.status) ? `<div class="mission-admin"><label>담당 에이전트<select id="mission-assignee">${assignees.map((a) => `<option value="${esc(a.name)}" ${a.name === task.assignee ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label><button class="outline" id="mission-assign">재배정</button>${task.status === "blocked" || task.status === "scheduled" ? '<button class="primary" id="mission-unblock">다시 실행</button>' : '<button class="outline danger" id="mission-block">중지</button>'}</div>` : ""}</article>`;
    $("mission-close").onclick = () => target.replaceChildren();
    target
      .querySelectorAll("[data-related-mission]")
      .forEach(
        (button) =>
          (button.onclick = () => showMission(button.dataset.relatedMission)),
      );
    $("mission-comment-form").onsubmit = (event) => {
      event.preventDefault();
      const comment = new FormData(event.currentTarget).get("comment");
      deskAction(
        { action: "mission_comment", task: task.id, comment },
        "작업에 댓글을 추가했습니다.",
      );
    };
    if ($("mission-assign"))
      $("mission-assign").onclick = () =>
        deskAction(
          {
            action: "mission_assign",
            task: task.id,
            assignee: $("mission-assignee").value,
          },
          "담당 에이전트를 바꿨습니다.",
        );
    if ($("mission-unblock"))
      $("mission-unblock").onclick = () =>
        deskAction(
          { action: "mission_unblock", task: task.id },
          "작업을 실행 대기열로 돌려보냈습니다.",
        );
    if ($("mission-block"))
      $("mission-block").onclick = () => {
        const reason = prompt("중지 이유를 입력하세요.");
        if (reason)
          deskAction(
            { action: "mission_block", task: task.id, reason },
            "작업을 중지했습니다.",
          );
      };
    target.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    target.innerHTML = `<article class="desk-card"><p class="mission-error">${esc(error.message)}</p></article>`;
  }
}
function wireCoach(d) {
  const assignment = activeCoachAssignment(d),
    form = $("coach-feedback");
  const key = "hermes-feedback:" + assignment.id;
  const draft = localRead(key, {});
  for (const el of form.elements)
    if (el.name && draft[el.name] !== undefined) el.value = draft[el.name];
  form.oninput = () => localWrite(key, Object.fromEntries(new FormData(form)));
  $("jun-feedback").ontoggle = event => {
    const duration = form.elements.duration;
    if (!event.currentTarget.open || duration.value) return;
    const elapsed = studyElapsed(localRead("hermes-timer:" + assignment.id, {elapsed: 0, started: null}));
    const minutes = Math.ceil(elapsed / 60000);
    if (minutes > 0 && minutes <= 1440) {
      duration.value = minutes;
      form.oninput();
    }
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(form)),
      feedback = {};
    for (const [k, v] of Object.entries(values)) {
      if (k === "english_explained" && !v) continue;
      feedback[k] = ["lesson", "next_improvement"].includes(k)
        ? v
        : ["independent", "solution_viewed", "english_explained", "tests_and_complexity"].includes(k)
          ? v === "true"
          : Number(v);
    }
    const ok = await deskAction(
      {
        action: "feedback",
        track: d.track,
        assignment: assignment.id,
        feedback,
      },
      "실제 완료 기록과 다음 복습 날짜를 저장했습니다.",
    );
    if (ok) localWrite(key, null);
  };
  wireTimer(assignment.id);
}
function wireTelegramChat(d) {
  const form = $("telegram-chat-form"),
    field = $("telegram-chat-message"),
    key = `hermes-chat-draft:${d.room}`;
  field.oninput = () => localWrite(key, field.value);
  field.onkeydown = (event) => {
    if (event.key === "Enter" && event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  };
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (bench.busy) return;
    const message = field.value.trim();
    if (!message) return;
    bench.busy = true;
    form.querySelector("button").disabled = true;
    // Clear at the moment the user sends. A model turn may take minutes, so
    // waiting for its reply makes a successfully submitted draft look unsent.
    localWrite(key, null);
    field.value = "";
    $("bench-status").textContent =
      "Hermes가 답변을 준비 중입니다. 로컬 모델은 몇 분 걸릴 수 있습니다…";
    try {
      const response = await fetch("api/action", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Hermes-Action": "1",
        },
        body: JSON.stringify({
          action: "room_chat",
          room: d.room,
          message,
        }),
      });
      const result = await response.json();
      if (!response.ok)
        throw new Error(result.error || "Hermes에게 질문하지 못했습니다.");
      await loadWorkbench();
      $("bench-status").textContent = result.delivered
        ? "Hermes의 답변을 만들고 Telegram 그룹에도 전송했습니다."
        : `답변은 저장했지만 Telegram 전송에 실패했습니다: ${result.delivery_error}`;
    } catch (error) {
      $("bench-status").textContent = error.message;
    } finally {
      bench.busy = false;
      if ($("telegram-chat-form"))
        $("telegram-chat-form").querySelector("button").disabled = false;
    }
  };
}
function studyElapsed(timer) {
  return timer.elapsed + (timer.started ? Date.now() - timer.started : 0);
}

function wireTimer(id) {
  const key = "hermes-timer:" + id;
  const read = () => localRead(key, { elapsed: 0, started: null });
  $("timer-toggle").onclick = () => {
    const t = read();
    if (t.started) {
      t.elapsed += Date.now() - t.started;
      t.started = null;
    } else t.started = Date.now();
    localWrite(key, t);
    paintTimer();
  };
  $("timer-reset").onclick = () => {
    localWrite(key, { elapsed: 0, started: null });
    paintTimer();
  };
  function paintTimer() {
    if (!$("study-time") || activeCoachAssignment(bench.data || {})?.id !== id) return;
    const t = read(),
      seconds = Math.floor(studyElapsed(t) / 1000);
    $("study-time").textContent =
      [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
        .map((part) => String(part).padStart(2, "0")).join(":");
    $("timer-toggle").textContent = t.started ? "일시정지" : t.elapsed ? "타이머 이어가기" : "타이머 시작";
  }
  paintTimer();
  clearInterval(window.hermesStudyClock);
  window.hermesStudyClock = setInterval(paintTimer, 1000);
}
$("bench-home").onclick = () => view("office");
$("bench-chat-toggle").onclick = () => setWorkbenchChatOpen($("bench-character").hidden);
$("bench-reload").onclick = () => window.location.reload();
$("bench-history").onclick = () => {
  clearFilters();
  $("room-filter").value = bench.room;
  state.sessionsOffset = 0;
  view("sessions");
};
window.hermesMissionRefresh = setInterval(() => {
  const active = document.activeElement;
  if (
    bench.room === "hq" &&
    state.view === "workbench" &&
    !bench.busy &&
    !["INPUT", "TEXTAREA", "SELECT"].includes(active?.tagName) &&
    !$("mission-detail")?.children.length
  )
    loadWorkbench();
}, 10000);
