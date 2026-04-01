from __future__ import annotations

from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

from poker_engine import Card, Deck, beginner_tip, cards_to_text, compare_hands

HOST = "0.0.0.0"
PORT = 8000
STARTING_STACK = 1000
SMALL_BLIND = 10
BIG_BLIND = 20
STATIC_DIR = Path(__file__).with_name("web")
BETTING_PHASES = ("preflop", "flop", "turn", "river")


@dataclass
class PlayerState:
    token: str
    name: str
    stack: int = STARTING_STACK
    hand: list[Card] = field(default_factory=list)
    folded: bool = False
    contribution: int = 0
    acted: bool = False
    all_in: bool = False
    play_again: bool | None = None

    def reset_for_hand(self) -> None:
        self.hand = []
        self.folded = False
        self.contribution = 0
        self.acted = False
        self.all_in = False
        self.play_again = None


class HoldemGame:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.players: list[PlayerState] = []
        self.board: list[Card] = []
        self.pot = 0
        self.current_bet = 0
        self.minimum_raise = BIG_BLIND
        self.dealer_index = 0
        self.phase = "waiting"
        self.current_turn_index: int | None = None
        self.hand_number = 0
        self.last_event = "プレイヤーを待っています。"
        self.result_message = ""
        self.result_explanation = ""
        self.showdown_hands: dict[str, str] = {}
        self.deck: Deck | None = None

    def join(self, name: str) -> dict[str, Any]:
        with self.lock:
            if len(self.players) >= 2:
                raise ValueError("このテーブルは満席です。")

            player = PlayerState(
                token=secrets.token_urlsafe(16),
                name=name or f"Player {len(self.players) + 1}",
            )
            self.players.append(player)
            self.last_event = f"{player.name} が参加しました。"

            if len(self.players) == 2:
                self.start_hand()

            return {
                "token": player.token,
                "seat": len(self.players) - 1,
                "player_name": player.name,
            }

    def get_player(self, token: str) -> PlayerState:
        for player in self.players:
            if player.token == token:
                return player
        raise ValueError("プレイヤーが見つかりません。ページを再読み込みしてください。")

    def public_players(self) -> list[dict[str, Any]]:
        return [
            {
                "name": player.name,
                "stack": player.stack,
                "contribution": player.contribution,
                "folded": player.folded,
                "all_in": player.all_in,
            }
            for player in self.players
        ]

    def start_hand(self) -> None:
        self.hand_number += 1
        self.deck = Deck()
        self.board = []
        self.pot = 0
        self.current_bet = 0
        self.minimum_raise = BIG_BLIND
        self.phase = "preflop"
        self.result_message = ""
        self.result_explanation = ""
        self.showdown_hands = {}

        for player in self.players:
            player.reset_for_hand()
            player.hand = self.deck.draw(2)

        self.post_blind(self.players[self.dealer_index], SMALL_BLIND)
        self.post_blind(self.players[(self.dealer_index + 1) % 2], BIG_BLIND)
        self.current_turn_index = self.dealer_index
        self.last_event = f"ハンド {self.hand_number} 開始。プリフロップです。"
        self.advance_if_needed()

    def post_blind(self, player: PlayerState, amount: int) -> None:
        blind = min(player.stack, amount)
        player.stack -= blind
        player.contribution += blind
        self.pot += blind
        self.current_bet = max(self.current_bet, player.contribution)
        if player.stack == 0:
            player.all_in = True
            player.acted = True

    def available_actions(self, player: PlayerState) -> dict[str, Any]:
        if self.phase not in BETTING_PHASES:
            return {"allowed": [], "to_call": 0, "minimum_raise_to": self.current_bet}
        if self.current_player() is not player:
            return {"allowed": [], "to_call": 0, "minimum_raise_to": self.current_bet}
        if player.folded or player.all_in:
            return {"allowed": [], "to_call": 0, "minimum_raise_to": self.current_bet}

        to_call = max(0, self.current_bet - player.contribution)
        min_raise_to = self.current_bet + self.minimum_raise
        allowed = ["fold"]
        if to_call == 0:
            allowed.append("check")
        else:
            allowed.append("call")
        if player.stack + player.contribution > self.current_bet and player.stack > to_call:
            allowed.append("raise")

        return {
            "allowed": allowed,
            "to_call": to_call,
            "minimum_raise_to": min_raise_to,
        }

    def current_player(self) -> PlayerState | None:
        if self.current_turn_index is None or not self.players:
            return None
        return self.players[self.current_turn_index]

    def next_active_index(self, start_index: int) -> int | None:
        if not self.players:
            return None
        for offset in range(1, len(self.players) + 1):
            candidate = self.players[(start_index + offset) % len(self.players)]
            if not candidate.folded and not candidate.all_in:
                return (start_index + offset) % len(self.players)
        return None

    def round_complete(self) -> bool:
        active_players = [player for player in self.players if not player.folded]
        if len(active_players) <= 1:
            return True
        return all(
            player.acted and (player.contribution == self.current_bet or player.all_in)
            for player in active_players
        )

    def reset_round_bets(self) -> None:
        for player in self.players:
            player.contribution = 0
            player.acted = player.all_in
        self.current_bet = 0
        self.minimum_raise = BIG_BLIND

    def deal_street(self, phase: str, count: int, label: str) -> None:
        assert self.deck is not None
        self.board.extend(self.deck.draw(count))
        self.phase = phase
        self.reset_round_bets()
        self.current_turn_index = self.next_active_index(self.dealer_index)
        self.last_event = f"{label}: {cards_to_text(self.board)}"

    def resolve_showdown(self) -> None:
        remaining = [player for player in self.players if not player.folded]
        self.phase = "showdown"
        self.current_turn_index = None

        if len(remaining) == 1:
            winner = remaining[0]
            loser = next(player for player in self.players if player is not winner)
            winner.stack += self.pot
            self.result_message = f"{winner.name} が {self.pot} 点を獲得しました。"
            self.result_explanation = (
                f"{loser.name} がフォールドしたため、{winner.name} の勝利です。"
                " ショーダウン前に決着しました。"
            )
            self.showdown_hands = {}
            self.pot = 0
            self.phase = "awaiting_continue"
            self.last_event = self.result_message
            return

        outcome, hand_one, hand_two = compare_hands(
            self.players[0].hand,
            self.players[1].hand,
            self.board,
        )
        self.showdown_hands = {
            self.players[0].name: cards_to_text(self.players[0].hand),
            self.players[1].name: cards_to_text(self.players[1].hand),
        }

        if outcome > 0:
            self.players[0].stack += self.pot
            self.result_message = f"{self.players[0].name} が {self.pot} 点を獲得しました。"
            self.result_explanation = (
                f"{self.players[0].name} の役は {hand_one.description}。"
                f"{self.players[1].name} の {hand_two.description} より強いので勝利です。"
            )
        elif outcome < 0:
            self.players[1].stack += self.pot
            self.result_message = f"{self.players[1].name} が {self.pot} 点を獲得しました。"
            self.result_explanation = (
                f"{self.players[1].name} の役は {hand_two.description}。"
                f"{self.players[0].name} の {hand_one.description} より強いので勝利です。"
            )
        else:
            share = self.pot // 2
            self.players[0].stack += share
            self.players[1].stack += self.pot - share
            self.result_message = f"ポット {self.pot} 点を分け合いました。"
            self.result_explanation = (
                f"両者とも {hand_one.description} で引き分けです。"
                " 同じ強さなのでチョップになりました。"
            )

        self.pot = 0
        self.phase = "awaiting_continue"
        self.last_event = self.result_message

    def advance_if_needed(self) -> None:
        while True:
            remaining = [player for player in self.players if not player.folded]
            if len(remaining) <= 1:
                self.resolve_showdown()
                return

            if self.phase not in BETTING_PHASES:
                return

            next_player = self.current_player()
            if next_player is not None and (next_player.folded or next_player.all_in):
                self.current_turn_index = self.next_active_index(self.current_turn_index)

            if not self.round_complete():
                return

            if self.phase == "preflop":
                self.deal_street("flop", 3, "フロップ")
            elif self.phase == "flop":
                self.deal_street("turn", 1, "ターン")
            elif self.phase == "turn":
                self.deal_street("river", 1, "リバー")
            elif self.phase == "river":
                self.resolve_showdown()
                return

    def apply_action(self, token: str, move: str, raise_to: int | None) -> None:
        with self.lock:
            if len(self.players) < 2:
                raise ValueError("まだ対戦相手がいません。")

            player = self.get_player(token)
            options = self.available_actions(player)
            allowed = options["allowed"]
            if move not in allowed:
                raise ValueError("その操作は今は選べません。")

            to_call = options["to_call"]
            minimum_raise_to = options["minimum_raise_to"]

            if move == "fold":
                player.folded = True
                player.acted = True
                self.last_event = f"{player.name} がフォールドしました。"
            elif move == "check":
                player.acted = True
                self.last_event = f"{player.name} がチェックしました。"
            elif move == "call":
                paid = min(player.stack, to_call)
                player.stack -= paid
                player.contribution += paid
                player.acted = True
                self.pot += paid
                if player.stack == 0:
                    player.all_in = True
                self.last_event = f"{player.name} が {paid} 点コールしました。"
            elif move == "raise":
                if raise_to is None:
                    raise ValueError("レイズ額を入力してください。")
                if raise_to < minimum_raise_to:
                    raise ValueError(f"最低でも合計 {minimum_raise_to} 点までレイズしてください。")
                if raise_to > player.stack + player.contribution:
                    raise ValueError("持ち点を超えるレイズはできません。")

                added = raise_to - player.contribution
                player.stack -= added
                player.contribution = raise_to
                player.acted = True
                self.pot += added
                self.minimum_raise = raise_to - self.current_bet
                self.current_bet = raise_to
                if player.stack == 0:
                    player.all_in = True
                for other in self.players:
                    if other is not player and not other.folded and not other.all_in:
                        other.acted = False
                self.last_event = f"{player.name} が合計 {raise_to} 点までレイズしました。"

            self.current_turn_index = self.next_active_index(self.players.index(player))
            self.advance_if_needed()

    def apply_continue(self, token: str, play_again: bool) -> None:
        with self.lock:
            if self.phase != "awaiting_continue":
                raise ValueError("いまは次のハンド選択のタイミングではありません。")

            player = self.get_player(token)
            player.play_again = play_again
            self.last_event = f"{player.name} が次のハンドの選択をしました。"

            if any(choice is False for choice in (p.play_again for p in self.players)):
                self.phase = "finished"
                self.current_turn_index = None
                self.last_event = "どちらかのプレイヤーが終了を選んだのでゲーム終了です。"
                return

            if all(p.play_again is True for p in self.players):
                if any(p.stack <= 0 for p in self.players):
                    self.phase = "finished"
                    self.current_turn_index = None
                    self.last_event = "どちらかの持ち点が 0 になったためゲーム終了です。"
                    return
                self.dealer_index = (self.dealer_index + 1) % 2
                self.start_hand()

    def state_for(self, token: str) -> dict[str, Any]:
        with self.lock:
            player = self.get_player(token)
            current = self.current_player()
            options = self.available_actions(player)
            opponent_name = next((p.name for p in self.players if p.token != token), "募集中")
            return {
                "phase": self.phase,
                "hand_number": self.hand_number,
                "board": [str(card) for card in self.board],
                "pot": self.pot,
                "current_bet": self.current_bet,
                "players": self.public_players(),
                "your_name": player.name,
                "your_hand": [str(card) for card in player.hand],
                "your_stack": player.stack,
                "seat": self.players.index(player),
                "opponent_name": opponent_name,
                "is_your_turn": current is player,
                "current_turn_name": current.name if current else "",
                "allowed_actions": options["allowed"],
                "to_call": options["to_call"],
                "minimum_raise_to": options["minimum_raise_to"],
                "tip": beginner_tip(
                    options["to_call"],
                    options["minimum_raise_to"],
                    player.stack + player.contribution,
                ) if options["allowed"] else "",
                "last_event": self.last_event,
                "result_message": self.result_message,
                "result_explanation": self.result_explanation,
                "showdown_hands": self.showdown_hands,
                "waiting_for_opponent": len(self.players) < 2,
                "continue_ready": self.phase == "awaiting_continue",
            }


