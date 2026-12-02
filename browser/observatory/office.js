// Author: David Choi. Purpose: a persistent shared office and character conversations.
"use strict";
window.sharedOffice = (() => {
  // Coordinates are feet positions on a 1000 x 620 floor. All routes pass
  // through the open aisle; furniture stays outside that aisle.
  const homes = {
    papers: [145, 300], interview: [365, 300], coding: [625, 300],
    design: [855, 300], english: [275, 490], hq: [495, 420], podcast: [815, 480],
  };
  // Each role follows a small, deterministic work routine instead of choosing
  // arbitrary floor coordinates. Points are feet positions on the shared floor.
  const routines = {
    papers: [
      {point: homes.papers, label: "Reading papers"},
      {point: [145, 350], label: "Checking sources"},
      {point: [430, 400], label: "Sharing research notes"},
    ],
    interview: [
      {point: homes.interview, label: "Organizing notes"},
      {point: [410, 350], label: "Drafting responses"},
      {point: [570, 400], label: "Reviewing responses"},
    ],
    coding: [
      {point: homes.coding, label: "Solving a problem"},
      {point: [690, 350], label: "Reviewing code"},
      {point: [520, 400], label: "Checking solutions"},
    ],
    design: [
      {point: homes.design, label: "Sketching a system"},
      {point: [850, 350], label: "Checking bottlenecks"},
      {point: [680, 400], label: "Reviewing the design"},
    ],
    english: [
      {point: homes.english, label: "Preparing examples"},
      {point: [335, 440], label: "Practicing pronunciation"},
      {point: [625, 475], label: "Reviewing phrases"},
    ],
    hq: [
      {point: homes.hq, label: "Coordinating work"},
      {point: [260, 350], label: "Checking in on research"},
      {point: [745, 350], label: "Checking in on engineering"},
      {point: [180, 410], label: "Taking a breather"},
    ],
    podcast: [
      {point: homes.podcast, label: "Editing lessons"},
      {point: [770, 440], label: "Reviewing listening practice"},
      {point: [875, 455], label: "Checking recordings"},
    ],
  };
  // Hermes is the only ambient walker. Visits are randomized so a short glance
  // at the office does not replay the same fixed team route.
  const leaderVisits = [
    {room: "papers", point: [245, 345], label: "Talking research with Iris"},
    {room: "interview", point: [455, 345], label: "Checking in with Theo"},
    {room: "coding", point: [555, 345], label: "Checking in with Jun"},
    {room: "design", point: [765, 345], label: "Talking design with Mina"},
    {room: "english", point: [335, 440], label: "Checking in with Ellie"},
    {room: "podcast", point: [765, 440], label: "Checking in with Rina"},
    {room: "hq", point: homes.hq, label: "Coordinating work"},
  ];
  // Scripted small talk is decorative, never a model call or a work-status report.
  const ambientLines = {
    hq: ["필요하면 언제든 불러주세요.", "오늘의 흐름을 같이 정리해볼까요?", "천천히, 하나씩 해도 괜찮아요."],
    papers: ["흥미로운 논문을 같이 찾아볼까요?", "논문의 아이디어를 면접 답변으로 연결해봐요.", "초록부터 같이 읽어볼까요?"],
    interview: ["답을 소리 내어 말해볼까요?", "좋아요. 근거를 한 단계 더 붙여보죠.", "트레이드오프도 함께 설명해보세요."],
    coding: ["힌트 하나만 드릴까요?", "경계 조건부터 떠올려봐요.", "복잡도도 잊지 마세요!"],
    design: ["실패 시나리오부터 살펴볼까요?", "병목은 어디에서 생길까요?", "요구사항을 먼저 정리해보죠."],
    english: ["오늘 한 문장 말해볼까요?", "자연스럽게 다시 표현해봐요.", "틀려도 괜찮아요. 제가 도와드릴게요."],
    podcast: ["이 표현, 귀에 익혀봐요!", "짧게 따라 말해볼까요?", "오늘은 어떤 이야기를 들어볼까요?"],
  };
  const dialogueScenes = [
    {rooms: ["papers", "interview"], turns: [
      ["papers", "Theo, 논문 근거를 답변에 넣어볼까요?"],
      ["interview", "좋아요. 어떤 근거가 가장 설득력 있을까요?"],
      ["papers", "결론을 직접 뒷받침하는 실험 결과부터 골라봐요."],
      ["interview", "그럼 결과와 실제 사례를 한 문장씩 이어볼게요."],
    ]},
    {rooms: ["coding", "design"], turns: [
      ["coding", "Mina, 이 구조에서 먼저 볼 병목은 어디일까요?"],
      ["design", "요청이 몰리는 입구부터 볼게요. 피크 트래픽은 어느 정도예요?"],
      ["coding", "평소의 다섯 배를 가정하고, 쓰기 요청이 더 많아요."],
      ["design", "그럼 큐로 흡수하고 소비자 확장 기준까지 같이 정해보죠."],
    ]},
    {rooms: ["english", "podcast"], turns: [
      ["english", "Rina, 오늘 연습할 자연스러운 표현 하나 골라줄래요?"],
      ["podcast", "좋아요. 짧고 또렷하게 들리는 구간으로 찾아볼게요!"],
      ["english", "강세랑 소리가 줄어드는 부분도 표시해줄 수 있죠?"],
      ["podcast", "그럼요. 한 번 듣고 두 번 따라 하기 좋게 잘라둘게요."],
    ]},
    {rooms: ["hq", "papers"], turns: [
      ["hq", "Iris, 요즘 어떤 연구 주제가 눈에 띄나요?"],
      ["papers", "추론과 에이전트 신뢰성 흐름을 보고 있어요."],
      ["hq", "David에게 전할 핵심 하나만 먼저 고른다면요?"],
      ["papers", "평가 결과와 실제 실패 사례가 함께 있는 연구부터 볼게요."],
    ]},
    {rooms: ["interview", "design"], turns: [
      ["interview", "Mina, 이 시스템 디자인 답변의 약점도 봐줄래요?"],
      ["design", "실패 조건과 복구 방법이 아직 조금 모호해요."],
      ["interview", "큐가 밀리는 상황을 구체적인 예로 붙여볼게요."],
      ["design", "좋아요. 감지 지표와 복구 트레이드오프까지 연결해봐요."],
    ]},
  ];
  const leaderSmallTalk = {
    papers: [
      ["Iris, 커피는 챙겼어요?", "네, 논문보다 따뜻해요.", "다 읽고 나면 핵심 한 줄도 들려주세요.", "커피가 식기 전에 하나 골라둘게요."],
      ["Iris, 오늘 눈에 띈 아이디어가 있나요?", "하나 골라 면접 관점으로 정리해볼게요.", "David가 바로 써먹을 만한 부분도 있을까요?", "실험 결과와 연결되는 사례를 함께 찾아볼게요."],
      ["Iris, 읽을 순서를 같이 줄여볼까요?", "좋아요. 가장 중요한 근거부터 볼게요.", "그다음은 반례를 확인하면 될까요?", "네, 결론과 한계를 나란히 정리해둘게요."],
    ],
    interview: [
      ["Theo, 오늘 질문이 너무 어렵진 않죠?", "좋은 질문은 조금 어려워야죠.", "David이 막히면 어디부터 풀어줄까요?", "결론 한 문장부터 세우게 해볼게요."],
      ["Theo, 답변 하나만 다듬어볼까요?", "결론부터 또렷하게 만들어보죠.", "근거가 길어지면 무엇을 덜어낼까요?", "상황 설명을 줄이고 판단과 결과를 남길게요."],
      ["Theo, 오늘은 어떤 역량을 보여줄까요?", "영향력과 판단 근거를 연결해볼게요.", "협업 장면도 하나 들어가면 좋겠네요.", "네, 반대 의견을 조율한 순간을 붙여볼게요."],
    ],
    coding: [
      ["Jun, 키보드 소리만 들려도 든든하네요.", "버그도 그 소리를 들으면 도망가면 좋겠어요.", "오늘은 어떤 실수를 먼저 잡을까요?", "경계 조건을 놓치지 않게 체크할게요."],
      ["Jun, 다음 문제 준비됐나요?", "네, 지금 수준에 맞춰 골라뒀어요.", "같은 패턴이 눈에 익을 만한 문제죠?", "네, 여섯 문제 블록 안에서 한 단계만 올렸어요."],
      ["Jun, 오늘은 어떤 패턴인가요?", "풀이 전에 단서부터 같이 찾아보죠.", "단서를 찾으면 바로 코드로 가도 될까요?", "먼저 자료구조와 복잡도를 말한 뒤 시작해봐요."],
    ],
    design: [
      ["Mina, 화이트보드 자리가 아직 남았나요?", "좋은 생각 하나만 가져오시면요.", "그럼 실패 경로부터 하나 그려볼까요?", "좋아요. 정상 흐름 옆에 바로 붙여둘게요."],
      ["Mina, 오늘 병목은 어디일까요?", "요청 흐름부터 좁혀볼게요.", "트래픽이 몰리는 순간부터 보면 될까요?", "네, 피크 수치와 허용 지연을 먼저 정해봐요."],
      ["Mina, 설계를 한 장으로 줄일 수 있을까요?", "핵심 경계부터 그려보죠.", "컴포넌트보다 데이터 흐름이 먼저겠네요.", "맞아요. 쓰기와 읽기 경로를 나눠 표시할게요."],
    ],
    english: [
      ["Ellie, 오늘도 한 문장 배워볼까요?", "물론이죠. 부담 없이 시작해요.", "실제로 면접에서 쓸 수 있는 문장이면 좋겠어요.", "그럼 경험을 설명할 때 바로 쓰는 표현으로 골라볼게요."],
      ["Ellie, 오늘 표현은 짧게 갈까요?", "네, 바로 쓸 수 있는 문장으로요.", "소리 내어 말할 때 어려운 부분도 있나요?", "연결되는 소리 하나만 짚고 세 번 연습해봐요."],
      ["Ellie, 복습할 표현이 남았나요?", "가장 헷갈린 것부터 꺼내볼게요.", "오늘 새 표현과도 연결할 수 있을까요?", "네, 두 표현을 한 답변 안에서 써보게 만들게요."],
    ],
    podcast: [
      ["Rina, 음악은 너무 크게 틀지 말아줘요.", "좋은 부분만 살짝 들려드릴게요!", "David가 한 번에 따라 할 수 있을까요?", "긴 문장은 둘로 잘라서 들려줄게요."],
      ["Rina, 오늘 들을 구간은 골랐나요?", "짧고 따라 하기 좋은 부분으로요.", "왜 그 구간을 골랐는지도 알려줄래요?", "실제 대화에서 자주 쓰는 리듬이 잘 들리거든요."],
      ["Rina, 귀에 남은 표현이 있나요?", "한 번 더 들으면 확실히 남을 거예요.", "뜻보다 소리에 먼저 집중해볼까요?", "좋아요. 듣고 따라 한 뒤 마지막에 뜻을 확인해요."],
    ],
  };
  const jobLabels = {
    "papers-digest": "연구 다이제스트", "interview-prep": "MLE 면접 드릴",
    "coding-coach": "코딩 훈련", "system-design-coach": "시스템 디자인 훈련",
    "weekly-review": "주간 리뷰", "english-intake": "영어 피드백",
    "english-drill": "영어 복습", "english-weekly-review": "영어 주간 리뷰",
    "english-podcast-daily": "팟캐스트 영어", "career-rewards-daily": "오늘의 보상",
  };
  const rewardRooms = {coding: "coding", design: "design", english: "english", paper: "papers", weekly: "hq", combo: "hq"};
  const restLabel = "On break";
  const presenceLabels = {resting: restLabel, working: "In progress", blocked: "Needs attention"};
  const actors = new Map();
  const conversations = new Map();
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let selected = null, paused = localRead("office-paused", false);
  let officeZoom = Math.min(1.4, Math.max(0.6, Number(localRead("office-zoom", 1)) || 1));
  let previous = 0, frame = 0, roomData = [], historyRequest = 0;
  let talkTimer = 0, replyTimer = 0, followupTimer = 0, closingTimer = 0;
  let lastVisitRoom = null, lastNoticeRoom = null;
  let lastDialogue = null, lastAmbientRoom = null;
  let visitDeck = [];
  let officeResizeObserver = null;
  const lastLeaderTalk = new Map();
  const speakingRooms = new Set();
  const conversation = (room) => {
    if (!conversations.has(room))
      conversations.set(room, {history: [], busy: false, available: false, loaded: false, error: ""});
    return conversations.get(room);
  };
  const sprite = (room, className = "") => {
    const source = room === "english"
      ? "assets/ellie-english-tutor.png"
      : "assets/hermes-agent-cast.png";
    return `<span class="cast-art ${className}" data-character="${room}" style="--cast-index:${officeCast[room].index}" aria-hidden="true"><img src="${source}" alt="" /></span>`;
  };

  function build() {
    $("rooms").innerHTML = `<div class="office-viewport" tabindex="0" aria-label="창 너비에 맞춘 사무실. 직접 확대하면 좌우로 스크롤할 수 있습니다.">
      <div class="shared-floor">
        <div class="back-wall" aria-hidden="true"><div class="wide-window"></div><span>HERMES<br><small>IDEAS LIVE HERE</small></span><div class="wide-window"></div></div>
        <button class="reward-hud" id="reward-hud" type="button" hidden aria-expanded="false" aria-controls="reward-guide" title="남은 Career Cash를 채우는 활동 보기"><span class="reward-wallet">$<b id="reward-balance">0</b></span><span><small id="reward-streak">TODAY'S MISSION</small><strong id="reward-offer">첫 보상을 준비 중</strong><i><em id="reward-progress"></em></i><small class="reward-hint">클릭해서 남은 CASH 확인</small></span></button>
        <div class="reward-shower" id="reward-shower" aria-hidden="true"></div>
        <div class="floor-sign">THE STUDIO <span>↙ LOUNGE · COFFEE ↗</span></div>
        <div class="wall-board research-board" aria-hidden="true"><b>RESEARCH PULSE</b><i></i><i></i><i></i></div>
        <div class="wall-board systems-board" aria-hidden="true"><b>SYSTEM MAP</b><i></i><i></i><i></i></div>
        <div class="studio-plaque research-plaque" lang="en"><small>IRIS · THEO</small><b>RESEARCH &amp; REASONING</b><span>READ · THINK · EXPLAIN</span></div>
        <div class="studio-plaque engineering-plaque"><small>JUN · MINA</small><b>CODE / SYSTEM DESIGN</b><span>BUILD · REVIEW · ARCHITECTURE</span></div>
        <div class="ceiling-light light-one" aria-hidden="true"></div><div class="ceiling-light light-two" aria-hidden="true"></div>
        <div class="floor-runner" aria-hidden="true"><span>HERMES COMMONS</span></div>
        <div class="zone-rug collaboration-zone" aria-hidden="true"><span>COLLABORATION COMMONS</span></div>
        <div class="furniture desk-island desk-one"><i></i><i></i><em>FIELD NOTES · QUESTION LAB</em><div class="desk-lamp lamp-left" aria-hidden="true"></div><div class="desk-lamp lamp-right" aria-hidden="true"></div><div class="zone-actions" id="research-actions"></div></div>
        <div class="furniture desk-island desk-two"><i></i><i></i><em>BUILD · REVIEW · SYSTEM MAP</em><div class="desk-lamp lamp-left" aria-hidden="true"></div><div class="desk-lamp lamp-right" aria-hidden="true"></div><div class="zone-actions" id="engineering-actions"></div></div>
        <div class="furniture archive-shelf" aria-hidden="true"><b>FIELD NOTES</b><i></i><i></i><i></i><span>ARCHIVE</span></div>
        <div class="furniture review-board" aria-hidden="true"><b>REVIEW</b><i></i><i></i><span></span></div>
        <div class="furniture coffee-bar"><b>☕</b><span><strong>COFFEE CLUB</strong><small>ESPRESSO BAR</small></span><i></i><div class="zone-actions" id="english-actions"></div></div>
        <div class="furniture sofa"><span><strong>LOUNGE</strong></span><i></i><i></i><i></i><b>✦</b></div>
        <div class="furniture meeting-table"><i></i><span>✦</span><i></i><div class="zone-actions" id="hq-actions"></div></div>
        <div class="furniture sound-desk"><span><strong>LISTENING STUDIO</strong></span><b>▥ ▥ ▥</b><i></i><div class="zone-actions" id="podcast-actions"></div></div>
        <div class="furniture green-plant plant-one">✺</div><div class="furniture green-plant plant-two">✺</div>
        <div class="walking-floor" id="walking-floor"></div>
        <div class="shared-floor-caption">일상 연출 <span>캐릭터를 클릭해 작업실을 열어 보세요</span></div>
      </div></div>
      <section id="office-conversation" class="office-conversation" aria-label="캐릭터 대화" hidden>
        <div class="conversation-portrait" id="conversation-portrait"></div>
        <div class="conversation-main">
          <div class="conversation-heading"><div><small id="conversation-role"></small><h2 id="conversation-name"></h2></div><button id="conversation-close" class="outline" aria-label="대화 패널 닫기">×</button></div>
          <p id="conversation-context"></p>
          <div class="conversation-history" id="conversation-history" role="log" aria-label="대화 기록"></div>
          <div id="conversation-suggestions"></div>
          <form id="office-chat-form"><label class="sr-only" for="office-message">캐릭터에게 할 말</label><textarea id="office-message" maxlength="4000" rows="2" required placeholder="편하게 이야기해 보세요…"></textarea><button class="primary" id="office-send">보내기</button></form>
          <div class="conversation-footer"><label id="office-response-mode-label">답변 방식 <select id="office-response-mode"><option value="fast">빠른 답변</option><option value="deep">전체 문맥 · 도구</option></select></label><span id="office-chat-status" role="status"></span><button class="text-button" id="conversation-reload">기록 새로고침</button><button class="text-button" id="conversation-workbench">작업실 열기 ↗</button></div>
          <small class="conversation-note">사무실 대화는 웹에 저장됩니다 · Telegram 전송 없음</small>
        </div>
      </section>
      <section id="reward-guide" class="reward-guide" aria-labelledby="reward-guide-title" hidden tabindex="-1">
        <div class="reward-guide-heading"><div><small>CAREER CASH PLAN</small><h2 id="reward-guide-title">남은 CASH 채우기</h2></div><button class="outline" id="reward-guide-close" type="button" aria-label="Career Cash 안내 닫기">×</button></div>
        <p id="reward-guide-summary"></p><div id="reward-guide-content"></div>
        <small class="reward-guide-note">Career Cash와 오퍼 카드는 실제 현금·채용 제안이 아닌 동기부여용 게임 보상입니다.</small>
      </section>`;
    $("conversation-close").onclick = close;
    $("reward-hud").onclick = toggleRewardGuide;
    $("reward-guide-close").onclick = () => toggleRewardGuide(false);
    $("reward-guide").onkeydown = (event) => { if (event.key === "Escape") toggleRewardGuide(false); };
    $("conversation-workbench").onclick = () => { if (selected) openWorkbench(selected); };
    $("conversation-reload").onclick = () => { if (selected) loadHistory(selected); };
    $("office-chat-form").onsubmit = send;
    $("office-message").oninput = () => { if (selected) localWrite("office-draft:" + selected, $("office-message").value); };
    $("office-message").onkeydown = (event) => {
      if (event.key === "Enter" && event.shiftKey && !event.isComposing) {
        event.preventDefault();
        $("office-chat-form").requestSubmit();
      }
    };
    $("office-conversation").onkeydown = (event) => { if (event.key === "Escape") close(); };
    $("office-motion").onclick = () => {
      paused = !paused;
      localWrite("office-paused", paused);
      visibility();
    };
    $("office-zoom-out").onclick = () => setOfficeZoom(officeZoom - 0.1);
    $("office-zoom-in").onclick = () => setOfficeZoom(officeZoom + 0.1);
    const viewport = document.querySelector(".office-viewport");
    let pinchDistance = 0, pinchZoom = officeZoom;
    viewport.addEventListener("touchstart", (event) => {
      if (event.touches.length !== 2) return;
      pinchDistance = Math.hypot(event.touches[0].clientX - event.touches[1].clientX,
        event.touches[0].clientY - event.touches[1].clientY);
      pinchZoom = officeZoom;
    }, {passive: true});
    viewport.addEventListener("touchmove", (event) => {
      if (event.touches.length !== 2 || !pinchDistance) return;
      event.preventDefault();
      const distance = Math.hypot(event.touches[0].clientX - event.touches[1].clientX,
        event.touches[0].clientY - event.touches[1].clientY);
      const center = (event.touches[0].clientX + event.touches[1].clientX) / 2 - viewport.getBoundingClientRect().left;
      setOfficeZoom(pinchZoom * distance / pinchDistance, center, false);
    }, {passive: false});
    const finishPinch = () => {
      if (pinchDistance) localWrite("office-zoom", officeZoom);
      pinchDistance = 0;
    };
    viewport.addEventListener("touchend", finishPinch, {passive: true});
    viewport.addEventListener("touchcancel", finishPinch, {passive: true});
    setOfficeZoom(officeZoom, null, false);
    officeResizeObserver?.disconnect();
    officeResizeObserver = new ResizeObserver(() => setOfficeZoom(officeZoom, null, false));
    officeResizeObserver.observe(viewport);
  }

  function setOfficeZoom(value, focusX = null, persist = true) {
    const viewport = document.querySelector(".office-viewport"), floor = document.querySelector(".shared-floor");
    if (!viewport || !floor) return;
    const previousScale = Number(floor.dataset.scale) || 1;
    officeZoom = Math.round(Math.min(1.4, Math.max(0.6, value)) * 20) / 20;
    const center = focusX ?? viewport.clientWidth / 2;
    const contentPoint = (viewport.scrollLeft + center) / previousScale;
    const referenceWidth = Math.max(780, viewport.clientWidth);
    const fitScale = Math.min(1, viewport.clientWidth / referenceWidth);
    const floorWidth = referenceWidth / Math.min(1, officeZoom);
    const scale = Math.round(fitScale * officeZoom * 1000) / 1000;
    floor.style.width = floorWidth + "px";
    floor.style.zoom = String(scale);
    floor.dataset.scale = String(scale);
    viewport.scrollLeft = Math.max(0, contentPoint * scale - center);
    $("office-zoom-label").textContent = Math.round(officeZoom * 100) + "%";
    $("office-zoom-out").disabled = officeZoom <= 0.6;
    $("office-zoom-in").disabled = officeZoom >= 1.4;
    if (persist) localWrite("office-zoom", officeZoom);
  }

  function render(rooms, rewards = null) {
    roomData = rooms;
    if (!$("walking-floor")) build();
    const visibleIds = new Set(rooms.map(room => room.id));
    for (const [id, actor] of actors) {
      if (visibleIds.has(id)) continue;
      actor.node.remove();
      actors.delete(id);
    }
    for (const room of rooms) {
      if (!officeCast[room.id]) continue;
      let actor = actors.get(room.id);
      if (!actor) {
        const button = document.createElement("button");
        button.className = "walking-agent";
        button.dataset.room = room.id;
        button.innerHTML = `<span class="walk-bubble" role="status" aria-live="polite"></span>${sprite(room.id)}<span class="walk-name" lang="en"><b>${officeCast[room.id].name}</b><small class="walk-purpose"></small><i></i></span>`;
        button.onclick = () => select(room.id);
        button.addEventListener("pointerenter", () => showHoverNotice(room.id));
        button.addEventListener("pointerleave", () => button.classList.remove("is-hovering"));
        $("walking-floor").append(button);
        actor = {node: button, x: homes[room.id][0], y: homes[room.id][1], route: [],
          wait: room.id === "hq" ? 4 + Math.random() * 4 : Infinity, visitRoom: null,
          pendingPurpose: "", purpose: routines[room.id][0].label, mode: "ambient"};
        actors.set(room.id, actor);
        setPurpose(actor, actor.purpose);
      }
      const mode = room.automation_paused ? "resting" : room.presence?.mode || "ambient";
      if (actor.mode !== mode) {
        actor.route = [];
        actor.visitRoom = null;
        if (mode === "resting") {
          actor.node.classList.remove("is-hovering", "rewarding");
          if (speakingRooms.has(room.id)) stopTalk();
        }
        setPurpose(actor, presenceLabels[mode] || routines[room.id][0].label);
      }
      actor.mode = mode;
      actor.node.dataset.presence = mode;
      actor.node.title = `${room.title} · ${actor.purpose}${mode === "ambient" ? " (ambient)" : ""}`;
      const name = officeCast[room.id].name;
      actor.node.setAttribute("aria-label", mode === "resting" ? `${name} · ${restLabel}` : `Open ${name}’s workroom · ${room.title}`);
      paint(actor);
    }
    // Stable actor nodes retain positions, keyboard focus and animation on polling.
    renderUserActions(rooms.filter(room => !room.automation_paused));
    renderRewards(rewards);
    $("office-roster").innerHTML = rooms.map(room => {
      const name = esc(officeCast[room.id]?.name || room.title);
      if (room.automation_paused) return `<button class="outline" data-cast="${esc(room.id)}"><b>${name}</b><small lang="en">${restLabel}</small></button>`;
      const action = room.action || {title: "Next Step", detail: "Open workroom"};
      return `<button class="outline" lang="en" data-cast="${esc(room.id)}"><b>${name}</b><small>${esc(room.subtitle)}</small><span class="roster-action"><strong>${esc(action.title)}</strong><em>${esc(action.detail)}</em></span></button>`;
    }).join("");
    $("office-roster").querySelectorAll("[data-cast]").forEach(button => {
      button.onclick = () => officeCast[button.dataset.cast] ? select(button.dataset.cast) : openWorkbench(button.dataset.cast);
    });
    visibility();
  }
  function renderRewards(rewards) {
    const hud = $("reward-hud");
    if (!hud || !rewards || rewards.available === false) {
      if (hud) hud.hidden = true;
      return;
    }
    hud.hidden = false;
    const balance = Number(rewards.balance || 0);
    $("reward-balance").textContent = balance.toLocaleString();
    $("reward-streak").textContent = `CAREER CASH · 🔥 ${Number(rewards.streak || 0)} DAY`;
    $("reward-offer").textContent = rewards.next_offer
      ? `Next milestone · $${Number(rewards.next_offer.remaining)} to go`
      : "All milestones unlocked";
    const threshold = Number(rewards.next_offer?.threshold || balance || 1);
    $("reward-progress").style.width = `${Math.min(100, balance / threshold * 100)}%`;
    renderRewardGuide(rewards);
    const previousBalance = Number(localRead("career-cash-seen", 0) || 0);
    if (balance > previousBalance) celebrateReward(rewards, balance - previousBalance);
    localWrite("career-cash-seen", balance);
  }
  function toggleRewardGuide(force) {
    const guide = $("reward-guide"), shouldOpen = force ?? guide.hidden;
    guide.hidden = !shouldOpen;
    $("reward-hud").setAttribute("aria-expanded", String(shouldOpen));
    if (shouldOpen) {
      guide.focus({preventScroll: true});
      guide.scrollIntoView({block: "nearest", behavior: reduced.matches ? "instant" : "smooth"});
    } else $("reward-hud").focus({preventScroll: true});
  }
  function renderRewardGuide(rewards) {
    const balance = Number(rewards.balance || 0), next = rewards.next_offer;
    const weekly = rewards.weekly || {counts: {}, goals: {}};
    const sources = [
      {room: "coding", label: "코딩 문제 완료", amount: 30, key: "coding"},
      {room: "design", label: "시스템 설계 완료", amount: 45, key: "design"},
      {room: "english", label: "영어 SRS 하루 복습", amount: 10, key: "english"},
      {room: "papers", label: "논문 완독", amount: 20, key: "paper"},
    ];
    $("reward-guide-summary").textContent = next
      ? `현재 $${balance.toLocaleString()} / $${Number(next.threshold).toLocaleString()} · ${next.label}까지 $${Number(next.remaining).toLocaleString()} 남았습니다.`
      : `현재 $${balance.toLocaleString()} · 모든 가상 오퍼 카드를 해금했습니다.`;
    const paused = new Set(roomData.filter(room => room.automation_paused).map(room => room.id));
    const rows = sources.filter(source => !paused.has(source.room)).map(source => {
      const count = Math.min(Number(weekly.counts?.[source.key] || 0), Number(weekly.goals?.[source.key] || 0));
      const goal = Number(weekly.goals?.[source.key] || 0);
      return `<button class="reward-source" type="button" data-reward-room="${source.room}"><span><b>${source.label}</b><small>이번 주 ${count}/${goal}</small></span><strong>+$${source.amount}</strong><em>작업실 열기 →</em></button>`;
    }).join("");
    const combo = `<div class="reward-bonus"><b>서로 다른 두 영역을 같은 날 완료</b><span>일일 콤보 +$15</span></div>`;
    const weeklyBonus = `<div class="reward-bonus"><b>이번 주 미션 전체 완료</b><span>주간 보너스 +$150</span></div>`;
    $("reward-guide-content").innerHTML = `<p class="reward-guide-intro">아래의 실제 완료 기록이 Career Cash에 반영됩니다. 필요한 활동을 열어 바로 시작하세요.</p><div class="reward-sources">${rows}</div><div class="reward-bonuses">${combo}${weeklyBonus}</div>`;
    $("reward-guide-content").querySelectorAll("[data-reward-room]").forEach(button => {
      button.onclick = () => openWorkbench(button.dataset.rewardRoom);
    });
  }
  function celebrateReward(rewards, earned) {
    const latest = (rewards.recent || []).find(item => item.kind === "activity") || rewards.recent?.[0];
    const owner = rewardRooms[latest?.category];
    const room = isOfficeActive(owner) ? owner : "hq";
    const actor = actors.get(room), leader = actors.get("hq");
    const shower = $("reward-shower"), floor = document.querySelector(".shared-floor");
    if (shower) shower.innerHTML = Array.from({length: 14}, (_, index) => `<i style="--coin:${index}">$</i>`).join("");
    floor?.classList.add("reward-party");
    actor?.node.classList.add("rewarding");
    stopTalk();
    showBubble(room, `미션 완료! Career Cash +$${earned} 🎉`, "reward");
    if (room !== "hq") replyTimer = setTimeout(() => showBubble("hq", `잘했어요 David! 잔액 $${Number(rewards.balance).toLocaleString()}`, "reward"), 1800);
    finishTalk(8500);
    setTimeout(() => {
      floor?.classList.remove("reward-party");
      actor?.node.classList.remove("rewarding");
      if (shower) shower.replaceChildren();
    }, 8200);
  }
  function renderUserActions(rooms) {
    const byId = new Map(rooms.map(room => [room.id, room]));
    const slots = {
      "research-actions": ["papers", "interview"],
      "engineering-actions": ["coding", "design"],
      "english-actions": ["english"],
      "hq-actions": ["hq"],
      "podcast-actions": ["podcast"],
    };
    for (const [slotId, roomIds] of Object.entries(slots)) {
      const slot = $(slotId);
      if (!slot) continue;
      slot.innerHTML = roomIds.filter(roomId => byId.has(roomId)).map((roomId) => {
        const room = byId.get(roomId), action = room.action || {title: "Next Step", detail: "Open workroom"};
        return `<button lang="en" data-action-room="${esc(roomId)}" title="Open ${esc(room.title)}"><b>${esc(room.icon || "✦")} ${esc(action.title)}</b><small>${esc(action.detail)}</small></button>`;
      }).join("");
      slot.querySelectorAll("[data-action-room]").forEach(button => {
        button.onclick = () => openWorkbench(button.dataset.actionRoom);
      });
    }
  }
  function setPurpose(actor, purpose) {
    actor.purpose = purpose;
    actor.node.querySelector(".walk-purpose").textContent = purpose;
  }
  function route(actor, target, purpose, visitRoom = null) {
    actor.route = [[actor.x, 345], [target[0], 345], target];
    actor.pendingPurpose = purpose;
    actor.visitRoom = visitRoom;
    setPurpose(actor, purpose + " · on the move");
  }
  function paint(actor) {
    actor.node.style.left = actor.x / 10 + "%";
    actor.node.style.top = actor.y / 6.2 + "%";
    actor.node.style.zIndex = Math.round(actor.y);
  }
  function tick(now) {
    const delta = Math.min((now - previous) / 1000 || 0, 0.05);
    previous = now;
    for (const [room, actor] of actors) {
      const held = selected === room || Boolean(state.replay) || actor.node.matches(":hover, :focus-visible");
      if (!held && actor.route.length) {
        const [x, y] = actor.route[0], dx = x - actor.x, dy = y - actor.y;
        const distance = Math.hypot(dx, dy), step = delta * 45;
        if (distance <= step) {
          actor.x = x; actor.y = y; actor.route.shift();
          if (!actor.route.length && actor.pendingPurpose) {
            setPurpose(actor, actor.pendingPurpose);
            actor.pendingPurpose = "";
            const visitRoom = actor.visitRoom;
            actor.visitRoom = null;
            if (room === "hq" && visitRoom) startLeaderSmallTalk(visitRoom);
          }
        } else { actor.x += dx / distance * step; actor.y += dy / distance * step; }
      } else if (!held && room === "hq" && actor.mode === "ambient") {
        actor.wait -= delta;
        if (actor.wait <= 0) {
          const visit = nextLeaderVisit();
          if (!visit) continue;
          lastVisitRoom = visit.room;
          route(actor, visit.point, visit.label, visit.room === "hq" ? null : visit.room);
          actor.wait = 12 + Math.random() * 12;
        }
      }
      actor.node.classList.toggle("is-walking", !held && actor.route.length > 0);
      actor.node.classList.toggle("is-selected", selected === room);
      paint(actor);
    }
    frame = requestAnimationFrame(tick);
  }
  function visibility() {
    cancelAnimationFrame(frame);
    const stop = paused || reduced.matches || document.hidden || state.view !== "office";
    document.querySelector(".shared-floor")?.classList.toggle("motion-paused", stop);
    if ($("office-motion")) {
      $("office-motion").textContent = paused ? "Resume motion" : "Pause motion";
      $("office-motion").setAttribute("aria-pressed", String(paused));
    }
    previous = 0;
    if (!stop) frame = requestAnimationFrame(tick);
    if (document.hidden || state.view !== "office" || state.replay) stopTalk();
    else scheduleTalk();
  }
  function stopTalk() {
    clearTimeout(talkTimer);
    clearTimeout(replyTimer);
    clearTimeout(followupTimer);
    clearTimeout(closingTimer);
    talkTimer = 0;
    replyTimer = 0;
    followupTimer = 0;
    closingTimer = 0;
    for (const actor of actors.values())
      actor.node.classList.remove("is-speaking", "bubble-shift-left", "bubble-shift-right");
    speakingRooms.clear();
  }
  function separateBubbles(firstRoom, secondRoom) {
    const first = actors.get(firstRoom), second = actors.get(secondRoom);
    if (!first || !second || Math.abs(first.x - second.x) > 220) return;
    const left = first.x <= second.x ? first : second;
    const right = left === first ? second : first;
    left.node.classList.add("bubble-shift-left");
    right.node.classList.add("bubble-shift-right");
  }
  function isOfficeActive(room) {
    const actor = actors.get(room);
    return Boolean(actor && actor.mode !== "resting");
  }
  function showBubble(room, text, kind) {
    if (!isOfficeActive(room)) return false;
    const actor = actors.get(room);
    const bubble = actor.node.querySelector(".walk-bubble");
    bubble.textContent = text;
    bubble.dataset.kind = kind;
    actor.node.classList.add("is-speaking");
    speakingRooms.add(room);
    return true;
  }
  function finishTalk(duration) {
    talkTimer = setTimeout(() => {
      stopTalk();
      scheduleTalk();
    }, duration);
  }
  function speak(room, text, duration = 7200, kind = "ambient") {
    stopTalk();
    if (showBubble(room, text, kind)) finishTalk(duration);
  }
  function notificationLine(room) {
    const data = roomData.find((item) => item.id === room);
    const action = data?.action;
    if (action) return `${action.title} · ${action.detail}`;
    const job = data && nextRoomJob(data);
    if (job) return `${jobLabels[job.name] || job.name} · ${when(job.next_run_at)}`;
    return "다음 할 일을 같이 골라볼까요?";
  }
  function hoverNoticeLine(room) {
    const data = roomData.find((item) => item.id === room);
    const recent = data?.notice?.text || data?.latest?.title || "No recent activity";
    const action = data?.action || {title: "Next Step", detail: "Open workroom"};
    return `Recent · ${recent}\nUp next · ${action.title} · ${action.detail}`;
  }
  function showHoverNotice(room) {
    if (state.replay || !isOfficeActive(room)) return;
    const actor = actors.get(room);
    if (actor.node.classList.contains("is-speaking")) return;
    const bubble = actor.node.querySelector(".walk-bubble");
    bubble.textContent = hoverNoticeLine(room);
    bubble.dataset.kind = "notice";
    actor.node.classList.add("is-hovering");
  }
  function speakNotification() {
    const eligible = [...actors.keys()].filter(room => room !== selected && isOfficeActive(room));
    const rooms = eligible.filter(room => room !== lastNoticeRoom);
    const room = randomItem(rooms.length ? rooms : eligible);
    if (!room) return;
    lastNoticeRoom = room;
    speak(room, notificationLine(room), 4300, "notice");
  }
  function speakDialogue() {
    const scenes = dialogueScenes.filter(scene => scene !== lastDialogue
      && !scene.rooms.includes(selected)
      && scene.rooms.every(isOfficeActive));
    const scene = randomItem(scenes);
    if (!scene) return speakNotification();
    lastDialogue = scene;
    stopTalk();
    separateBubbles(scene.rooms[0], scene.rooms[1]);
    showBubble(scene.turns[0][0], scene.turns[0][1], "dialogue");
    replyTimer = setTimeout(() => showBubble(scene.turns[1][0], scene.turns[1][1], "dialogue"), 2400);
    followupTimer = setTimeout(() => showBubble(scene.turns[2][0], scene.turns[2][1], "dialogue"), 5200);
    closingTimer = setTimeout(() => showBubble(scene.turns[3][0], scene.turns[3][1], "dialogue"), 8000);
    finishTalk(11800);
  }
  function startLeaderSmallTalk(partner) {
    const variants = leaderSmallTalk[partner];
    if (!variants || !isOfficeActive(partner) || selected || state.replay || document.hidden || state.view !== "office") return;
    const previous = lastLeaderTalk.get(partner);
    const choices = variants.filter(lines => lines !== previous);
    const lines = randomItem(choices.length ? choices : variants);
    lastLeaderTalk.set(partner, lines);
    stopTalk();
    separateBubbles("hq", partner);
    showBubble("hq", lines[0], "dialogue");
    replyTimer = setTimeout(() => showBubble(partner, lines[1], "dialogue"), 2400);
    followupTimer = setTimeout(() => showBubble("hq", lines[2], "dialogue"), 5200);
    closingTimer = setTimeout(() => showBubble(partner, lines[3], "dialogue"), 8000);
    finishTalk(11800);
  }
  function speakAmbient() {
    const rooms = [...actors.keys()].filter(room => room !== selected && room !== lastAmbientRoom && isOfficeActive(room));
    if (!rooms.length) return;
    const room = randomItem(rooms);
    lastAmbientRoom = room;
    const lines = ambientLines[room];
    speak(room, randomItem(lines), 4000);
  }
  function randomItem(items) {
    return items?.length ? items[Math.floor(Math.random() * items.length)] : null;
  }
  function shuffled(items) {
    const result = [...items];
    for (let index = result.length - 1; index > 0; index--) {
      const swap = Math.floor(Math.random() * (index + 1));
      [result[index], result[swap]] = [result[swap], result[index]];
    }
    return result;
  }
  function nextLeaderVisit() {
    visitDeck = visitDeck.filter(visit => isOfficeActive(visit.room));
    if (!visitDeck.length) {
      visitDeck = shuffled(leaderVisits).filter(visit => isOfficeActive(visit.room));
      if (visitDeck[0]?.room === lastVisitRoom && visitDeck.length > 1)
        [visitDeck[0], visitDeck[1]] = [visitDeck[1], visitDeck[0]];
    }
    let index = visitDeck.findIndex(visit => visit.room !== selected && visit.room !== lastVisitRoom);
    if (index < 0) index = visitDeck.findIndex(visit => visit.room !== selected);
    return index < 0 ? null : visitDeck.splice(index, 1)[0];
  }
  function scheduleTalk() {
    if (talkTimer || document.hidden || state.view !== "office" || state.replay || !actors.size) return;
    talkTimer = setTimeout(() => {
      talkTimer = 0;
      if (document.hidden || state.view !== "office" || state.replay) return;
      const roll = Math.random();
      if (roll < 0.58) speakNotification();
      else if (roll < 0.85) speakDialogue();
      else speakAmbient();
    }, 3200 + Math.random() * 2800);
  }
  function close() {
    if (state.view === "workbench") {
      $("office-message")?.focus({preventScroll: true});
      return;
    }
    const last = selected;
    selected = null;
    historyRequest++;
    $("office-conversation").hidden = true;
    actors.get(last)?.node.classList.remove("is-selected");
    if (state.view === "workbench") $("office-message")?.focus({preventScroll: true});
    else actors.get(last)?.node.focus({preventScroll: true});
  }
  function select(room, insideWorkbench = false) {
    if (!officeCast[room]) return;
    if (!insideWorkbench) { openWorkbench(room); return; }
    selected = room;
    if (state.replay) stopReplay();
    if (!insideWorkbench) view("office");
    (insideWorkbench ? $("bench-character") : $("rooms")).append($("office-conversation"));
    const cast = officeCast[room], actor = actors.get(room);
    actor?.node.classList.add("is-selected");
    speak(room, "불러주셨나요?", 4200, "greeting");
    if (!insideWorkbench) actor?.node.scrollIntoView({block: "nearest", inline: "center", behavior: "smooth"});
    $("conversation-portrait").innerHTML = sprite(room, "portrait-art");
    $("office-conversation").dataset.character = room;
    $("conversation-role").textContent = cast.role;
    $("conversation-name").textContent = cast.name;
    const data = roomData.find(item => item.id === room), job = data && nextRoomJob(data);
    $("conversation-context").textContent = `${data?.title || room} · ${job ? "다음 일정 " + when(job.next_run_at) : "함께 이야기할 준비가 됐어요"}`;
    $("office-conversation").hidden = false;
    $("office-message").value = localRead("office-draft:" + room, "");
    $("office-message").placeholder = cast.name + "에게 이야기해 보세요…";
    const modeKey = room === "coding" ? "jun-response-mode" : "office-response-mode:" + room;
    $("office-response-mode").value = localRead(modeKey, "fast") === "deep" ? "deep" : "fast";
    $("office-response-mode").onchange = () => localWrite(modeKey, $("office-response-mode").value);
    $("conversation-suggestions").innerHTML = ["어떤 일을 도와줄 수 있어?", "오늘 같이 뭘 해볼까?"].map(text =>
      `<button class="outline">${text}</button>`).join("");
    $("conversation-suggestions").querySelectorAll("button").forEach(button => {
      button.onclick = () => { $("office-message").value = button.textContent; $("office-message").dispatchEvent(new Event("input")); $("office-message").focus(); };
    });
    showConversation(room);
    loadHistory(room);
    // Opening a workbench keeps focus on its overview; typing starts on request.
  }
  function showConversation(room) {
    if (room !== selected) return;
    const chat = conversation(room);
    $("conversation-history").innerHTML = chat.history.length ?
      chat.history.map(item => `<div class="office-message ${item.role === "user" ? "from-user" : "from-agent"}"><b>${item.role === "user" ? "David" : officeCast[room].name}</b><p>${linkedText(item.content)}</p></div>`).join("") :
      '<p class="conversation-empty">이곳에서 나눈 이야기가 이어집니다. 먼저 인사해 보세요.</p>';
    $("office-chat-status").textContent = chat.busy ? (chat.receiving ? "답변을 쓰고 있어요…" : "첫 답변을 기다리고 있어요…") :
      chat.error || (!chat.loaded ? "대화를 불러오는 중…" : !chat.available ? "대화 연결을 준비하지 못했습니다." : "");
    $("office-send").disabled = chat.busy || !chat.loaded || !chat.available;
    $("office-response-mode").disabled = chat.busy;
    $("conversation-portrait").classList.toggle("thinking", chat.busy);
    $("conversation-history").scrollTop = $("conversation-history").scrollHeight;
  }
  async function loadHistory(room) {
    const request = ++historyRequest, chat = conversation(room);
    try {
      const result = await api("office-chat", {room});
      if (request !== historyRequest || chat.busy) return;
      chat.history = result.history; chat.available = result.available; chat.loaded = true;
      chat.error = result.busy ? "이 캐릭터가 답변 중입니다. 잠시 후 기록을 새로고침해 주세요." : "";
      showConversation(room);
    } catch (err) {
      if (request !== historyRequest) return;
      chat.error = err.message; showConversation(room);
    }
  }
  async function send(event) {
    event.preventDefault();
    const room = selected, chat = conversation(room), message = $("office-message").value.trim();
    if (!message || chat.busy || !chat.available) return;
    historyRequest++;
    chat.busy = true; chat.receiving = false; chat.error = "";
    chat.history.push({role: "user", content: message});
    // The send action has started; do not leave a duplicate in the composer
    // while the local model works through a potentially long response.
    localWrite("office-draft:" + room, null);
    $("office-message").value = "";
    showConversation(room);
    try {
      const response = await fetch("api/office-chat/stream", {
        method: "POST", headers: {"Content-Type": "application/json", "X-Hermes-Action": "1"},
        body: JSON.stringify({action: "office_chat", room, message, response_mode: $("office-response-mode").value}),
      });
      if (!response.ok) {
        const result = await response.json();
        throw new Error(result.error || "답변을 확인하지 못했습니다.");
      }
      if (!response.body || !response.headers.get("content-type")?.includes("text/event-stream")) {
        throw new Error("스트리밍 연결을 확인하지 못했습니다.");
      }
      const reader = response.body.getReader(), decoder = new TextDecoder();
      let buffer = "", answer = null, completed = false;
      const receive = frame => {
        const data = frame.split(/\r?\n/).filter(line => line.startsWith("data:")).map(line => line.slice(5).trimStart()).join("\n");
        if (!data) return;
        const item = JSON.parse(data);
        if (item.event === "error") throw new Error(item.error || "답변 연결이 중단되었습니다.");
        if (item.event === "delta" && typeof item.text === "string") {
          if (!answer) { answer = {role: "assistant", content: ""}; chat.history.push(answer); }
          answer.content += item.text; chat.receiving = true;
          showConversation(room);
        } else if (item.event === "complete") {
          if (!answer) { answer = {role: "assistant", content: ""}; chat.history.push(answer); }
          answer.content = item.response; completed = true;
          showConversation(room);
        }
      };
      try {
        while (true) {
          const {value, done} = await reader.read();
          buffer += decoder.decode(value || new Uint8Array(), {stream: !done});
          const frames = buffer.split(/\r?\n\r?\n/);
          buffer = frames.pop(); frames.forEach(receive);
          if (done) break;
        }
        if (!completed) throw new Error("답변이 끝나기 전에 연결이 끊겼습니다.");
      } finally { reader.releaseLock(); }
    } catch (err) {
      chat.error = err.message + " 기록을 새로고침해 저장 여부를 확인해 주세요.";
    } finally { chat.busy = false; chat.receiving = false; showConversation(room); }
  }
  function workbench(room) {
    const target = $("bench-character");
    const companion = $("bench-companion");
    const summary = $("bench-summary");
    if ($("office-conversation")) {
      $("rooms").append($("office-conversation"));
      $("office-conversation").hidden = true;
      selected = null;
      historyRequest++;
    }
    target.replaceChildren();
    companion.replaceChildren();
    companion.hidden = !officeCast[room];
    summary.replaceChildren();
    summary.hidden = true;
    if (!officeCast[room]) return;
    const cast = officeCast[room];
    const heading = $("bench-title");
    heading.lang = room === "interview" ? "en" : "ko";
    heading.textContent = room === "interview" ? `${cast.name}’s ${deskTitles[room]}`
      : `${cast.name}${room === "coding" ? "과" : "와"} 함께하는 ${deskTitles[room] || roomName(room)}`;
    companion.innerHTML = sprite(room);
    select(room, true);
    $("conversation-workbench").hidden = true;
  }
  document.addEventListener("visibilitychange", visibility);
  reduced.addEventListener("change", visibility);
  return {render, visibility, select, workbench, setZoom: setOfficeZoom};
})();
