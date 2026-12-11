import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { Alert, Button, Collapse, Empty, Input, List, Tag, Typography } from "antd";
import { responseError } from "../api/client";

type Element = { role: string; name: string; href?: string | null };
type Job = {
  id: string; status: string; source: string; error?: string | null; analysis?: string | null;
  snapshot?: { title: string; url: string; text: string; captured_at: string; truncated: boolean; elements: Element[]; limitations: string[] } | null;
};

const LABEL: Record<string, { text: string; color: string }> = {
  awaiting_permission: { text: "首次站点待授权 · 点击扩展图标继续", color: "orange" },
  queued: { text: "等扩展自动接收", color: "default" },
  dispatched: { text: "页面读取中", color: "blue" },
  awaiting_user: { text: "需人工处理", color: "orange" },
  completed: { text: "读取完成", color: "green" },
  failed: { text: "读取失败", color: "red" },
  expired: { text: "读取超时", color: "orange" },
};

async function api(path: string, method = "GET", body?: unknown) {
  const res = await fetch("/api/browser/" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!res.ok) throw new Error(await responseError(res));
  return res.json();
}

export default function BrowserPage() {
  const [connection, setConnection] = useState({ paired: false, connected: false });
  const [jobs, setJobs] = useState<Job[]>([]);
  const [url, setUrl] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [analyzing, setAnalyzing] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let live = true;
    let inflight = false;
    const poll = async () => {
      if (inflight) return;
      inflight = true;
      try {
        const [s, j] = await Promise.all([api("status"), api("jobs")]);
        if (live) { setConnection(s); setJobs(j.jobs); }
      } catch (e) {
        if (live) setError(e instanceof Error ? e.message : "服务不可用");
      } finally {
        inflight = false;
      }
    };
    void poll();
    const timer = setInterval(poll, 2000);
    return () => { live = false; clearInterval(timer); };
  }, [refresh]);

  const pair = async () => {
    setBusy(true); setError("");
    try { const res = await api("pairing", "POST"); setCode(res.code); setRefresh(v => v + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "配对失败"); }
    finally { setBusy(false); }
  };
  const revoke = async () => {
    setBusy(true);
    try { await api("session", "DELETE"); setCode(""); setJobs([]); setRefresh(v => v + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "撤销失败"); }
    finally { setBusy(false); }
  };
  const open = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError("");
    try { await api("jobs", "POST", { url: url.trim() }); setRefresh(v => v + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "读取失败"); }
    finally { setBusy(false); }
  };
  const analyze = async (id: string) => {
    setAnalyzing(id); setError("");
    try {
      const res = await api("jobs/" + id + "/analyze", "POST");
      if (res.input_truncated) setError("页面正文超出模型预算，分析仅使用截断内容。");
      setRefresh(v => v + 1);
    } catch (e) { setError(e instanceof Error ? e.message : "分析失败"); }
    finally { setAnalyzing(null); }
  };

  return (
    <section className="page browser-reader">
      <header className="page-head">
        <div>
          <h1>浏览器读取 · 实验</h1>
          <p>在已安装扩展的浏览器中新开 Tab，复用该配置的登录状态；只读取，不点击、不提交、不加请求头。</p>
        </div>
      </header>

      <Collapse
        className="flat-collapse"
        defaultActiveKey={connection.paired ? [] : ["connect"]}
        items={[{
          key: "connect",
          label: connection.connected ? "扩展已自动连接 · 输入网址即可" : connection.paired ? "扩展暂未连接 · 后台自动重连" : "首次使用，请连接浏览器",
          children: (
            <div className="stack">
              {!connection.paired && (
                <>
                  <Typography.Paragraph type="secondary" style={{ margin: 0 }}>
                    首次安装／更新扩展后，生成配对码，在扩展“浏览器连接”页填入一次即可。
                  </Typography.Paragraph>
                  <Typography.Text code>工作台地址：{window.location.origin}</Typography.Text>
                  <div><Button onClick={() => void pair()} loading={busy}>生成首次配对码</Button></div>
                  {code && <Typography.Text>配对码：<b>{code}</b>（5 分钟有效，使用一次）</Typography.Text>}
                </>
              )}
              <ol className="hint-list">
                <li>Chrome 扩展管理页加载本项目 browser-extension 目录；已有扩展更新后点重新加载。</li>
                <li>点击扩展图标 → 浏览器连接，填入工作台地址与配对码一次。</li>
                <li>配对后可关闭连接页，刷新、重启会自动连接；首次新站点或登录需要人工处理时再点击扩展图标。</li>
              </ol>
              <div className="row-gap">
                <Button onClick={() => void pair()} loading={busy}>重新配对（撤销旧连接）</Button>
                <Button danger onClick={() => void revoke()} loading={busy}>撤销连接并清空内容</Button>
              </div>
            </div>
          ),
        }]}
      />

      <form className="browser-form" onSubmit={open}>
        <Input
          aria-label="指定网址"
          type="url"
          value={url}
          onChange={e => setUrl(e.target.value)}
          placeholder="https://example.com/"
          addonBefore="指定网址"
          allowClear
        />
        <Button type="primary" htmlType="submit" disabled={busy || !connection.paired || !url.trim()}>新增 Tab 并读取</Button>
      </form>

      {error && <Alert type="warning" showIcon message={error} style={{ margin: "10px 0" }} />}
      <Typography.Paragraph type="secondary" className="fine-print">
        仅采集已渲染主文档；表单值、Cookie 及浏览器存储不读取。内容仅临时保存在本机内存约 10 分钟，手动点击本地分析才交给本地模型。
        可见正文仍可能含私人信息，请只使用你授权且适合读取的页面。访问互联网网页会联网。跨来源跳转需对新网址重新发起。
      </Typography.Paragraph>

      {jobs.length === 0 && <Empty description="尚无读取记录。扩展未安装时不能替代你的浏览器打开页面。" />}
      <div className="flat-list">
        {jobs.map(j => (
          <article className="flat-block" key={j.id}>
            <div className="flat-block-head">
              <Typography.Text strong>{j.snapshot?.title || "页面读取"}</Typography.Text>
              <Tag color={LABEL[j.status]?.color}>{LABEL[j.status]?.text || j.status}</Tag>
              <span className="muted push-right">{j.source}</span>
            </div>
            {j.error && <Alert type="error" showIcon message={j.error} style={{ margin: "8px 0" }} />}
            {j.snapshot && (
              <>
                <p className="muted">读取于 {j.snapshot.captured_at}{j.snapshot.truncated ? " · 正文已截断" : ""}</p>
                <ul className="hint-list">{j.snapshot.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
                <Collapse
                  className="flat-collapse"
                  defaultActiveKey={["text"]}
                  items={[
                    { key: "text", label: "页面正文（不可信资料）", children: <pre className="browser-text">{j.snapshot.text}</pre> },
                    {
                      key: "elements", label: `可见控件／链接（${j.snapshot.elements.length}）`,
                      children: (
                        <List
                          size="small"
                          dataSource={j.snapshot.elements}
                          renderItem={(el: Element) => (
                            <List.Item>
                              <span className="muted">{el.role} · {el.name}</span>
                              {el.href && <span className="muted ellipsis">{el.href}</span>}
                            </List.Item>
                          )}
                        />
                      ),
                    },
                  ]}
                />
                <div className="row-gap" style={{ marginTop: 8 }}>
                  <Button size="small" onClick={() => void analyze(j.id)} loading={analyzing === j.id}>本地分析此页面</Button>
                </div>
                {j.analysis && (
                  <>
                    <h3 className="sub-title">AI 分析（不是自测通过结论）</h3>
                    <div className="md-body">
                      <ReactMarkdown skipHtml components={{ img: () => null, a: ({ children }) => <span>{children}</span> }}>{j.analysis}</ReactMarkdown>
                    </div>
                  </>
                )}
              </>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}
