const state = {
  token: sessionStorage.getItem("poker_token") || "",
  pollingId: null,
};

const joinPanel = document.getElementById("join-panel");
const gamePanel = document.getElementById("game-panel");
const joinForm = document.getElementById("join-form");
const joinError = document.getElementById("join-error");
const actionError = document.getElementById("action-error");

function suitSymbol(card) {
  const suit = card.slice(-1);
  return { S: "♠", H: "♥", D: "♦", C: "♣" }[suit] || suit;
}

function rankLabel(card) {
  return card.slice(0, -1);
}

function makeCard(card, hidden = false) {
  const article = document.createElement("article");
  article.className = `card ${hidden ? "hidden-card" : ""}`;
  if (hidden) {
    article.innerHTML = "<span>?</span>";
    return article;
  }
  const suit = card.slice(-1);
  article.innerHTML = `<span class="rank">${rankLabel(card)}</span><span class="suit suit-${suit}">${suitSymbol(card)}</span>`;
  return article;
}

function renderCardRow(containerId, cards, hidden = false) {
  const container = document.getElementById(containerId);
  container.innerHTML = "";
  if (!cards.length) {
    container.innerHTML = '<div class="card placeholder">--</div>';
    return;
  }
  cards.forEach((card) => container.appendChild(makeCard(card, hidden)));
}

function setText(id, text) {
  document.getElementById(id).textContent = text;
}

function renderPlayers(players, yourName) {
  const list = document.getElementById("player-list");
  list.innerHTML = "";
  players.forEach((player) => {
    const row = document.createElement("div");
    row.className = "player-row";
    const flags = [];
    if (player.folded) flags.push("folded");
    if (player.all_in) flags.push("all-in");
    if (player.name === yourName) flags.push("you");
    row.innerHTML = `
      <strong>${player.name}</strong>
      <span>${player.stack} 点</span>
      <span>ベット ${player.contribution}</span>
      <span>${flags.join(" / ")}</span>
    `;
    list.appendChild(row);
  });
}

function updateActionButtons(allowed) {
  document.querySelectorAll("[data-action]").forEach((button) => {
    button.disabled = !allowed.includes(button.dataset.action);
  });
  document.getElementById("raise-button").disabled = !allowed.includes("raise");
  document.getElementById("raise-to").disabled = !allowed.includes("raise");
}

function renderShowdownHands(hands) {
  const container = document.getElementById("showdown-hands");
  container.innerHTML = "";
  Object.entries(hands || {}).forEach(([name, hand]) => {
    const row = document.createElement("div");
    row.className = "showdown-row";
    row.textContent = `${name}: ${hand}`;
    container.appendChild(row);
  });
}

function renderState(data) {
  joinPanel.classList.add("hidden");
  gamePanel.classList.remove("hidden");
  actionError.textContent = "";

  setText("hand-number", String(data.hand_number));
  setText("phase-label", data.phase);
  setText("pot", String(data.pot));
  setText("current-bet", String(data.current_bet));
  setText("your-name", data.your_name);
  setText("opponent-name", data.opponent_name);
  setText("last-event", data.last_event || "");
  setText(
    "turn-indicator",
    data.waiting_for_opponent
      ? "対戦相手を待っています"
      : data.is_your_turn
        ? "あなたのターンです"
        : `${data.current_turn_name || "相手"} のターンです`
  );
  setText("your-stack", `${data.your_stack} 点`);

  const opponent = data.players.find((player) => player.name === data.opponent_name);
  setText("opponent-stack", opponent ? `${opponent.stack} 点` : "参加待ち");

  renderCardRow("board-cards", data.board);
  renderCardRow("your-cards", data.your_hand);
  renderCardRow("opponent-cards", opponent ? ["??", "??"] : [], Boolean(opponent));
  renderPlayers(data.players, data.your_name);

  setText("tip-text", data.tip || "いまは相手の操作待ちです。");
  setText("to-call", String(data.to_call));
  setText("min-raise", String(data.minimum_raise_to));
  document.getElementById("raise-to").value = String(data.minimum_raise_to || 0);
  updateActionButtons(data.allowed_actions || []);

  setText("result-message", data.result_message || "ショーダウン後に結果が表示されます。");
  setText("result-explanation", data.result_explanation || "");
  renderShowdownHands(data.showdown_hands);

  document.getElementById("play-again").disabled = !data.continue_ready;
  document.getElementById("leave-table").disabled = !data.continue_ready;
}

async function fetchState() {
  if (!state.token) return;
  const response = await fetch(`/api/state?token=${encodeURIComponent(state.token)}`, {
    cache: "no-store",
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "状態取得に失敗しました。");
  }
  renderState(data);
}

async function joinTable(name) {
  const response = await fetch("/api/join", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "参加に失敗しました。");
  }
  state.token = data.token;
  sessionStorage.setItem("poker_token", state.token);
  await fetchState();
}

async function sendAction(move, raiseTo = null) {
  const payload = { token: state.token, move };
  if (raiseTo !== null) payload.raise_to = raiseTo;
  const response = await fetch("/api/action", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "アクション送信に失敗しました。");
  }
  await fetchState();
}

async function sendContinue(playAgain) {
  const response = await fetch("/api/continue", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: state.token, play_again: playAgain }),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "継続選択の送信に失敗しました。");
  }
  await fetchState();
}

function startPolling() {
  if (state.pollingId) clearInterval(state.pollingId);
  state.pollingId = setInterval(async () => {
    try {
      await fetchState();
    } catch (error) {
      console.error(error);
    }
  }, 1500);
}

joinForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  joinError.textContent = "";
  const name = document.getElementById("name").value.trim();
  try {
    await joinTable(name);
    startPolling();
  } catch (error) {
    joinError.textContent = error.message;
  }
});

document.querySelectorAll("[data-action]").forEach((button) => {
  button.addEventListener("click", async () => {
    actionError.textContent = "";
    try {
      await sendAction(button.dataset.action);
    } catch (error) {
      actionError.textContent = error.message;
    }
  });
});

document.getElementById("raise-button").addEventListener("click", async () => {
  actionError.textContent = "";
  const raw = document.getElementById("raise-to").value.trim();
  try {
    await sendAction("raise", Number(raw));
  } catch (error) {
    actionError.textContent = error.message;
  }
});

document.getElementById("play-again").addEventListener("click", async () => {
  actionError.textContent = "";
  try {
    await sendContinue(true);
  } catch (error) {
    actionError.textContent = error.message;
  }
});

document.getElementById("leave-table").addEventListener("click", async () => {
  actionError.textContent = "";
  try {
    await sendContinue(false);
  } catch (error) {
    actionError.textContent = error.message;
  }
});

window.addEventListener("load", async () => {
  if (!state.token) return;
  try {
    await fetchState();
    startPolling();
  } catch (error) {
    sessionStorage.removeItem("poker_token");
    state.token = "";
    console.error(error);
  }
});
