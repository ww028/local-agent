import { useEffect, useRef, useState } from "react";

const STEPS = [["extract", "提取材料"], ["lookup", "查规则"], ["validate", "校验"], ["draft", "生成草稿"]] as const;
const LABELS: Record<string, string> = { pending: "未执行", running: "执行中", succeeded: "成功", failed: "失败", draft_ready: "草稿已生成，待人工核对" };
const ERRORS: Record<string, string> = { timeout: "超时", interrupted: "执行中断", step_failed: "步骤执行失败" };
const STORAGE_KEY = "local-agent.precheck-workflow.v1";
type Step = { status: string; attempts: number; error?: string };
type Run = { id: string; status: string; steps: Record<string, Step>; draft: null | { items: { field: string; status: string; rule_ids: string[] }[] } };

export default function PrecheckWorkflow() {
  const [material, setMaterial] = useState("申请人：小林\n联系人邮箱：");
  const [event, setEvent] = useState("community");
  const [applicant, setApplicant] = useState("student");
  const [simulate, setSimulate] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [key, setKey] = useState(() => localStorage.getItem(STORAGE_KEY) || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reads = useRef(0);
  const submitting = useRef(false);

  async function api(path: string, data?: object) {
    const res = await fetch(`/api/precheck/workflows${path}`, data === undefined ? undefined : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(res.status === 404 ? "找不到这次任务，可新建一轮实验。" : "工作流请求失败，请检查本地服务。");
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

  const executing = busy || run?.status === "running";
  return <section className="precheck-result" aria-label="第 5 周工作流">
    <h2>第 5 周 · 可恢复工作流</h2>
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
      {run.draft && <section aria-label="工作流草稿"><h3>草稿（待人工核对）</h3><ul>{run.draft.items.map((row) => <li key={row.field}>{row.field}：{row.status}{row.rule_ids.length > 0 && `（${row.rule_ids.join("、")}）`}</li>)}</ul></section>}
    </>}
  </section>;
}
