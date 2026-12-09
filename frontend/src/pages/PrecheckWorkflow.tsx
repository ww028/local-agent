import { useEffect, useRef, useState } from "react";

const STEPS = [["extract", "提取材料"], ["lookup", "查规则"], ["validate", "校验"], ["draft", "生成草稿"]] as const;
const LABELS: Record<string, string> = { pending: "未执行", running: "执行中", succeeded: "成功", failed: "失败", draft_ready: "草稿已生成，待人工核对", completed: "已确认 · 完成" };
const EVENTS: Record<string, string> = { campus: "校园交流会", community: "社区志愿活动", lecture: "公开讲座" };
const ERRORS: Record<string, string> = { timeout: "超时", interrupted: "执行中断", step_failed: "步骤执行失败" };
const STORAGE_KEY = "local-agent.precheck-workflow.v1";
type Step = { status: string; attempts: number; error?: string };
type Evidence = { id: string; start_line: number; end_line: number; text: string };
type Run = {
  id: string; status: string; steps: Record<string, Step>;
  input: { material: string; event: string; applicant: string };
  draft: null | { draft_id: string; missing_evidence: string[]; evidence: Evidence[]; items: { field: string; status: string; rule_ids: string[] }[] };
  confirmation?: { draft_id: string; confirmed_at: string };
};

export default function PrecheckWorkflow() {
  const [material, setMaterial] = useState("申请人：小林\n联系人邮箱：");
  const [event, setEvent] = useState("community");
  const [applicant, setApplicant] = useState("student");
  const [simulate, setSimulate] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [key, setKey] = useState(() => localStorage.getItem(STORAGE_KEY) || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reviewedDraft, setReviewedDraft] = useState("");
  const reads = useRef(0);
  const submitting = useRef(false);

  async function api(path: string, data?: object) {
    const res = await fetch(`/api/precheck/workflows${path}`, data === undefined ? undefined : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => null);
      throw new Error(res.status === 404 ? "找不到这次任务，可新建一轮实验。" :
        typeof body?.detail === "string" ? body.detail : "工作流请求失败，请检查本地服务。");
    }
    return await res.json() as Run;
  }

  useEffect(() => {
    if (!key) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function read() {
      const seq = ++reads.current;
      try {
        const value = await api(`/${key}`);
        if (active && seq === reads.current) setRun(value);
        if (active && (value.status === "running" || busy)) timer = setTimeout(read, 350);
      } catch (err) {
        if (active && seq === reads.current && !busy) setError((err as Error).message);
      }
    }
    void read();
    return () => { active = false; if (timer) clearTimeout(timer); };
  }, [key, busy]);

  async function execute(retry: boolean) {
    if (submitting.current || (!retry && !material.trim())) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      let id = key;
      if (!retry) {
        const created = await api("", { material, event, applicant, simulate_lookup_timeout: simulate });
        id = created.id;
        localStorage.setItem(STORAGE_KEY, id);
        setKey(id);
        setRun(created);
      }
      const value = await api(`/${id}/run`, {});
      reads.current += 1;
      setRun(value);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  async function confirm() {
    if (submitting.current || run?.status !== "draft_ready" || !run.draft ||
        run.draft.missing_evidence.length || reviewedDraft !== run.draft.draft_id) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      const value = await api(`/${run.id}/confirm`, { draft_id: run.draft.draft_id });
      reads.current += 1;
      setRun(value);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  const executing = busy || run?.status === "running";
  return <section className="precheck-result" aria-label="材料预审工作流">
    <h2>材料预审工作流 · 原文核对与确认</h2>
    <p>请用合成样例。材料、步骤和草稿保存在本机，不会对外提交。</p>
    <form onSubmit={(e) => { e.preventDefault(); void execute(false); }}>
      <label htmlFor="flow-material">工作流材料</label>
      <textarea id="flow-material" rows={3} maxLength={4000} required value={material} disabled={executing} onChange={(e) => setMaterial(e.target.value)} />
      <label htmlFor="flow-event">工作流活动</label>
      <select id="flow-event" value={event} disabled={executing} onChange={(e) => setEvent(e.target.value)}><option value="community">社区志愿活动</option><option value="campus">校园交流会</option><option value="lecture">公开讲座</option></select>
      <label htmlFor="flow-applicant">工作流报名人</label>
      <select id="flow-applicant" value={applicant} disabled={executing} onChange={(e) => setApplicant(e.target.value)}><option value="student">学生</option><option value="staff">工作人员</option></select>
      <label><input type="checkbox" checked={simulate} disabled={executing} onChange={(e) => setSimulate(e.target.checked)} /> 模拟首次查规则超时（仅演练）</label>
      <div className="precheck-actions"><button disabled={executing || !material.trim()}>新建并运行工作流</button>
        {key && (run?.status === "failed" || run?.status === "pending") && <button type="button" disabled={executing} onClick={() => void execute(true)}>从未完成步骤继续</button>}
      </div>
    </form>
    {error && <p role="alert">{error}</p>}
    {run && <><p role="status" aria-label="工作流状态">{LABELS[run.status] || run.status}</p>
      <p>任务：{run.id}</p>
      <table><thead><tr><th scope="col">步骤</th><th scope="col">状态</th><th scope="col">尝试次数</th></tr></thead>
        <tbody>{STEPS.map(([name, label]) => { const step = run.steps[name]; return <tr key={name}><td>{label}</td><td>{LABELS[step.status]}{step.error && ` · ${ERRORS[step.error] || step.error}`}</td><td>{step.attempts}</td></tr>; })}</tbody>
      </table>
      {run.draft && <section aria-label="工作流草稿">
        <h3>{run.confirmation ? "已确认的草稿" : "草稿（待人工核对）"}</h3>
        <p>本次材料：{EVENTS[run.input.event]} · {run.input.applicant === "student" ? "学生" : "工作人员"}</p>
        <blockquote style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{run.input.material}</blockquote>
        <ul>{run.draft.items.map((row) => <li key={row.field}>{row.field}：{row.status}{row.rule_ids.map((id) => <span key={id}>{" · "}
          <a href={`#flow-source-${id}`} onClick={(e) => {
            e.preventDefault();
            const source = document.getElementById(`flow-source-${id}`);
            source?.scrollIntoView({ block: "nearest" });
            source?.focus({ preventScroll: true });
          }}>{id}</a></span>)}</li>)}</ul>
        <h4>规则原文</h4>
        {run.draft.evidence.map((row) => <article key={row.id} id={`flow-source-${row.id}`} tabIndex={-1}>
          <p><strong>{row.id}</strong> · 第 {row.start_line === row.end_line ? row.start_line : `${row.start_line}–${row.end_line}`} 行</p>
          <blockquote>{row.text}</blockquote>
        </article>)}
        {run.draft.missing_evidence.length > 0 && <p>依据不全：{run.draft.missing_evidence.join("、")}。不下结论，不能确认完成。</p>}
        {run.status === "draft_ready" && run.draft.missing_evidence.length === 0 && <div className="precheck-actions">
          <label><input type="checkbox" disabled={executing} checked={reviewedDraft === run.draft.draft_id}
            onChange={(e) => setReviewedDraft(e.target.checked ? run.draft!.draft_id : "")} /> 我已核对材料和规则原文</label>
          <button type="button" disabled={executing || reviewedDraft !== run.draft.draft_id} onClick={() => void confirm()}>确认完成</button>
        </div>}
        {run.confirmation && <p>确认时间：{new Date(run.confirmation.confirmed_at).toLocaleString()}。仅记录本地核对，不代表报名通过。</p>}
      </section>}
    </>}
  </section>;
}
