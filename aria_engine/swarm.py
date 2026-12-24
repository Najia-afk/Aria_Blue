"""
Swarm Orchestrator — Emergent collective intelligence engine.

Unlike Roundtable (structured rounds + central synthesizer), Swarm uses:
- Pheromone-weighted voting instead of a single synthesizer
- Stigmergy: agents share state via a "trail" — each agent reads all
  prior contributions and reinforces or diverges
- Iterative convergence: rounds continue until consensus threshold is met
  or max iterations reached
- No fixed roles — any agent can lead, follow, or dissent

Topology: fully-connected mesh (every agent sees every other agent's output).
"""
import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select, func, and_, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from db.models import EngineChatSession, EngineChatMessage, EngineAgentState

from aria_engine.agent_pool import AgentPool
from aria_engine.config import EngineConfig
from aria_engine.exceptions import EngineError
from aria_engine.routing import EngineRouter

logger = logging.getLogger("aria.engine.swarm")

# Defaults
DEFAULT_MAX_ITERATIONS = 5
DEFAULT_CONSENSUS_THRESHOLD = 0.7  # 70% agreement → converged
DEFAULT_AGENT_TIMEOUT = EngineConfig.limits.default_agent_timeout
DEFAULT_TOTAL_TIMEOUT = EngineConfig.limits.swarm_total_timeout
MIN_AGENTS = 2
MAX_AGENTS = 12
CONSENSUS_MAX_TRAIL_CHARS = 12_000
CONSENSUS_CHUNK_CHARS = 8_000
MAX_TRAIL_VOTES = 40
COLD_START_SCORE = EngineConfig.limits.cold_start_score

