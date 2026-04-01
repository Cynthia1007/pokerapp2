from __future__ import annotations

import json
import socket

PORT = 5000


def send(writer, payload):
    writer.write(json.dumps(payload, ensure_ascii=False) + "\n")
    writer.flush()


def render_state(state: dict) -> None:
    print("")
    print(f"Board: {state['board']}")
    print(f"Pot: {state['pot']}  Current bet: {state['current_bet']}")
    print(f"Your hand: {state.get('your_hand', '(hidden)')}")
    for player in state["players"]:
        folded = " (folded)" if player["folded"] else ""
        all_in = " (all-in)" if player.get("all_in") else ""
        print(
            f"- {player['name']}: stack={player['stack']} "
            f"bet={player['contribution']}{folded}{all_in}"
        )
    print("")


def main() -> None:
    host = input("接続先ホスト [127.0.0.1]: ").strip() or "127.0.0.1"
    with socket.create_connection((host, PORT)) as sock:
        reader = sock.makefile("r", encoding="utf-8")
        writer = sock.makefile("w", encoding="utf-8")

        while True:
            line = reader.readline()
            if not line:
                print("サーバーとの接続が終了しました。")
                break
            message = json.loads(line)
            kind = message.get("type")

            if kind == "ask_name":
                print(message.get("message", "名前を入力してください。"))
                name = input("> ").strip() or "Player"
                send(writer, {"name": name})
                continue

            if kind in {"hand_start", "state", "street"}:
                if "message" in message:
                    print(message["message"])
                render_state(message["state"])
                continue

            if kind == "info":
                print(message["message"])
                continue

            if kind == "error":
                print(f"エラー: {message['message']}")
                continue

            if kind == "prompt_action":
                render_state(message["state"])
                print(message["tip"])
                print(f"選べる操作: {', '.join(message['allowed_actions'])}")
                while True:
                    move = input("action> ").strip().lower()
                    if move not in message["allowed_actions"]:
                        print("その操作は今は選べません。")
                        continue
                    payload = {"type": "action", "move": move}
                    if move == "raise":
                        print(f"最低レイズ合計額: {message['minimum_raise_to']}")
                        while True:
                            raw = input("raise_to> ").strip()
                            if raw.isdigit():
                                payload["raise_to"] = int(raw)
                                break
                            print("整数で入力してください。")
                    send(writer, payload)
                    break
                continue

            if kind == "result":
                print("")
                print(message["message"])
                print(f"Board: {message['board']}")
                if "hands" in message:
                    for name, hand in message["hands"].items():
                        print(f"{name}: {hand}")
                print(message["explanation"])
                print("")
                continue

            if kind == "prompt_continue":
                print(message["message"])
                answer = input("> ").strip().lower()
                send(writer, {"play_again": "yes" if answer in {"y", "yes"} else "no"})
                continue

            print(message)


if __name__ == "__main__":
    main()
