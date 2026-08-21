export function Header() {
  return (
    <header className="topbar">
      <div>
        <span className="eyebrow">Operations workspace</span>
        <h1>Incident command</h1>
      </div>
      <div className="backend-state" title="Data is requested from the configured backend">
        <span className="status-dot" /> Backend-connected views
      </div>
    </header>
  );
}
