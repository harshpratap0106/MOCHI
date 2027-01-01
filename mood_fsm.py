"""Finite State Machine (FSM), silent Mood Engine, Pet Care stats, and Focus Streak tracker for Mochi."""

from __future__ import annotations

import datetime
from enum import Enum
import random
import time
from typing import Any


class PetState(str, Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    FLYING = "FLYING"
    SLEEPING = "SLEEPING"
    HIDDEN_FULLSCREEN = "HIDDEN_FULLSCREEN"


MOOD_BEHAVIORS: dict[str, list[str]] = {
    "happy": ["stretch", "fly", "spin", "hop", "walk_taskbar"],
    "sleepy": ["stretch", "blink_slow", "sneeze"],
    "curious": ["curious_tilt", "hop", "sneeze", "fly", "walk_taskbar"],
    "mischievous": ["spin", "fall", "hop", "fly"],
    "excited": ["fly", "spin", "hop", "stretch"],
    "calm": ["stretch", "blink_slow", "walk_taskbar"],
}


class MoodAndCareEngine:
    """Manages Mochi's strict FSM state, silent organic moods, pet care stats, and focus streak."""

    def __init__(self, memory: dict[str, Any]) -> None:
        self.state = PetState.IDLE
        self.mood = "happy"
        self.memory = memory
        self.next_mood_shift = time.time() + random.uniform(42.0, 78.0)
        self.next_random_action = time.time() + random.uniform(14.0, 24.0)

        # Study/coding streak tracking (opt-in when Study Mode is active)
        self.focus_streak_start: float = 0.0
        self.last_streak_remind_min: int = 0

        stats = self.memory.setdefault("pet_stats", {"energy": 90, "happiness": 92})
        self.energy = int(stats.get("energy", 90))
        self.happiness = int(stats.get("happiness", 92))
        now = time.time()
        self.last_interaction_at = now
        self._last_care_decay_at = now
        self._decay_step = 0

    def set_state(self, new_state: PetState) -> None:
        self.state = new_state

    def adjust_care(self, d_energy: int = 0, d_happiness: int = 0) -> None:
        self.energy = max(5, min(100, self.energy + d_energy))
        self.happiness = max(5, min(100, self.happiness + d_happiness))
        if d_happiness > 0:
            self.last_interaction_at = time.time()
        self.memory["pet_stats"] = {"energy": self.energy, "happiness": self.happiness}

    def tick_care_decay(self, now: float, is_sleeping: bool = False, busy: bool = False) -> bool:
        """Gradually decay Happiness when idle/ignored and balance Energy over time."""
        if now - self._last_care_decay_at < 20.0:
            return False
        self._last_care_decay_at = now
        self._decay_step += 1
        old_pair = (self.energy, self.happiness)

        if is_sleeping:
            self.adjust_care(d_energy=+2)
        elif not busy:
            idle_sec = now - self.last_interaction_at
            if idle_sec >= 20.0:
                drop_h = -2 if idle_sec >= 120.0 else -1
                self.adjust_care(d_happiness=drop_h)
            if self._decay_step % 2 == 0:
                self.adjust_care(d_energy=-1)

        return (self.energy, self.happiness) != old_pair

    def maybe_shift_mood(self, now: float) -> str:
        if now >= self.next_mood_shift:
            hr = datetime.datetime.now().hour
            if self.energy < 30 or hr >= 22 or hr < 6:
                pool = ["sleepy", "calm", "curious"]
            elif self.happiness > 85:
                pool = ["happy", "excited", "curious", "mischievous", "calm"]
            else:
                pool = ["happy", "curious", "mischievous", "calm", "sleepy"]
            self.mood = random.choice(pool)
            self.next_mood_shift = now + random.uniform(42.0, 78.0)
        return self.mood

    def pick_autonomous_action(self, now: float) -> str:
        self.maybe_shift_mood(now)
        act = random.choice(MOOD_BEHAVIORS.get(self.mood, ["stretch", "sneeze", "spin"]))
        delay_range = (11.0, 19.0) if self.mood == "excited" else (18.0, 30.0)
        self.next_random_action = now + random.uniform(*delay_range)
        return act

    def update_coding_streak(self, active_title: str, studying_mode: bool, now: float) -> bool:
        """Return True when the user hits a 45-minute continuous coding/study streak."""
        if not studying_mode:
            self.focus_streak_start = 0.0
            self.last_streak_remind_min = 0
            return False
        ide_keywords = ("visual studio code", "antigravity", "pycharm", "intellij", "turbo c", "notepad", "word", "pdf", "coursera", "leetcode", "github")
        low = active_title.lower()
        if any(k in low for k in ide_keywords):
            if self.focus_streak_start == 0.0:
                self.focus_streak_start = now
                self.last_streak_remind_min = 0
            elapsed_min = int((now - self.focus_streak_start) // 60)
            if elapsed_min >= 45 and (elapsed_min - self.last_streak_remind_min) >= 45:
                self.last_streak_remind_min = elapsed_min
                return True
        return False
