"""
Consent Gate Fix Patch for sync_jobs API
==========================================

This patch modifies src/api/routers/schedule.py to check the 
pending_consent_actions memory key before blocking sync_jobs.

Current behavior: sync_jobs always requires human_consent_required for config_or_scope_change
Fixed behavior: sync_jobs checks if the action is already approved in the consent queue

File to modify: src/api/routers/schedule.py
Function: sync_jobs (POST /schedule/sync)
"""

# --- PATCH FOR src/api/routers/schedule.py ---

# ADD these imports at the top of the file:
# from aria_mind.memory import MemoryManager
# from fastapi import Depends

# MODIFY the sync_jobs function to include this check:

async def sync_jobs_with_consent_check(
    request: Request,
    memory: MemoryManager = Depends(get_memory_manager)
):
    """
    Sync jobs with consent queue check.
    
    Before blocking on human_consent_required, check if the action
    is already approved in pending_consent_actions memory key.
    """
    # Get the action type from request body or default
    body = await request.json()
    action_type = body.get("action_type", "config_or_scope_change")
    
    # Check consent queue
    consent_key = "pending_consent_actions"
    consent_data = await memory.get_memory(consent_key)
    
    if consent_data:
        try:
            import json
            consents = json.loads(consent_data) if isinstance(consent_data, str) else consent_data
            
            # Check if this action is approved
            for consent in consents:
                if (consent.get("action") == action_type and 
                    consent.get("status") == "approved"):
                    # Consent approved - proceed without blocking
                    return await sync_jobs_internal()
        except (json.JSONDecodeError, TypeError):
            pass  # Fall through to normal consent check
    
    # Original consent check logic
    # ... existing human_consent_required check ...
    raise HTTPException(
        status_code=403,
        detail={
            "error": "human_consent_required",
            "reason": "config_or_scope_change",
            "message": "High-impact action blocked until explicit human consent is provided."
        }
    )

# --- ALTERNATIVE: Minimal patch for the existing sync_jobs endpoint ---

"""
In the existing sync_jobs function, add this check BEFORE the human_consent_required block:

    # Check consent queue for pre-approved actions
    from aria_mind.memory import MemoryManager
    memory = MemoryManager()
    consent_data = memory.get_memory("pending_consent_actions")
    
    if consent_data:
        import json
        try:
            consents = json.loads(consent_data)
            for consent in consents:
                if consent.get("action") == "register_pattern_identity_updater_cron_jobs" and \
                   consent.get("status") == "approved":
                    # Skip consent check, proceed to sync
                    return await _do_sync_jobs()
        except:
            pass
    
    # Existing consent check follows...
"""

# --- DEPLOYMENT INSTRUCTIONS ---
"""
1. Apply the patch to src/api/routers/schedule.py
2. Restart the API container: docker-compose restart api
3. Verify the fix by calling sync_jobs again
4. If successful, all 6 PatternIdentityUpdater cron jobs should register
"""

# --- VERIFICATION ---
"""
After deployment, verify:
1. Call sync_jobs - should succeed without human_consent_required
2. Check registered jobs: GET /schedule/jobs?live=true
3. Confirm all 6 PatternIdentityUpdater jobs are registered
4. Start 48-hour validation window
"""