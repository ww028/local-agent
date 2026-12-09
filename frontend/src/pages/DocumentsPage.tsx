import { useCallback, useEffect, useRef, useState } from "react";
import { latestRequest } from '../api/latestRequest';
import { useSearchParams } from "react-router-dom";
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
const labels: Record<string,string> = { pending:"待索引", indexing:"索引中", ready:"可检索", error:"索引失败", deleting:"删除中" };

function documentMeta(doc: DocumentMeta) {
  const size = doc.char_count ? `${doc.char_count.toLocaleString()} 字` : `${Math.max(1, Math.round(doc.byte_size / 1024))} KB`;
  return doc.segment_count ? `${size} · ${doc.segment_count} 段` : size;
}

export default function DocumentsPage() {
  const [documents,setDocuments]=useState<DocumentMeta[]>([]);
  const [preview,setPreview]=useState<DocumentPreview|null>(null);
  const [windowTarget,setWindowTarget]=useState<string|null>(null);
  const [busy,setBusy]=useState(false);
  const [merge,setMerge]=useState(true);
  const [bookTitle,setBookTitle]=useState("");
  const [error,setError]=useState("");
  const [params]=useSearchParams();
  const refresh=useCallback(async()=>{ setDocuments((await listDocuments()).documents); },[]);
  const previewGate=useRef(latestRequest());
  const [previewLoading,setPreviewLoading]=useState(false);
  const selected=useRef<string|null>(null);

  const openPage=useCallback(async(id:string,offset=0)=>{
    const ticket=previewGate.current.begin();selected.current=id;setPreview(null);setPreviewLoading(true);setError("");setWindowTarget(null);
    try { const result=await getDocument(id,offset,PAGE_SIZE);if(previewGate.current.current(ticket))setPreview(result); }
    catch(e){if(previewGate.current.current(ticket))setError('来源不可用：文档可能已删除，或本地服务暂时不可用。'+(e instanceof Error?' '+e.message:''));}
    finally{if(previewGate.current.current(ticket))setPreviewLoading(false);}
  },[]);

  const openChunk=useCallback(async(id:string,chunkId:string)=>{
    const ticket=previewGate.current.begin();selected.current=id;setPreview(null);setPreviewLoading(true);setError("");setWindowTarget(chunkId);
    try {
      const result=await getDocumentChunk(id,chunkId);
      if(previewGate.current.current(ticket))setPreview({
        document:result.document,
        segments:result.segments,
        chunks:result.chunks,
        offset:0,
        limit:result.chunks.length,
        chunk_total:result.chunk_total,
      });
    }
    catch(e){if(previewGate.current.current(ticket))setError('引用片段不可用：文档可能已删除，或本地服务暂时不可用。'+(e instanceof Error?' '+e.message:''));}
    finally{if(previewGate.current.current(ticket))setPreviewLoading(false);}
  },[]);

  useEffect(()=>()=>previewGate.current.invalidate(),[]);
  useEffect(()=>{ void refresh().catch(e=>setError(e.message));const timer=setInterval(()=>void refresh().catch(()=>undefined),2000);return()=>clearInterval(timer); },[refresh]);
  useEffect(()=>{
    const id=params.get("id");
    if(!id)return;
    const chunk=params.get("chunk");
    if(chunk)void openChunk(id,chunk);
    else void openPage(id,0);
  },[params,openPage,openChunk]);

  useEffect(()=>{
    if(preview&&windowTarget)document.getElementById(windowTarget)?.scrollIntoView({block:"center"});
  },[preview,windowTarget]);

  const upload=async(files:FileList|null)=>{
    if(!files)return;
    const list=Array.from(files);
    if(!list.length)return;
    setBusy(true);setError("");
    try {
      if(list.length>1&&merge){
        await uploadDocuments(list,{merge:true,title:bookTitle.trim()||undefined});
      } else {
        for(const file of list) await uploadDocument(file);
      }
      await refresh();
    }
    catch(e){setError(e instanceof Error?e.message:"上传失败");}
    finally{setBusy(false);}
  };

  const remove=async(id:string)=>{ if(!confirm("删除此文档和检索索引？"))return;try{await deleteDocument(id);if(selected.current===id){previewGate.current.invalidate();selected.current=null;setPreview(null);setWindowTarget(null);setPreviewLoading(false);}await refresh();}catch(e){setError(e instanceof Error?e.message:"删除失败");} };

  return <div className="knowledge-page">
    <header><h2>本地知识库</h2><p>Markdown / TXT · 文件不出本机 · 单文件与合并导入最大 32 MB</p></header>
    {error&&<p className="error" role="alert">{error}</p>}
    <div className="knowledge-layout">
      <section className="document-list">
        <label className="upload-zone">{busy?"上传中…":"＋ 导入文档"}<input aria-label="导入文档" type="file" multiple accept=".md,.markdown,.txt" disabled={busy} onChange={e=>{void upload(e.target.files);e.target.value="";}} /></label>
        <div className="upload-options">
          <label><input type="checkbox" checked={merge} disabled={busy} onChange={e=>setMerge(e.target.checked)} /> 多文件合并为一本书</label>
          {merge&&<input aria-label="书名" placeholder="书名（可选，默认取第一个文件名）" value={bookTitle} maxLength={200} disabled={busy} onChange={e=>setBookTitle(e.target.value)} />}
        </div>
        {!documents.length&&<p className="empty">导入资料后即可在对话中开启知识库问答。</p>}
        {documents.map(doc=><article className="document-item" key={doc.document_id}>
          <button onClick={()=>void openPage(doc.document_id,0)}>{doc.title}</button>
          <p><span className={`badge ${doc.status}`}>{labels[doc.status]||doc.status}</span> · {doc.indexed_chunks}/{doc.chunk_count} 片段</p>
          <p className="document-meta">{documentMeta(doc)}</p>
          {doc.error&&<p className="error">{doc.error}</p>}
          <div><button disabled={doc.status==="indexing"||doc.status==="pending"} onClick={()=>void reindexDocument(doc.document_id).then(refresh).catch(e=>setError(e.message))}>重建索引</button> <button onClick={()=>void remove(doc.document_id)}>删除</button></div>
        </article>)}
      </section>
      <section className="document-preview">
        {previewLoading?<p role="status">正在读取原文…</p>:preview?<>
          <h3>{preview.document.title}</h3>
          <p className="document-meta">{documentMeta(preview.document)} · {preview.chunk_total} 个片段{windowTarget?" · 已定位到引用片段":""}</p>
          {preview.segments.length>0&&<details className="segment-outline" open>
            <summary>目录 · {preview.segments.length} 段</summary>
            <ol>{preview.segments.map(segment=><li key={segment.segment_id}>
              <button className="segment-link" onClick={()=>void openPage(preview.document.document_id,segment.chunk_start_order??0)}>
                {segment.title||`第${segment.ordinal+1}段`}<small>行 {segment.start_line}–{segment.end_line}</small>
              </button>
            </li>)}</ol>
          </details>}
          <div className="chunk-page-head">{windowTarget&&preview.chunks.length
            ? `片段 ${preview.chunks[0].order+1}–${preview.chunks[preview.chunks.length-1].order+1} / ${preview.chunk_total} · 已定位到引用`
            : `片段 ${preview.chunks.length?preview.offset+1:0}–${preview.offset+preview.chunks.length} / ${preview.chunk_total}`}</div>
          {preview.chunks.map(chunk=><article key={chunk.chunk_id} id={chunk.chunk_id} className={`source-chunk ${windowTarget===chunk.chunk_id?"highlighted":""}`}>
            <h4>{chunk.heading||"正文"} <small>行 {chunk.start_line}–{chunk.end_line}</small></h4><pre className="source-text">{chunk.text}</pre>
          </article>)}
          {!windowTarget
            ? <div className="chunk-pager">
                <button disabled={preview.offset<=0} onClick={()=>void openPage(preview.document.document_id,Math.max(0,preview.offset-PAGE_SIZE))}>上一页</button>
                <button disabled={preview.offset+preview.chunks.length>=preview.chunk_total} onClick={()=>void openPage(preview.document.document_id,preview.offset+PAGE_SIZE)}>下一页</button>
              </div>
            : <div className="chunk-pager"><button onClick={()=>void openPage(preview.document.document_id,0)}>返回分页浏览</button></div>}
        </>:<div className="empty"><h3>原文与来源</h3><p>选择文档查看结构片段；对话的引用可跳回这里。</p></div>}
      </section>
    </div>
  </div>;
}
