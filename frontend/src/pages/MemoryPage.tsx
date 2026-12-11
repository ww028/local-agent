import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { App, Alert, Button, Empty, Input, List, Modal, Select, Tag, Typography } from "antd";
import { memoryApi } from "../api/client";
import type { MemoryItem, MemoryProject } from "../api/types";
import { selectProject, useSelectedProject } from "../store/selectedProject";

const KIND: Record<string, string> = { preference: "个人偏好", rule: "项目规则", decision: "已确认决策", progress: "当前进度", summary: "会话摘要" };
const KIND_COLOR: Record<string, string> = { preference: "blue", rule: "geekblue", decision: "green", progress: "orange", summary: "default" };

export default function MemoryPage() {
  const { modal } = App.useApp();
  const [projects, setProjects] = useState<MemoryProject[]>([]);
  const project = useSelectedProject();
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [kind, setKind] = useState("rule");
  const [topic, setTopic] = useState("");
  const [content, setContent] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  const [draft, setDraft] = useState<{ mode: "project" | "edit"; value: string; item?: MemoryItem } | null>(null);

  useEffect(() => {
    let alive = true;
    void (async () => {
      const p = await memoryApi("projects");
      if (!alive) return;
      setProjects(p.projects);
      if (project && !p.projects.some((v: MemoryProject) => v.project_id === project)) {
        selectProject("");
        return;
      }
      const r = await memoryApi("items" + (project ? "?project_id=" + project : ""));
      if (alive) setItems(r.items);
    })().catch(e => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [project, revision]);

  const action = async (fn: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(true); setError("");
    try { await fn(); refresh(n => n + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  };

  const submitDraft = () => {
    const value = draft?.value.trim();
    if (!draft || !value) return;
    if (draft.mode === "project") {
      setDraft(null);
      void action(async () => { const p = await memoryApi("projects", "POST", { name: value }); selectProject(p.project_id); });
      return;
    }
    const item = draft.item!;
    setDraft(null);
    void action(() => memoryApi("items/" + item.memory_id, "PATCH", { topic: item.topic, content: value, expected_revision: item.revision }));
  };

  const confirmItem = (m: MemoryItem) => {
    const conflict = items.find(i => i.status === "active" && i.scope === m.scope && i.project_id === m.project_id && i.topic === m.topic);
    modal.confirm({
      title: conflict ? "覆盖同主题的生效记忆？" : "确认这条记忆生效？",
      content: conflict ? "此候选将替代同主题的生效记忆。" : "请先审核来源和内容，确认后才会参与跨会话检索。",
      okText: "确认生效",
      cancelText: "再想想",
      onOk: () => action(() => memoryApi("items/" + m.memory_id + "/confirm", "POST", { expected_revision: m.revision, replace_id: conflict?.memory_id })),
    });
  };

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>项目与长期记忆</h1>
          <p>只有你保存或确认的记忆才参与跨会话检索；记忆不等于执行证据或操作授权。</p>
        </div>
      </header>

      <div className="row-gap memory-scope">
        <span className="muted">项目</span>
        <Select
          aria-label="记忆项目"
          value={project || ""}
          disabled={busy}
          onChange={v => selectProject(v)}
          style={{ minWidth: 200 }}
          options={[{ value: "", label: "仅个人偏好" }, ...projects.map(p => ({ value: p.project_id, label: p.name }))]}
        />
        <Button onClick={() => setDraft({ mode: "project", value: "" })} disabled={busy}>新建项目</Button>
        {project && (
          <Button danger disabled={busy} onClick={() => modal.confirm({
            title: "删除项目及全部项目记忆？",
            content: "原始会话保留，但项目会解绑。",
            okText: "删除", okButtonProps: { danger: true }, cancelText: "取消",
            onOk: () => action(async () => { await memoryApi("projects/" + project, "DELETE"); selectProject(""); }),
          })}>删除项目及项目记忆</Button>
        )}
      </div>

      {error && <Alert type="error" showIcon message={error} style={{ margin: "10px 0" }} />}

      <form
        className="flat-block memory-form"
        onSubmit={e => {
          e.preventDefault();
          void action(async () => {
            await memoryApi("items", "POST", { scope: kind === "preference" ? "personal" : "project", project_id: kind === "preference" ? null : project, kind, topic, content });
            setContent(""); setTopic("");
          });
        }}
      >
        <h2 className="sub-title">手动保存已确认记忆</h2>
        <div className="memory-form-row">
          <Select aria-label="记忆类型" value={kind} onChange={setKind} style={{ width: 150 }}
            options={Object.entries(KIND).map(([k, v]) => ({ value: k, label: v }))} />
          <Input aria-label="记忆主题" placeholder="主题，例如：提交规则" value={topic} onChange={e => setTopic(e.target.value)} maxLength={100} />
        </div>
        <Input.TextArea aria-label="记忆内容" placeholder="明确、稳定的事实；不要填密码或一次性操作授权" value={content}
          onChange={e => setContent(e.target.value)} autoSize={{ minRows: 2, maxRows: 8 }} />
        <div className="row-gap">
          <Button type="primary" htmlType="submit" disabled={busy || !content.trim() || !topic.trim() || (kind !== "preference" && !project)}>保存生效</Button>
          <span className="muted">同主题编辑会替代旧版本；不同主题的语义冲突仍需你审核。每条最多 800 UTF-8 字节，召回最多 6 条。</span>
        </div>
      </form>

      <List
        className="flat-list"
        itemLayout="vertical"
        locale={{ emptyText: <Empty description="暂无记忆。" /> }}
        dataSource={items}
        renderItem={(m: MemoryItem) => (
          <List.Item className="memory-item" key={m.memory_id}>
            <div className="flat-block-head">
              <Tag color={KIND_COLOR[m.kind]}>{KIND[m.kind]}</Tag>
              <Typography.Text strong>{m.topic}</Typography.Text>
              <span className="muted push-right">
                {m.status === "candidate" ? "待确认（不会召回）" : m.status === "superseded" ? "已替代（不会召回）" : "已生效"} · 版本 {m.revision}
                {m.expires_at ? ` · 到期 ${m.expires_at}` : ""}
              </span>
            </div>
            <p className="memory-content">{m.content}</p>
            {m.source_conversation ? (
              <div className="memory-source">
                <Link to={"/?conversation=" + m.source_conversation}>查看来源会话</Link>
                <blockquote>{m.quote}</blockquote>
                <small className="muted">来源为模型回复时不代表已经执行或验证。</small>
              </div>
            ) : <small className="muted">人工录入</small>}
            <div className="row-gap" style={{ marginTop: 8 }}>
              {m.status === "candidate" && <Button size="small" type="primary" ghost disabled={busy} onClick={() => confirmItem(m)}>审核后确认</Button>}
              {m.status !== "superseded" && <Button size="small" disabled={busy} onClick={() => setDraft({ mode: "edit", value: m.content, item: m })}>修改为新版本</Button>}
              <Button size="small" danger disabled={busy} onClick={() => modal.confirm({
                title: "删除此主题版本链及检索记录？",
                okText: "删除", okButtonProps: { danger: true }, cancelText: "取消",
                onOk: () => action(() => memoryApi("items/" + m.memory_id, "DELETE")),
              })}>删除记忆</Button>
            </div>
          </List.Item>
        )}
      />

      <Modal
        open={!!draft}
        title={draft?.mode === "project" ? "新建项目" : "修改内容（生成新版本）"}
        okText={draft?.mode === "project" ? "创建" : "保存"}
        cancelText="取消"
        onCancel={() => setDraft(null)}
        onOk={submitDraft}
        destroyOnClose
      >
        {draft?.mode === "project"
          ? <Input autoFocus placeholder="项目名称" value={draft?.value ?? ""} onChange={e => setDraft(d => d && { ...d, value: e.target.value })} />
          : <Input.TextArea autoFocus autoSize={{ minRows: 3, maxRows: 10 }} value={draft?.value ?? ""} onChange={e => setDraft(d => d && { ...d, value: e.target.value })} />}
      </Modal>
    </section>
  );
}
