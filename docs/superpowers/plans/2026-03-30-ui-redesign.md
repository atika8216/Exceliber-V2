# Exceliber UI Redesign — "The Monolith & The Void" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign the entire Exceliber frontend from a SaaS-template feel to a premium, Apple-caliber UI using the "Monolith & Void" design system — a 56px dark sidebar, monochromatic palette, Electric Indigo accents, extreme whitespace, and tonal layering instead of borders.

**Architecture:** Replace the top-nav gradient header with a fixed 56px sidebar ("The Monolith") and an expansive white content area ("The Void"). All components shift from border-heavy cards to tonal-layered surfaces with background-shift containers. Progress indication moves from chunky bars to a 2px "Intelligence Trace" gradient at the top of the content area.

**Tech Stack:** React 19, TypeScript 5.9, Tailwind CSS v4 (via `@tailwindcss/vite`), Zustand 5, lucide-react icons, Inter font

---

## File Structure

| File | Responsibility | Action |
|------|---------------|--------|
| `frontend/src/index.css` | Design tokens, global styles, animations | **Rewrite** — new monochromatic palette, sidebar styles, Intelligence Trace animation |
| `frontend/src/App.tsx` | App shell layout + routing | **Rewrite** — sidebar nav replacing top nav |
| `frontend/src/components/Sidebar.tsx` | The Monolith — 56px icon sidebar | **Create** |
| `frontend/src/components/IntelligenceTrace.tsx` | 2px animated gradient progress bar | **Create** |
| `frontend/src/components/FileUploader.tsx` | Upload drop zone | **Rewrite** — minimal, no dashed border, tonal surface |
| `frontend/src/components/SetupPanel.tsx` | AI model selector | **Rewrite** — inline compact selector |
| `frontend/src/components/ProgressBar.tsx` | Step-by-step progress | **Rewrite** — use Intelligence Trace, step list with dots |
| `frontend/src/components/ActivityLog.tsx` | SSE event log | **Modify** — restyle to match dark terminal aesthetic |
| `frontend/src/components/ConnectionBanner.tsx` | Health status bar | **Rewrite** — subtle top-of-content banner |
| `frontend/src/components/SheetPreview.tsx` | Sheet tabs + raw grid | **Modify** — remove border cards, use tonal surfaces |
| `frontend/src/components/TableDetector.tsx` | Detected tables list + actions | **Rewrite** — spacing-based separation, accent pill active state |
| `frontend/src/components/AIInsights.tsx` | AI summary/purpose card | **Rewrite** — clean tonal surface, no gradient bg |
| `frontend/src/components/AISuggestions.tsx` | Per-table suggestions | **Modify** — restyle to match palette |
| `frontend/src/components/ActivityBadge.tsx` | Async op status chips | **Modify** — dots + label, remove colored pills |
| `frontend/src/components/QualityBadge.tsx` | Quality score + issues | **Modify** — tonal style, remove colored bg |
| `frontend/src/components/NormalizedPreview.tsx` | Normalized table preview | **Modify** — restyle, remove borders |
| `frontend/src/components/LoadToTableDialog.tsx` | 3-step wizard modal | **Modify** — ambient shadow modal, tonal steps |
| `frontend/src/components/UndoToast.tsx` | Bottom undo pills | **Modify** — restyle |
| `frontend/src/components/CodeEditor.tsx` | Monaco + run/explain | **Modify** — restyle wrapper |
| `frontend/src/components/PromptBar.tsx` | Prompt input + generate | **Modify** — underline style input |
| `frontend/src/components/DataPreview.tsx` | Transform output table | **Modify** — restyle |
| `frontend/src/components/ErrorBoundary.tsx` | Fallback UI | **Modify** — minimal restyle |
| `frontend/src/pages/SmartParse.tsx` | Smart Parse page | **Modify** — compose redesigned sub-components, layout changes |
| `frontend/src/pages/CombineTransform.tsx` | Transform page | **Modify** — layout + style pass |
| `frontend/src/pages/History.tsx` | Job history | **Rewrite** — modern table, no borders |
| `frontend/src/pages/Connections.tsx` | Connections manager | **Modify** — restyle cards + modal |
| `frontend/src/pages/Admin.tsx` | Settings/admin | **Modify** — restyle tabs + forms |

---

## Design Token Reference (from Stitch)

```
Primary:          #000000 (buttons, text)
Electric Indigo:  #6366F1 / #494bd6 (interactive accents only)
Deep Indigo:      #201cb4 (tertiary, used sparingly)

Surface:          #fcf8f9
Surface Dim:      #dcd9da
Surface Container Low:   #f6f3f4
Surface Container:       #f0edee
Surface Container High:  #ebe7e8
Surface Container Highest: #e5e2e3
Surface Lowest (white):  #ffffff

On Surface:       #1c1b1c
On Surface Variant: #474747
Outline:          #777777
Outline Variant:  #c6c6c6

Sidebar (Monolith):      #0A0A0B
Sidebar Active Icon:     #6366F1 with 2px left pill

Error:            #ba1a1a
Success:          #10b981 (keep existing)
Warning:          #f59e0b (keep existing)

Font: Inter — Semibold -0.02em tracking for headlines
Roundness: 4px (round-four → rounded)
Shadows: Only on floating modals: box-shadow: 0 20px 50px rgba(0, 0, 0, 0.04)
```

---

### Task 1: Design System Foundation — CSS Tokens & Global Styles

**Files:**
- Rewrite: `frontend/src/index.css`

- [ ] **Step 1: Rewrite `index.css` with new design tokens**

