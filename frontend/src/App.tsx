import { useEffect, useState } from "react";
import { Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Button, Menu, Tooltip } from "antd";
import {
  AuditOutlined,
  BookOutlined,
  CodeOutlined,
  DatabaseOutlined,
  GlobalOutlined,
  HistoryOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  MessageOutlined,
  ProfileOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";
import type { MenuProps } from "antd";
import ChatPage from "./pages/ChatPage";
import DocumentsPage from "./pages/DocumentsPage";
import RunsPage from "./pages/RunsPage";
import JobsPage from "./pages/JobsPage";
import TerminalPage from "./pages/TerminalPage";
import BrowserPage from "./pages/BrowserPage";
import MemoryPage from "./pages/MemoryPage";
import PrecheckPage from "./pages/PrecheckPage";
import RulesPage from "./pages/RulesPage";

const NAV: MenuProps["items"] = [
  { key: "/", icon: <MessageOutlined />, label: "对话" },
  { key: "/documents", icon: <DatabaseOutlined />, label: "知识库" },
  { key: "/precheck", icon: <AuditOutlined />, label: "材料预审" },
  { key: "/rules", icon: <ProfileOutlined />, label: "规则工作台" },
  { key: "/terminal", icon: <CodeOutlined />, label: "AI终端" },
  { key: "/browser", icon: <GlobalOutlined />, label: "浏览器读取" },
  { key: "/memory", icon: <BookOutlined />, label: "项目记忆" },
  { key: "/jobs", icon: <UnorderedListOutlined />, label: "任务中心" },
  { key: "/runs", icon: <HistoryOutlined />, label: "执行记录" },
];

const TITLES: Record<string, string> = {
  "/": "对话",
  "/documents": "知识库",
  "/precheck": "材料预审 · 实验",
  "/rules": "规则工作台 · Aim 2",
  "/terminal": "AI终端 · 实验",
  "/browser": "浏览器读取 · 实验",
  "/memory": "项目记忆",
  "/jobs": "任务中心",
  "/runs": "执行记录",
};

export default function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(max-width: 760px)").matches,
  );
  useEffect(() => {
    const media = window.matchMedia("(max-width: 760px)");
    const onChange = (event: MediaQueryListEvent) => setCollapsed(event.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  const selected = location.pathname === "/" ? "/" : `/${location.pathname.split("/")[1]}`;

  return (
    <div className={`layout${collapsed ? " sidebar-collapsed" : ""}`}>
      <aside className="sidebar" aria-label="主导航">
        <div className="brand-row">
          {!collapsed && <span className="brand">local-agent</span>}
          <Tooltip title={collapsed ? "展开导航" : "收起导航"} placement="right">
            <Button
              className="sidebar-toggle"
              type="text"
              size="small"
              aria-label={collapsed ? "展开导航" : "收起导航"}
              aria-expanded={!collapsed}
              onClick={() => setCollapsed(value => !value)}
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            />
          </Tooltip>
        </div>
        {!collapsed && <span className="brand-sub">本地优先 · 完全离线</span>}
        <Menu
          mode="inline"
          inlineCollapsed={collapsed}
          selectedKeys={[selected]}
          items={NAV}
          onClick={({ key }) => navigate(key)}
          aria-label="主导航菜单"
        />
        <div id="sidebar-conversations" className="sidebar-conversations" />
        <div className="side-user">
          <span className="side-avatar">L</span>
          {!collapsed && (
            <span className="side-user-text">
              <b>本机</b>
              <small>离线 · 无需登录</small>
            </span>
          )}
        </div>
      </aside>
      <main className="content" aria-label={TITLES[selected] || "工作台"}>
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