NO_VOTE = "none"  # no tag, two tags that contradict each other, or no answer at all
# "extend" is "agree, and more" in the words of the prompt. "disagree" and "pivot" turn against
# the current direction: all of them together still agree on nothing.
AGREEING_VOTES = ("agree", "extend")
# A tag in brackets anywhere, or on a line of its own.
_VOTE_TAG = re.compile(
    r"\[\s*vote\s*:\s*(agree|disagree|extend|pivot)\s*\]"
    r"|^[-#>\s]*vote\s*:\s*(agree|disagree|extend|pivot)\s*\.?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_CONFIDENCE_TAG = re.compile(
    r"\[\s*confidence\s*:\s*([\d.]+)\s*\]|^[-#>\s]*confidence\s*:\s*([\d.]+)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass
class SwarmVote:
    """A single agent's contribution + vote in a swarm iteration."""
    agent_id: str
    iteration: int
    content: str
    vote: str          # "agree" | "disagree" | "extend" | "pivot" | "none"
    confidence: float  # 0.0 – 1.0
    duration_ms: int
    failed: bool = False  # no answer: content says why, and is nobody's opinion
    tokens: int = 0       # 0: not known
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


@dataclass
class SwarmResult:
    """Complete result of a swarm decision."""
    session_id: str
    topic: str
    participants: list[str]
    iterations: int
    votes: list[SwarmVote]
    consensus: str          # Final merged output
    consensus_score: float  # 0.0 – 1.0 (how converged)
    converged: bool         # True if consensus_threshold was met
    total_duration_ms: int
    chunked_mode: bool = False
    chunk_count: int = 0
    chunk_notice: str | None = None
    chunk_kind: str | None = None
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def vote_count(self) -> int:
        return len(self.votes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "topic": self.topic,
            "participants": self.participants,
            "iterations": self.iterations,
            "vote_count": self.vote_count,
            "consensus": self.consensus,
            "consensus_score": round(self.consensus_score, 3),
            "converged": self.converged,
            "total_duration_ms": self.total_duration_ms,
            "chunked_mode": self.chunked_mode,
            "chunk_count": self.chunk_count,
            "chunk_notice": self.chunk_notice,
            "chunk_kind": self.chunk_kind,
            "created_at": self.created_at.isoformat(),
            "votes": [
                {
                    "agent_id": v.agent_id,
                    "iteration": v.iteration,
                    "content": (
                        v.content[:200] + "..."
                        if len(v.content) > 200
                        else v.content
                    ),
                    "vote": v.vote,
                    "confidence": round(v.confidence, 3),
                    "duration_ms": v.duration_ms,
                }
                for v in self.votes
            ],
        }


class SwarmOrchestrator:
    """
    Emergent collective intelligence via pheromone-weighted voting.

    Unlike Roundtable's structured rounds, Swarm iterates until
    agents converge on a consensus or max_iterations is reached.

    Usage:
        swarm = SwarmOrchestrator(db_engine, agent_pool, router)
        result = await swarm.execute(
            topic="Should we refactor the auth module?",
            agent_ids=["analyst", "devops", "main"],
        )
        print(result.consensus, result.consensus_score)
    """

    def __init__(
        self,
        db_engine: AsyncEngine,
        agent_pool: AgentPool,
        router: EngineRouter,
    ):
        self._db_engine = db_engine
        self._pool = agent_pool
        self._router = router
        self._async_session = async_sessionmaker(
            db_engine, expire_on_commit=False,
        )

    async def execute(
        self,
        topic: str,
        agent_ids: list[str],
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
        consensus_threshold: float = DEFAULT_CONSENSUS_THRESHOLD,
        agent_timeout: int = DEFAULT_AGENT_TIMEOUT,
        total_timeout: int = DEFAULT_TOTAL_TIMEOUT,
        on_vote: Any = None,  # Optional async callback(SwarmVote)
    ) -> SwarmResult:
        """
        Execute a swarm decision process.

        Args:
            topic: The question/decision to process.
            agent_ids: Agent IDs to participate (min 2).
            max_iterations: Maximum voting rounds.
            consensus_threshold: Agreement level to stop early (0.0 – 1.0).
            agent_timeout: Seconds per agent per iteration.
            total_timeout: Max total seconds.
            on_vote: Optional async callback for each vote (for streaming).

        Returns:
            SwarmResult with consensus and convergence info.
        """
        if len(agent_ids) < MIN_AGENTS:
            raise EngineError(
                f"Swarm requires at least {MIN_AGENTS} participants"
            )
        if len(agent_ids) > MAX_AGENTS:
            raise EngineError(
                f"Swarm limited to {MAX_AGENTS} participants"
            )

        start = time.monotonic()
        session_id = str(uuid4())

        await self._create_session(session_id, topic, agent_ids)

        logger.info(
            "Swarm started: '%s' with %s (max %d iterations, threshold=%.2f)",
            topic[:80], agent_ids, max_iterations, consensus_threshold,
        )

        all_votes: list[SwarmVote] = []
        consensus_score = 0.0
        converged = False

        for iteration in range(1, max_iterations + 1):
            elapsed = time.monotonic() - start
            if elapsed > total_timeout:
                logger.warning(
                    "Swarm total timeout after iteration %d (%.0fs)",
                    iteration - 1, elapsed,
                )
                break

            remaining = total_timeout - elapsed
            round_timeout = min(
                agent_timeout * len(agent_ids), remaining,
            )

            # Get pheromone scores for weighted influence
            pheromone_weights = await self._get_pheromone_weights(agent_ids)

            iteration_votes = await self._run_iteration(
                session_id=session_id,
                topic=topic,
                agent_ids=agent_ids,
                iteration=iteration,
                prior_votes=all_votes,
                pheromone_weights=pheromone_weights,
                agent_timeout=agent_timeout,
                round_timeout=round_timeout,
                on_vote=on_vote,
            )
            all_votes.extend(iteration_votes)

            # Calculate consensus from this iteration
            consensus_score = self._calculate_consensus(
                iteration_votes, len(agent_ids),
            )

            logger.info(
                "Swarm iteration %d: %d votes, consensus=%.3f",
                iteration, len(iteration_votes), consensus_score,
            )

            if consensus_score >= consensus_threshold:
                converged = True
                logger.info(
                    "Swarm converged at iteration %d (score=%.3f >= %.3f)",
                    iteration, consensus_score, consensus_threshold,
                )
                break

        # Build consensus from pheromone-weighted votes
        elapsed_before_consensus = time.monotonic() - start
        if elapsed_before_consensus < total_timeout:
            consensus, consensus_chunk_meta = await self._build_consensus(
                session_id=session_id,
                topic=topic,
                votes=all_votes,
                pheromone_weights=await self._get_pheromone_weights(agent_ids),
                timeout=min(agent_timeout * 2, total_timeout - elapsed_before_consensus),
            )
        else:
            consensus = self._fallback_consensus(all_votes)
            consensus_chunk_meta = None

        total_ms = int((time.monotonic() - start) * 1000)
        iterations_completed = max(
            (v.iteration for v in all_votes), default=0
        )

        result = SwarmResult(
            session_id=session_id,
            topic=topic,
            participants=agent_ids,
            iterations=iterations_completed,
            votes=all_votes,
            consensus=consensus,
            consensus_score=consensus_score,
            converged=converged,
            total_duration_ms=total_ms,
            chunked_mode=bool(consensus_chunk_meta),
            chunk_count=(
                int(consensus_chunk_meta.get("chunk_count", 0))
                if consensus_chunk_meta
                else 0
            ),
            chunk_notice=(
                consensus_chunk_meta.get("notice")
                if consensus_chunk_meta
                else None
            ),
            chunk_kind=(
                consensus_chunk_meta.get("kind")
                if consensus_chunk_meta
                else None
            ),
        )

        # Persist consensus
        consensus_meta = {
            "agent_id": "swarm",
            "consensus_score": consensus_score,
            "converged": converged,
            "iterations": iterations_completed,
            "vote_count": len(all_votes),
            "total_duration_ms": total_ms,
        }
        if consensus_chunk_meta:
            consensus_meta.update(
                {
                    "chunked_mode": True,
                    "chunk_count": int(consensus_chunk_meta.get("chunk_count", 0)),
                    "chunk_notice": consensus_chunk_meta.get("notice"),
                    "chunk_kind": consensus_chunk_meta.get("kind"),
                }
            )
        await self._persist_message(
            session_id,
            "swarm",
            consensus,
            "consensus",
            metadata=consensus_meta,
        )

        # Update pheromone scores — credit agents who voted, whatever they voted
        for agent_id in agent_ids:
            agent_votes = [v for v in all_votes if v.agent_id == agent_id]
            if agent_votes:
                cast = sum(1 for v in agent_votes if v.vote != NO_VOTE)
                avg_ms = sum(v.duration_ms for v in agent_votes) // len(agent_votes)
                spent = [v.tokens for v in agent_votes if v.tokens]
                await self._router.update_scores(
                    agent_id=agent_id,
                    success=cast * 2 > len(agent_votes),
                    duration_ms=avg_ms,
                    tokens=sum(spent) // len(spent) if spent else None,
                )

        logger.info(
            "Swarm complete: %d votes, %d iterations, consensus=%.3f, converged=%s, %.1fs",
            len(all_votes), iterations_completed, consensus_score,
            converged, total_ms / 1000,
        )

        return result

    async def _run_iteration(
        self,
        session_id: str,
        topic: str,
        agent_ids: list[str],
        iteration: int,
        prior_votes: list[SwarmVote],
        pheromone_weights: dict[str, float],
        agent_timeout: int,
        round_timeout: float,
        on_vote: Any = None,
    ) -> list[SwarmVote]:
        """Run one swarm iteration — all agents vote in parallel."""
        trail = self._build_trail(prior_votes, pheromone_weights)
        prompt = self._build_iteration_prompt(
            topic, iteration, trail, len(agent_ids)
        )

        # Collect results INSIDE each task so a single agent failure never
        # discards votes from agents that already completed, while keeping a
        # hard cap around the full task (model call + persistence).
        votes: list[SwarmVote | None] = [None] * len(agent_ids)

        async with asyncio.TaskGroup() as tg:
            for i, agent_id in enumerate(agent_ids):
                async def _collect(
                    idx: int = i, aid: str = agent_id,
                ) -> None:
                    try:
                        vote = await asyncio.wait_for(
                            self._get_agent_vote(
                                session_id=session_id,
                                agent_id=aid,
                                prompt=prompt,
                                iteration=iteration,
                                timeout=min(agent_timeout, round_timeout),
                            ),
                            timeout=round_timeout,
                        )
                        votes[idx] = vote
                    except asyncio.TimeoutError:
                        logger.warning(
                            "Agent %s timed out in swarm iteration %d after %.2fs",
                            aid, iteration, round_timeout,
                        )
                    except Exception as e:
                        logger.warning(
                            "Agent %s vote error in iteration %d: %s",
                            aid, iteration, e,
                        )

                tg.create_task(
                    _collect(),
                    name=f"swarm-{iteration}-{agent_id}",
                )

        ordered_votes = [v for v in votes if v is not None]
        if on_vote is not None:
            for vote in ordered_votes:
                try:
                    await on_vote(vote)
                except Exception:
                    logger.exception("on_vote callback failed for agent")

        return ordered_votes

    async def _get_agent_vote(
        self,
        session_id: str,
        agent_id: str,
        prompt: str,
        iteration: int,
        timeout: int,
    ) -> SwarmVote:
        """Get a single agent's vote for this iteration."""
        start = time.monotonic()
        failed, tokens = False, 0

        try:
            response = await asyncio.wait_for(
                self._pool.process_with_agent(
                    agent_id=agent_id,
                    message=prompt,
                    session_id=session_id,
                ),
                timeout=timeout,
            )
            if isinstance(response, dict):
                content = response.get("content") or ""
                tokens = (response.get("input_tokens") or 0) + (response.get("output_tokens") or 0)
            else:
                content = str(response)
            failed = not content.strip()
        except asyncio.TimeoutError:
            failed = True
            content = f"[{agent_id} timed out after {timeout}s]"
        except Exception as e:
            failed = True
            content = f"[{agent_id} error: {e}]"
            logger.warning(
                "Agent %s failed in swarm iteration %d: %s",
                agent_id, iteration, e,
            )

        duration_ms = int((time.monotonic() - start) * 1000)

        vote_type, confidence = (NO_VOTE, 0.0) if failed else self._parse_vote(content)

        vote = SwarmVote(
            agent_id=agent_id,
            iteration=iteration,
            content=content,
            vote=vote_type,
            confidence=confidence,
            duration_ms=duration_ms,
            failed=failed,
            tokens=tokens,
        )

        await self._persist_message(
            session_id, agent_id, content, f"swarm-{iteration}",
            metadata={
                "iteration": iteration,
                "vote": vote_type,
                "confidence": confidence,
                "duration_ms": duration_ms,
                **({"failed": True} if failed else {}),
            },
        )

        return vote

    def _parse_vote(self, content: str) -> tuple[str, float]:
        """
        Parse vote direction and confidence from agent response.

        Agents are prompted to include [VOTE: agree|disagree|extend|pivot]
        and [CONFIDENCE: 0.0-1.0] in their response. Case, spaces and markdown
        do not matter. Without one clear vote tag the vote is "none": what an
        agent thinks is never guessed from its prose.
        """
        plain = re.sub(r"[*_`\\]", "", content)

        cast = {(m.group(1) or m.group(2)).lower() for m in _VOTE_TAG.finditer(plain)}
        if len(cast) != 1:
            return NO_VOTE, 0.0

        confidence = 0.5
        conf_match = _CONFIDENCE_TAG.search(plain)
        if conf_match:
            try:
                confidence = min(1.0, float(conf_match.group(1) or conf_match.group(2)))
            except ValueError:
                pass

        return cast.pop(), round(confidence, 3)

    def _calculate_consensus(
        self, votes: list[SwarmVote], participants: int | None = None,
    ) -> float:
        """
        Calculate consensus score from an iteration's votes.

        60% is the share of the participants who agree, 40% their average
        confidence. A participant without a vote counts in the share like one
        who does not agree. Without a majority the score is at most the share,
        so one confident voice is no consensus.
        """
        total = max(participants or 0, len(votes))
        agreeing = [v.confidence for v in votes if v.vote in AGREEING_VOTES]
        if not agreeing:
            return 0.0

        share = len(agreeing) / total
        score = share * 0.6 + sum(agreeing) / len(agreeing) * 0.4
        return score if len(agreeing) * 2 > total else min(score, share)

    def _build_trail(
        self,
        votes: list[SwarmVote],
        pheromone_weights: dict[str, float],
    ) -> str:
        """
        Build the stigmergy trail — prior contributions weighted by
        pheromone scores. Higher-scored agents' contributions appear
        more prominently. A failed call left no contribution.
        """
        votes = [v for v in votes if not v.failed]
        if not votes:
            return "(No prior swarm activity)"

        # Sort by pheromone weight (strongest trail first)
        weighted_votes = sorted(
            votes,
            key=lambda v: pheromone_weights.get(v.agent_id, 0.5),
            reverse=True,
        )

        if len(weighted_votes) > MAX_TRAIL_VOTES:
            weighted_votes = weighted_votes[:MAX_TRAIL_VOTES]

        lines = []
        for v in weighted_votes:
            weight = pheromone_weights.get(v.agent_id, 0.5)
            marker = "★" if weight > 0.7 else "●" if weight > 0.4 else "○"
            truncated = v.content[:300] if len(v.content) > 300 else v.content
            lines.append(
                f"{marker} [{v.agent_id} iter-{v.iteration} "
                f"vote={v.vote} conf={v.confidence:.2f}]: {truncated}"
            )

        return "\n\n".join(lines)

    def _build_iteration_prompt(
        self,
        topic: str,
        iteration: int,
        trail: str,
        participant_count: int,
    ) -> str:
        """Build the prompt for a swarm iteration."""
        if iteration == 1:
            phase = "EXPLORE — Share your initial position"
        elif iteration <= 3:
            phase = "CONVERGE — Read the trail. Reinforce what works, challenge what doesn't"
        else:
            phase = "FINALIZE — Build final consensus. Minimize dissent"

        return (
            f"SWARM DECISION (Iteration {iteration}, Phase: {phase})\n"
            f"Participants: {participant_count} agents\n\n"
            f"TOPIC: {topic}\n\n"
            f"PHEROMONE TRAIL (prior contributions, strongest first):\n"
            f"{trail}\n\n"
            f"YOUR TURN: Contribute your perspective.\n"
            f"You MUST include these tags in your response:\n"
            f"  [VOTE: agree|disagree|extend|pivot]\n"
            f"  [CONFIDENCE: 0.0-1.0]\n\n"
            f"Where:\n"
            f"  agree = concur with emerging consensus\n"
            f"  disagree = oppose the current direction\n"
            f"  extend = agree but add significant new information\n"
            f"  pivot = propose an entirely different approach\n"
            f"An answer without the VOTE tag is read, but not counted as a vote.\n"
        )

    async def _build_consensus(
        self,
        session_id: str,
        topic: str,
        votes: list[SwarmVote],
        pheromone_weights: dict[str, float],
        timeout: float,
    ) -> tuple[str, dict[str, Any] | None]:
        """
        Build consensus from all votes, weighted by pheromone scores.

        Uses the highest-scoring agent to synthesize, weighted by
        both pheromone score and vote confidence.
        """
        votes = [v for v in votes if not v.failed]
        if not votes:
            return self._fallback_consensus(votes), None

        trail = self._build_trail(votes, pheromone_weights)
        trail_for_prompt = trail
        chunk_meta: dict[str, Any] | None = None

        if len(trail) > CONSENSUS_MAX_TRAIL_CHARS:
            logger.info(
                "Swarm consensus trail too large (%d chars) — chunking first",
                len(trail),
            )
            trail_for_prompt, chunk_count = await self._summarize_large_trail_for_consensus(
                session_id=session_id,
                topic=topic,
                trail=trail,
                timeout=timeout,
            )
            if chunk_count > 1:
                chunk_meta = {
                    "kind": "swarm_consensus",
                    "chunk_count": int(chunk_count),
                    "notice": (
                        "Chunked consensus mode activated: "
                        f"summarized {chunk_count} trail chunks before final merge."
                    ),
                }

        # Pick the agent with highest combined score to do synthesis
        agent_scores: dict[str, float] = {}
        for v in votes:
            weight = pheromone_weights.get(v.agent_id, 0.5)
            combined = weight * 0.6 + v.confidence * 0.4
            if v.agent_id not in agent_scores or combined > agent_scores[v.agent_id]:
                agent_scores[v.agent_id] = combined

        synthesizer = max(agent_scores, key=agent_scores.get) if agent_scores else "main"

        prompt = (
            f"You are synthesizing a SWARM DECISION.\n\n"
            f"TOPIC: {topic}\n\n"
            f"FULL TRAIL ({len(votes)} votes from "
            f"{len(set(v.agent_id for v in votes))} agents):\n\n"
            f"{trail_for_prompt}\n\n"
            f"TASK: Merge the swarm's collective intelligence into a coherent "
            f"decision. Weight contributions by their pheromone markers "
            f"(★ = high authority, ● = medium, ○ = low). "
            f"Highlight the consensus position and note any significant "
            f"dissent. Be actionable and decisive."
        )

        try:
            response = await asyncio.wait_for(
                self._pool.process_with_agent(
                    agent_id=synthesizer,
                    message=prompt,
                    session_id=session_id,
                ),
                timeout=timeout,
            )
            consensus = (
                response.get("content", "")
                if isinstance(response, dict)
                else str(response)
            )
            return consensus, chunk_meta
        except Exception as e:
            logger.error("Swarm consensus synthesis failed: %s", e)
            return self._fallback_consensus(votes), chunk_meta

    def _fallback_consensus(self, votes: list[SwarmVote]) -> str:
        """Generate a simple consensus when LLM synthesis fails."""
        votes = [v for v in votes if not v.failed]
        if not votes:
            return "(No votes to synthesize)"

        # Count final iteration votes
        last_iter = max(v.iteration for v in votes)
        final_votes = [v for v in votes if v.iteration == last_iter]

        vote_counts: dict[str, int] = {}
        for v in final_votes:
            vote_counts[v.vote] = vote_counts.get(v.vote, 0) + 1

        parts = [
            f"[Auto-consensus from {len(votes)} votes, "
            f"{len(set(v.agent_id for v in votes))} agents, "
            f"{last_iter} iterations]\n",
            f"Vote distribution: {vote_counts}\n",
        ]
        for v in final_votes:
            parts.append(
                f"- {v.agent_id} ({v.vote}, conf={v.confidence:.2f}): "
                f"{v.content[:300]}"
            )

        return "\n".join(parts)

    @staticmethod
    def _chunk_text(text: str, max_chars: int) -> list[str]:
        """Split text into stable chunks without excessive fragmentation."""
        if not text:
            return []
        if len(text) <= max_chars:
            return [text]

        chunks: list[str] = []
        current: list[str] = []
        current_len = 0

        for part in text.split("\n\n"):
            block = part.strip()
            if not block:
                continue
            block_len = len(block) + 2
            if current and current_len + block_len > max_chars:
                chunks.append("\n\n".join(current))
                current = [block]
                current_len = len(block)
            else:
                current.append(block)
                current_len += block_len

        if current:
            chunks.append("\n\n".join(current))

        return chunks

    async def _summarize_large_trail_for_consensus(
        self,
        session_id: str,
        topic: str,
        trail: str,
        timeout: float,
    ) -> tuple[str, int]:
        """Summarize oversized swarm trail chunk-by-chunk before final merge."""
        chunks = self._chunk_text(trail, CONSENSUS_CHUNK_CHARS)
        if len(chunks) <= 1:
            return trail, len(chunks)

        # Keep deterministic default; final consensus still uses dynamic synthesizer.
        summarizer_id = "main"

        per_chunk_timeout = max(20.0, float(timeout) / float(len(chunks) + 1))
        summaries: list[str] = []

        for idx, chunk in enumerate(chunks, start=1):
            chunk_prompt = (
                f"Swarm trail chunk {idx}/{len(chunks)} for topic: {topic}\n\n"
                "Summarize in 6-10 concise bullets preserving: vote direction, "
                "confidence signals, consensus trends, dissent, and key action ideas. "
                "Keep agent IDs and iteration markers when present.\n\n"
                f"CHUNK:\n{chunk}"
            )
            try:
                response = await asyncio.wait_for(
                    self._pool.process_with_agent(
                        agent_id=summarizer_id,
                        message=chunk_prompt,
                        session_id=session_id,
                    ),
                    timeout=per_chunk_timeout,
                )
                summary = (
                    response.get("content", "")
                    if isinstance(response, dict)
                    else str(response)
                )
            except Exception as exc:
                logger.warning(
                    "Swarm chunk summary failed (%d/%d): %s",
                    idx,
                    len(chunks),
                    exc,
                )
                summary = chunk[:1200]

            summaries.append(f"[Chunk {idx}]\n{summary}")

        return "\n\n".join(summaries), len(chunks)

    async def _get_pheromone_weights(
        self, agent_ids: list[str]
    ) -> dict[str, float]:
        """Load pheromone scores for agents from the routing table (ORM)."""
        weights: dict[str, float] = {}
        try:
            stmt = (
                select(
                    EngineAgentState.agent_id,
                    EngineAgentState.pheromone_score,
                )
                .where(EngineAgentState.agent_id.in_(agent_ids))
            )

            async with self._async_session() as session:
                result = await session.execute(stmt)
                for row in result:
                    weights[row.agent_id] = float(
                        COLD_START_SCORE if row.pheromone_score is None else row.pheromone_score
                    )
        except Exception as e:
            logger.warning("Failed to load pheromone weights: %s", e)

        # Fill missing with cold-start score
        for aid in agent_ids:
            if aid not in weights:
                weights[aid] = COLD_START_SCORE

        return weights

    async def _create_session(
        self,
        session_id: str,
        topic: str,
        agent_ids: list[str],
    ) -> None:
        """Create a swarm session in the database (ORM)."""
        title = f"Swarm: {topic[:100]}"

        async with self._async_session() as session:
            async with session.begin():
                obj = EngineChatSession(
                    id=session_id,
                    title=title,
                    agent_id="swarm",
                    session_type="swarm",
                    metadata_json={"participants": agent_ids, "mode": "swarm", "origin": "swarm"},
                )
                session.add(obj)

    async def _persist_message(
        self,
        session_id: str,
        agent_id: str,
        content: str,
        role: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Persist a swarm message to the database (ORM)."""
        async with self._async_session() as session:
            async with session.begin():
                msg_meta = {"agent_id": agent_id}
                if metadata:
                    msg_meta.update(metadata)
                msg = EngineChatMessage(
                    session_id=session_id,
                    role=role,
                    content=content,
                    metadata_json=msg_meta,
                )
                session.add(msg)
                await session.execute(
                    update(EngineChatSession)
                    .where(EngineChatSession.id == session_id)
                    .values(message_count=EngineChatSession.message_count + 1, updated_at=func.now())
                )

    async def list_swarms(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List past swarm sessions (ORM)."""
        stmt = (
            select(
                EngineChatSession.id,
                EngineChatSession.title,
                EngineChatSession.metadata_json,
                EngineChatSession.created_at,
                func.count(EngineChatMessage.id).label("message_count"),
            )
            .outerjoin(
                EngineChatMessage,
                EngineChatMessage.session_id == EngineChatSession.id,
            )
            .where(EngineChatSession.session_type == "swarm")
            .group_by(
                EngineChatSession.id,
                EngineChatSession.title,
                EngineChatSession.metadata_json,
                EngineChatSession.created_at,
            )
            .order_by(EngineChatSession.created_at.desc())
            .limit(limit)
            .offset(offset)
        )

        async with self._async_session() as session:
            result = await session.execute(stmt)
            rows = result.all()

        return [
            {
                "session_id": str(row.id),
                "title": row.title,
                "participants": (
                    (row.metadata_json or {}).get("participants", [])
                    if isinstance(row.metadata_json, dict)
                    else []
                ),
                "message_count": row.message_count,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
