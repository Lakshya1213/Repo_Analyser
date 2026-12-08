import { useEffect, useRef, useState } from 'react';
import { useFrameSequence } from '../lib/useFrameSequence';

interface Ambient3DCanvasProps {
  sequence: 'rings' | 'core' | 'nodes' | 'monolith' | 'sculpture' | 'particles' | 'obsidian';
  className?: string;
  label?: string;
  speedMs?: number;
  interactive?: boolean;
}

/**
 * Interactive 3D frame-sequence viewport for dashboard panels.
 * Gently oscillates through the extracted 3D WebP sequence when idle and
 * scrubs smoothly with pointer position on hover.
 */
export default function Ambient3DCanvas({
  sequence,
  className = '',
  label,
  speedMs = 9000,
  interactive = true,
}: Ambient3DCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { ready, draw } = useFrameSequence(sequence);
  const hoverProgress = useRef<number | null>(null);
  const [isHovered, setIsHovered] = useState(false);

  useEffect(() => {
    if (!ready) return;
    let rafId = 0;
    const start = performance.now();

    const loop = (now: number) => {
      if (interactive && hoverProgress.current !== null) {
        draw(canvasRef.current, hoverProgress.current);
      } else {
        // Smooth ping-pong oscillation
        const t = ((now - start) / speedMs) % 2;
        const p = t <= 1 ? t : 2 - t;
        draw(canvasRef.current, p);
      }
      rafId = requestAnimationFrame(loop);
    };

    rafId = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(rafId);
  }, [ready, draw, speedMs, interactive]);

  return (
    <div
      onMouseEnter={interactive ? () => setIsHovered(true) : undefined}
      onMouseMove={
        interactive
          ? (e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const rel = (e.clientX - rect.left) / Math.max(1, rect.width);
              hoverProgress.current = Math.min(1, Math.max(0, rel));
            }
          : undefined
      }
      onMouseLeave={
        interactive
          ? () => {
              setIsHovered(false);
              hoverProgress.current = null;
            }
          : undefined
      }
      className={`relative overflow-hidden bg-[#06070a] ${className}`}
    >
      <canvas ref={canvasRef} className="block h-full w-full" />
      <div className="film-vignette pointer-events-none absolute inset-0" />
      {label && (
        <div className="pointer-events-none absolute bottom-2.5 left-3 right-3 flex items-center justify-between font-mono text-[10px] text-slate-400">
          <span className="rounded bg-black/60 px-2 py-0.5 text-teal-300 backdrop-blur-sm">
            {label}
          </span>
          <span className="rounded bg-black/50 px-2 py-0.5 text-slate-400 backdrop-blur-sm">
            {isHovered ? 'Scrubbing 3D' : 'Hover to scrub'}
          </span>
        </div>
      )}
    </div>
  );
}
