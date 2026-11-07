import type { WorkMissionCriterionInput, WorkMissionDeliverableKind } from "./api";

export const missionDeliverableChoices: {kind: WorkMissionDeliverableKind; label: string}[] = [
  {kind: "document", label: "Document"}, {kind: "report", label: "Report"},
  {kind: "memo", label: "Memo"}, {kind: "spreadsheet", label: "Spreadsheet (XLSX)"},
  {kind: "presentation", label: "Presentation (PPTX)"}, {kind: "website", label: "Website (HTML)"},
];

export function buildMissionRequirements(manual: string, verified: boolean, kinds: readonly WorkMissionDeliverableKind[]): WorkMissionCriterionInput[] {
  const unique = [...new Set(kinds)];
  if (unique.some(kind => !missionDeliverableChoices.some(choice => choice.kind === kind))) {
    throw new Error("This Deliverable format is not available in Mission generation yet.");
  }
  const criteria: WorkMissionCriterionInput[] = [
    ...(verified ? [{type: "run_verified" as const}] : []),
    ...unique.map(kind => ({type: "deliverable_kind" as const, kind})),
    ...manual.split(/\r?\n/).map(text => text.trim()).filter(Boolean),
  ];
  if (!criteria.length) throw new Error("Choose a verification rule, a Deliverable, or a manual success criterion.");
  if (criteria.length > 20) throw new Error("A Mission supports at most 20 total success requirements. Remove a requirement and try again.");
  return criteria;
}
