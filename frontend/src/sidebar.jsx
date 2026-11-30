import { Icon } from "./icons.jsx";

function NavItem({ icon, label, onClick, active = false, disabled = false }) {
  return (
    <button
      type="button"
      className={`nav-item${active ? " active" : ""}`}
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      aria-current={active ? "page" : undefined}
    >
      <Icon name={icon} size={18} />
      <span className="nav-label">{label}</span>
    </button>
  );
}

export function Sidebar({ collapsed, onToggle, panel, canNewChat, onNewChat, onPanel }) {
  const toggleLabel = collapsed ? "Expand sidebar" : "Collapse sidebar";
  return (
    <nav className={`sidebar${collapsed ? " collapsed" : ""}`} aria-label="Main">
      <div className="sidebar-top">
        <span className="brand-mark" aria-hidden="true">
          <Icon name="sparkle" size={16} />
        </span>
        <button
          type="button"
          className="icon-btn"
          onClick={onToggle}
          aria-label={toggleLabel}
          title={toggleLabel}
        >
          <Icon name="panel" size={18} />
        </button>
      </div>
      <NavItem icon="plus" label="New chat" onClick={onNewChat} disabled={!canNewChat} />
      <NavItem
        icon="clock"
        label="History"
        onClick={() => onPanel("history")}
        active={panel === "history"}
      />
      <NavItem
        icon="sliders"
        label="Settings"
        onClick={() => onPanel("settings")}
        active={panel === "settings"}
      />
      <div className="spacer" />
    </nav>
  );
}