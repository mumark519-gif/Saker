import type { FinanceSource } from "./api";

export interface ResolvedFinanceRisk {
  severity: string;
  title: string;
  evidence: string;
  sources: Array<{ citationId: string; sourceIndex: number; source: FinanceSource }>;
  missingCitationIds: string[];
  calculationRefs: string[];
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && item.length > 0) : [];
}

export function resolveFinanceRisks(value: unknown, sources: FinanceSource[]): ResolvedFinanceRisk[] {
  if (!Array.isArray(value)) return [];
  const sourceById = new Map<string, { sourceIndex: number; source: FinanceSource }>();
  sources.forEach((source, sourceIndex) => {
    if (source.citation_id && !sourceById.has(source.citation_id)) sourceById.set(source.citation_id, { sourceIndex, source });
  });
  return value.filter(record).map((risk) => {
    const resolved: ResolvedFinanceRisk["sources"] = [];
    const missingCitationIds: string[] = [];
    for (const citationId of new Set(strings(risk.citation_ids))) {
      const match = sourceById.get(citationId);
      if (match) resolved.push({ citationId, ...match });
      else missingCitationIds.push(citationId);
    }
    return {
      severity: typeof risk.severity === "string" ? risk.severity : "data gap",
      title: typeof risk.title === "string" ? risk.title : "Unspecified risk",
      evidence: typeof risk.evidence === "string" ? risk.evidence : "No evidence supplied.",
      sources: resolved,
      missingCitationIds,
      calculationRefs: [...new Set(strings(risk.calculation_refs))],
    };
  });
}

export function formatPercentagePointDifference(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${value >= 0 ? "+" : ""}${value.toFixed(1)} pp` : "—";
}