```css
@import "tailwindcss";

:root {
  --color-primary: #000000;
  --color-indigo: #6366F1;
  --color-indigo-deep: #201cb4;
  --color-indigo-dim: #494bd6;

  --color-surface: #fcf8f9;
  --color-surface-dim: #dcd9da;
  --color-surface-lowest: #ffffff;
  --color-surface-low: #f6f3f4;
  --color-surface-container: #f0edee;
  --color-surface-high: #ebe7e8;
  --color-surface-highest: #e5e2e3;

  --color-on-surface: #1c1b1c;
  --color-on-surface-variant: #474747;
  --color-outline: #777777;
  --color-outline-variant: #c6c6c6;

  --color-sidebar: #0A0A0B;
  --color-sidebar-hover: #1a1a1b;

  --color-success: #10b981;
  --color-warning: #f59e0b;
  --color-danger: #ba1a1a;
  --color-error-container: #ffdad6;

  --shadow-modal: 0 20px 50px rgba(0, 0, 0, 0.04);
  --sidebar-width: 56px;
}

body {
  margin: 0;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  background-color: var(--color-surface);
  color: var(--color-on-surface);
}

@keyframes intelligenceTrace {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(200%); }
}

@keyframes toastSlideIn {
  from { opacity: 0; transform: translateY(1rem); }
  to { opacity: 1; transform: translateY(0); }
}

@keyframes pulseIndigo {
  0%, 100% { opacity: 0.6; }
  50% { opacity: 1; }
}

@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}

@keyframes suggestionApplied {
  0% { background-color: rgba(16, 185, 129, 0.3); transform: scale(1.005); }
  100% { background-color: rgba(16, 185, 129, 0.05); transform: scale(1); }
}

@keyframes suggestionUndone {
  0% { background-color: rgba(186, 26, 26, 0.15); }
  100% { background-color: transparent; }
}

@keyframes progressShimmer {
  0% { background-position: -200% 0; }
  100% { background-position: 200% 0; }
}

.dark-scrollbar::-webkit-scrollbar {
  width: 4px;
}
.dark-scrollbar::-webkit-scrollbar-track {
  background: transparent;
}
.dark-scrollbar::-webkit-scrollbar-thumb {
  background: var(--color-outline);
  border-radius: 2px;
}
```

> **IMPORTANT:** Also add an Inter font import to `frontend/index.html` inside `<head>`:
> ```html
> <link rel="preconnect" href="https://fonts.googleapis.com">
> <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
> <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
> ```

- [ ] **Step 2: Verify the dev server starts and the new tokens load**

Run: `cd frontend && npm run dev`
Open `http://localhost:5173` — background should be `#fcf8f9` (very subtle warm grey), text `#1c1b1c`

- [ ] **Step 3: Commit**

```bash
git add frontend/src/index.css
git commit -m "feat(ui): replace design tokens with Monolith & Void palette"
```

---

### Task 2: App Shell — The Monolith Sidebar

**Files:**
- Create: `frontend/src/components/Sidebar.tsx`
- Rewrite: `frontend/src/App.tsx`

- [ ] **Step 1: Create `Sidebar.tsx`**

```tsx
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
```

- [ ] **Step 2: Rewrite `App.tsx` with sidebar layout**

```tsx
import { Routes, Route } from 'react-router-dom';
import SmartParse from './pages/SmartParse';
import CombineTransform from './pages/CombineTransform';
import Connections from './pages/Connections';
import History from './pages/History';
import Admin from './pages/Admin';
import Sidebar from './components/Sidebar';
import ConnectionBanner from './components/ConnectionBanner';
import ErrorBoundary from './components/ErrorBoundary';

export default function App() {
  return (
    <div className="min-h-screen flex">
      <Sidebar />

      <div
        className="flex-1 flex flex-col min-h-screen"
        style={{ marginLeft: 'var(--sidebar-width)' }}
      >
        <ConnectionBanner />

        <main className="flex-1 px-12 py-10 max-w-[1200px] w-full mx-auto">
          <ErrorBoundary>
            <Routes>
              <Route path="/" element={<SmartParse />} />
              <Route path="/transform" element={<CombineTransform />} />
              <Route path="/connections" element={<Connections />} />
              <Route path="/history" element={<History />} />
              <Route path="/admin" element={<Admin />} />
            </Routes>
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
```

- [ ] **Step 3: Mount `IntelligenceTrace` in `App.tsx`**

Add the IntelligenceTrace import and render it in the App shell so it's available globally. Wire it to a simple global loading state from the store:

```tsx
import IntelligenceTrace from './components/IntelligenceTrace';
import { useAppStore } from './stores/appStore';
// inside App():
const isLoading = useAppStore((s) => s.isLoading);
// render just inside the marginLeft div, above ConnectionBanner:
<IntelligenceTrace active={isLoading} />
```

> **Note:** This ensures the trace is visible during any loading state. Individual pages (SmartParse, CombineTransform) will also pass more specific flags like `enriching || normalizing || isRefining` — but the global mount ensures it works from Task 2 onward.

- [ ] **Step 4: Verify sidebar renders with correct layout**

Run: dev server at `http://localhost:5173`
Expected: 56px dark sidebar on the left with centered icons. Content area fills the rest. Active route icon has indigo color + left pill. No footer. No top header.

> **Responsive note:** This is a desktop-first app deployed within Databricks. The sidebar stays fixed at 56px for all viewport sizes. If needed later, a `@media (max-width: 768px)` breakpoint could collapse the sidebar to a bottom tab bar, but that is out of scope for this plan.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/Sidebar.tsx frontend/src/App.tsx
git commit -m "feat(ui): replace top nav with 56px Monolith sidebar"
```

---

### Task 3: Intelligence Trace + Redesigned Progress

**Files:**
- Create: `frontend/src/components/IntelligenceTrace.tsx`
- Rewrite: `frontend/src/components/ProgressBar.tsx`

- [ ] **Step 1: Create `IntelligenceTrace.tsx`**

```tsx
interface Props {
  active: boolean;
}

