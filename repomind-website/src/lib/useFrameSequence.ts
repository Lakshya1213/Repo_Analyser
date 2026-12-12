import { useEffect, useRef, useState } from 'react';

type Frame =
  | { kind: 'bitmap'; img: ImageBitmap }
  | { kind: 'element'; img: HTMLImageElement; url: string };

interface SequenceCacheEntry {
  count: number;
  blobs: (Blob | null)[];
  promise: Promise<void> | null;
}

interface DrawCacheEntry {
  frameIndex: number;
  cw: number;
  ch: number;
  exact: boolean;
}

export interface FrameSequenceOptions {
  /** Cap canvas backing-store DPR (lower values drastically reduce pixel fill cost). */
  maxDpr?: number;
}

// Module-level blob cache so switching workspace tabs never re-fetches WebP sequences.
const sequenceCache = new Map<string, SequenceCacheEntry>();
const canvasDrawState = new WeakMap<HTMLCanvasElement, DrawCacheEntry>();

/**
 * Decodes a WebP blob via createImageBitmap with HTMLImageElement fallback
 * (prevents blank canvases in hidden/throttled webviews).
 */
async function decodeBlob(blob: Blob): Promise<Frame> {
  try {
    const img = await createImageBitmap(blob);
    return { kind: 'bitmap', img };
  } catch {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.decoding = 'async';
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error('img decode failed'));
      img.src = url;
    });
    return { kind: 'element', img, url };
  }
}

function releaseFrame(f: Frame) {
  if (f.kind === 'bitmap') f.img.close();
  else URL.revokeObjectURL(f.url);
}

/**
 * Loads a WebP frame sequence from public/frames/<name>/ and exposes a
 * cached, frame-deduplicated contain-fit canvas scrubber.
 */
export function useFrameSequence(
  name: string,
  onProgress?: (pct: number) => void,
  options?: FrameSequenceOptions
) {
  const maxDpr = options?.maxDpr ?? 1.5;
  const blobs = useRef<(Blob | null)[]>([]);
  const frames = useRef<Map<number, Frame>>(new Map());
  const decoding = useRef<Set<number>>(new Set());
  const countRef = useRef(0);
  const lastProgress = useRef(0);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        let entry = sequenceCache.get(name);
        if (entry && entry.count > 0 && entry.blobs[0]) {
          countRef.current = entry.count;
          blobs.current = entry.blobs;
          onProgress?.(100);
          try {
            const f = await decodeBlob(entry.blobs[0]);
            if (!alive) return releaseFrame(f);
            frames.current.set(0, f);
          } catch {
            /* retried on draw */
          }
          if (alive) setReady(true);
          return;
        }

        const res = await fetch(`frames/${name}/manifest.json`);
        if (!res.ok) return;
        const m = (await res.json()) as { count: number; pattern: string };
        if (!alive) return;

        if (!entry) {
          entry = {
            count: m.count,
            blobs: new Array(m.count).fill(null),
            promise: null,
          };
          sequenceCache.set(name, entry);
        }

        countRef.current = m.count;
        blobs.current = entry.blobs;

        const url = (i: number) =>
          m.pattern.replace('%03d', String(i + 1).padStart(3, '0'));

        const eagerCount = Math.min(12, m.count);
        let done = 0;

        await Promise.all(
          Array.from({ length: eagerCount }, async (_, i) => {
            if (entry!.blobs[i]) {
              done++;
              onProgress?.(Math.round((done / eagerCount) * 100));
              return;
            }
            try {
              const b = await fetch(url(i)).then((r) => r.blob());
              entry!.blobs[i] = b;
              if (alive) {
                done++;
                onProgress?.(Math.round((done / eagerCount) * 100));
              }
            } catch {
              /* retried on demand */
            }
          })
        );

        if (!alive) return;
        if (entry.blobs[0]) {
          try {
            const f = await decodeBlob(entry.blobs[0]);
            if (!alive) return releaseFrame(f);
            frames.current.set(0, f);
          } catch {
            /* retried on draw */
          }
        }
        setReady(true);

        // Background fetch remaining frames gently (2 concurrent workers)
        if (!entry.promise) {
          let next = eagerCount;
          entry.promise = Promise.all(
            Array.from({ length: 2 }, async () => {
              while (next < m.count) {
                const i = next++;
                if (entry!.blobs[i]) continue;
                try {
                  const b = await fetch(url(i)).then((r) => r.blob());
                  entry!.blobs[i] = b;
                } catch {
                  /* retried on demand */
                }
              }
            })
          ).then(() => undefined);
        }
      } catch {
        setReady(true);
      }
    })();

    return () => {
      alive = false;
      frames.current.forEach(releaseFrame);
      frames.current.clear();
      decoding.current.clear();
    };
  }, [name]);

  function decode(i: number) {
    if (frames.current.has(i) || decoding.current.has(i) || !blobs.current[i]) return;
    decoding.current.add(i);
    decodeBlob(blobs.current[i]!)
      .then((f) => frames.current.set(i, f))
      .catch(() => {})
      .finally(() => decoding.current.delete(i));
  }

  function manageWindow(center: number) {
    const AHEAD = 6;
    const KEEP = 14;
    for (let d = 0; d <= AHEAD; d++) {
      const a = center + d;
      const b = center - d;
      if (a < countRef.current) decode(a);
      if (b >= 0) decode(b);
    }
    if (frames.current.size > KEEP * 2) {
      for (const [idx, f] of frames.current) {
        if (Math.abs(idx - center) > KEEP) {
          releaseFrame(f);
          frames.current.delete(idx);
        }
      }
    }
  }

  function nearestDecoded(i: number): { frame: Frame; exact: boolean } | null {
    const exact = frames.current.get(i);
    if (exact) return { frame: exact, exact: true };
    for (let d = 1; d < countRef.current; d++) {
      const prev = frames.current.get(i - d);
      if (prev) return { frame: prev, exact: false };
      const next = frames.current.get(i + d);
      if (next) return { frame: next, exact: false };
    }
    return null;
  }

  function draw(canvas: HTMLCanvasElement | null, progress: number) {
    if (!canvas || countRef.current === 0) return;
    lastProgress.current = progress;
    const i = Math.round(Math.min(1, Math.max(0, progress)) * (countRef.current - 1));

    const dpr = Math.min(window.devicePixelRatio || 1, maxDpr);
    const cw = Math.round(canvas.clientWidth * dpr);
    const ch = Math.round(canvas.clientHeight * dpr);
    if (cw === 0 || ch === 0) return;

    const prevDraw = canvasDrawState.get(canvas);
    if (prevDraw && prevDraw.frameIndex === i && prevDraw.cw === cw && prevDraw.ch === ch && prevDraw.exact) {
      return;
    }

    manageWindow(i);
    const resolved = nearestDecoded(i);
    if (!resolved) return;
    const src = resolved.frame.img;

    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width = cw;
      canvas.height = ch;
    }
    const ctx = canvas.getContext('2d', { alpha: false });
    if (!ctx) return;
    ctx.fillStyle = '#06070a';
    ctx.fillRect(0, 0, cw, ch);
    const s = Math.min(cw / src.width, ch / src.height) * 1.04;
    const w = src.width * s;
    const h = src.height * s;
    ctx.drawImage(src, (cw - w) / 2, (ch - h) / 2, w, h);

    canvasDrawState.set(canvas, {
      frameIndex: i,
      cw,
      ch,
      exact: resolved.exact,
    });
  }

  return { ready, draw, lastProgress };
}
