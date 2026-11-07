from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse


@dataclass
class Source:
    url: str
    title: str = ""
    snippet: str = ""
    credibility: float = 0.5
    claims: list[str] = field(default_factory=list)


@dataclass
class ResearchReport:
    query: str
    sources: list[Source]
    evidence: list[dict]
    contradictions: list[dict]
    citations: list[str]
    markdown: str


class ResearchController:
    """Build an auditable extractive report without inventing source content."""

    AUTHORITY_SUFFIXES = (".gov", ".edu", ".int")

    def deduplicate(self, sources: list[Source]) -> list[Source]:
        seen: set[str] = set()
        output: list[Source] = []
        for source in sources:
            canonical = source.url.split("?", 1)[0].rstrip("/").lower()
            key = hashlib.sha256(canonical.encode()).hexdigest()
            if key not in seen:
                seen.add(key)
                output.append(source)
        return output

    def quality(self, source: Source) -> tuple[float, list[str]]:
        parsed = urlparse(source.url)
        host = (parsed.hostname or "").lower()
        score = max(0.0, min(1.0, float(source.credibility or 0.0)))
        reasons = ["provider relevance score"]
        if parsed.scheme == "https":
            score += 0.05
            reasons.append("HTTPS source")
        if host.endswith(self.AUTHORITY_SUFFIXES):
            score += 0.15
            reasons.append("institutional domain")
        if len(source.snippet.strip()) >= 120:
            score += 0.05
            reasons.append("substantive search excerpt")
        if source.title.strip():
            score += 0.03
            reasons.append("identified title")
        return round(min(score, 1.0), 3), reasons

    def rank(self, sources: list[Source]) -> list[Source]:
        for source in sources:
            source.credibility = self.quality(source)[0]
        return sorted(sources, key=lambda source: (source.credibility, len(source.snippet)), reverse=True)

    @staticmethod
    def _numbers(text: str) -> set[str]:
        return set(re.findall(r"(?<!\w)-?\d+(?:\.\d+)?%?", text))

    def report(self, query: str, sources: list[Source]) -> ResearchReport:
        ranked = self.rank(self.deduplicate(sources))
        evidence: list[dict] = []
        for index, source in enumerate(ranked, start=1):
            quality, reasons = self.quality(source)
            evidence.append(
                {
                    "source_id": index,
                    "title": source.title or source.url,
                    "url": source.url,
                    "excerpt": source.snippet,
                    "quality_score": quality,
                    "quality_reasons": reasons,
                }
            )

        contradictions: list[dict] = []
        for left_index, left in enumerate(evidence):
            left_numbers = self._numbers(left["excerpt"])
            if not left_numbers:
                continue
            for right in evidence[left_index + 1 :]:
                right_numbers = self._numbers(right["excerpt"])
                if right_numbers and left_numbers.isdisjoint(right_numbers):
                    contradictions.append(
                        {
                            "type": "numeric_disagreement_to_review",
                            "source_ids": [left["source_id"], right["source_id"]],
                            "values": [sorted(left_numbers), sorted(right_numbers)],
                            "note": "Search excerpts contain different numeric values; inspect the original sources before concluding they conflict.",
                        }
                    )

        lines = [
            f"# Research report: {query}",
            "",
            "## Scope and method",
            "",
            "Falcon searched the configured provider, deduplicated results, scored source quality, and assembled the evidence below. Findings are extractive summaries of returned search excerpts; follow the citations for full-source verification.",
            "",
            "## Evidence-backed findings",
            "",
        ]
        if evidence:
            for item in evidence:
                excerpt = item["excerpt"].strip() or "No excerpt was returned by the search provider."
                lines.extend(
                    [
                        f"### [{item['source_id']}] {item['title']}",
                        "",
                        excerpt,
                        "",
                        f"Source quality: {round(item['quality_score'] * 100)}% — {', '.join(item['quality_reasons'])}.",
                        "",
                    ]
                )
        else:
            lines.extend(["No evidence was returned by the configured search provider.", ""])
        lines.extend(["## Contradiction checks", ""])
        if contradictions:
            lines.extend(
                f"- Review sources {item['source_ids'][0]} and {item['source_ids'][1]}: {item['note']}"
                for item in contradictions
            )
        else:
            lines.append(
                "No numeric disagreement was detected in the available excerpts. This does not prove the sources agree on every claim."
            )
        lines.extend(["", "## Sources", ""])
        lines.extend(f"- [{item['source_id']}] [{item['title']}]({item['url']})" for item in evidence)

        return ResearchReport(
            query=query,
            sources=ranked,
            evidence=evidence,
            contradictions=contradictions,
            citations=[source.url for source in ranked],
            markdown="\n".join(lines).strip() + "\n",
        )

    @staticmethod
    def serialize_sources(sources: list[Source]) -> list[dict]:
        return [asdict(source) for source in sources]
