"""Falcon reusable Skills registry."""
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str
    category: str
    tools: tuple[str, ...]
    status: str = "response_only"
    version: str = "1.0.0"
BUILTIN_SKILLS = [
    Skill("deep-research","Deep Research","Plan multi-source research and produce cited reports.","research",("web.search","web.open","report")),
    Skill("coding-agent","Coding Agent","Inspect, edit, test and explain software changes.","coding",("filesystem","terminal","git")),
    Skill("data-analysis","Data Analysis","Analyze structured data and generate decision-ready outputs.","analysis",("python","files","charts")),
    Skill("document-writer","Document Writer","Create and revise professional documents.","creation",("files","artifacts")),
    Skill("business-analyst","Business Analyst","Turn business questions into structured analysis.","business",("web.search","data","report")),
    Skill("browser-operator","Browser Operator","Navigate approved web pages and complete browser tasks.","computer",("browser","computer")),
    Skill("automation-builder","Automation Builder","Turn instructions into repeatable workflows.","automation",("scheduler","connectors","tools")),
    Skill("spreadsheet-analyst","Spreadsheet Analyst","Build and explain workbooks from supplied data.","analysis",("files","artifacts"),"response_only"),
    Skill("slide-maker","Slide Maker","Draft a presentation outline and speaker notes.","creation",("files","artifacts"),"response_only"),
    Skill("pdf-reader","PDF Reader","Read uploaded PDFs and answer from those pages.","documents",("files","document_search"),"response_only"),
    Skill("email-drafter","Email Drafter","Draft email you can review before anything is sent.","communication",("files",),"response_only"),
    Skill("finance-analyst","Finance Analyst","Explain sourced market and company questions.","finance",("web.search","data"),"response_only"),
    Skill("news-briefing","News Briefing","Summarize configured news sources with attribution.","news",("web.search","news"),"response_only"),
    Skill("travel-planner","Travel Planner","Plan trips from places, dates, and constraints you provide.","travel",("web.search","maps"),"response_only"),
    Skill("image-director","Image Director","Write an image prompt and save a generated image in Library when a provider is configured.","creation",("artifacts",),"response_only"),
    Skill("application-writer","Application Writer","Draft scholarship and application materials for you to review. It does not submit them.","documents",("files","web.search"),"response_only"),
]
def list_skills() -> list[dict[str, Any]]:
    return [asdict(x) for x in BUILTIN_SKILLS]
