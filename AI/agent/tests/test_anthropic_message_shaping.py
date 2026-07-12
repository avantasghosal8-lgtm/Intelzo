"""Offline tests for `workflow_adapters.shape_anthropic_messages` — the
guard against Claude's trailing-assistant prefill semantics (a history
ending in an assistant turn can validly complete to *empty*, which crashed
a live call into dead air on 2026-07-12)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from workflow_adapters import shape_anthropic_messages  # noqa: E402


def test_empty_history_gets_a_user_turn():
    shaped = shape_anthropic_messages([])
    assert shaped[0]["role"] == "user"
    assert len(shaped) == 1


def test_assistant_greeting_only_gets_bracketed():
    # The exact live-failure shape: engine opening runs right after the
    # greeting was appended to history.
    shaped = shape_anthropic_messages([{"role": "assistant", "content": "Hi, thanks for calling!"}])
    assert shaped[0]["role"] == "user"
    assert shaped[-1]["role"] == "user"
    assert shaped[1] == {"role": "assistant", "content": "Hi, thanks for calling!"}


def test_wellformed_history_is_untouched():
    msgs = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
        {"role": "user", "content": "book a class"},
    ]
    assert shape_anthropic_messages(msgs) == msgs


def test_original_list_is_not_mutated():
    msgs = [{"role": "assistant", "content": "greeting"}]
    shape_anthropic_messages(msgs)
    assert msgs == [{"role": "assistant", "content": "greeting"}]