export default function IntelligenceTrace({ active }: Props) {
  if (!active) return null;

  return (
    <div className="fixed top-0 left-[var(--sidebar-width)] right-0 h-[2px] z-40 overflow-hidden"
         style={{ backgroundColor: 'var(--color-surface-high)' }}>
      <div
        className="h-full w-1/3"
        style={{
          background: `linear-gradient(90deg, var(--color-indigo-deep), var(--color-indigo))`,
          animation: 'intelligenceTrace 1.5s ease-in-out infinite',
        }}
      />
    </div>
  );
}
```

- [ ] **Step 2: Rewrite `ProgressBar.tsx` with tonal styling**

```tsx
import { CheckCircle2, Circle } from 'lucide-react';

export interface ProgressStep {
  id: string;
  label: string;
  status: 'pending' | 'active' | 'completed' | 'failed';
}

interface Props {
  steps: ProgressStep[];
  error?: string | null;
}

export default function ProgressBar({ steps, error }: Props) {
  return (
    <div
      className="rounded p-6 space-y-4"
      style={{ backgroundColor: 'var(--color-surface-low)' }}
    >
      <p
        className="text-xs font-semibold uppercase tracking-widest"
        style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
      >
        Processing
      </p>

      <div className="space-y-3">
        {steps.map((step) => (
          <div key={step.id} className="flex items-center gap-3">
            {step.status === 'completed' && (
              <CheckCircle2 className="w-4 h-4 shrink-0" style={{ color: 'var(--color-success)' }} />
            )}
            {step.status === 'active' && (
              <div
                className="w-2 h-2 rounded-full shrink-0"
                style={{ backgroundColor: 'var(--color-indigo)', animation: 'pulseIndigo 1.5s ease-in-out infinite' }}
              />
            )}
            {step.status === 'pending' && (
              <Circle className="w-4 h-4 shrink-0" style={{ color: 'var(--color-outline-variant)' }} />
            )}
            {step.status === 'failed' && (
              <Circle className="w-4 h-4 shrink-0" style={{ color: 'var(--color-danger)' }} />
            )}
            <span
              className={`text-sm ${step.status === 'active' ? 'font-semibold' : ''}`}
              style={{
                color: step.status === 'active' || step.status === 'completed'
                  ? 'var(--color-on-surface)'
                  : step.status === 'failed'
                    ? 'var(--color-danger)'
                    : 'var(--color-outline)',
              }}
            >
              {step.label}
            </span>
          </div>
        ))}
      </div>

      {error && (
        <div
          className="text-sm rounded px-3 py-2"
          style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
        >
          {error}
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 3: Verify IntelligenceTrace animates correctly**

Open dev server. Since IntelligenceTrace was already mounted in App.tsx (Task 2 Step 3), trigger a file upload on Smart Parse. The 2px gradient bar should animate across the top of the content area like a scanning laser — indigo gradient sliding left-to-right. The bar appears whenever the global `isLoading` store state is true.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/IntelligenceTrace.tsx frontend/src/components/ProgressBar.tsx
git commit -m "feat(ui): add Intelligence Trace and redesign progress steps"
```

---

### Task 4: FileUploader — Minimal Drop Zone

**Files:**
- Rewrite: `frontend/src/components/FileUploader.tsx`

- [ ] **Step 1: Rewrite `FileUploader.tsx`**

```tsx
import { useCallback, useState } from 'react';
import { Upload, FileSpreadsheet } from 'lucide-react';

interface Props {
  onUpload: (file: File) => Promise<void>;
  isLoading: boolean;
}

export default function FileUploader({ onUpload, isLoading }: Props) {
  const [isDragging, setIsDragging] = useState(false);

  const handleDrop = useCallback(
    async (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragging(false);
      const file = e.dataTransfer.files[0];
      if (file) await onUpload(file);
    },
    [onUpload]
  );

  const handleFileSelect = useCallback(
    async (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (file) await onUpload(file);
    },
    [onUpload]
  );

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={handleDrop}
      className={`relative rounded p-16 text-center transition-all cursor-pointer ${
        isLoading ? 'opacity-60 pointer-events-none' : ''
      }`}
      style={{
        backgroundColor: isDragging ? 'var(--color-surface-high)' : 'var(--color-surface-low)',
      }}
    >
      <input
        type="file"
        accept=".xlsx,.xls,.xlsm,.csv"
        onChange={handleFileSelect}
        className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
        disabled={isLoading}
      />

      <div className="flex flex-col items-center gap-5">
        {isLoading ? (
          <div
            className="w-2 h-2 rounded-full"
            style={{
              backgroundColor: 'var(--color-indigo)',
              animation: 'pulseIndigo 1s ease-in-out infinite',
            }}
          />
        ) : (
          <Upload className="w-6 h-6" style={{ color: 'var(--color-outline)' }} />
        )}

        <div>
          <p className="text-base font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            {isLoading ? 'Processing...' : 'Drop your Excel file here'}
          </p>
          <p className="text-sm mt-2" style={{ color: 'var(--color-outline)' }}>
            or click to browse
          </p>
        </div>

        <div className="flex items-center gap-6 text-xs" style={{ color: 'var(--color-outline-variant)' }}>
          <span className="flex items-center gap-1.5">
            <FileSpreadsheet className="w-3.5 h-3.5" />
            .xlsx, .xls, .xlsm, .csv
          </span>
          <span>Max 100 MB</span>
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Verify the drop zone renders with correct tonal surface**

Expected: No dashed border. Subtle warm-grey background (`surface-low`). On drag, shifts to `surface-high`. No orange accent — just surface shifts. Upload icon is `outline` grey.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/FileUploader.tsx
git commit -m "feat(ui): redesign FileUploader as minimal tonal drop zone"
```

---

### Task 5: SetupPanel — Compact Model Selector

**Files:**
- Rewrite: `frontend/src/components/SetupPanel.tsx`

- [ ] **Step 1: Read the current `SetupPanel.tsx` to understand model-fetching logic**

Read: `frontend/src/components/SetupPanel.tsx`
Note the model list fetch from `/api/models/` and test connection logic. Preserve these.

- [ ] **Step 2: Rewrite `SetupPanel.tsx`**

Keep the existing model-fetching + test logic. Restyle the UI:
- Remove the white card + border wrapper
- Use an underline-style select (no border, just `surface-variant` bottom line)
- Test connection button becomes a ghost button
- Use `label-sm` uppercase for "AI MODEL" label
- On focus, 1px `indigo` bottom stroke on select

Key class changes:
- Container: no `bg-white`, no `border`. Just a flex row with `gap-4`
- Label: `text-xs font-semibold uppercase tracking-widest` with `color: var(--color-on-surface-variant)`
- Select: `bg-transparent border-b border-b-[var(--color-surface-highest)] focus:border-b-[var(--color-indigo)] outline-none py-1.5 text-sm font-medium`
- Test button: `text-xs font-medium hover:bg-[var(--color-surface-high)] px-3 py-1.5 rounded transition-colors` with `color: var(--color-on-surface-variant)`

- [ ] **Step 3: Verify model dropdown and test button render correctly**

Expected: Minimal inline row. Underline select. No card container.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/SetupPanel.tsx
git commit -m "feat(ui): redesign SetupPanel as minimal inline model selector"
```

---

### Task 6: ConnectionBanner — Subtle Status Bar

**Files:**
- Rewrite: `frontend/src/components/ConnectionBanner.tsx`

- [ ] **Step 1: Rewrite `ConnectionBanner.tsx`**

```tsx
import { WifiOff, AlertTriangle, RefreshCw } from 'lucide-react';
import { useHealthCheck, type ConnectionState } from '../hooks/useHealthCheck';

const CONFIG: Record<
  Exclude<ConnectionState, 'connecting' | 'connected'>,
  { bg: string; text: string; icon: typeof WifiOff; label: string }
> = {
  degraded: {
    bg: 'var(--color-surface-high)',
    text: 'var(--color-warning)',
    icon: AlertTriangle,
    label: 'Some services are degraded',
  },
  disconnected: {
    bg: 'var(--color-error-container)',
    text: 'var(--color-danger)',
    icon: WifiOff,
    label: 'Backend unreachable',
  },
};

export default function ConnectionBanner() {
  const { state, checks, retry } = useHealthCheck();
  if (state === 'connecting' || state === 'connected') return null;

  const cfg = CONFIG[state];
  const Icon = cfg.icon;
  const failedChecks = Object.entries(checks).filter(
    ([, v]) => v !== 'ok' && v !== 'demo_mode',
  );

  return (
    <div
      className="flex items-center gap-3 px-6 py-2 text-xs font-medium"
      style={{ backgroundColor: cfg.bg, color: cfg.text }}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" />
      <span>{cfg.label}</span>
      {failedChecks.length > 0 && (
        <span className="opacity-60 truncate">
          ({failedChecks.map(([k]) => k).join(', ')})
        </span>
      )}
      <button
        onClick={retry}
        className="ml-auto flex items-center gap-1 opacity-70 hover:opacity-100 transition-opacity"
      >
        <RefreshCw className="w-3 h-3" />
        Retry
      </button>
    </div>
  );
}
```

- [ ] **Step 2: Commit**

```bash
git add frontend/src/components/ConnectionBanner.tsx
git commit -m "feat(ui): redesign ConnectionBanner as subtle tonal bar"
```

---

### Task 7: Smart Parse Page — Compose Redesigned Layout

**Files:**
- Modify: `frontend/src/pages/SmartParse.tsx`

- [ ] **Step 1: Update SmartParse page header and structure**

Replace the current page header and layout classes. Key changes:

1. **Page title**: Use `text-2xl font-semibold` with `color: var(--color-on-surface)` and `-0.02em` letter-spacing. Remove `text-slate-800`.
2. **Subtitle**: Use `text-sm` with `color: var(--color-outline)`. Remove `text-slate-500`.
3. **Error banner**: Use `color: var(--color-danger)` + `backgroundColor: var(--color-error-container)`. Remove `bg-red-50 border border-red-200`.
4. **Add IntelligenceTrace** at top of the page, active during `isLoading`.
5. **Results header** (filename + model badge): Remove `text-slate-700`. Use `on-surface` for filename. Model badge: `surface-high` bg, `on-surface-variant` text, no border.
6. **"Upload another file" link**: style as ghost button — `text-xs font-medium` with `style={{ color: 'var(--color-outline)' }}` and `onMouseEnter/Leave` to toggle `color` to `var(--color-on-surface)`. Remove underline class. (Do NOT use `hover:color:` — Tailwind uses `hover:text-[...]` for text color, or use inline style handlers.)
7. **AI Workflow Cards** (Enrich/Normalize): Replace gradient backgrounds:
   - Enrich card: `backgroundColor: var(--color-surface-lowest)` (white). No gradient, no border.
   - Normalize card: `backgroundColor: var(--color-surface-low)`. No gradient, no border.
   - Button styles: Primary action uses `bg-[var(--color-indigo)] text-white hover:bg-[var(--color-indigo-deep)]`
   - Labels become uppercase tracking-wide `text-xs`
8. **Container spacing**: Use `space-y-12` between major sections (not `space-y-6`).

Replace outer `className="space-y-6"` with `className="space-y-12"`.

Replace the page header:
```tsx
<div>
  <h2
    className="text-2xl font-semibold"
    style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}
  >
    Smart Parse
  </h2>
  <p className="text-sm mt-2" style={{ color: 'var(--color-outline)' }}>
    Drop a complex Excel file — AI detects tables, exports to Parquet, or loads to Databricks.
  </p>
</div>
```

Replace the error block:
```tsx
{error && (
  <div
    className="rounded px-4 py-3 text-sm"
    style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
  >
    {error}
  </div>
)}
```

The `IntelligenceTrace` is already globally mounted in `App.tsx` (Task 2). For SmartParse-specific loading states, update the App-level trace by setting `isLoading` in the store during enriching/normalizing/refining, OR keep the global trace and accept that the store's `isLoading` covers the upload flow. The enriching/normalizing/refining flags are local state in SmartParse — if you want the trace during those operations, set `useAppStore.getState().setLoading(true)` at their start and `false` at their end, or add a second `IntelligenceTrace` at the top of SmartParse's return that covers local states:
```tsx
<IntelligenceTrace active={isLoading || enriching || normalizing || isRefining} />
```
(Note: `isRefining` is included to cover the normalization refine flow.)

- [ ] **Step 2: Update AI Workflow cards (Enrich and Normalize)**

Replace the Enrich card (`bg-gradient-to-br from-emerald-50 to-teal-50 rounded-xl border border-emerald-200 p-5`) with:
```tsx
<div className="rounded p-6" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
```

Replace the Normalize card (`bg-gradient-to-br from-violet-50 to-blue-50 rounded-xl border border-violet-200 p-5`) with:
```tsx
<div className="rounded p-6" style={{ backgroundColor: 'var(--color-surface-low)' }}>
```

Replace both action buttons (emerald/violet bg) with:
```tsx
className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded transition-colors w-full justify-center text-white"
style={{ backgroundColor: 'var(--color-indigo)' }}
// hover: add onMouseEnter/Leave or use Tailwind: hover:opacity-90
```

Replace card titles from colored text to:
```tsx
<h3 className="text-xs font-semibold uppercase tracking-widest" style={{ color: 'var(--color-on-surface-variant)' }}>
```

- [ ] **Step 3: Update results section styling**

Replace filename header:
```tsx
<h3 className="text-lg font-semibold" style={{ color: 'var(--color-on-surface)' }}>
```

Replace model badge:
```tsx
<span
  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium"
  style={{ backgroundColor: 'var(--color-surface-high)', color: 'var(--color-on-surface-variant)' }}
>
```

- [ ] **Step 4: Verify the full Smart Parse flow**

1. Empty state: Model selector + upload zone should be minimal, no borders
2. Processing: Intelligence Trace should animate across top, step list shows in tonal surface
3. Results: Clean filename header, tonal AI cards, no gradients, no borders

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/SmartParse.tsx
git commit -m "feat(ui): redesign Smart Parse page with Monolith & Void styling"
```

---

### Task 8: TableDetector & SheetPreview — Tonal Surfaces

**Files:**
- Modify: `frontend/src/components/TableDetector.tsx`
- Modify: `frontend/src/components/SheetPreview.tsx`

- [ ] **Step 1: Read `TableDetector.tsx` and `SheetPreview.tsx`**

Read both files fully to understand current structure.

- [ ] **Step 2: Restyle `SheetPreview.tsx`**

Apply these class replacements throughout the file:
- `bg-white rounded-xl border border-slate-200` → `rounded` with `style={{ backgroundColor: 'var(--color-surface-lowest)' }}`
- `border-b border-slate-200` (tab bar) → remove border, use `style={{ backgroundColor: 'var(--color-surface-low)' }}` for the tab bar container
- Active tab: remove `bg-white`, use `style={{ backgroundColor: 'var(--color-surface-lowest)', color: 'var(--color-on-surface)' }}` + add 2px bottom indigo indicator
- Inactive tab: `style={{ color: 'var(--color-outline)' }}`
- Table headers: `style={{ backgroundColor: 'var(--color-surface-container)' }}` instead of `bg-slate-50`
- Table cells: remove `border` classes, use spacing only
- All `text-slate-*` → use design token colors via `style`

- [ ] **Step 3: Restyle `TableDetector.tsx`**

Apply these changes:
- Remove all `border`, `rounded-xl`, `border-slate-200` card wrappers
- Replace with spacing-based separation: `space-y-6` between table cards (no dividers per the design system)
- Section title: `text-xs font-semibold uppercase tracking-widest` with `color: var(--color-on-surface-variant)`
- Table name: `text-sm font-semibold` with `color: var(--color-on-surface)`
- Action buttons (Parquet, Load to Table): Ghost style — no border, `style={{ backgroundColor: 'var(--color-surface-high)' }}` on hover. Text `color: var(--color-on-surface-variant)`.
- "Load to Table" primary action button: `style={{ backgroundColor: 'var(--color-indigo)', color: 'white' }}`
- Expanded preview: `style={{ backgroundColor: 'var(--color-surface-low)' }}` container
- Replace emerald/indigo color accents in badges with single indigo or surface tones
- **Also restyle `ActivityBadge.tsx` and `QualityBadge.tsx`** (imported by TableDetector):
  - `ActivityBadge`: Replace colored pill backgrounds (emerald/amber/red) with small dots (`w-2 h-2 rounded-full`) using `var(--color-success)` / `var(--color-warning)` / `var(--color-danger)` + `text-xs` label in `var(--color-on-surface-variant)`
  - `QualityBadge`: Score text in `var(--color-on-surface)` bold. Expandable issues list: `var(--color-outline)` text, no border. Remove colored background pills.

- [ ] **Step 4: Verify sheet tabs and table detection render correctly**

Expected: Sheet tabs have no borders, use background shifts. Active tab has indigo bottom indicator. Table cards separated by whitespace, no card borders.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/TableDetector.tsx frontend/src/components/SheetPreview.tsx
git commit -m "feat(ui): restyle TableDetector and SheetPreview with tonal surfaces"
```

---

### Task 9: AIInsights & AISuggestions — Clean Intelligence Display

**Files:**
- Modify: `frontend/src/components/AIInsights.tsx`
- Modify: `frontend/src/components/AISuggestions.tsx`

- [ ] **Step 1: Read both files**

Read `frontend/src/components/AIInsights.tsx` and `frontend/src/components/AISuggestions.tsx`.

- [ ] **Step 2: Restyle `AIInsights.tsx`**

- Container: Replace gradient/border card with `rounded p-6` and `style={{ backgroundColor: 'var(--color-surface-low)' }}`
- Section heading: `text-xs font-semibold uppercase tracking-widest` with `color: var(--color-on-surface-variant)`
- Summary text: `text-sm leading-relaxed` with `color: var(--color-on-surface)`
- Sub-sections (purpose, relationships, hints): Separate with `space-y-6` (generous whitespace, no dividers)
- Relationship graph container: Keep as-is but remove any border styling

- [ ] **Step 3: Restyle `AISuggestions.tsx`**

- Suggestion cards: No borders. Use `style={{ backgroundColor: 'var(--color-surface-low)' }}` for individual suggestion items
- Apply button: Indigo ghost style — `hover:bg-[var(--color-surface-high)]`
- AI edit input: Underline style — `border-b border-b-[var(--color-surface-highest)] focus:border-b-[var(--color-indigo)]`, no other borders
- Animation classes: Keep `suggestionApplied` / `suggestionUndone` but update colors to match new tokens

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/AIInsights.tsx frontend/src/components/AISuggestions.tsx
git commit -m "feat(ui): restyle AI Insights and Suggestions with tonal surfaces"
```

---

### Task 10: LoadToTableDialog — Ambient Shadow Modal

**Files:**
- Modify: `frontend/src/components/LoadToTableDialog.tsx`

- [ ] **Step 1: Read `LoadToTableDialog.tsx`**

Read the full file.

- [ ] **Step 2: Restyle modal container**

Replace the modal backdrop and content wrapper:
- Backdrop: `fixed inset-0 z-50 flex items-center justify-center` with `style={{ backgroundColor: 'rgba(0, 0, 0, 0.15)' }}` (very subtle, not heavy dark overlay)
- Modal card: `rounded p-8 w-full max-w-2xl max-h-[80vh] overflow-y-auto` with `style={{ backgroundColor: 'var(--color-surface-lowest)', boxShadow: 'var(--shadow-modal)' }}`
- Remove all `border` classes from modal

Step indicator (the 3-step wizard):
- Steps use dots: completed = `var(--color-success)`, active = `var(--color-indigo)` with pulse, pending = `var(--color-outline-variant)`
- Step labels: `text-xs font-semibold uppercase tracking-widest`
- Connecting lines between steps: `var(--color-outline-variant)`, 1px

Form inputs throughout:
- Underline style: remove `border rounded-lg` → use `bg-transparent border-b` with `border-b-color: var(--color-surface-highest)` focus: `var(--color-indigo)`
- Select dropdowns: same underline style

Primary action buttons: `bg-[var(--color-indigo)] text-white`
Secondary/cancel buttons: ghost style

- [ ] **Step 3: Prevent backdrop-click from closing modal (UX fix)**

Replace `onClick={onClose}` on backdrop with an empty handler or a dedicated close button. Backdrop clicks on complex modals cause accidental data loss. Ensure:
- A visible **X close button** in the top-right corner of the modal (`style={{ color: 'var(--color-outline)' }}`)
- **Escape key** handler via `useEffect` with `keydown` listener that calls `onClose`
- Backdrop click does NOT close

- [ ] **Step 4: Verify the 3-step load wizard**

Open a Load to Table action on a detected table. The modal should float with a barely-visible ambient shadow. Steps should show as tonal dot indicators.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/LoadToTableDialog.tsx
git commit -m "feat(ui): restyle LoadToTableDialog with ambient shadow modal"
```

---

### Task 11: NormalizedPreview & UndoToast — Polish

**Files:**
- Modify: `frontend/src/components/NormalizedPreview.tsx`
- Modify: `frontend/src/components/UndoToast.tsx`

- [ ] **Step 1: Read both files**

- [ ] **Step 2: Restyle `NormalizedPreview.tsx`**

- Accordion headers: No borders. Use `style={{ backgroundColor: 'var(--color-surface-low)' }}` with `cursor-pointer`
- Expanded content: `style={{ backgroundColor: 'var(--color-surface-lowest)' }}`
- Table data: Remove `border` on table cells. Use spacing-based separation
- Export buttons (CSV, Parquet, Load): Ghost style with `var(--color-surface-high)` hover. "Load to Table" as indigo button.
- Refine input: Underline style

- [ ] **Step 3: Restyle `UndoToast.tsx`**

- Toast container: `style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-lowest)' }}` (dark toast matching the sidebar)
- Undo button: `style={{ color: 'var(--color-indigo)' }}` text
- Dismiss: subtle X, `opacity-60 hover:opacity-100`
- Keep `toastSlideIn` animation

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/NormalizedPreview.tsx frontend/src/components/UndoToast.tsx
git commit -m "feat(ui): restyle NormalizedPreview and UndoToast"
```

---

### Task 12: Combine & Transform Page

**Files:**
- Modify: `frontend/src/pages/CombineTransform.tsx`
- Modify: `frontend/src/components/PromptBar.tsx`
- Modify: `frontend/src/components/CodeEditor.tsx`
- Modify: `frontend/src/components/DataPreview.tsx`

- [ ] **Step 1: Read all four files**

- [ ] **Step 2: Restyle `PromptBar.tsx`**

- Input: Underline style. Large text input (`text-base`) with `border-b border-b-[var(--color-surface-highest)]` and `focus:border-b-[var(--color-indigo)]`. No wrapping card.
- Generate button: Inline at right edge of input row — `bg-[var(--color-indigo)] text-white rounded px-4 py-2 text-sm font-medium`

- [ ] **Step 3: Restyle `CodeEditor.tsx`**

- Wrapper: `style={{ backgroundColor: 'var(--color-surface-low)' }}` rounded container
- Monaco theme: Leave as default (Monaco has its own theme system)
- Run/Explain buttons bar: Ghost style buttons in a row below editor
- Output area: `style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-lowest)' }}` (dark terminal look matching sidebar aesthetic)

- [ ] **Step 4: Restyle `DataPreview.tsx`**

- Table: Remove borders. Use `style={{ backgroundColor: 'var(--color-surface-lowest)' }}`
- Headers: `style={{ backgroundColor: 'var(--color-surface-container)' }}`, `text-xs font-semibold uppercase tracking-widest`
- Cells: Remove `border-b`, use `py-2.5` spacing separation

- [ ] **Step 5: Restyle `CombineTransform.tsx` page**

- Page title: Same pattern as Smart Parse — `text-2xl font-semibold` with `-0.02em` tracking
- Uploaded files list: No card border. Use `style={{ backgroundColor: 'var(--color-surface-low)' }}` for each file chip
- Replace all `text-slate-*` → use design token colors
- Add `IntelligenceTrace` during generation/execution
- Overall spacing: `space-y-12`

- [ ] **Step 6: Verify the full transform flow**

Upload files → enter prompt → generate code → run → see output. All styled with tonal surfaces, no borders, indigo accent on primary actions.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/pages/CombineTransform.tsx frontend/src/components/PromptBar.tsx frontend/src/components/CodeEditor.tsx frontend/src/components/DataPreview.tsx
git commit -m "feat(ui): redesign Combine & Transform page and sub-components"
```

---

### Task 13: History Page — Modern Table

**Files:**
- Rewrite: `frontend/src/pages/History.tsx`

- [ ] **Step 1: Rewrite `History.tsx`**

```tsx
import { useEffect, useState } from 'react';
import { Clock, FileSpreadsheet, CheckCircle2, XCircle } from 'lucide-react';
import { listJobs } from '../api/client';

interface JobListItem {
  id: string;
  filename: string;
  mode: string;
  status: string;
  sheets?: { name: string }[];
  created_at: string;
}

export default function History() {
  const [jobs, setJobs] = useState<JobListItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    listJobs()
      .then((data) => setJobs(Array.isArray(data) ? data : []))
      .catch(() => setJobs([]))
      .finally(() => setLoading(false));
  }, []);

  const statusIcon = (status: string) => {
    switch (status) {
      case 'completed': return <CheckCircle2 className="w-3.5 h-3.5" style={{ color: 'var(--color-success)' }} />;
      case 'failed': return <XCircle className="w-3.5 h-3.5" style={{ color: 'var(--color-danger)' }} />;
      default: return (
        <div
          className="w-2 h-2 rounded-full"
          style={{ backgroundColor: 'var(--color-warning)', animation: 'pulseIndigo 1.5s ease-in-out infinite' }}
        />
      );
    }
  };

  return (
    <div className="space-y-12">
      <div>
        <h2
          className="text-2xl font-semibold"
          style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}
        >
          History
        </h2>
        <p className="text-sm mt-2" style={{ color: 'var(--color-outline)' }}>
          Track all parsing, transformation, and export jobs.
        </p>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-16">
          <div
            className="w-2 h-2 rounded-full"
            style={{ backgroundColor: 'var(--color-indigo)', animation: 'pulseIndigo 1s ease-in-out infinite' }}
          />
        </div>
      ) : jobs.length === 0 ? (
        <div className="py-16 text-center">
          <Clock className="w-8 h-8 mx-auto mb-4" style={{ color: 'var(--color-outline-variant)' }} />
          <p style={{ color: 'var(--color-outline)' }}>No jobs yet. Upload an Excel file to get started.</p>
        </div>
      ) : (
        <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          <table className="w-full text-sm">
            <thead>
              <tr style={{ backgroundColor: 'var(--color-surface-container)' }}>
                <th
                  className="px-5 py-3 text-left text-xs font-semibold uppercase"
                  style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
                >
                  File
                </th>
                <th
                  className="px-5 py-3 text-left text-xs font-semibold uppercase"
                  style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
                >
                  Mode
                </th>
                <th
                  className="px-5 py-3 text-left text-xs font-semibold uppercase"
                  style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
                >
                  Status
                </th>
                <th
                  className="px-5 py-3 text-left text-xs font-semibold uppercase"
                  style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
                >
                  Sheets
                </th>
                <th
                  className="px-5 py-3 text-left text-xs font-semibold uppercase"
                  style={{ color: 'var(--color-on-surface-variant)', letterSpacing: '0.08em' }}
                >
                  Created
                </th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr
                  key={job.id}
                  className="transition-colors cursor-default"
                  style={{ borderTop: 'none' }}
                  onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = 'var(--color-surface-low)')}
                  onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = '')}
                >
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <FileSpreadsheet className="w-4 h-4" style={{ color: 'var(--color-outline)' }} />
                      <span className="font-medium" style={{ color: 'var(--color-on-surface)' }}>
                        {job.filename}
                      </span>
                    </div>
                  </td>
                  <td className="px-5 py-3.5" style={{ color: 'var(--color-outline)' }}>
                    {job.mode}
                  </td>
                  <td className="px-5 py-3.5">
                    <span className="inline-flex items-center gap-1.5 text-xs font-medium">
                      {statusIcon(job.status)}
                      <span style={{ color: 'var(--color-on-surface-variant)' }}>{job.status}</span>
                    </span>
                  </td>
                  <td className="px-5 py-3.5" style={{ color: 'var(--color-outline)' }}>
                    {job.sheets?.length || 0}
                  </td>
                  <td className="px-5 py-3.5 text-xs" style={{ color: 'var(--color-outline)' }}>
                    {new Date(job.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify table renders with no row dividers, tonal hover**

Expected: Clean table with no borders. Rows separate by whitespace. Hover shifts row to `surface-low`. Header uses uppercase labels.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/History.tsx
git commit -m "feat(ui): redesign History page with borderless tonal table"
```

---

### Task 14: Connections Page — Tonal Cards & Modal

**Files:**
- Modify: `frontend/src/pages/Connections.tsx`

- [ ] **Step 1: Read the full `Connections.tsx`**

- [ ] **Step 2: Apply tonal styling throughout**

Key replacements across the file:
- Page title: Same pattern — `text-2xl font-semibold`, `-0.02em` tracking
- Connection cards: Remove `border rounded-xl`. Use `style={{ backgroundColor: 'var(--color-surface-lowest)' }}` with `rounded p-5`
- Card hover: `onMouseEnter` → `surface-low`
- "Add Connection" button: `bg-[var(--color-indigo)] text-white` rounded
- Edit/Delete buttons: Ghost style, `color: var(--color-outline)`, `hover:color: var(--color-on-surface)`
- Modal: Same ambient shadow pattern as LoadToTableDialog
- Form inputs: Underline style
- File browser: `style={{ backgroundColor: 'var(--color-surface-low)' }}` for the file list area
- Status badges: Remove colored pill backgrounds, use dot + text
- All `text-slate-*` → design token replacements
- Remove all `border border-slate-*` classes
- Overall spacing: `space-y-12` for page sections, `space-y-4` within connection list

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/Connections.tsx
git commit -m "feat(ui): restyle Connections page with tonal cards and modal"
```

---

### Task 15: Admin Page — Lightweight Restyle

**Files:**
- Modify: `frontend/src/pages/Admin.tsx`

- [ ] **Step 1: Read `frontend/src/pages/Admin.tsx`**

- [ ] **Step 2: Apply tonal styling**

Key replacements:
- Page title: Same pattern as other pages
- Tab bar: No borders. Active tab gets indigo bottom indicator (2px), inactive tabs `color: var(--color-outline)`
- Tab panels: No border cards. Use `style={{ backgroundColor: 'var(--color-surface-low)' }}` for panel containers
- Form inputs: Underline style
- Save/Test buttons: Primary = indigo, secondary = ghost
- Status indicators: Replace colored backgrounds with dots
- All `text-slate-*` and `border-slate-*` → design token replacements
- Spacing: `space-y-8` within panels

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/Admin.tsx
git commit -m "feat(ui): restyle Admin page with tonal surfaces"
```

---

### Task 16: ActivityLog — Dark Terminal Aesthetic

**Files:**
- Modify: `frontend/src/components/ActivityLog.tsx`

- [ ] **Step 1: Read `frontend/src/components/ActivityLog.tsx`**

- [ ] **Step 2: Restyle to dark terminal**

- Container: `style={{ backgroundColor: 'var(--color-sidebar)', color: 'var(--color-surface-highest)', borderRadius: '4px' }}`
- Text: `font-mono text-xs`
- Timestamps: `color: var(--color-outline)`
- Expand/collapse toggle: Ghost style, `color: var(--color-outline-variant)`
- Scrollbar: Add `className="dark-scrollbar"` to the scrollable container (class defined in `index.css` from Task 1)
- Max height: `max-h-40 overflow-y-auto`

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/ActivityLog.tsx
git commit -m "feat(ui): restyle ActivityLog as dark terminal"
```

---

### Task 17: Dead Code Cleanup & Final Polish

**Files:**
- Delete or empty: `frontend/src/components/ModelSelector.tsx` (duplicate, unused)
- Delete or empty: `frontend/src/components/CatalogBrowser.tsx` (unused)
- Delete or empty: `frontend/src/components/CleansingPanel.tsx` (unused)
- Delete or empty: `frontend/src/components/SchemaMapper.tsx` (unused)
- Modify: `frontend/src/components/ErrorBoundary.tsx` — minimal restyle

- [ ] **Step 1: Remove unused component files**

Check each file is truly unused (no imports from pages or other components):
```bash
rg "ModelSelector" frontend/src/ --type ts --type tsx
rg "CatalogBrowser" frontend/src/ --type ts --type tsx
rg "CleansingPanel" frontend/src/ --type ts --type tsx
rg "SchemaMapper" frontend/src/ --type ts --type tsx
```

Delete any that have zero imports outside their own file.

- [ ] **Step 2: Restyle `ErrorBoundary.tsx`**

Replace error UI:
- Remove border card
- Use `style={{ backgroundColor: 'var(--color-error-container)', color: 'var(--color-danger)' }}`
- Clean centered layout with `py-16`

- [ ] **Step 3: Verify dark scrollbar styles work**

The `.dark-scrollbar` CSS class was already added to `index.css` in Task 1. Verify the ActivityLog (Task 16) uses `className="dark-scrollbar"` on its scrollable container.

- [ ] **Step 4: Full visual walkthrough**

Test every page and flow:
1. `/` (Smart Parse) — empty → upload → processing → results → enrich → normalize → load to table
2. `/transform` — upload → prompt → generate → execute → export
3. `/connections` — list → add → browse → delete
4. `/history` — view jobs
5. `/admin` — all tabs

Check for:
- No remnant `text-slate-*`, `border-slate-*`, or `bg-gradient-*` classes anywhere
- No `gradient-bg` class references (removed with old header)
- Consistent use of design tokens
- TypeScript compiles cleanly
- No console errors

- [ ] **Step 5: Final commit**

```bash
git add frontend/src/
git commit -m "feat(ui): complete Monolith & Void redesign, remove dead code"
```

---

## Summary of Design Principles Applied

| Principle | Implementation |
|-----------|---------------|
| **No-Line Rule** | Zero 1px borders on cards/sections. Background shifts for separation. Hairlines allowed only for: input focus states (1px indigo), active nav pill (2px), step connectors in wizards. |
| **The Monolith** | 56px fixed dark sidebar, icon-only nav, indigo active pill |
| **The Void** | Expansive white content area, `max-w-[1200px]`, generous `px-12 py-10` |
| **Electric Indigo** | Reserved for: active nav, primary CTAs, focus states, Intelligence Trace |
| **Tonal Layering** | `surface-lowest` → `surface-low` → `surface` → `surface-container` → `surface-high` |
| **Intelligence Trace** | 2px animated indigo gradient bar replaces chunky progress bars |
| **Weight > Color** | Text hierarchy via `font-semibold` vs `font-regular`, not grey-on-grey |
| **Extreme Whitespace** | `space-y-12` between major sections, `p-6` to `p-8` in containers |
| **Ambient Shadows** | Only on floating modals: `0 20px 50px rgba(0,0,0,0.04)` |
| **Dark Terminal** | ActivityLog + code output use sidebar-colored backgrounds |
