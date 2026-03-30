import { NavLink } from 'react-router-dom';
import { FileSpreadsheet, Wand2, Link2, Clock, Settings } from 'lucide-react';

const navItems = [
  { path: '/', icon: FileSpreadsheet, label: 'Smart Parse' },
  { path: '/transform', icon: Wand2, label: 'Transform' },
  { path: '/connections', icon: Link2, label: 'Connections' },
  { path: '/history', icon: Clock, label: 'History' },
  { path: '/admin', icon: Settings, label: 'Admin' },
];

export default function Sidebar() {
  return (
    <aside
      className="fixed top-0 left-0 h-screen flex flex-col items-center py-6 gap-2 z-50"
      style={{
        width: 'var(--sidebar-width)',
        backgroundColor: 'var(--color-sidebar)',
      }}
    >
      <div className="mb-6">
        <div
          className="w-8 h-8 rounded flex items-center justify-center font-bold text-sm"
          style={{ backgroundColor: 'var(--color-indigo)', color: '#e1e0ff' }}
        >
          E
        </div>
      </div>

      <nav className="flex flex-col gap-1 flex-1">
        {navItems.map(({ path, icon: Icon, label }) => (
          <NavLink
            key={path}
            to={path}
            title={label}
            className={({ isActive }) =>
              `relative flex items-center justify-center w-10 h-10 rounded transition-colors ${
                isActive
                  ? 'text-[var(--color-indigo)]'
                  : 'text-[var(--color-outline)] hover:text-[var(--color-surface-highest)]'
              }`
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <span
                    className="absolute left-0 top-1/2 -translate-y-1/2 w-[2px] h-5 rounded-r"
                    style={{ backgroundColor: 'var(--color-indigo)' }}
                  />
                )}
                <Icon className="w-5 h-5" />
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
