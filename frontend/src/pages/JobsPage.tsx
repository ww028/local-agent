import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Alert, Button, Checkbox, Empty, Input, Pagination, Select, Tag, Typography } from "antd";
import { cancelJob, getJob, getModels, listJobs, retryJob, submitJob } from "../api/client";
import type { Job } from "../api/types";
import JobDetails, { jobLabels as labels } from "../components/JobDetails";

const STATUS_COLOR: Record<string, string> = {
  queued: "default", running: "blue", cancelling: "orange", completed: "green",
  failed: "red", cancelled: "default", interrupted: "red",
};

export default function JobsPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selected, setSelected] = useState<Job | null>(null);
  const [instruction, setInstruction] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [model, setModel] = useState("");
  const [diagnostics, setDiagnostics] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [offset, setOffset] = useState(0);
  const [params, setParams] = useSearchParams();
  const active = params.get("id");
  const alive = useRef(true);
  const inFlight = useRef(false);
  const latestSelection = useRef({ active, offset });
  latestSelection.current = { active, offset };

  const refresh = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const [list, detail] = await Promise.all([listJobs(offset), active ? getJob(active) : Promise.resolve(null)]);
      if (alive.current && latestSelection.current.active === active && latestSelection.current.offset === offset) {
        setJobs(list.jobs); setSelected(detail); setError("");
      }
    } catch (e) {
      if (alive.current && latestSelection.current.active === active && latestSelection.current.offset === offset) {
        setError(e instanceof Error ? e.message : "无法读取任务状态");
      }
    } finally {
      inFlight.current = false;
    }
  }, [active, offset]);
  useEffect(() => {
    alive.current = true;
    void refresh();
    const timer = setInterval(() => void refresh(), 2000);
    return () => { alive.current = false; clearInterval(timer); }; // Never cancel jobs on page unload.
  }, [refresh]);
  useEffect(() => {
    void getModels()
      .then(result => {
        if (!alive.current) return;
        setModels(result.available.map(m => m.name));
        setModel(result.available.some(m => m.name === result.llm) ? result.llm : result.available[0]?.name || "");
      })
      .catch(e => setError(e.message));
  }, []);

  const submit = async () => {
    if (!instruction.trim() || !model || busy) return;
    setBusy(true); setError("");
    try {
      const job = await submitJob(instruction.trim(), model, diagnostics);
      setParams({ id: job.job_id }); setSelected(job); setInstruction(""); setOffset(0);
    } catch (e) { setError(e instanceof Error ? e.message : "提交失败"); }
    finally { setBusy(false); }
  };
  const action = async (kind: "cancel" | "retry") => {
    if (!selected || busy) return;
    setBusy(true);
    try {
      const job = await (kind === "cancel" ? cancelJob(selected.job_id) : retryJob(selected.job_id));
      setParams({ id: job.job_id }); setSelected(job);
      if (kind === "retry") setOffset(0);
    } catch (e) { setError(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  };

  return (
    <section className="page jobs-page">
      <header className="page-head">
        <div>
          <h1>后台任务中心</h1>
          <p>下达指令后后台独立执行。刷新、换页或关闭网页不取消；电脑与后台服务需保持运行。</p>
        </div>
      </header>

      <div className="flat-block job-submit">
        <Input.TextArea aria-label="任务指令" placeholder="例如：查询8091端口被哪个进程监听（需勾选本机诊断）"
          value={instruction} maxLength={2000} onChange={e => setInstruction(e.target.value)} autoSize={{ minRows: 2, maxRows: 6 }} />
        <div className="row-gap job-controls">
          <Select aria-label="任务模型" value={model || undefined} onChange={setModel} style={{ width: 200 }}
            placeholder="暂无本地模型" options={models.map(name => ({ value: name, label: name }))} />
          <Checkbox aria-label="允许只读本机诊断" checked={diagnostics} onChange={e => setDiagnostics(e.target.checked)}>
            允许此任务读取本机端口/系统信息
          </Checkbox>
          <Button type="primary" disabled={busy || !model || !instruction.trim()} loading={busy} onClick={() => void submit()}>
            提交后台任务
          </Button>
        </div>
        <Typography.Text type="secondary" className="fine-print">
          只读能力：知识搜索、导入文档、计算；诊断需明确开启。不能删除文件、结束进程或操作桌面。
        </Typography.Text>
      </div>

      {error && <Alert type="error" showIcon message={error} style={{ margin: "10px 0" }} />}

      <div className="job-layout">
        <aside className="job-list" aria-label="任务列表">
          {!jobs.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无任务，先提交一条指令。" />}
          {jobs.map(job => (
            <button
              className={`job-item${active === job.job_id ? " selected" : ""}`}
              key={job.job_id}
              onClick={() => { setParams({ id: job.job_id }); setSelected(job); }}
            >
              <strong>{job.instruction}</strong>
              <span className="row-gap">
                <Tag color={STATUS_COLOR[job.status]}>{labels[job.status]}</Tag>
                <small className="muted ellipsis">{job.summary}</small>
              </span>
            </button>
          ))}
          <Pagination
            size="small"
            simple
            current={Math.floor(offset / 50) + 1}
            total={offset + jobs.length + (jobs.length < 50 ? 0 : 50)}
            pageSize={50}
            onChange={page => setOffset((page - 1) * 50)}
            showSizeChanger={false}
          />
        </aside>
        <main className="job-result">
          {selected
            ? <JobDetails job={selected} busy={busy} onAction={kind => void action(kind)} />
            : <Empty description="选择任务查看。执行细节默认折叠。" />}
        </main>
      </div>
    </section>
  );
}
