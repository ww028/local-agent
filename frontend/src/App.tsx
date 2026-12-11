import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import ChatPage from "./pages/ChatPage";
import DocumentsPage from "./pages/DocumentsPage";
import RunsPage from "./pages/RunsPage";
import JobsPage from "./pages/JobsPage";
import TerminalPage from "./pages/TerminalPage";
import BrowserPage from "./pages/BrowserPage";
import MemoryPage from "./pages/MemoryPage";
import PrecheckPage from "./pages/PrecheckPage";
import RulesPage from "./pages/RulesPage";

const ICONS: Record<string, string> = {
  chat: "M4 4h12a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H8l-4 3V5a1 1 0 0 1 1-1Z",
  terminal: "M3 4h14v10H3zM3 4l14 10M6.5 14 5 15.5h6",
  jobs: "M5 3h11v14H5zM8 7h5M8 10h5M8 13h3",
  docs: "M4 3h8l3 3v11H4zM12 3v3h3",
  browser: "M2 3h14v12H2zM2 6h14M4 4.5h1M7 4.5h1",
  runs: "M9 3a6 6 0 1 1 0 12 6 6 0 0 1 0-12ZM9 6v4l3 2",
};

function Icon({ name }: { name: string }) {
  return (
    <svg className="nav-icon" viewBox="0 0 18 18" width="16" height="16" aria-hidden="true">
      <path d={ICONS[name]} fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

export default function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(max-width: 760px)").matches,
  );
  useEffect(() => {
    const media = window.matchMedia("(max-width: 760px)");
    const onChange = (event: MediaQueryListEvent) => setSidebarCollapsed(event.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return (
    <div className={`layout${sidebarCollapsed ? " sidebar-collapsed" : ""}`}>
      <aside className="sidebar" aria-label="主导航">
        <div className="brand-row">
          <span className="brand">local-agent</span>
          <button className="sidebar-toggle" type="button" onClick={() => setSidebarCollapsed(value => !value)} aria-label={sidebarCollapsed ? "展开导航" : "收起导航"} aria-expanded={!sidebarCollapsed} title={sidebarCollapsed ? "展开导航" : "收起导航"}>
            <svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true"><path d="M3 3h12v12H3zM7 3v12" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round"/></svg>
          </button>
        </div>
        <span className="brand-sub">本地优先 · 完全离线</span>
        <nav>
          <NavLink to="/" end aria-label="对话" title="对话"><Icon name="chat" /><span>对话</span></NavLink>
          <NavLink to="/documents" aria-label="知识库" title="知识库"><Icon name="docs" /><span>知识库</span></NavLink>
          <NavLink to="/precheck" aria-label="材料预审 · 实验" title="材料预审 · 实验"><Icon name="jobs" /><span>材料预审 · 实验</span></NavLink>
          <NavLink to="/rules" aria-label="规则工作台 · Aim 2" title="规则工作台 · Aim 2：PRD 拆规则、人工确认后按版本执行"><Icon name="jobs" /><span>规则工作台 · Aim 2</span></NavLink>
          <NavLink to="/terminal" aria-label="AI终端 · 实验" title="AI终端 · 实验：命令可能修改文件或结束进程，使用前检查计划"><Icon name="terminal" /><span>AI终端 · 实验</span></NavLink>
          <NavLink to="/browser" aria-label="浏览器读取 · 实验" title="浏览器读取 · 实验"><Icon name="browser" /><span>浏览器读取 · 实验</span></NavLink>
          <NavLink to="/memory" aria-label="项目记忆" title="项目记忆"><Icon name="docs" /><span>项目记忆</span></NavLink>
          <NavLink to="/jobs" aria-label="任务中心" title="任务中心"><Icon name="jobs" /><span>任务中心</span></NavLink>
          <NavLink to="/runs" aria-label="执行记录" title="执行记录"><Icon name="runs" /><span>执行记录</span></NavLink>
        </nav>
        <div id="sidebar-conversations" className="sidebar-conversations" />
        <div className="side-user">
          <span className="side-avatar">L</span>
          <span className="side-user-text"><b>本机</b><small>离线 · 无需登录</small></span>
          <svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><circle cx="8" cy="8" r="3" fill="none" stroke="currentColor" strokeWidth="1.1"/><path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M12.6 3.4l-1.4 1.4M4.8 11.2l-1.4 1.4" stroke="currentColor" strokeWidth="1.1"/></svg>
        </div>
      </aside>
      <main className="content">
        <Routes>
          <Route path="/" element={<ChatPage />} />
          <Route path="/terminal" element={<TerminalPage />} />
          <Route path="/browser" element={<BrowserPage />} />
          <Route path="/memory" element={<MemoryPage />} />
          <Route path="/jobs" element={<JobsPage />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/precheck" element={<PrecheckPage />} />
          <Route path="/rules" element={<RulesPage />} />
          <Route path="/runs" element={<RunsPage />} />
        </Routes>
      </main>
    </div>
  );
}