GAME = HoldemGame()


class PokerHTTPRequestHandler(BaseHTTPRequestHandler):
    server_version = "PokerWeb/1.0"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/state":
            self.handle_state(parsed)
            return
        self.serve_static(parsed.path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/join":
            self.handle_join()
            return
        if parsed.path == "/api/action":
            self.handle_action()
            return
        if parsed.path == "/api/continue":
            self.handle_continue()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def serve_static(self, path: str) -> None:
        if path in {"/", ""}:
            target = STATIC_DIR / "index.html"
        else:
            target = STATIC_DIR / path.lstrip("/")

        if not target.exists() or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        if target != STATIC_DIR / "index.html" and STATIC_DIR not in target.parents:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }.get(target.suffix, "application/octet-stream")

        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def parse_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError("JSON の形式が不正です。") from error

    def handle_join(self) -> None:
        try:
            payload = self.parse_json_body()
            response = GAME.join(str(payload.get("name", "")).strip())
            self.send_json(response, status=HTTPStatus.CREATED)
        except ValueError as error:
            self.send_json({"error": str(error)}, status=HTTPStatus.BAD_REQUEST)

    def handle_action(self) -> None:
        try:
            payload = self.parse_json_body()
            move = str(payload.get("move", "")).strip().lower()
            raise_to = payload.get("raise_to")
            raise_value = int(raise_to) if raise_to is not None else None
            GAME.apply_action(str(payload.get("token", "")), move, raise_value)
            self.send_json({"ok": True})
        except ValueError as error:
            self.send_json({"error": str(error)}, status=HTTPStatus.BAD_REQUEST)

    def handle_continue(self) -> None:
        try:
            payload = self.parse_json_body()
            GAME.apply_continue(str(payload.get("token", "")), bool(payload.get("play_again")))
            self.send_json({"ok": True})
        except ValueError as error:
            self.send_json({"error": str(error)}, status=HTTPStatus.BAD_REQUEST)

    def handle_state(self, parsed) -> None:
        params = parse_qs(parsed.query)
        token = params.get("token", [""])[0]
        try:
            self.send_json(GAME.state_for(token))
        except ValueError as error:
            self.send_json({"error": str(error)}, status=HTTPStatus.BAD_REQUEST)

    def send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        return


def run() -> None:
    with ThreadingHTTPServer((HOST, PORT), PokerHTTPRequestHandler) as httpd:
        print(f"Texas Hold'em web server listening on http://127.0.0.1:{PORT}")
        httpd.serve_forever()


if __name__ == "__main__":
    run()
