import { Suspense, lazy } from 'react';
import { Routes, Route } from 'react-router-dom';
import SmartParse from './pages/SmartParse';
import CombineTransform from './pages/CombineTransform';
import Connections from './pages/Connections';
import History from './pages/History';
import Admin from './pages/Admin';
import Sidebar from './components/Sidebar';
import ConnectionBanner from './components/ConnectionBanner';
import ErrorBoundary from './components/ErrorBoundary';

// Lazy-loaded BETA page so the JS bundle is unaffected when the feature is off.
const DocumentMode = lazy(() => import('./pages/DocumentMode'));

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
              <Route path="/documents" element={
                <Suspense fallback={<div className="p-8 text-sm opacity-60">Loading Document Intelligence...</div>}>
                  <DocumentMode />
                </Suspense>
              } />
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
