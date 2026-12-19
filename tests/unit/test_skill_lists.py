"""S-259: a skill is described by its manifest (skill.json) and its code; no hand list beside them."""
import ast
import re
from pathlib import Path

import aria_skills

SKILLS = Path(aria_skills.__file__).resolve().parent
# What `from aria_skills import *` gave before the list was derived from the imports.
EXPORTED_BEFORE = {
    "BaseSkill", "SkillConfig", "SkillResult", "SkillStatus", "SkillRegistry",
    "MoltbookSkill", "OllamaSkill", "MoonshotSkill", "KnowledgeGraphSkill", "HealthMonitorSkill",
    "GoalSchedulerSkill", "PytestSkill", "PerformanceSkill", "SocialSkill", "HourlyGoalsSkill",
    "LiteLLMSkill", "ScheduleSkill", "InputGuardSkill", "SecurityScanSkill", "CICDSkill",
    "DataPipelineSkill", "MarketDataSkill", "PortfolioSkill", "ResearchSkill", "AriaAPIClient",
    "get_api_client", "PipelineSkill", "AgentManagerSkill", "SandboxSkill", "TelegramSkill", "XSkill",
    "WorkingMemorySkill", "MemoryCompressionSkill", "SentimentAnalysisSkill", "PatternRecognitionSkill",
    "UnifiedSearchSkill", "ConversationSummarySkill", "MemeothySkill", "SessionManagerSkill",
    "SprintManagerSkill", "RPGPathfinderSkill", "RPGCampaignSkill", "ModelSwitcherSkill",
}
# run_skill entries that name a module without a manifest; the line leaves with the entry.
RUN_SKILL_WITHOUT_MANIFEST = {"database"}


def test_the_package_exports_what_it_imports_and_no_name_is_typed_twice():
    tree = ast.parse((SKILLS / "__init__.py").read_text(encoding="utf-8"))
    typed = [
        node.value for node in tree.body
        if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == "__all__" for target in node.targets)
    ]

    assert set(aria_skills.__all__) == EXPORTED_BEFORE
    assert all(hasattr(aria_skills, name) for name in aria_skills.__all__)
    assert len(typed) == 1 and not isinstance(typed[0], ast.List)


def test_a_skill_has_one_manifest():
    assert sorted(path.parent.name for path in SKILLS.glob("*/skill.yaml")) == []


def test_a_run_skill_entry_names_a_skill_that_has_a_manifest():
    source = (SKILLS.parent / "aria_mind" / "skills" / "_skill_registry.py").read_text(encoding="utf-8")
    modules = set(re.findall(r'"aria_skills\.([a-z_0-9]+)"', source))
    manifests = {path.parent.name for path in SKILLS.glob("*/skill.json")}

    assert modules - manifests == RUN_SKILL_WITHOUT_MANIFEST
