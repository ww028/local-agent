import { useCallback, useEffect, useRef, useState } from "react";
import { latestRequest } from "../api/latestRequest";
import { useSearchParams } from "react-router-dom";
import { Alert, App, Button, Checkbox, Collapse, Empty, Input, Pagination, Spin, Tag, Typography } from "antd";
import { UploadOutlined } from "@ant-design/icons";
import {
  deleteDocument,
  getDocument,
  getDocumentChunk,
  listDocuments,
  reindexDocument,
  uploadDocument,
  uploadDocuments,
} from "../api/client";
import type { DocumentMeta, DocumentPreview } from "../api/types";

const PAGE_SIZE = 20;
const labels: Record<string, string> = { pending: "待索引", indexing: "索引中", ready: "可检索", error: "索引失败", deleting: "删除中" };
const statusColor: Record<string, string> = { pending: "gold", indexing: "blue", ready: "green", error: "red", deleting: "default" };

function documentMeta(doc: DocumentMeta) {
  const size = doc.char_count ? `${doc.char_count.toLocaleString()} 字` : `${Math.max(1, Math.round(doc.byte_size / 1024))} KB`;
  return doc.segment_count ? `${size} · ${doc.segment_count} 段` : size;
}

export default function DocumentsPage() {
  const { modal } = App.useApp();
  const [documents, setDocuments] = useState<DocumentMeta[]>([]);
  const [preview, setPreview] = useState<DocumentPreview | null>(null);
  const [windowTarget, setWindowTarget] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [merge, setMerge] = useState(true);
  const [bookTitle, setBookTitle] = useState("");
  const [error, setError] = useState("");
  const [params] = useSearchParams();
  const refresh = useCallback(async () => { setDocuments((await listDocuments()).documents); }, []);
  const previewGate = useRef(latestRequest());
  const [previewLoading, setPreviewLoading] = useState(false);
  const selected = useRef<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const openPage = useCallback(async (id: string, offset = 0) => {
    const ticket = previewGate.current.begin();
    selected.current = id; setPreview(null); setPreviewLoading(true); setError(""); setWindowTarget(null);
    try { const result = await getDocument(id, offset, PAGE_SIZE); if (previewGate.current.current(ticket)) setPreview(result); }
    catch (e) { if (previewGate.current.current(ticket)) setError("来源不可用：文档可能已删除，或本地服务暂时不可用。" + (e instanceof Error ? " " + e.message : "")); }
    finally { if (previewGate.current.current(ticket)) setPreviewLoading(false); }
  }, []);

  const openChunk = useCallback(async (id: string, chunkId: string) => {
    const ticket = previewGate.current.begin();
    selected.current = id; setPreview(null); setPreviewLoading(true); setError(""); setWindowTarget(chunkId);
    try {
      const result = await getDocumentChunk(id, chunkId);
      if (previewGate.current.current(ticket)) {
        setPreview({ document: result.document, segments: result.segments, chunks: result.chunks, offset: 0, limit: result.chunks.length, chunk_total: result.chunk_total });
      }
    } catch (e) { if (previewGate.current.current(ticket)) setError("引用片段不可用：文档可能已删除，或本地服务暂时不可用。" + (e instanceof Error ? " " + e.message : "")); }
    finally { if (previewGate.current.current(ticket)) setPreviewLoading(false); }
  }, []);

  useEffect(() => () => previewGate.current.invalidate(), []);
  useEffect(() => {
    void refresh().catch(e => setError(e.message));
    const timer = setInterval(() => void refresh().catch(() => undefined), 2000);
    return () => clearInterval(timer);
  }, [refresh]);
  useEffect(() => {
    const id = params.get("id");
    if (!id) return;
    const chunk = params.get("chunk");
    if (chunk) void openChunk(id, chunk);
    else void openPage(id, 0);
  }, [params, openPage, openChunk]);

  useEffect(() => {
    if (preview && windowTarget) document.getElementById(windowTarget)?.scrollIntoView({ block: "center" });
  }, [preview, windowTarget]);

  const upload = async (files: FileList | null) => {
    if (!files) return;
    const list = Array.from(files);
    if (!list.length) return;
    setBusy(true); setError("");
    try {
      if (list.length > 1 && merge) {
        await uploadDocuments(list, { merge: true, title: bookTitle.trim() || undefined });
      } else {
        for (const file of list) await uploadDocument(file);
      }
      await refresh();
    } catch (e) { setError(e instanceof Error ? e.message : "上传失败"); }
    finally { setBusy(false); }
  };

  const remove = (id: string) => modal.confirm({
    title: "删除此文档和检索索引？",
    okText: "删除", okButtonProps: { danger: true }, cancelText: "取消",
    onOk: async () => {
      try {
        await deleteDocument(id);
        if (selected.current === id) { previewGate.current.invalidate(); selected.current = null; setPreview(null); setWindowTarget(null); setPreviewLoading(false); }
        await refresh();
      } catch (e) { setError(e instanceof Error ? e.message : "删除失败"); }
    },
  });

  const offsetPage = preview ? Math.floor(preview.offset / PAGE_SIZE) + 1 : 1;

  return (
    <section className="page knowledge-page">
      <header className="page-head">
        <div>
          <h1>本地知识库</h1>
          <p>Markdown / TXT · 文件不出本机 · 单文件与合并导入最大 32 MB</p>
        </div>
      </header>
      {error && <Alert type="error" showIcon message={error} style={{ margin: "8px 0" }} />}

      <div className="knowledge-layout">
        <section className="document-list" aria-label="文档列表">
          <div className="upload-zone">
            <Button type="primary" ghost icon={<UploadOutlined />} loading={busy} onClick={() => fileInput.current?.click()}>
              {busy ? "上传中…" : "导入文档"}
            </Button>
            <input
              ref={fileInput}
              aria-label="导入文档"
              type="file"
              multiple
              accept=".md,.markdown,.txt"
              disabled={busy}
              className="visually-hidden"
              onChange={e => { void upload(e.target.files); e.target.value = ""; }}
            />
            <div className="upload-options">
              <Checkbox checked={merge} disabled={busy} onChange={e => setMerge(e.target.checked)}>多文件合并为一本书</Checkbox>
              {merge && (
                <Input aria-label="书名" placeholder="书名（可选，默认取第一个文件名）" value={bookTitle} maxLength={200} disabled={busy} onChange={e => setBookTitle(e.target.value)} />
              )}
            </div>
          </div>

          {!documents.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="导入资料后即可在对话中开启知识库问答。" />}
          {documents.map(doc => (
            <article className="document-item" key={doc.document_id}>
              <button className="doc-title" onClick={() => void openPage(doc.document_id, 0)}>{doc.title}</button>
              <div className="row-gap">
                <Tag color={statusColor[doc.status]}>{labels[doc.status] || doc.status}</Tag>
                <span className="muted">{doc.indexed_chunks}/{doc.chunk_count} 片段 · {documentMeta(doc)}</span>
              </div>
              {doc.error && <Alert type="error" showIcon message={doc.error} style={{ marginTop: 6 }} />}
              <div className="row-gap" style={{ marginTop: 6 }}>
                <Button size="small" disabled={doc.status === "indexing" || doc.status === "pending"}
                  onClick={() => void reindexDocument(doc.document_id).then(refresh).catch(e => setError(e.message))}>重建索引</Button>
                <Button size="small" danger onClick={() => remove(doc.document_id)}>删除</Button>
              </div>
            </article>
          ))}
        </section>

        <section className="document-preview" aria-label="原文与来源">
          {previewLoading ? <Spin tip="正在读取原文…"><div style={{ height: 80 }} /></Spin> : preview ? (
            <>
              <Typography.Title level={4} style={{ marginTop: 0 }}>{preview.document.title}</Typography.Title>
              <p className="muted">{documentMeta(preview.document)} · {preview.chunk_total} 个片段{windowTarget ? " · 已定位到引用片段" : ""}</p>
              {preview.segments.length > 0 && (
                <Collapse
                  className="flat-collapse"
                  defaultActiveKey={["outline"]}
                  items={[{
                    key: "outline",
                    label: `目录 · ${preview.segments.length} 段`,
                    children: (
                      <ol className="segment-outline">
                        {preview.segments.map(segment => (
                          <li key={segment.segment_id}>
                            <button className="segment-link" onClick={() => void openPage(preview.document.document_id, segment.chunk_start_order ?? 0)}>
                              {segment.title || `第${segment.ordinal + 1}段`}<small>行 {segment.start_line}–{segment.end_line}</small>
                            </button>
                          </li>
                        ))}
                      </ol>
                    ),
                  }]}
                />
              )}
              <div className="chunk-page-head">
                {windowTarget && preview.chunks.length
                  ? `片段 ${preview.chunks[0].order + 1}–${preview.chunks[preview.chunks.length - 1].order + 1} / ${preview.chunk_total} · 已定位到引用`
                  : `片段 ${preview.chunks.length ? preview.offset + 1 : 0}–${preview.offset + preview.chunks.length} / ${preview.chunk_total}`}
              </div>
              {preview.chunks.map(chunk => (
                <article key={chunk.chunk_id} id={chunk.chunk_id} className={`source-chunk ${windowTarget === chunk.chunk_id ? "highlighted" : ""}`}>
                  <h4>{chunk.heading || "正文"} <small>行 {chunk.start_line}–{chunk.end_line}</small></h4>
                  <pre className="source-text">{chunk.text}</pre>
                </article>
              ))}
              {!windowTarget
                ? <Pagination
                    size="small"
                    className="chunk-pager"
                    current={offsetPage}
                    pageSize={PAGE_SIZE}
                    total={preview.chunk_total}
                    onChange={page => void openPage(preview.document.document_id, (page - 1) * PAGE_SIZE)}
                    showSizeChanger={false}
                    showTotal={() => `共 ${preview.chunk_total} 个片段`}
                  />
                : <div className="chunk-pager"><Button size="small" onClick={() => void openPage(preview.document.document_id, 0)}>返回分页浏览</Button></div>}
            </>
          ) : <Empty description="选择文档查看结构片段；对话的引用可跳回这里。" />}
        </section>
      </div>
    </section>
  );
}
