import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import PrecheckWorkflow from "./PrecheckWorkflow";
import "./precheck.css";

type Item = { field: string; status: string; rule_ids: string[] };
type Evidence = { id: string; start_line: number; end_line: number; text: string };
type Result = {
  draft: Item[];
  tool: { name: string; rules: unknown[] };
  retrieval?: { source: string; evidence: Evidence[]; incomplete_fields: string[] };
};

const SAMPLE_RULES = JSON.stringify([
  { id: "R1", field: "申请人姓名", required: true, scope: "all" },
  { id: "R2", field: "联系人邮箱", required: true, scope: "student" },
], null, 2);

export default function PrecheckPage() {
  const [material, setMaterial] = useState("申请人：小林\n联系人邮箱：");
  const [applicant, setApplicant] = useState("student");
  const [rules, setRules] = useState(SAMPLE_RULES);
  const [eventType, setEventType] = useState("campus");
  const [status, setStatus] = useState("尚未运行");
  const [result, setResult] = useState<Result | null>(null);
  const [pending, setPending] = useState(false);
  const current = useRef<AbortController | null>(null);

  useEffect(() => () => {
    const request = current.current;
    current.current = null;
    request?.abort();
  }, []);

  function cancel() {
    const request = current.current;
    if (!request) return;
    current.current = null;
    request.abort();
    setPending(false);
    setResult(null);
    setStatus("已取消，未生成草稿。");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (current.current) return;
    setResult(null);
    let parsed: unknown;
    try { parsed = eventType === "manual" ? JSON.parse(rules) : []; } catch { parsed = null; }
    if (!Array.isArray(parsed)) {
      setStatus("规则必须是 JSON 数组，未生成草稿。");
      return;
    }
    if (!material.trim()) {
      setStatus("请填写申请材料，未生成草稿。");
      return;
    }
    const request = new AbortController();
    current.current = request;
    setPending(true);
    setStatus("正在查询规则并检查材料…");
    try {
      const response = await fetch("/api/precheck", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ material, applicant, rules: parsed, ...(eventType === "manual" ? {} : { event: eventType }) }),
        signal: request.signal,
      });
      const data = await response.json();
      if (current.current !== request) return;
      if (!response.ok) {
        setStatus(typeof data.message === "string" ? data.message : response.status === 422
          ? "输入字段或规则不合法，未生成草稿。" : "预审失败，未生成草稿。");
        return;
      }
      if (!Array.isArray(data?.draft) || data.draft.length !== 2 || !Array.isArray(data.tool?.rules)) {
        throw new Error("Invalid precheck response");
      }
      setResult(data);
      setStatus("预审完成，请核对草稿。");
    } catch {
      if (current.current === request) setStatus("无法取得有效结果，未生成草稿。");
    } finally {
      if (current.current === request) {
        current.current = null;
        setPending(false);
      }
    }
  }

  return (
    <section className="precheck-page">
      <header><h1>材料预审 · 实验</h1><p>即时预审不保存；下方工作流会在本机保存材料和草稿，仅供实验，不会提交。</p></header>
      <PrecheckWorkflow />
      <h2>即时预审（前几周对照）</h2>
      <form onSubmit={submit}>
        <label htmlFor="precheck-material">申请材料（纯文本）</label>
        <textarea id="precheck-material" value={material} rows={4} maxLength={4000} required disabled={pending} onChange={(e) => setMaterial(e.target.value)} />
        <label htmlFor="precheck-applicant">报名人类型</label>
        <select id="precheck-applicant" value={applicant} disabled={pending} onChange={(e) => setApplicant(e.target.value)}>
          <option value="student">学生</option><option value="staff">工作人员</option>
        </select>
        <label htmlFor="precheck-event">规则来源</label>
        <select id="precheck-event" value={eventType} disabled={pending} onChange={(e) => setEventType(e.target.value)}>
          <option value="campus">规则库 · 校园交流会</option>
          <option value="community">规则库 · 社区志愿活动</option>
          <option value="lecture">规则库 · 公开讲座</option>
          <option value="manual">手填规则（第 2 周对照）</option>
        </select>
        {eventType === "manual" && <>
          <label htmlFor="precheck-rules">规则（JSON）</label>
          <textarea id="precheck-rules" value={rules} rows={8} spellCheck={false} disabled={pending} onChange={(e) => setRules(e.target.value)} />
        </>}
        <div className="precheck-actions">
          <button type="submit" disabled={pending}>开始预审</button>
          <button type="button" disabled={!pending} onClick={cancel}>取消</button>
        </div>
      </form>
      <section className="precheck-result" aria-label="执行结果">
        <p role="status">{status}</p>
        {result && <>
          <h2>待人工核对的草稿</h2>
          <p>已查询 {result.tool.rules.length} 条适用规则。</p>
          <table>
            <thead><tr><th scope="col">检查项</th><th scope="col">状态</th><th scope="col">依据</th></tr></thead>
            <tbody>{result.draft.map((item) => <tr key={item.field}>
              <td>{item.field}</td>
              <td>{result.retrieval?.incomplete_fields.includes(item.field) ? "依据不全 · 需人工核对" : item.status}</td>
              <td>{item.rule_ids.length === 0 ? "—" : result.retrieval ? item.rule_ids.map((id, i) => <span key={id}>
                {i > 0 && "、"}<a href={`#precheck-source-${id}`} onClick={(e) => {
                  e.preventDefault();
                  const source = document.getElementById(`precheck-source-${id}`);
                  source?.scrollIntoView({ block: "nearest" });
                  source?.focus({ preventScroll: true });
                }}>{id}</a>
              </span>) : item.rule_ids.join("、")}</td>
            </tr>)}</tbody>
          </table>
          {result.retrieval && <section aria-label="规则原文">
            <h2>规则原文</h2>
            {result.retrieval.evidence.length === 0 && <p>没有召回可引用的规则段落。</p>}
            {result.retrieval.evidence.map((row) => <article key={row.id} id={`precheck-source-${row.id}`} tabIndex={-1}>
              <p><strong>{row.id}</strong> · {result.retrieval?.source} · 第 {row.start_line === row.end_line ? `${row.start_line} 行` : `${row.start_line}–${row.end_line} 行`}</p>
              <blockquote>{row.text}</blockquote>
            </article>)}
          </section>}
        </>}
      </section>
    </section>
  );
}
