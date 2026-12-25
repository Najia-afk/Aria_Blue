"""The version of Aria. This line is the only place where it is written (U-8).

pyproject.toml reads it when an image is built ([tool.hatch.version]). aria_engine, aria_mind,
aria_skills, the API, the engine's health answer, its build_info metric and its trace resource
import it. A released change set changes this line and gets a section in UPGRADING.md.
"""

__version__ = "4.12.0"
