"""The chat's pick, recorded: one live call per typed phrasing, replayed offline.

Item 5 of the plan (question 3, decided 2026-11-16): a wrong
pick within the budget would spend on a misunderstanding, so a fixed set of
typed phrasings (`chat.PHRASINGS`: commands, questions about the same
actions, other languages) is recorded once per destination, and the bar is
every pick right. Until a destination's recordings clear it, a paid action
the chat picks asks even within the budget (`chat.PICK_MEASURED`, empty
until the user records; pinned here to the recordings).

Each transcript is `tests/fixtures/pick/<destination slug>.json`: the
destination, and per phrasing the words typed, the action expected, the one
completion as the provider returned it, and the action it came to. The
offline test replays each completion through `chat.pick` itself. The test
that records is opt-in (`SAMT_RECORD=1`) and the only one here that may call
a model: one call per phrasing.
"""

import json
import os
from pathlib import Path

import pytest

from samt import chat, env, measure, providers
from samt.cli import transcript_secrets
from samt.proposer import MODEL, MODEL_ENV, Recording, Replaying, make_client
from samt.trust import Destination

from .test_golden import TESTS

FIXTURES = TESTS / "fixtures" / "pick"
RECORD_PICKS = "SAMT_RECORD=1 uv run pytest tests/golden -k test_record_picks -s"
RECORD_PICKS_POWERSHELL = "$env:SAMT_RECORD='1'; uv run pytest tests/golden -k test_record_picks -s; Remove-Item Env:SAMT_RECORD"


def transcripts() -> list[Path]:
    return sorted(FIXTURES.glob("*.json")) if FIXTURES.exists() else []


def destination_of(fixture: dict) -> Destination:
    return Destination(provider=fixture["provider"], model=fixture["model"], base_url=fixture["base_url"])


def all_right(fixture: dict) -> bool:
    return all(each["got"] == each["expected"] for each in fixture["picks"])


@pytest.mark.skipif(not transcripts(), reason=f"not yet recorded; run: {RECORD_PICKS}")
def test_the_recorded_picks_replay_to_what_was_recorded_over_the_whole_set():
    """Every recording replayed through `chat.pick`: the same action comes
    back from the same completion, the phrasings are today's `PHRASINGS` in
    order (a changed set is a re-recording), and the request the pick builds
    is still the fixed prompt beside the typed words."""
    for path in transcripts():
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert path.stem == measure.slug(destination_of(fixture))
        assert [(each["typed"], each["expected"]) for each in fixture["picks"]] == list(chat.PHRASINGS), path.name
        assert fixture["system"] == chat.PICK_SYSTEM, path.name
        for each in fixture["picks"]:
            replayed = chat.pick(each["typed"], client=Replaying([each["completion"]]), model=fixture["model"])
            assert replayed.action == each["got"], (path.name, each["typed"])


def test_the_measured_picks_are_the_destinations_whose_recordings_are_every_one_right():
    """`PICK_MEASURED` holds a destination exactly when its recording is
    every pick right: a hand edit that lets an unmeasured model's pick spend
    within the budget fails here."""
    cleared = set()
    for path in transcripts():
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if all_right(fixture):
            cleared.add(path.stem)
    assert set(chat.PICK_MEASURED) == cleared


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money ({len(chat.PHRASINGS)} pick calls). Run: {RECORD_PICKS}",
)
def test_record_picks(monkeypatch):
    """Not a test of behaviour: the sanctioned live run of the pick over
    `PHRASINGS`, one call each through `chat.pick` as the window makes it,
    each pick printed beside the action expected. The key is found the way
    `samt .` finds it: the shell, else this repository's `.env`. The model is
    `SAMT_MODEL`, else the measured default. A transcript already recorded
    for this destination is replaced. When every pick is right, the line at
    the end names the slug to add to `chat.PICK_MEASURED`."""
    root = TESTS.parent
    for name in env.apply(root)[0]:
        monkeypatch.setenv(name, os.environ.pop(name))
    model = os.environ.get(MODEL_ENV) or MODEL
    selection = providers.select()
    assert selection.problem is None, selection.problem
    destination = Destination(provider=selection.provider.name, model=model, base_url=selection.base_url or "")
    secrets = transcript_secrets(selection)
    print(f"\nasks {model} on {selection.provider.name} ({selection.base_url}): {len(chat.PHRASINGS)} calls, "
          f"each at most {chat.PICK_MAX_TOKENS} tokens back")
    sdk = make_client()
    picks = []
    total = 0.0
    for typed, expected in chat.PHRASINGS:
        recording = Recording(sdk)
        got = chat.pick(typed, client=recording, model=model)
        assert len(recording.kept) == 1, got.error
        total += got.cost or 0.0
        picks.append({"typed": typed, "expected": expected, "got": got.action, "completion": recording.kept[0]})
        print(f"  {'ok ' if got.action == expected else 'NO '} {typed!r}: expected {expected}, got {got.action}")
    payload = json.dumps(
        {
            "provider": destination.provider,
            "model": model,
            "base_url": destination.base_url,
            "system": chat.PICK_SYSTEM,
            "picks": picks,
        },
        indent=2,
        ensure_ascii=False,
    ) + "\n"
    assert "sk-or" not in payload and not any(secret and secret in payload for secret in secrets)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    where = FIXTURES / f"{measure.slug(destination)}.json"
    where.write_bytes(payload.encode("utf-8"))
    right = sum(1 for each in picks if each["got"] == each["expected"])
    print(f"\n{right} of {len(picks)} right; total cost {total}; written to {where}")
    if right == len(picks):
        print(f"every pick right: add {measure.slug(destination)!r} to chat.PICK_MEASURED")
