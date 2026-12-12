import { useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { ArrowRight, GitBranch, Lock, ShieldCheck, Sparkles } from 'lucide-react';
import SmoothScroll from '../SmoothScroll';
import { useFrameSequence } from '../../lib/useFrameSequence';

gsap.registerPlugin(ScrollTrigger);

interface ScrollStoryPageProps {
  onOpenAuth: (mode: 'signin' | 'signup') => void;
  isAuthenticated: boolean;
  onEnterWorkspace: () => void;
}

interface ChapterDef {
  id: string;
  seq: string;
  kicker: string;
  title: string;
  accentWord?: string;
  subtitle: string;
  align: 'center' | 'left' | 'right';
  badge: string;
}

const CHAPTERS: ChapterDef[] = [
  {
    id: 'ch-hero',
    seq: 'obsidian',
    kicker: 'AI-Powered GitHub Repository Intelligence',
    title: 'RepoMind',
    accentWord: 'Workbench',
    subtitle:
      'Analyze any Python, JavaScript, or TypeScript GitHub repo using Tree-sitter ASTs, NetworkX graphs, hybrid RAG, and Human-in-the-Loop refactoring.',
    align: 'center',
    badge: 'Live Platform · Supabase + MongoDB Atlas + Groq',
  },
  {
    id: 'ch-ingest',
    seq: 'monolith',
    kicker: 'Stage 01 · GitHub Ingestion & Diffing',
    title: 'Every commit,',
    accentWord: 'indexed.',
    subtitle:
      'Depth-1 shallow git clones with git ls-remote fallback, .gitignore and binary/symlink guardrails, plus incremental SHA-256 commit syncs.',
    align: 'left',
    badge: 'Public HTTPS + PAT · Live SSE Sync',
  },
  {
    id: 'ch-ast',
    seq: 'sculpture',
    kicker: 'Stage 02 · Multi-Language AST',
    title: 'Syntax parsed',
    accentWord: 'in two passes.',
    subtitle:
      'Tree-sitter extracts functions, classes, methods, and exact line spans across Python, JS, JSX, TS, TSX, and CommonJS without breaking chunks.',
    align: 'right',
    badge: 'Python + JS/TS Tree-sitter · Symbol Inventory',
  },
  {
    id: 'ch-graph',
    seq: 'nodes',
    kicker: 'Stage 03 · Dependency Explorer',
    title: 'Trace every',
    accentWord: 'blast radius.',
    subtitle:
      'NetworkX maps CALLS, IMPORTS, and INHERITS for upstream callers, downstream callees, shortest call paths, PageRank hubs, and Tarjan SCC cycles.',
    align: 'left',
    badge: 'React Flow Explorer · Reverse BFS · Tarjan SCC',
  },
  {
    id: 'ch-rag',
    seq: 'particles',
    kicker: 'Stage 04 · Code-Aware Hybrid RAG',
    title: 'Semantic search,',
    accentWord: 'zero drift.',
    subtitle:
      'Offline-cached BGE embeddings and FAISS semantic search fused with BM25 lexical matching and 1-hop graph expansion via Reciprocal Rank Fusion.',
    align: 'right',
    badge: 'Offline BAAI/bge-small · FAISS + BM25 RRF',
  },
  {
    id: 'ch-agent',
    seq: 'core',
    kicker: 'Stage 05 · Repository Chat & Guardrails',
    title: 'Grounded',
    accentWord: 'investigations.',
    subtitle:
      'Seven read-only LangGraph tools powered by Groq verify every file path and line range against PostgreSQL—with saved multi-turn conversation history.',
    align: 'left',
    badge: 'Level 1 Read-Only · 100% Verified Citations',
  },
  {
    id: 'ch-hitl',
    seq: 'rings',
    kicker: 'Stage 06 · Human Review Center & Audit Log',
    title: 'Zero blind',
    accentWord: 'mutations.',
    subtitle:
      'Refactoring pauses at LangGraph PostgresSaver interrupt() gates, runs AST and pytest checks in an isolated git worktree, and enforces RBAC Level 3 PR approval.',
    align: 'center',
    badge: 'Level 2 Diff Review · RBAC Level 3 PR Gate',
  },
];

function ScrubChapter({
  chapter,
  isFirst,
  onHeroProgress,
}: {
  chapter: ChapterDef;
  isFirst?: boolean;
  onHeroProgress?: (pct: number) => void;
}) {
  const rootRef = useRef<HTMLElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const copyRef = useRef<HTMLDivElement>(null);
  const { ready, draw } = useFrameSequence(chapter.seq, isFirst ? onHeroProgress : undefined);

  useEffect(() => {
    if (!ready) return;
    draw(canvasRef.current, 0);

    const ctx = gsap.context(() => {
      const state = { p: 0 };
      gsap.to(state, {
        p: 1,
        ease: 'none',
        scrollTrigger: {
          trigger: rootRef.current,
          start: 'top top',
          end: 'bottom bottom',
          scrub: 0.6,
        },
        onUpdate: () => draw(canvasRef.current, state.p),
      });

      if (copyRef.current) {
        gsap.fromTo(
          copyRef.current,
          { opacity: isFirst ? 1 : 0, y: isFirst ? 0 : 28 },
          {
            opacity: 1,
            y: 0,
            duration: 0.9,
            ease: 'power3.out',
            scrollTrigger: {
              trigger: rootRef.current,
              start: isFirst ? 'top top' : 'top 65%',
              end: 'top 15%',
              scrub: !isFirst,
            },
          }
        );
      }
    }, rootRef);

    return () => ctx.revert();
  }, [ready, isFirst]);

  const alignClasses =
    chapter.align === 'center'
      ? 'inset-x-6 top-1/2 -translate-y-1/2 text-center items-center mx-auto max-w-3xl'
      : chapter.align === 'left'
        ? 'left-[7vw] top-1/2 -translate-y-1/2 text-left items-start max-w-xl'
        : 'right-[7vw] top-1/2 -translate-y-1/2 text-right items-end max-w-xl ml-auto';

  return (
    <section ref={rootRef} id={chapter.id} className="relative h-[220vh]">
      <div className="sticky top-0 h-screen w-full overflow-hidden bg-[#06070a]">
        <canvas ref={canvasRef} className="absolute inset-0 h-full w-full block" />
        <div className="film-vignette pointer-events-none absolute inset-0 z-10" />
        <div className="film-grain pointer-events-none absolute inset-0 z-10 opacity-40" />

        <div
          ref={copyRef}
          className={`absolute z-20 flex flex-col gap-4 px-2 pointer-events-none ${alignClasses}`}
        >
          <span className="inline-flex items-center gap-2 rounded-full border border-indigo-400/25 bg-indigo-950/40 px-3.5 py-1 text-[11px] font-medium uppercase tracking-[0.22em] text-indigo-300 backdrop-blur-md">
            <span className="h-1.5 w-1.5 rounded-full bg-teal-400" />
            {chapter.kicker}
          </span>

          <h2
            ref={titleRef}
            className="font-display text-4xl font-semibold tracking-tight text-white sm:text-6xl lg:text-7xl leading-[1.03]"
          >
            {chapter.title}{' '}
            {chapter.accentWord && (
              <span className="bg-gradient-to-r from-indigo-400 via-violet-300 to-teal-300 bg-clip-text text-transparent">
                {chapter.accentWord}
              </span>
            )}
          </h2>

          <p className="text-sm leading-relaxed text-slate-300/85 sm:text-lg max-w-[44ch]">
            {chapter.subtitle}
          </p>

          <div className="mt-1 inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.2em] text-slate-400">
            <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
            {chapter.badge}
          </div>
        </div>

        {isFirst && (
          <div className="pointer-events-none absolute bottom-8 left-1/2 z-20 flex -translate-x-1/2 flex-col items-center gap-2 text-[11px] uppercase tracking-[0.32em] text-slate-400">
            <span>Scroll to explore</span>
            <div className="h-8 w-px bg-gradient-to-b from-indigo-400 to-transparent animate-pulse" />
          </div>
        )}
      </div>
    </section>
  );
}

export default function ScrollStoryPage({
  onOpenAuth,
  isAuthenticated,
  onEnterWorkspace,
}: ScrollStoryPageProps) {
  const [heroPct, setHeroPct] = useState(0);
  const [loaderDone, setLoaderDone] = useState(false);
  const [showStickyNav, setShowStickyNav] = useState(false);
  const filmWrapperRef = useRef<HTMLDivElement>(null);
  const brandRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (heroPct >= 100) {
      const t = setTimeout(() => setLoaderDone(true), 250);
      return () => clearTimeout(t);
    }
    const fallback = setTimeout(() => setLoaderDone(true), 2400);
    return () => clearTimeout(fallback);
  }, [heroPct]);

  useEffect(() => {
    const onScroll = () => {
      const filmEl = filmWrapperRef.current;
      if (!filmEl) return;
      const filmBottom = filmEl.offsetTop + filmEl.offsetHeight - window.innerHeight * 1.1;
      setShowStickyNav(window.scrollY > filmBottom);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const ctx = gsap.context(() => {
      gsap.utils.toArray<HTMLElement>('[data-reveal]').forEach((el) => {
        gsap.fromTo(
          el,
          { opacity: 0, y: 28 },
          {
            opacity: 1,
            y: 0,
            duration: 0.75,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: el,
              start: 'top 82%',
              toggleActions: 'play none none none',
            },
          }
        );
      });
    }, brandRef);
    return () => ctx.revert();
  }, []);

  return (
    <SmoothScroll>
      <div className="min-h-screen bg-[#06070a] text-slate-100">
        {/* Initial Loader (per scroll-site-generator) */}
        <div
          className={`fixed inset-0 z-[100] flex flex-col items-center justify-center gap-6 bg-[#06070a] transition-opacity duration-700 ${
            loaderDone ? 'pointer-events-none opacity-0' : 'opacity-100'
          }`}
        >
          <div className="font-display text-sm font-semibold uppercase tracking-[0.5em] text-indigo-300">
            RepoMind
          </div>
          <div className="h-px w-48 overflow-hidden bg-indigo-500/20">
            <div
              className="h-full bg-gradient-to-r from-indigo-500 to-teal-400 transition-all duration-200"
              style={{ width: `${Math.max(12, heroPct)}%` }}
            />
          </div>
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-slate-500">
            Initializing 3D spatial layers
          </p>
        </div>

        {/* Always-accessible floating quick entry pill during the film */}
        <div
          className={`fixed right-6 top-5 z-50 flex items-center gap-2.5 transition-opacity duration-300 ${
            showStickyNav ? 'pointer-events-none opacity-0' : 'opacity-100'
          }`}
        >
          {isAuthenticated ? (
            <button
              onClick={onEnterWorkspace}
              className="inline-flex items-center gap-2 rounded-full border border-indigo-400/40 bg-[#0d1017]/80 px-4 py-2 text-xs font-medium text-indigo-200 backdrop-blur-md transition hover:border-indigo-400 hover:bg-indigo-600/25"
            >
              Open Workbench
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          ) : (
            <>
              <button
                onClick={() => onOpenAuth('signin')}
                className="rounded-full border border-slate-700/80 bg-[#0d1017]/75 px-4 py-2 text-xs font-medium text-slate-200 backdrop-blur-md transition hover:border-slate-500 hover:text-white"
              >
                Sign In
              </button>
              <button
                onClick={() => onOpenAuth('signup')}
                className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-4 py-2 text-xs font-medium text-white shadow-lg shadow-indigo-600/30 transition hover:bg-indigo-500"
              >
                Create Account
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>

        {/* Sticky Brand Nav (appears smoothly after the 7-chapter 3D film) */}
        <nav
          className={`fixed inset-x-0 top-0 z-50 flex items-center justify-between border-b border-slate-800/70 bg-[#06070a]/80 px-[5vw] py-4 backdrop-blur-xl transition-all duration-500 ${
            showStickyNav
              ? 'pointer-events-auto translate-y-0 opacity-100'
              : 'pointer-events-none -translate-y-2 opacity-0'
          }`}
        >
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-600/20 border border-indigo-500/40 text-indigo-400">
              <GitBranch className="h-4 w-4" />
            </div>
            <span className="font-display text-xs font-semibold uppercase tracking-[0.35em] text-indigo-300">
              RepoMind
            </span>
          </div>

          <div className="hidden items-center gap-7 text-[11px] uppercase tracking-[0.2em] text-slate-400 md:flex">
            <a href="#story" className="transition hover:text-white">
              Manifesto
            </a>
            <a href="#craft" className="transition hover:text-white">
              Engine
            </a>
            <a href="#specs" className="transition hover:text-white">
              Specs
            </a>
            <a href="#gallery" className="transition hover:text-white">
              Architecture
            </a>
          </div>

          <div className="flex items-center gap-2.5">
            {isAuthenticated ? (
              <button
                onClick={onEnterWorkspace}
                className="inline-flex items-center gap-1.5 rounded-full border border-indigo-500/60 bg-indigo-600/20 px-4 py-1.5 text-xs font-medium text-indigo-200 transition hover:bg-indigo-600 hover:text-white"
              >
                Open Workbench
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            ) : (
              <>
                <button
                  onClick={() => onOpenAuth('signin')}
                  className="rounded-full px-3.5 py-1.5 text-xs font-medium text-slate-300 transition hover:text-white"
                >
                  Sign In
                </button>
                <button
                  onClick={() => onOpenAuth('signup')}
                  className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/60 bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white transition hover:bg-indigo-500"
                >
                  Create Account
                </button>
              </>
            )}
          </div>
        </nav>

        {/* PART 1: 7 Pinned 3D Scrubbed Film Chapters */}
        <div ref={filmWrapperRef}>
          {CHAPTERS.map((ch, idx) => (
            <ScrubChapter
              key={ch.id}
              chapter={ch}
              isFirst={idx === 0}
              onHeroProgress={idx === 0 ? setHeroPct : undefined}
            />
          ))}
        </div>

        {/* PART 2: Below-the-Film Continuous Brand Narrative (brand-page.md) */}
        <div ref={brandRef} className="relative bg-[#06070a]">
          {/* 1. Manifesto */}
          <section id="story" className="mx-auto max-w-6xl px-[7vw] py-36 text-center">
            <div data-reveal>
              <p className="mb-5 font-mono text-[11px] uppercase tracking-[0.35em] text-indigo-400">
                RepoMind Philosophy
              </p>
              <h2 className="mx-auto max-w-[16ch] font-display text-4xl font-semibold tracking-tight text-white sm:text-6xl lg:text-7xl leading-[1.02]">
                Every line of code tells a structural truth.
              </h2>
            </div>
          </section>

          {/* 2. Origin / Why */}
          <section className="mx-auto max-w-6xl px-[7vw] py-20">
            <div className="grid grid-cols-1 items-center gap-12 md:grid-cols-2">
              <div data-reveal>
                <p className="mb-3 font-mono text-[11px] uppercase tracking-[0.3em] text-teal-400">
                  Origin
                </p>
                <h3 className="font-display text-3xl font-semibold tracking-tight text-white sm:text-5xl leading-[1.06]">
                  Built inside-out, never UI-first.
                </h3>
                <p className="mt-5 max-w-[44ch] text-base leading-relaxed text-slate-400">
                  Naive chatbots split source files into arbitrary 500-character chunks and hallucinate file paths.
                  RepoMind resolves AST symbols, imports, and call graphs before an LLM ever writes a word.
                </p>
              </div>
              <div data-reveal>
                <img
                  src="img/monolith.webp"
                  alt="RepoMind Ingestion Monolith"
                  className="img-blend w-full rounded-lg object-cover"
                />
              </div>
            </div>
          </section>

          {/* 3. Craft 01 — AST & Dependency Graph */}
          <section id="craft" className="mx-auto max-w-6xl px-[7vw] py-20">
            <div className="grid grid-cols-1 items-center gap-12 md:grid-cols-2">
              <div data-reveal className="order-2 md:order-1">
                <img
                  src="img/nodes.webp"
                  alt="NetworkX Dependency Graph"
                  className="img-blend w-full rounded-lg object-cover"
                />
              </div>
              <div data-reveal className="order-1 md:order-2">
                <p className="mb-3 font-mono text-[11px] uppercase tracking-[0.3em] text-indigo-400">
                  Craft — 01
                </p>
                <h3 className="font-display text-3xl font-semibold tracking-tight text-white sm:text-5xl leading-[1.06]">
                  Two-pass AST across Python, JS &amp; TS.
                </h3>
                <p className="mt-5 max-w-[44ch] text-base leading-relaxed text-slate-400">
                  Pass 1 indexes classes, functions, and methods with exact line spans; Pass 2 resolves cross-file
                  imports and callers into an interactive React Flow + NetworkX graph with click-to-inspect code.
                </p>
              </div>
            </div>
          </section>

          {/* 4. Craft 02 — 3-Tier HITL Safety */}
          <section className="mx-auto max-w-6xl px-[7vw] py-20">
            <div className="grid grid-cols-1 items-center gap-12 md:grid-cols-2">
              <div data-reveal>
                <p className="mb-3 font-mono text-[11px] uppercase tracking-[0.3em] text-amber-400">
                  Craft — 02
                </p>
                <h3 className="font-display text-3xl font-semibold tracking-tight text-white sm:text-5xl leading-[1.06]">
                  Controlled mutations via interrupt().
                </h3>
                <p className="mt-5 max-w-[44ch] text-base leading-relaxed text-slate-400">
                  Code modifications run AST syntax checks and pytest inside an isolated git worktree, pause on
                  Supabase PostgresSaver checkpoints for revision loops, and enforce RBAC before Level 3 PR push.
                </p>
              </div>
              <div data-reveal>
                <img
                  src="img/rings.webp"
                  alt="3-Tier HITL Authorization Rings"
                  className="img-blend w-full rounded-lg object-cover"
                />
              </div>
            </div>
          </section>

          {/* 5. Numbers Strip */}
          <section className="mx-auto max-w-6xl px-[7vw] py-24">
            <div className="flex flex-wrap justify-center gap-14 text-center md:gap-20">
              {[
                { num: '6+', lbl: 'AST Languages Supported' },
                { num: '7', lbl: 'Read-Only Agent Tools' },
                { num: '3', lbl: 'HITL Permission Tiers' },
                { num: '100%', lbl: 'Verified Line Citations' },
              ].map((stat) => (
                <div key={stat.lbl} data-reveal>
                  <div className="font-display text-4xl font-semibold tracking-tight text-indigo-400 sm:text-6xl">
                    {stat.num}
                  </div>
                  <div className="mt-2 font-mono text-[11px] uppercase tracking-[0.24em] text-slate-400">
                    {stat.lbl}
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* 6. Specifications Table (from RepoMind PDF) */}
          <section id="specs" className="mx-auto max-w-4xl px-[7vw] py-20">
            <div data-reveal>
              <p className="mb-8 text-center font-mono text-[11px] uppercase tracking-[0.35em] text-indigo-400">
                Technical Specifications
              </p>
              <div className="divide-y divide-slate-800/80 border-y border-slate-800/80">
                {[
                  ['AST Code Parsing', 'Tree-sitter Two-Pass Parser (Python, JS, JSX, TS, TSX & CommonJS)'],
                  ['Dependency Graph', 'NetworkX MultiDiGraph (Reverse/Forward BFS, Shortest Path, Tarjan SCC, PageRank)'],
                  ['Hybrid Retrieval', 'Offline BAAI/bge-small-en-v1.5 + FAISS + BM25 + 1-Hop Graph RRF'],
                  ['Agent & Checkpoints', 'LangGraph + Groq (openai/gpt-oss-120b) + Supabase PostgresSaver'],
                  ['Dual Database Store', 'Supabase PostgreSQL (AST, Sessions, HITL, Audit) + MongoDB Atlas'],
                  ['Sandbox Verification', 'Isolated git worktree + AST Syntax / pytest / ruff Runner'],
                  ['Developer Workbench', 'FastAPI SSE Streaming + React Flow + Review Center + Eval Metrics'],
                ].map(([k, v]) => (
                  <div
                    key={k}
                    className="flex flex-col justify-between gap-2 py-4 text-sm sm:flex-row sm:items-center"
                  >
                    <span className="font-mono text-xs uppercase tracking-[0.16em] text-slate-400">
                      {k}
                    </span>
                    <span className="text-right font-medium text-slate-200">{v}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* 7. Voices / Pull Quote */}
          <section className="mx-auto max-w-4xl px-[7vw] py-28 text-center">
            <div data-reveal>
              <blockquote className="font-display text-2xl font-medium leading-snug tracking-tight text-slate-100 sm:text-4xl">
                “Never allow the LLM itself to decide whether it has permission to mutate code or open a PR. Deterministic policy guards belong in your backend.”
              </blockquote>
              <cite className="mt-6 block font-mono text-xs uppercase tracking-[0.25em] not-italic text-slate-500">
                RepoMind Security Principle · Phase 5 HITL Spec
              </cite>
            </div>
          </section>

          {/* 8. Gallery (Asymmetric 3D Renders) */}
          <section id="gallery" className="mx-auto max-w-6xl px-[7vw] py-16">
            <div className="grid grid-cols-12 gap-4">
              <img
                data-reveal
                src="img/sculpture.webp"
                alt="AST Spatial Layers"
                className="img-blend col-span-12 aspect-[4/3] w-full rounded-lg object-cover md:col-span-7"
              />
              <img
                data-reveal
                src="img/particles.webp"
                alt="Hybrid RAG Vectors"
                className="img-blend col-span-12 aspect-[4/5] w-full rounded-lg object-cover md:col-span-5"
              />
              <img
                data-reveal
                src="img/core.webp"
                alt="LangGraph Reasoning Core"
                className="img-blend col-span-12 aspect-square w-full rounded-lg object-cover md:col-span-5"
              />
              <img
                data-reveal
                src="img/obsidian.webp"
                alt="Obsidian Monolith Architecture"
                className="img-blend col-span-12 aspect-[16/10] w-full rounded-lg object-cover md:col-span-7"
              />
            </div>
          </section>

          {/* 9. Closing CTA Band -> Sign In / Create Account */}
          <section className="mx-auto max-w-5xl px-[7vw] py-32 text-center">
            <div data-reveal className="flex flex-col items-center gap-6">
              <div className="inline-flex items-center gap-2 rounded-full border border-teal-500/30 bg-teal-500/10 px-4 py-1 text-xs font-medium text-teal-300">
                <ShieldCheck className="h-3.5 w-3.5" />
                Authentication Required Before Entering Workbench
              </div>
              <h2 className="font-display text-4xl font-semibold tracking-tight text-white sm:text-6xl">
                Enter the Intelligence Workbench.
              </h2>
              <p className="max-w-xl text-base text-slate-400">
                Sign in or create an engineering account to explore repositories, inspect live dependency graphs,
                and authorize Level 2 &amp; Level 3 Human-in-the-Loop code reviews.
              </p>
              <div className="mt-2 flex flex-wrap items-center justify-center gap-4">
                {isAuthenticated ? (
                  <button
                    onClick={onEnterWorkspace}
                    className="inline-flex items-center gap-2 rounded-full bg-indigo-600 px-8 py-3.5 text-sm font-semibold uppercase tracking-[0.14em] text-white shadow-xl shadow-indigo-600/30 transition hover:bg-indigo-500"
                  >
                    Launch RepoMind Workbench
                    <ArrowRight className="h-4 w-4" />
                  </button>
                ) : (
                  <>
                    <button
                      onClick={() => onOpenAuth('signup')}
                      className="inline-flex items-center gap-2 rounded-full bg-indigo-600 px-8 py-3.5 text-sm font-semibold uppercase tracking-[0.14em] text-white shadow-xl shadow-indigo-600/30 transition hover:bg-indigo-500"
                    >
                      Create Account
                      <ArrowRight className="h-4 w-4" />
                    </button>
                    <button
                      onClick={() => onOpenAuth('signin')}
                      className="inline-flex items-center gap-2 rounded-full border border-slate-700 bg-slate-900/70 px-8 py-3.5 text-sm font-semibold uppercase tracking-[0.14em] text-slate-200 transition hover:border-indigo-400 hover:text-white"
                    >
                      <Lock className="h-4 w-4 text-indigo-400" />
                      Sign In
                    </button>
                  </>
                )}
              </div>
            </div>
          </section>

          {/* 10. Real Footer */}
          <footer className="border-t border-slate-800/70 px-[7vw] py-16">
            <div className="mx-auto grid max-w-6xl grid-cols-2 gap-10 md:grid-cols-4">
              <div className="col-span-2 md:col-span-1">
                <span className="font-display text-xs font-semibold uppercase tracking-[0.35em] text-indigo-400">
                  RepoMind
                </span>
                <p className="mt-3 text-xs leading-relaxed text-slate-500">
                  AI-Powered GitHub Repository Intelligence Platform combining AST parsing, NetworkX graphs,
                  hybrid RAG, and LangGraph HITL workflows.
                </p>
              </div>
              <div>
                <h4 className="mb-3 font-mono text-[10px] uppercase tracking-[0.25em] text-slate-500">
                  Platform
                </h4>
                <a href="#story" className="mb-2 block text-xs text-slate-400 hover:text-white">
                  Manifesto
                </a>
                <a href="#craft" className="mb-2 block text-xs text-slate-400 hover:text-white">
                  AST &amp; Graph Engine
                </a>
                <a href="#specs" className="mb-2 block text-xs text-slate-400 hover:text-white">
                  Specifications
                </a>
              </div>
              <div>
                <h4 className="mb-3 font-mono text-[10px] uppercase tracking-[0.25em] text-slate-500">
                  Workbench
                </h4>
                <button
                  onClick={() => onOpenAuth('signin')}
                  className="mb-2 block text-xs text-slate-400 hover:text-white"
                >
                  Sign In
                </button>
                <button
                  onClick={() => onOpenAuth('signup')}
                  className="mb-2 block text-xs text-slate-400 hover:text-white"
                >
                  Create Account
                </button>
                <a href="#gallery" className="mb-2 block text-xs text-slate-400 hover:text-white">
                  3D Architecture
                </a>
              </div>
              <div>
                <h4 className="mb-3 font-mono text-[10px] uppercase tracking-[0.25em] text-slate-500">
                  Live Features
                </h4>
                <span className="mb-2 block text-xs text-slate-400">Repository Chat &amp; History</span>
                <span className="mb-2 block text-xs text-slate-400">Dependency Explorer &amp; AST</span>
                <span className="mb-2 block text-xs text-slate-400">Human Review Center &amp; Audit</span>
              </div>
            </div>
            <p className="mt-12 text-center font-mono text-[10px] uppercase tracking-[0.24em] text-slate-600">
              © 2026 RepoMind Architecture · Built with Scroll-Site 3D Frame Engine
            </p>
          </footer>
        </div>
      </div>
    </SmoothScroll>
  );
}
