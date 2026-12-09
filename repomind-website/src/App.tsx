import { useEffect, useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import AuthPortal from './components/auth/AuthPortal';
import ScrollStoryPage from './components/scroll/ScrollStoryPage';
import WorkspaceApp from './components/workspace/WorkspaceApp';
import { api } from './services/api';
import { AuthSession, Repository } from './types/repomind';

type ViewMode = 'showcase' | 'auth' | 'workspace';

export default function App() {
  const [session, setSession] = useState<AuthSession | null>(() => api.getSavedSession());
  const [view, setView] = useState<ViewMode>('showcase');
  const [authMode, setAuthMode] = useState<'signin' | 'signup'>('signin');
  const [toast, setToast] = useState<string | null>(null);
  const [repos, setRepos] = useState<Repository[]>([]);

  useEffect(() => {
    if (!session) return;
    api
      .listRepositories()
      .then((list) => setRepos(list))
      .catch(() => setToast('Backend API unreachable — start FastAPI on port 8000.'));
  }, [session]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3800);
    return () => clearTimeout(t);
  }, [toast]);

  function handleOpenAuth(mode: 'signin' | 'signup') {
    setAuthMode(mode);
    setView('auth');
    window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
  }

  function handleAuthenticated(newSession: AuthSession, message: string) {
    setSession(newSession);
    setView('workspace');
    setToast(message);
  }

  function handleSignOut() {
    api.logout();
    setSession(null);
    setView('auth');
    setAuthMode('signin');
    setToast('Signed out cleanly.');
  }

  return (
    <>
      {view === 'showcase' && (
        <ScrollStoryPage
          onOpenAuth={handleOpenAuth}
          isAuthenticated={Boolean(session)}
          onEnterWorkspace={() => setView('workspace')}
        />
      )}

      {view === 'auth' && (
        <AuthPortal
          initialMode={authMode}
          onAuthenticated={handleAuthenticated}
          onBackToShowcase={() => setView('showcase')}
        />
      )}

      {view === 'workspace' && session && (
        <WorkspaceApp
          user={session.user}
          initialRepos={repos}
          initialLogs={[]}
          onSignOut={handleSignOut}
          onOpenShowcase={() => setView('showcase')}
          onNotify={setToast}
        />
      )}

      {view === 'workspace' && !session && (
        <AuthPortal
          initialMode="signin"
          onAuthenticated={handleAuthenticated}
          onBackToShowcase={() => setView('showcase')}
        />
      )}

      {toast && (
        <div className="fixed bottom-5 right-5 z-[120] flex items-center gap-2 rounded-xl border border-teal-500/40 bg-[#0d1017]/95 px-4 py-2.5 text-xs font-medium text-teal-200 shadow-2xl backdrop-blur-md">
          <CheckCircle2 className="h-4 w-4 text-teal-400" />
          <span>{toast}</span>
        </div>
      )}
    </>
  );
}
