import { useEffect, useState } from "react";
import { Alert, Empty, Tag, Typography } from "antd";
import RunDetails from "../components/RunDetails";

const STATUS: Record<string, { label: string; color: string }> = {
  complete: { label: "已完成", color: "green" },
  error: { label: "失败", color: "red" },
  interrupted: { label: "已停止", color: "orange" },
  running: { label: "运行中", color: "blue" },
};

export default function RunsPage() {
  const [runs, setRuns] = useState<{ run_id: string; status: string; title: string; created_at: string; model: string }[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    void fetch("/api/runs")
      .then(r => {
        if (!r.ok) throw new Error("无法加载执行记录");
        return r.json();
      })
      .then(data => setRuns(data.runs))
      .catch(e => setError(e.message));
  }, []);

  return (
    <section className="page runs-page">
      <header className="page-head">
        <div>
          <h1>工具执行记录</h1>
          <p>真实模型步骤和工具动作，保存在本机；不包含隐藏推理。</p>
        </div>
      </header>
      {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 12 }} />}
      {!runs.length && <Empty description="在 Agent 模式完成任务后，可在这里查看记录。" />}
      <div className="flat-list">
        {runs.map(run => (
          <article className="run-item" key={run.run_id}>
            <div className="run-item-head">
              <Typography.Text strong>{run.title}</Typography.Text>
              <Tag color={STATUS[run.status]?.color}>{STATUS[run.status]?.label || run.status}</Tag>
              <span className="muted">{run.model}</span>
              <span className="muted push-right">{new Date(run.created_at).toLocaleString()}</span>
            </div>
            <RunDetails id={run.run_id} />
          </article>
        ))}
      </div>
    </section>
  );
}
