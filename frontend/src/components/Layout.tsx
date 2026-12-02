import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

export function Layout() {
  const { logout } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="app-shell">
      <header className="topbar no-print">
        <div className="topbar-inner">
          <NavLink to="/" className="brand">
            <span className="brand-mark">瞳</span>
            <span>
              瞳知
              <span className="brand-sub" style={{ marginLeft: 8 }}>
                眼底多病辅助筛查与证据可视化平台
              </span>
            </span>
          </NavLink>
          <nav className="nav">
            <NavLink to="/" end className={({ isActive }) => (isActive ? "active" : "")}>
              上传分析
            </NavLink>
            <NavLink to="/history" className={({ isActive }) => (isActive ? "active" : "")}>
              历史任务
            </NavLink>
          </nav>
          <div className="topbar-spacer" />
          <button
            className="btn btn-sm btn-ghost"
            onClick={() => {
              logout();
              navigate("/");
            }}
          >
            退出
          </button>
        </div>
      </header>
      <main className="container">
        <Outlet />
      </main>
    </div>
  );
}
