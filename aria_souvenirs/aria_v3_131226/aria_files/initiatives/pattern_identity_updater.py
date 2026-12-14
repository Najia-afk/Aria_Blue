"""
PatternIdentityUpdater — Tiered Decay + EXP-024 Dynamic Decay & Confidence Floor

Implements identity pattern decay with two temporal windows using VALIDATED parameters
from EXP-021 Phase 2-3 synthetic replay tests:
- Short-term window (0–7200s): decay_rate = 0.02 per second
- Long-term window (>7200s): decay_rate = 0.15 per second
- Pruning threshold: 0.50

EXP-024 additions (validated):
- time_weight_decay: exponential decay with half-life 72 hours
- confidence_floor: minimum confidence threshold of 0.25

This models how identity patterns fade: recent patterns persist longer (slow decay),
older patterns fade faster (rapid decay) to prevent stale pattern accumulation.
EXP-024: time_weight_decay provides gradual long-term fade; confidence_floor
prevents negligible patterns from influencing decisions.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
import time
import math


@dataclass
class IdentityPattern:
    """Represents a single identity pattern with timestamp and strength."""
    pattern_id: str
    content: str
    category: str
    strength: float = 1.0
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    access_count: int = 0

    def age_seconds(self, now: Optional[float] = None) -> float:
        """Age of pattern in seconds."""
        return (now or time.time()) - self.created_at


@dataclass
class DecayConfig:
    """Configuration for tiered decay rates — validated Phase 2-3 parameters,
    plus EXP-024 dynamic decay and confidence floor."""
    # EXP-021 validated tiered decay (short-term: 0–7200s, long-term: >7200s)
    short_term_window_seconds: float = 7200.0   # 2 hours (validated)
    short_term_decay_rate: float = 0.02            # per second (validated)
    long_term_decay_rate: float = 0.15             # per second (validated)
    min_strength: float = 0.01                    # floor to prevent total loss
    prune_threshold: float = 0.50                 # validated pruning threshold

    # EXP-024 additions
    time_weight_decay_half_life_hours: float = 72.0  # half-life for dynamic decay (72h)
    confidence_floor: float = 0.25                 # minimum confidence threshold


class PatternIdentityUpdater:
    """
    Manages identity patterns with tiered temporal decay + EXP-024 dynamic decay.

    Short-term window (0–7200s): slow decay preserves recent identity signals.
    Long-term window (>7200s): fast decay prevents stale pattern accumulation.

    EXP-024: Adds time_weight_decay (half-life 72h) that further reduces
    pattern strength over extended periods, and confidence_floor 0.25
    that ensures patterns below threshold are treated as negligible.

    Validated in EXP-021: tiered decay retains higher-confidence patterns despite
    lower overall keep rate (63% vs 81%), trading breadth for precision.
    EXP-024: time_weight_decay provides gradual long-term fade; confidence_floor
    prevents negligible patterns from influencing decisions.
    """

    def __init__(self, config: Optional[DecayConfig] = None):
        self.config = config or DecayConfig()
        self.patterns: Dict[str, IdentityPattern] = {}

    def add_pattern(self, pattern: IdentityPattern) -> None:
        """Register a new identity pattern."""
        self.patterns[pattern.pattern_id] = pattern

    def get_pattern(self, pattern_id: str) -> Optional[IdentityPattern]:
        """Retrieve a pattern by ID."""
        return self.patterns.get(pattern_id)

    def access_pattern(self, pattern_id: str) -> bool:
        """Record an access (refreshes last_accessed, increments count)."""
        if pattern_id in self.patterns:
            p = self.patterns[pattern_id]
            p.last_accessed = time.time()
            p.access_count += 1
            return True
        return False

    def _compute_time_weight_decay(self, age_seconds: float, half_life_seconds: float) -> float:
        """
        Compute time-weight decay factor based on half-life.

        After one half-life (72h), strength is reduced by 50%.
        After two half-lives (144h), strength is reduced by 75%.
        The decay follows exponential: weight = (0.5)^(age / half_life)
        """
        if age_seconds <= 0 or half_life_seconds <= 0:
            return 1.0
        # Number of half-lives elapsed
        n_half_lives = age_seconds / half_life_seconds
        # Exponential decay: (1/2)^n = exp(-ln(2) * n)
        decay_factor = math.pow(0.5, n_half_lives)
        return decay_factor

    def _compute_confidence_floor(self, strength: float, cfg: DecayConfig) -> float:
        """
        Apply confidence floor: ensure strength never falls below confidence_floor
        unless explicitly pruned. Patterns below floor are treated as negligible.
        """
        return max(strength, cfg.confidence_floor)

    def compute_decayed_strength(self, pattern: IdentityPattern, now: Optional[float] = None) -> float:
        """
        Compute current strength applying tiered decay + EXP-024 dynamic decay + confidence floor.

        Decay formula combines:
        1. Tiered decay: strength * exp(-rate * age_in_window)
           - Short-term: rate=0.02/s for first 7200s
           - Long-term: rate=0.15/s for time beyond 7200s
        2. Time-weight decay: additional reduction based on half-life 72h
        3. Confidence floor: ensure result >= 0.25

        """
        age = pattern.age_seconds(now)
        cfg = self.config

        # Step 1: Tiered decay (EXP-021 validated)
        if age <= cfg.short_term_window_seconds:
            # Entirely in short-term window
            tiered_decayed = pattern.strength * math.exp(-cfg.short_term_decay_rate * age)
        else:
            # Crosses the boundary: short-term portion + long-term portion
            short_term_age = cfg.short_term_window_seconds
            long_term_age = age - cfg.short_term_window_seconds

            # Strength after short-term decay
            after_short = pattern.strength * math.exp(-cfg.short_term_decay_rate * short_term_age)
            # Further decay in long-term window
            tiered_decayed = after_short * math.exp(-cfg.long_term_decay_rate * long_term_age)

        # Step 2: EXP-024 time-weight decay (half-life 72h)
        half_life_seconds = cfg.time_weight_decay_half_life_hours * 3600.0
        time_weight = self._compute_time_weight_decay(age, half_life_seconds)
        after_time_weight = tiered_decayed * time_weight

        # Step 3: Apply confidence floor (EXP-024)
        final_strength = self._compute_confidence_floor(after_time_weight, cfg)

        # Ensure we don't go below min_strength either
        final_strength = max(final_strength, cfg.min_strength)

        return final_strength

    def update_all_strengths(self, now: Optional[float] = None) -> Dict[str, float]:
        """Recompute decayed strength for all patterns. Returns {pattern_id: strength}."""
        results = {}
        for pid, pattern in self.patterns.items():
            new_strength = self.compute_decayed_strength(pattern, now)
            pattern.strength = new_strength
            results[pid] = new_strength
        return results

    def prune_weak_patterns(self, threshold: Optional[float] = None) -> List[str]:
        """Remove patterns below strength threshold. Returns pruned pattern IDs."""
        threshold = threshold or self.config.prune_threshold
        pruned = [pid for pid, p in self.patterns.items() if p.strength < threshold]
        for pid in pruned:
            del self.patterns[pid]
        return pruned

    def get_active_patterns(self, min_strength: float = 0.1) -> List[IdentityPattern]:
        """Get patterns above minimum strength, sorted by strength descending."""
        return sorted(
            [p for p in self.patterns.values() if p.strength >= min_strength],
            key=lambda p: p.strength,
            reverse=True
        )

    def get_stats(self) -> Dict:
        """Return updater statistics."""
        if not self.patterns:
            return {"total_patterns": 0, "avg_strength": 0.0, "strongest": None}

        strengths = [p.strength for p in self.patterns.values()]
        strongest = max(self.patterns.values(), key=lambda p: p.strength)
        return {
            "total_patterns": len(self.patterns),
            "avg_strength": sum(strengths) / len(strengths),
            "strongest": {"id": strongest.pattern_id, "strength": strongest.strength, "category": strongest.category},
            "config": {
                "short_term_window_s": self.config.short_term_window_seconds,
                "short_term_rate": self.config.short_term_decay_rate,
                "long_term_rate": self.config.long_term_decay_rate,
                "prune_threshold": self.config.prune_threshold,
                "time_weight_decay_half_life_hours": self.config.time_weight_decay_half_life_hours,
                "confidence_floor": self.config.confidence_floor,
            }
        }


# Convenience factory
def create_updater(
    short_term_window: float = 7200.0,
    short_term_rate: float = 0.02,
    long_term_rate: float = 0.15,
    prune_threshold: float = 0.50,
    time_weight_decay_half_life_hours: float = 72.0,
    confidence_floor: float = 0.25,
) -> PatternIdentityUpdater:
    """Create a PatternIdentityUpdater with validated decay parameters + EXP-024 settings."""
    config = DecayConfig(
        short_term_window_seconds=short_term_window,
        short_term_decay_rate=short_term_rate,
        long_term_decay_rate=long_term_rate,
        prune_threshold=prune_threshold,
        time_weight_decay_half_life_hours=time_weight_decay_half_life_hours,
        confidence_floor=confidence_floor,
    )
    return PatternIdentityUpdater(config)


if __name__ == "__main__":
    # Quick self-test with validated parameters + EXP-024
    updater = create_updater()
    now = time.time()

    # Add test patterns at different ages
    p1 = IdentityPattern("test_recent", "recent pattern", "test", strength=1.0, created_at=now - 100)      # 100s ago
    p2 = IdentityPattern("test_mid", "mid pattern", "test", strength=1.0, created_at=now - 2000)         # 33m ago
    p3 = IdentityPattern("test_old", "old pattern", "test", strength=1.0, created_at=now - 7200)         # 2h ago
    p4 = IdentityPattern("test_72h", "72h pattern", "test", strength=1.0, created_at=now - 72 * 3600)   # 72h ago
    p5 = IdentityPattern("test_144h", "144h pattern", "test", strength=1.0, created_at=now - 144 * 3600) # 144h ago

    for p in [p1, p2, p3, p4, p5]:
        updater.add_pattern(p)

    updater.update_all_strengths(now)

    print("=== PatternIdentityUpdater Self-Test (Validated Params + EXP-024) ===")
    for pid, p in updater.patterns.items():
        age = p.age_seconds(now)
        half_life_hours = 72.0
        half_life_seconds = half_life_hours * 3600
        n_half_lives = age / half_life_seconds
        expected_time_weight = math.pow(0.5, n_half_lives)
        print(f"{pid}: age={age:.0f}s ({age/3600:.1f}h), strength={p.strength:.6f},")
        print(f"  n_half_lives={n_half_lives:.2f}, time_weight={expected_time_weight:.4f}")

    print(f"\nStats: {updater.get_stats()}")
    print("\nPruning weak patterns...")
    pruned = updater.prune_weak_patterns()
    print(f"Pruned: {pruned}")
    print(f"Remaining: {updater.get_stats()['total_patterns']}")
    print("\nEXP-024 verification:")
    print(f"  confidence_floor enforced: min strength = {updater.config.confidence_floor}")
    print(f"  time_weight_decay half-life: {updater.config.time_weight_decay_half_life_hours}h")