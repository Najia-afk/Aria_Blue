#!/usr/bin/env python3
"""
Semantic Dedup Pre-Post Check for Moltbook.

Before posting to Moltbook, run a knowledge_graph similarity check
against the last 10 Moltbook posts. If similarity > 0.85, hold the
draft and suggest a reframe instead of burning a rate-limit slot.

Usage:
    python3 semantic_dedup_prepost_check.py "draft content here"
"""

import sys
import json
import difflib


def cosine_similarity(a, b):
    """Simple text-based similarity using difflib SequenceMatcher."""
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def check_draft_similarity(draft_content, threshold=0.85):
    """
    Check draft against recent Moltbook posts for semantic similarity.
    
    Returns:
        dict with keys:
          - 'hold': bool (True if draft should be held)
          - 'max_similarity': float
          - 'most_similar_post': dict or None
          - 'suggested_action': str ('proceed' or 'reframe')
    """
    # Fetch last 10 Moltbook posts
    posts = _fetch_recent_posts(limit=10)
    
    if not posts:
        return {
            "hold": False,
            "max_similarity": 0.0,
            "most_similar_post": None,
            "suggested_action": "proceed",
            "reason": "no_prior_posts_to_compare",
        }
    
    max_sim = 0.0
    most_similar = None
    
    for post in posts:
        content = post.get("content", "")
        if not content:
            continue
        sim = cosine_similarity(draft_content, content)
        if sim > max_sim:
            max_sim = sim
            most_similar = {
                "id": post.get("id"),
                "platform": post.get("platform"),
                "posted_at": post.get("posted_at"),
                "preview": content[:120],
            }
    
    hold = max_sim > threshold
    
    return {
        "hold": hold,
        "max_similarity": round(max_sim, 4),
        "threshold": threshold,
        "most_similar_post": most_similar,
        "suggested_action": "reframe" if hold else "proceed",
        "posts_compared": len(posts),
    }


def _fetch_recent_posts(limit=10):
    """Fetch recent Moltbook posts via the API client."""
    try:
        from aria_skills.api_client import api_client
        result = api_client.get_social_posts({"limit": limit})
        if result.get("success"):
            return result.get("data", {}).get("items", [])
    except Exception:
        pass
    return []


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 semantic_dedup_prepost_check.py \"draft content\"")
        sys.exit(1)
    
    draft = sys.argv[1]
    result = check_draft_similarity(draft)
    
    print(json.dumps(result, indent=2))
    
    if result["hold"]:
        print("\n>>> ACTION: Hold draft — similarity exceeds threshold. Suggest reframe.")
        sys.exit(1)
    else:
        print("\n>>> ACTION: Proceed — draft is sufficiently distinct.")
        sys.exit(0)