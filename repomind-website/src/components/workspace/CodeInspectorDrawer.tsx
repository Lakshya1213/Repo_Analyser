import { useEffect, useRef } from 'react';
import { FileCode2, X } from 'lucide-react';
import { Citation, SourceFile } from '../../types/repomind';

interface CodeInspectorDrawerProps {
  citation: Citation | null;
  files: SourceFile[];
  commitSha?: string;
  onClose: () => void;
}

export default function CodeInspectorDrawer({
  citation,
  files,
  commitSha,
  onClose,
}: CodeInspectorDrawerProps) {
  const firstHighlightedRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (citation && firstHighlightedRef.current) {
      firstHighlightedRef.current.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
  }, [citation]);

  if (!citation) return null;

  const file = files.find((f) => f.path === citation.filePath);
  const lines = file ? file.content.split('\n') : ['// File preview unavailable'];

  return (
    <div className="fixed inset-y-0 right-0 z-50 flex w-full max-w-xl flex-col border-l border-cyan-500/20 bg-[#070b14]/95 backdrop-blur-xl shadow-2xl shadow-black/90">
      <div className="flex items-center justify-between border-b border-cyan-500/15 px-5 py-3.5">
        <div className="flex items-center gap-2.5 min-w-0">
          <FileCode2 className="h-4 w-4 shrink-0 text-cyan-400" />
          <div className="min-w-0">
            <p className="truncate font-mono text-xs font-semibold text-slate-100">
              {citation.filePath}
            </p>
            <p className="font-mono text-[10px] text-slate-400">
              Lines {citation.startLine}–{citation.endLine}
              {citation.symbol ? ` · ${citation.symbol}()` : ''}
              {commitSha ? ` · commit ${commitSha}` : ''}
            </p>
          </div>
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
          aria-label="Close code inspector"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-auto bg-[#030508] p-4 font-mono text-xs leading-6">
        {lines.map((line, idx) => {
          const lineNum = idx + 1;
          const highlighted =
            lineNum >= citation.startLine && lineNum <= citation.endLine;
          return (
            <div
              key={lineNum}
              ref={lineNum === citation.startLine ? firstHighlightedRef : undefined}
              className={`flex rounded px-2 ${
                highlighted
                  ? 'border-l-2 border-cyan-400 bg-cyan-500/15 text-cyan-50'
                  : 'text-slate-400 hover:bg-slate-900/60'
              }`}
            >
              <span className="mr-4 w-8 select-none text-right text-[11px] text-slate-600">
                {lineNum}
              </span>
              <pre className="whitespace-pre-wrap break-all">{line || ' '}</pre>
            </div>
          );
        })}
      </div>
    </div>
  );
}
