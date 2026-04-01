from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
import random
from typing import Iterable

RANK_ORDER = "23456789TJQKA"
RANK_VALUE = {rank: index + 2 for index, rank in enumerate(RANK_ORDER)}
VALUE_TO_RANK = {value: rank for rank, value in RANK_VALUE.items()}
SUITS = ["S", "H", "D", "C"]
HAND_CATEGORY_NAMES = {
    8: "Straight Flush",
    7: "Four of a Kind",
    6: "Full House",
    5: "Flush",
    4: "Straight",
    3: "Three of a Kind",
    2: "Two Pair",
    1: "One Pair",
    0: "High Card",
}


@dataclass(frozen=True)
class Card:
    rank: str
    suit: str

    @property
    def value(self) -> int:
        return RANK_VALUE[self.rank]

    def __str__(self) -> str:
        return f"{self.rank}{self.suit}"


class Deck:
    def __init__(self) -> None:
        self.cards = [Card(rank, suit) for suit in SUITS for rank in RANK_ORDER]
        random.shuffle(self.cards)

    def draw(self, amount: int = 1) -> list[Card]:
        drawn = self.cards[:amount]
        self.cards = self.cards[amount:]
        return drawn


@dataclass(frozen=True)
class EvaluatedHand:
    category: int
    tiebreak: tuple[int, ...]
    cards: tuple[Card, ...]
    description: str


def _straight_high(values: Iterable[int]) -> int | None:
    unique = sorted(set(values), reverse=True)
    if 14 in unique:
        unique.append(1)

    run = 1
    for index in range(1, len(unique)):
        if unique[index - 1] - 1 == unique[index]:
            run += 1
            if run >= 5:
                return unique[index - 4]
        elif unique[index - 1] != unique[index]:
            run = 1
    return None


def _rank_text(value: int) -> str:
    if value == 14:
        return "Ace"
    if value == 13:
        return "King"
    if value == 12:
        return "Queen"
    if value == 11:
        return "Jack"
    if value == 10:
        return "Ten"
    return str(value)


def evaluate_five(cards: list[Card]) -> EvaluatedHand:
    values = sorted((card.value for card in cards), reverse=True)
    counts: dict[int, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1

    is_flush = len({card.suit for card in cards}) == 1
    straight_high = _straight_high(values)
    ordered_groups = sorted(counts.items(), key=lambda item: (item[1], item[0]), reverse=True)

    if is_flush and straight_high is not None:
        description = f"Straight Flush, {_rank_text(straight_high)} high"
        return EvaluatedHand(8, (straight_high,), tuple(cards), description)

    if ordered_groups[0][1] == 4:
        four = ordered_groups[0][0]
        kicker = max(value for value in values if value != four)
        description = f"Four of a Kind, {_rank_text(four)}s"
        return EvaluatedHand(7, (four, kicker), tuple(cards), description)

    if ordered_groups[0][1] == 3 and ordered_groups[1][1] == 2:
        trips = ordered_groups[0][0]
        pair = ordered_groups[1][0]
        description = f"Full House, {_rank_text(trips)}s over {_rank_text(pair)}s"
        return EvaluatedHand(6, (trips, pair), tuple(cards), description)

    if is_flush:
        description = f"Flush, {_rank_text(values[0])} high"
        return EvaluatedHand(5, tuple(values), tuple(cards), description)

    if straight_high is not None:
        description = f"Straight, {_rank_text(straight_high)} high"
        return EvaluatedHand(4, (straight_high,), tuple(cards), description)

    if ordered_groups[0][1] == 3:
        trips = ordered_groups[0][0]
        kickers = sorted((value for value in values if value != trips), reverse=True)
        description = f"Three of a Kind, {_rank_text(trips)}s"
        return EvaluatedHand(3, (trips, *kickers), tuple(cards), description)

    if ordered_groups[0][1] == 2 and ordered_groups[1][1] == 2:
        high_pair = max(ordered_groups[0][0], ordered_groups[1][0])
        low_pair = min(ordered_groups[0][0], ordered_groups[1][0])
        kicker = max(value for value in values if value not in (high_pair, low_pair))
        description = f"Two Pair, {_rank_text(high_pair)}s and {_rank_text(low_pair)}s"
        return EvaluatedHand(2, (high_pair, low_pair, kicker), tuple(cards), description)

    if ordered_groups[0][1] == 2:
        pair = ordered_groups[0][0]
        kickers = sorted((value for value in values if value != pair), reverse=True)
        description = f"One Pair, {_rank_text(pair)}s"
        return EvaluatedHand(1, (pair, *kickers), tuple(cards), description)

    description = f"High Card, {_rank_text(values[0])}"
    return EvaluatedHand(0, tuple(values), tuple(cards), description)


def evaluate_best(cards: list[Card]) -> EvaluatedHand:
    if len(cards) < 5:
        raise ValueError("At least five cards are required to evaluate a poker hand.")
    best = max(
        (evaluate_five(list(combo)) for combo in combinations(cards, 5)),
        key=lambda hand: (hand.category, hand.tiebreak),
    )
    return best


def compare_hands(player_cards: list[Card], opponent_cards: list[Card], board: list[Card]) -> tuple[int, EvaluatedHand, EvaluatedHand]:
    player = evaluate_best(player_cards + board)
    opponent = evaluate_best(opponent_cards + board)
    if (player.category, player.tiebreak) > (opponent.category, opponent.tiebreak):
        return 1, player, opponent
    if (player.category, player.tiebreak) < (opponent.category, opponent.tiebreak):
        return -1, player, opponent
    return 0, player, opponent


def cards_to_text(cards: list[Card]) -> str:
    return " ".join(str(card) for card in cards) if cards else "(none)"


def beginner_tip(to_call: int, minimum_raise_to: int, stack: int) -> str:
    if to_call == 0:
        return (
            "いまは追加で払わなくても進めます。"
            " 強いと思えばレイズ、様子見ならチェックができます。"
        )

    if minimum_raise_to > stack:
        return (
            f"相手に追いつくには {to_call} 点必要です。"
            " レイズ条件を満たせないので、コールかフォールドを選びましょう。"
        )

    return (
        f"相手のベットに追いつくには {to_call} 点必要です。"
        f" さらに強気にいくなら合計 {minimum_raise_to} 点以上へレイズできます。"
    )

