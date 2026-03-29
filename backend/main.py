"""
Football card game API: start a round with 3 plays, guess the right one, track scores.
"""

import random
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# --- In-memory stores (resets when the server restarts; no database) ---

# Pool of possible play cards; each round picks 3 unique plays from here.
PLAY_POOL = [
    "Run Left",
    "Run Right",
    "Run Up the Middle",
    "Pass Short",
    "Pass Deep",
    "Play Action",
    "Field Goal",
    "Punt",
    "Screen Pass",
    "QB Sneak",
]

# Active rounds: game_id -> round state (player, the 3 choices, secret correct play).
games: dict[str, dict[str, Any]] = {}

# Total points per player name (used for the leaderboard).
player_scores: dict[str, int] = {}

# --- FastAPI app & CORS (lets browsers on another origin call this API) ---

app = FastAPI(title="Football Card Game", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Request / response shapes ---

class StartGameRequest(BaseModel):
    """Body for starting a new round: the player's display name."""

    name: str = Field(..., min_length=1, description="Player name shown on the leaderboard")


class StartGameResponse(BaseModel):
    """Returned when a round starts: id to use when guessing, and the 3 play options."""

    game_id: str
    cards: list[str]


class PredictRequest(BaseModel):
    """Body for submitting a guess: which of the 3 plays the player chose."""

    game_id: str
    picked_card: str


class PredictResponse(BaseModel):
    """Result of a guess: whether it matched the hidden play and points for this round."""

    correct: bool
    points_earned: int
    correct_card: str
    message: str


class LeaderboardEntry(BaseModel):
    """One row on the leaderboard."""

    rank: int
    name: str
    score: int


# --- Endpoints ---

@app.post("/game/start", response_model=StartGameResponse)
def start_game(body: StartGameRequest) -> StartGameResponse:
    """
    Start a round: save the player name, draw 3 random distinct plays,
    and secretly mark one as the 'defense weakness' the player tries to predict.
    """
    cards = random.sample(PLAY_POOL, k=3)
    correct = random.choice(cards)
    game_id = str(uuid.uuid4())
    games[game_id] = {
        "player_name": body.name.strip(),
        "cards": cards,
        "correct_card": correct,
        "resolved": False,
    }
    return StartGameResponse(game_id=game_id, cards=cards)


@app.post("/game/predict", response_model=PredictResponse)
def predict(body: PredictRequest) -> PredictResponse:
    """
    Submit the chosen play for a round. Compares to the server-side correct play,
    awards points, updates the leaderboard total, and closes the round.
    """
    game = games.get(body.game_id)
    if not game:
        raise HTTPException(status_code=404, detail="Unknown or expired game_id")

    if game["resolved"]:
        raise HTTPException(status_code=400, detail="This round was already finished")

    pick = body.picked_card.strip()
    if pick not in game["cards"]:
        raise HTTPException(
            status_code=400,
            detail=f"Pick must be one of this round's cards: {game['cards']}",
        )

    correct_card: str = game["correct_card"]
    is_correct = pick == correct_card
    # Simple scoring: full points for the right play, none for a miss.
    points = 10 if is_correct else 0

    name: str = game["player_name"]
    player_scores[name] = player_scores.get(name, 0) + points
    game["resolved"] = True

    if is_correct:
        msg = "Nice call — that's the play that worked!"
    else:
        msg = f"Not quite — the result favored '{correct_card}'."

    return PredictResponse(
        correct=is_correct,
        points_earned=points,
        correct_card=correct_card,
        message=msg,
    )


@app.get("/leaderboard", response_model=list[LeaderboardEntry])
def leaderboard() -> list[LeaderboardEntry]:
    """Top 10 players by total score (all finished rounds summed in memory)."""
    sorted_players = sorted(player_scores.items(), key=lambda x: x[1], reverse=True)[:10]
    return [
        LeaderboardEntry(rank=i + 1, name=name, score=score)
        for i, (name, score) in enumerate(sorted_players)
    ]


@app.get("/health")
def health() -> dict[str, str]:
    """Lightweight check that the server is up (optional for frontends or deploy probes)."""
    return {"status": "ok"}
