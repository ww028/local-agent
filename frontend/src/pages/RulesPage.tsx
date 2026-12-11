import { useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button, Checkbox, Descriptions, Input, Select, Spin, Table, Tag } from "antd";
import "./rules.css";

type Rule = { id: string; field: string; scope: string; requirement: string; exception_of: string | null; evidence: string[] };
const REVISION_KINDS: Record<string, string> = { human: "人工修订", model: "模型提取", source_change: "原文变更重提取" };

type Issue = { id: string; kind: string; question: string; evidence: string[]; related_rules: string[] };
type Coverage = { paragraph_id: string; kind: string; target_ids: string[]; reason: string };
type Draft = { rules: Rule[]; issues: Issue[]; coverage: Coverage[] };
type Revision = { revision: number; kind: string; draft: Draft | null; contract: unknown; extraction: { model?: string | null; prompt_version?: string; elapsed_ms?: number; error?: string | null; raw?: string } | null; base_revision: number | null; note: string | null; ok: boolean; created_at: string };
type Version = { version: number; revision: number; draft: Draft; draft_sha: string; confirmed_at: string };
type Execution = { execution_id: string; version: number; applicant: string; material: string; presence: { has_name: boolean; has_email: boolean } | null; result: { items: { field: string; status: string; rule_ids: string[]; reason: string; present: boolean }[]; overall: string } | null; status: string; error: string | null; created_at: string };
type Session = { id: string; source: string; status: string; model: string; error: string | null; revisions: Revision[]; versions: Version[]; executions: Execution[]; latest_revision: number | null; latest_draft_sha: string | null; confirmed_version: number | null; needs_confirmation: boolean; diff: null | { rules_added: string[]; rules_removed: string[]; rules_changed: string[]; issues_added: string[]; issues_removed: string[]; issues_changed: string[]; coverage_changed: boolean } };

const STORAGE_KEY = "local-agent.rule-studio.v1";
const SCOPES: Record<string, string> = { all: "所有人", student: "学生", staff: "工作人员" };
const KINDS: Record<string, string> = { ambiguity: "歧义", conflict: "冲突", unsupported: "暂不支持" };
const STATUS_LABEL: Record<string, string> = { extracting: "提取中", draft: "草稿待确认", confirmed: "已确认", failed: "失败" };
const ERRORS: Record<string, string> = { invalid_json: "输出不是完整 JSON", truncated: "输出超长被截断", model_error: "模型调用失败", timeout: "模型超时", invalid_exception: "例外引用不合法", invalid_target: "对账目标不合法", coverage_gap: "原文有段落未对账", evidence_mismatch: "对账与引用不一致", unknown_paragraph: "引用了不存在的段落", duplicate_id: "编号重复", invalid_text: "文本超限" };

function pretty(value: unknown) { return JSON.stringify(value, null, 2); }
function verdictColor(verdict?: string) {
  if (!verdict) return "default";
  if (verdict === "齐全" || verdict === "通过") return "green";
  if (verdict === "无规则") return "default";
  return "orange";
}

