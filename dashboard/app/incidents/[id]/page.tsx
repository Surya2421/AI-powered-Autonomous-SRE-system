import { notFound } from "next/navigation";

import { ApprovalPanel } from "@/components/ApprovalPanel";
import { CodeIntelligencePanel } from "@/components/CodeIntelligencePanel";
import { DiagnosisPanel } from "@/components/DiagnosisPanel";
import { ExecutionPanel } from "@/components/ExecutionPanel";
import { InvestigationResultPanel } from "@/components/InvestigationResultPanel";
import { PolicyGatePanel } from "@/components/PolicyGatePanel";
import { RealtimeFeed } from "@/components/RealtimeFeed";
import { RecoveryPlanPanel } from "@/components/RecoveryPlanPanel";
import { ResolutionPanel } from "@/components/ResolutionPanel";
import { VerificationPanel } from "@/components/VerificationPanel";
import { getApproval, getCodeIntelligence, getDiagnosis, getExecution, getIncident, getInvestigation, getPolicyDecision, getRecoveryPlan, getResolution, getVerification } from "@/lib/api";

const stages = ["Investigation", "Evidence", "Code Intelligence", "Diagnosis", "Resolution", "Policy Gate", "Approval", "Execution", "Verification", "Recovery Gate"];

export default async function IncidentDetailsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let incident;
  try { incident = await getIncident(id); } catch { notFound(); }
  const [investigation, codeIntelligence, diagnosis, resolution, policyDecision, approval, execution, verification, recoveryPlan] = await Promise.all([
    getInvestigation(id),
    getCodeIntelligence(id),
    getDiagnosis(id),
    getResolution(id),
    getPolicyDecision(id),
    getApproval(id),
    getExecution(id),
    getVerification(id),
    getRecoveryPlan(id),
  ]);
  return (
    <>
      <div className="page-heading"><div><span className="eyebrow">Incident detail</span><h1>{incident.title}</h1><p>{incident.description ?? "No description was supplied by the incident source."}</p></div><span className={`pill severity-${incident.severity}`}>{incident.severity}</span></div>
      <div className="detail-grid">
        <section className="panel"><div className="panel-heading"><h2>Incident record</h2></div><dl className="definition-list"><div><dt>Service</dt><dd>{incident.service}</dd></div><div><dt>Environment</dt><dd>{incident.environment}</dd></div><div><dt>Status</dt><dd>{incident.status.replaceAll("_", " ")}</dd></div><div><dt>Source</dt><dd>{incident.source}</dd></div><div><dt>Detected</dt><dd>{new Date(incident.detected_at).toLocaleString()}</dd></div><div><dt>ID</dt><dd>{incident.id}</dd></div></dl></section>
        <section className="panel"><div className="panel-heading"><h2>Response stages</h2></div><div className="stage-grid">{stages.map((stage) => <div className="stage" key={stage}><strong>{stage}</strong><span>{stage === "Investigation" && investigation ? investigation.status.replaceAll("_", " ") : stage === "Code Intelligence" && codeIntelligence ? codeIntelligence.status.replaceAll("_", " ") : stage === "Diagnosis" && diagnosis ? diagnosis.diagnosis_status.replaceAll("_", " ") : stage === "Resolution" && resolution ? resolution.resolution_status.replaceAll("_", " ") : stage === "Policy Gate" && policyDecision ? policyDecision.outcome.replaceAll("_", " ") : stage === "Approval" && approval ? approval.approval_status.replaceAll("_", " ") : stage === "Approval" && policyDecision?.outcome === "auto_allowed" ? "not required" : stage === "Execution" && execution ? execution.execution_status.replaceAll("_", " ") : stage === "Verification" && verification ? verification.status.replaceAll("_", " ") : stage === "Recovery Gate" && recoveryPlan ? recoveryPlan.decision.outcome.replaceAll("_", " ") : "No backend result recorded."}</span></div>)}</div></section>
      </div>
      <InvestigationResultPanel result={investigation} />
      <CodeIntelligencePanel result={codeIntelligence} />
      <DiagnosisPanel result={diagnosis} />
      <ResolutionPanel result={resolution} />
      <PolicyGatePanel decision={policyDecision} />
      <ApprovalPanel incidentId={incident.id} policy={policyDecision} initialApproval={approval} />
      <ExecutionPanel incident={incident} resolution={resolution} policy={policyDecision} approval={approval} initialExecution={execution} />
      <VerificationPanel execution={execution} result={verification} />
      <RecoveryPlanPanel verification={verification} plan={recoveryPlan} />
      <RealtimeFeed incidentId={incident.id} />
    </>
  );
}