export default function RulesPage() {
  const [session, setSession] = useState<Session | null>(null);
  const [sessions, setSessions] = useState<{ id: string; status: string; latest_version: number | null; updated_at: string }[]>([]);
  const [source, setSource] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [jsonMode, setJsonMode] = useState(false);
  const [jsonText, setJsonText] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [checked, setChecked] = useState(false);
  const [material, setMaterial] = useState("申请人：小林\n联系人邮箱：");
  const [applicant, setApplicant] = useState("student");
  const [version, setVersion] = useState(0);
  const [execution, setExecution] = useState<Execution | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const submitting = useRef(false);

  async function api(path: string, body?: unknown, method = "POST") {
    const res = await fetch(`/api/rule-studio${path}`, body === undefined ? undefined : {
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const detail = data?.detail ? `（${data.detail.path}：${data.detail.message}）` : "";
      throw new Error(`${data?.message || `请求失败（${res.status}）`}${detail}`);
    }
    return data;
  }

  function adopt(value: Session) {
    setSession(value);
    setSource(value.source);
    const latest = value.revisions[value.revisions.length - 1];
    setDraft(latest?.draft ? JSON.parse(pretty(latest.draft)) : null);
    setJsonText(latest?.draft ? pretty(latest.draft) : "");
    setChecked(false);
    setVersion(value.versions.length ? value.versions[value.versions.length - 1].version : 0);
    if (value.id) localStorage.setItem(STORAGE_KEY, value.id);
  }

  useEffect(() => {
    void (async () => {
      try {
        const list = await api("/sessions", undefined, "GET");
        setSessions(list.sessions || []);
        const stored = localStorage.getItem(STORAGE_KEY);
        if (stored) adopt(await api(`/sessions/${stored}`, undefined, "GET"));
      } catch { /* first run: no sessions yet */ }
    })();
  }, []);

  useEffect(() => {
    if (!busy) return;
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Math.round((Date.now() - started) / 1000)), 500);
    return () => clearInterval(timer);
  }, [busy]);

  async function run(label: string, work: () => Promise<Session>) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(label);
    setError("");
    try {
      adopt(await work());
      setSessions((await api("/sessions", undefined, "GET")).sessions || []);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      submitting.current = false;
      setBusy("");
      setElapsed(0);
    }
  }

  const dirty = useMemo(() => {
    const latest = session?.revisions[session.revisions.length - 1];
    return !!draft && !!latest?.draft && pretty(draft) !== pretty(latest.draft);
  }, [draft, session]);
  const sourceChanged = !!session && source.trim() !== session.source;
  const latestOk = !!session?.revisions.length && session.revisions[session.revisions.length - 1].ok;

  function patchRule(index: number, patch: Partial<Rule>) {
    if (!draft) return;
    const rules = draft.rules.map((rule, i) => (i === index ? { ...rule, ...patch } : rule));
    setDraft({ ...draft, rules });
  }

  function openJson() {
    setJsonText(draft ? pretty(draft) : "");
    setJsonMode(true);
  }

  function applyJson() {
    try {
      const parsed = JSON.parse(jsonText);
      setDraft(parsed);
      setJsonMode(false);
      setError("");
    } catch {
      setError("JSON 语法错误，未应用到草稿。");
    }
  }

  async function save() {
    if (!session || !draft) return;
    await run("保存修订", () => api(`/sessions/${session.id}/revisions`, { base_revision: session.latest_revision, draft, note: note || null }));
    setNote("");
  }

  async function confirm() {
    if (!session || !session.latest_draft_sha) return;
    await run("确认版本", () => api(`/sessions/${session.id}/confirm`, { revision: session.latest_revision, draft_sha: session.latest_draft_sha }));
  }

  async function execute() {
    if (!session || !version) return;
    setBusy("执行检查");
    setError("");
    try {
      const value = await api(`/sessions/${session.id}/execute`, { version, material, applicant });
      setExecution(value);
      adopt(await api(`/sessions/${session.id}`, undefined, "GET"));
      setExecution(value);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  const paragraphList = useMemo(() => source.split("\n").map((text, i) => ({ id: `P${i + 1}`, text })).filter((row) => row.text.trim()), [source]);
  const latest = session?.revisions[session.revisions.length - 1];

  return <section className="rules-page" aria-label="规则工作台">
    <div className="rules-shell">
      <header className="rules-header">
        <div>
          <p className="rules-eyebrow">AIM 2 · STEP 2–7</p>
          <h1>规则工作台</h1>
          <p className="rules-note">把 PRD 拆成可核对规则：模型只出草稿，人工确认后才成为可执行版本。</p>
        </div>
        <div className="rules-header-side">
          <Tag color="green" className="rules-local">本机模型 {session?.model || "qwen3:14b"}</Tag>
          {sessions.length > 0 && (
            <Select
              aria-label="历史任务"
              value={session?.id || ""}
              style={{ width: 260 }}
              placeholder={`历史任务（${sessions.length}）`}
              onChange={(id) => { if (id) void run("读取任务", () => api(`/sessions/${id}`, undefined, "GET")); }}
              options={sessions.map(row => ({
                value: row.id,
                label: `${row.id.slice(0, 8)} · ${STATUS_LABEL[row.status] || row.status}${row.latest_version ? ` · v${row.latest_version}` : ""}`,
              }))}
            />
          )}
        </div>
      </header>

      {error && <Alert type="warning" showIcon closable message={error} onClose={() => setError("")} style={{ margin: "12px 0" }} />}

      <div className="rules-grid">
        <section className="rules-pane" aria-labelledby="rules-source-title">
          <div className="rules-pane-head">
            <h2 id="rules-source-title">需求原文</h2>
            <span>{source.length} / 4000</span>
          </div>
          <Input.TextArea rows={10} maxLength={4000} value={source} disabled={!!busy} onChange={(e) => setSource(e.target.value)} aria-label="需求原文" />
          <div className="rules-actions">
            <Button type="primary" disabled={!!busy || !source.trim()} onClick={() => void run("提取规则", () => api("/sessions", { source }))}>提取规则</Button>
            <Button disabled={!!busy || !session || sourceChanged} onClick={() => session && void run("重新提取", () => api(`/sessions/${session.id}/reextract`))}>同原文再提取</Button>
            <Button disabled={!!busy || !session || !sourceChanged} onClick={() => session && void run("更新原文", () => api(`/sessions/${session.id}/source`, { source }))}>保存新原文并重提取</Button>
          </div>
          {sourceChanged && <p className="rules-hint">原文已修改：保存后会产生新修订，旧版本仍可执行，但需要重新确认。</p>}
          {busy && <p className="rules-busy" role="status"><Spin size="small" /> {busy}… {elapsed}s（本机 14B 单次通常 8–30 秒）</p>}
          <h3 className="rules-sub">原文段落</h3>
          <ol className="rules-paragraphs">{paragraphList.map((row) => <li key={row.id}><b>{row.id}</b><span>{row.text}</span></li>)}</ol>
          <h3 className="rules-sub">修订记录</h3>
          <ol className="rules-history">
            {session?.revisions.map((row) => <li key={row.revision} data-ok={row.ok}>
              <b>第 {row.revision} 次 · {REVISION_KINDS[row.kind] || "模型提取"}</b>
              <span>{row.ok ? "结构合格" : `结构不合格：${ERRORS[row.extraction?.error || ""] || row.extraction?.error || "未通过"}`}</span>
              <small>{row.extraction?.elapsed_ms ? `${(row.extraction.elapsed_ms / 1000).toFixed(1)}s` : ""}{row.note ? ` · ${row.note}` : ""}</small>
            </li>)}
          </ol>
          {!session && <p className="rules-hint">还没有任务。粘贴 PRD 后点“提取规则”，模型会按段落编号生成草稿。</p>}
        </section>

        <section className="rules-pane" aria-labelledby="rules-draft-title">
          <div className="rules-pane-head">
            <h2 id="rules-draft-title">规则草稿</h2>
            <div className="rules-head-actions">
              {draft && <Button size="small" onClick={() => (jsonMode ? applyJson() : openJson())}>{jsonMode ? "应用 JSON" : "编辑 JSON"}</Button>}
            </div>
          </div>
          {!draft && <p className="rules-hint">草稿尚未生成。模型结构不合格时也能看到失败原因，可改 JSON 后人工修订。</p>}
          {draft && jsonMode && (
            <Input.TextArea className="rules-json mono" rows={16} value={jsonText} onChange={(e) => setJsonText(e.target.value)} aria-label="规则 JSON" />
          )}
          {draft && !jsonMode && <>
            <Table<Rule>
              size="small"
              pagination={false}
              rowKey="id"
              className="rules-table rules-table--draft"
              tableLayout="fixed"
              dataSource={draft.rules}
              columns={[
                { title: "编号", dataIndex: "id", width: 40 },
                { title: "字段", dataIndex: "field", width: 92 },
                {
                  title: "范围", width: 86,
                  render: (_, rule, index) => (
                    <Select
                      aria-label={`${rule.id} 范围`}
                      size="small"
                      variant="borderless"
                      value={rule.scope}
                      style={{ width: 84 }}
                      popupMatchSelectWidth={false}
                      onChange={(value) => patchRule(index, { scope: value })}
                      options={(rule.scope === "all" ? ["all"] : ["student", "staff"]).map(scope => ({ value: scope, label: SCOPES[scope] }))}
                    />
                  ),
                },
                {
                  title: "要求", width: 62,
                  render: (_, rule, index) => (
                    <Select
                      aria-label={`${rule.id} 要求`}
                      size="small"
                      variant="borderless"
                      value={rule.requirement}
                      style={{ width: 74 }}
                      popupMatchSelectWidth={false}
                      onChange={(value) => patchRule(index, { requirement: value })}
                      options={[{ value: "required", label: "必填" }, { value: "optional", label: "选填" }]}
                    />
                  ),
                },
                {
                  title: "例外", width: 56,
                  render: (_, rule, index) => (
                    <Select
                      aria-label={`${rule.id} 例外`}
                      size="small"
                      variant="borderless"
                      value={rule.exception_of || ""}
                      style={{ width: 70 }}
                      popupMatchSelectWidth={false}
                      onChange={(value) => patchRule(index, { exception_of: value || null })}
                      options={[
                        { value: "", label: "无" },
                        ...draft.rules.filter(r => r.id !== rule.id && r.scope === "all" && r.field === rule.field).map(r => ({ value: r.id, label: r.id })),
                      ]}
                    />
                  ),
                },
                { title: "依据", render: (_, rule) => <span className="rules-evidence">{rule.evidence.join("、")}</span> },
              ]}
            />
            {draft.rules.length === 0 && <p className="rules-hint">模型没有给出规则，只提出了问题。</p>}
            <h3 className="rules-sub">待确认问题（{draft.issues.length}）</h3>
            <ul className="rules-issues">{draft.issues.map((issue) => <li key={issue.id} data-kind={issue.kind}>
              <b>{issue.id} · {KINDS[issue.kind] || issue.kind}</b><span>{issue.question}</span>
              <small>{issue.evidence.join("、")}{issue.related_rules.length ? ` · ${issue.related_rules.join("、")}` : ""}</small>
            </li>)}</ul>
            <h3 className="rules-sub">原文对账（{draft.coverage.length} / {paragraphList.length}）</h3>
            <ul className="rules-coverage">{draft.coverage.map((row) => <li key={row.paragraph_id}>
              <b>{row.paragraph_id}</b><span>{row.kind}{row.target_ids.length ? ` · ${row.target_ids.join("、")}` : ""}</span>{row.reason && <small>{row.reason}</small>}
            </li>)}</ul>
            <div className="rules-actions">
              <Input className="rules-note-input" placeholder="修订说明（可选，例如：工作人员也必填）" maxLength={500} value={note}
                onChange={(e) => setNote(e.target.value)} aria-label="修订说明" />
              <Button type="primary" disabled={!!busy || !dirty || !session} onClick={() => void save()}>保存为新修订</Button>
            </div>
            {session && <p className="rules-hint">{dirty ? "有未保存修改。" : `当前基于第 ${session.latest_revision} 次修订。`}{session.diff && session.diff.rules_changed.length > 0 && ` 本次变化：${session.diff.rules_changed.join("、")}`}</p>}
          </>}
        </section>

        <aside className="rules-pane rules-side" aria-labelledby="rules-side-title">
          <h2 id="rules-side-title">确认与执行</h2>
          <Descriptions size="small" column={2} className="rules-state" items={[
            { key: "status", label: "状态", children: <Tag color={session?.status === "confirmed" ? "green" : session?.status === "failed" ? "red" : "default"}>{session ? STATUS_LABEL[session.status] || session.status : "未开始"}</Tag> },
            { key: "revision", label: "最新修订", children: session?.latest_revision ?? "—" },
            { key: "confirmed", label: "已确认版本", children: session?.confirmed_version ? `v${session.confirmed_version}` : "—" },
            { key: "sha", label: "草稿摘要", children: <span className="rules-sha">{session?.latest_draft_sha ? session.latest_draft_sha.slice(0, 12) : "—"}</span> },
          ]} />
          {latest && !latest.ok && <Alert type="warning" showIcon message="这条修订未通过结构校验，不能确认。可查看失败原因并人工修订。" />}
          {session?.needs_confirmation && <div className="rules-confirm">
            <Checkbox checked={checked} onChange={(e) => setChecked(e.target.checked)}>我已逐条核对规则、问题与原文依据</Checkbox>
            <Button type="primary" disabled={!checked || !!busy || !latestOk} onClick={() => void confirm()}>确认为版本 v{(session.confirmed_version || 0) + 1}</Button>
          </div>}
          {session?.confirmed_version && !session.needs_confirmation && <p className="rules-hint">当前修订已确认，可直接执行；再次修改需重新确认。</p>}

          <h3 className="rules-sub">用已确认版本检查材料</h3>
          {session?.versions.length ? <>
            <div className="rules-inline">
              <span>版本</span>
              <Select size="small" value={version} onChange={setVersion} style={{ flex: 1 }}
                options={session.versions.map(row => ({ value: row.version, label: `v${row.version} · 第 ${row.revision} 次修订` }))} />
            </div>
            <div className="rules-inline">
              <span>报名人</span>
              <Select size="small" value={applicant} onChange={setApplicant} style={{ flex: 1 }}
                options={[{ value: "student", label: "学生" }, { value: "staff", label: "工作人员" }]} />
            </div>
            <Input.TextArea rows={4} maxLength={4000} value={material} onChange={(e) => setMaterial(e.target.value)} aria-label="材料正文" />
            <div className="rules-actions"><Button type="primary" disabled={!!busy || !material.trim()} onClick={() => void execute()}>执行检查</Button></div>
          </> : <p className="rules-hint">确认一个版本后才能执行。执行只用已确认规则，模型只负责读取材料是否填写。</p>}

          {execution?.result && <div className="rules-result">
            <h3 className="rules-sub">执行结果 · v{execution.version} · {SCOPES[execution.applicant]}</h3>
            <p className="rules-overall" data-verdict={execution.result.overall}>{execution.result.overall}</p>
            <Table
              size="small"
              pagination={false}
              rowKey="field"
              className="rules-table"
              dataSource={execution.result.items}
              columns={[
                { title: "检查项", dataIndex: "field" },
                { title: "状态", render: (_, row) => <Tag color={verdictColor(row.status)}>{row.status}</Tag> },
                { title: "依据", render: (_, row) => <>{row.rule_ids.join("、") || "—"}<small className="rules-reason">{row.reason}</small></> },
              ]}
            />
            <p className="rules-hint">材料读取：姓名{execution.presence?.has_name ? "已填" : "未填"}、邮箱{execution.presence?.has_email ? "已填" : "未填"}。只判断是否填写，不判断内容真假。</p>
          </div>}
          {session && session.executions.length > 0 && <>
            <h3 className="rules-sub">执行记录</h3>
            <ul className="rules-history">{session.executions.slice(0, 5).map((row) => <li key={row.execution_id} data-ok={row.status === "succeeded"}>
              <b>v{row.version} · {SCOPES[row.applicant] || row.applicant}</b><span>{row.result?.overall || (row.status === "failed" ? "执行失败" : "—")}</span>
              <small>{new Date(row.created_at).toLocaleString()}</small>
            </li>)}</ul>
          </>}
        </aside>
      </div>
    </div>
  </section>;
}
