import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  Bug,
  Code2,
  Cpu,
  FileArchive,
  FileCode2,
  FolderGit2,
  Gauge,
  GitBranch,
  History,
  Play,
  Terminal,
  TerminalSquare,
  Users,
  Wrench,
} from 'lucide-react';
import { getAuthToken } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';
import './LiquidGlassPage.css';

/* Subtle monochrome WebGL refraction behind fluted architectural ribs */
const VS = 'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}';
const FS = `
precision highp float;
uniform vec2 res, mouse;
uniform float time;

float hash(vec2 p) {
  return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5453);
}

void main() {
  vec2 uv = gl_FragCoord.xy / max(res, vec2(1.0));
  vec2 m = mouse / max(res, vec2(1.0));

  // Vertical fluted glass light bands matching the architectural glass reference
  float ribs = 9.0;
  float band = fract(uv.x * ribs);
  float edge = pow(1.0 - band, 3.2) * 0.65 + smoothstep(0.0, 0.14, band) * (1.0 - band) * 0.35;

  // Vertical silhouette falloff centered in the upper-middle hero plane
  float vMask = smoothstep(0.02, 0.45, uv.y) * smoothstep(1.0, 0.22, uv.y);
  float hMask = 1.0 - smoothstep(0.18, 0.62, abs(uv.x - 0.5));

  // Subtle slow specular drift and gentle cursor sheen
  float wave = 0.5 + 0.5 * sin(uv.x * 18.0 + time * 0.22 + cos(uv.y * 4.0 - time * 0.15));
  float cursorDist = length((uv - vec2(m.x, 1.0 - m.y)) * vec2(res.x / max(res.y, 1.0), 1.0));
  float cursorGlow = exp(-cursorDist * 3.8) * 0.04;

  vec3 base = vec3(0.020, 0.020, 0.027); // #050507 obsidian
  float lum = edge * vMask * (0.045 + 0.035 * hMask + 0.015 * wave) + cursorGlow * (0.4 + 0.6 * edge);

  vec3 col = base + vec3(lum);
  col += (hash(gl_FragCoord.xy) - 0.5) * 0.008;
  gl_FragColor = vec4(col, 1.0);
}
`;

const HERO_PILLARS = [
  { label: 'Multi-Language IDE', icon: Code2 },
  { label: 'Sandbox Execution', icon: TerminalSquare },
  { label: 'AI Code Explanation', icon: BookOpen },
  { label: 'AI Debug & Fix', icon: Wrench },
  { label: 'Visual Flowcharts', icon: GitBranch },
  { label: 'Step Debugger', icon: Cpu },
];

const FEATURE_ITEMS = [
  {
    code: '01',
    title: 'Multi-Language Code Editor',
    description:
      'Author and switch cleanly across 12 programming language specs in a unified multi-file editor without leaving your workspace.',
    icon: Code2,
  },
  {
    code: '02',
    title: 'Isolated Sandbox Execution',
    description:
      'Compile and run programs directly inside an isolated backend sandbox with standard input support, exit codes and live console feedback.',
    icon: Play,
  },
  {
    code: '03',
    title: 'AI Code Explanation',
    description:
      'Analyze control structure and semantics with How I Read Your Code for clear, line-aware explanations of program behavior.',
    icon: BookOpen,
  },
  {
    code: '04',
    title: 'AI Debugging & Issue Detection',
    description:
      'Surface logical bugs, edge cases and runtime exceptions automatically with contextual diagnostics and root-cause analysis.',
    icon: Bug,
  },
  {
    code: '05',
    title: 'AI Fix with Diff Verification',
    description:
      'Generate targeted code corrections, inspect exact line-by-line diffs and verify proposed fixes before applying them.',
    icon: Wrench,
  },
  {
    code: '06',
    title: 'Interactive Python Debugging',
    description:
      'Step through Python execution line by line, configure breakpoints and inspect active stack frames and runtime variables.',
    icon: Cpu,
  },
  {
    code: '07',
    title: 'Code Profiling & Flowcharts',
    description:
      'Profile execution timing alongside automatically generated interactive control-flow diagrams of your source logic.',
    icon: Gauge,
  },
  {
    code: '08',
    title: 'Snapshots & ZIP Portability',
    description:
      'Save multi-file projects, restore earlier snapshots on demand, upload files and import or export full ZIP archives.',
    icon: FileArchive,
  },
  {
    code: '09',
    title: 'Collaboration & Project Sharing',
    description:
      'Share workspaces and collaborate in real time with authenticated project members and live presence tracking.',
    icon: Users,
  },
];

const SUPPORTED_LANGUAGES = [
  { name: 'Python', ext: '.py', runtime: 'Python 3 · Step Trace' },
  { name: 'C', ext: '.c', runtime: 'GCC Compiler' },
  { name: 'C++', ext: '.cpp', runtime: 'G++ Native' },
  { name: 'Java', ext: '.java', runtime: 'JDK + JVM' },
  { name: 'JavaScript', ext: '.js', runtime: 'Node.js V8' },
  { name: 'TypeScript', ext: '.ts', runtime: 'tsc + Node.js' },
  { name: 'SQL', ext: '.sql', runtime: 'SQLite Engine' },
  { name: 'Bash', ext: '.sh', runtime: 'Shell Execution' },
  { name: 'Go', ext: '.go', runtime: 'Go Toolchain' },
  { name: 'Rust', ext: '.rs', runtime: 'rustc Native' },
  { name: 'PHP', ext: '.php', runtime: 'PHP CLI' },
  { name: 'Ruby', ext: '.rb', runtime: 'Ruby Interpreter' },
];

const WORKSPACE_PILLARS = [
  {
    title: 'Multi-File Project Workspace',
    detail: 'Create, organize, upload and manage project files persistently inside one unified explorer.',
    icon: FolderGit2,
  },
  {
    title: 'Snapshots & Version Restoration',
    detail: 'Capture workspace checkpoints at any stage and restore previous file states safely.',
    icon: History,
  },
  {
    title: 'ZIP Import, Export & Sharing',
    detail: 'Bring existing archives directly into POLYGLOT, export bundles or share projects with collaborators.',
    icon: FileArchive,
  },
];

export const LiquidGlassPage: React.FC = () => {
  const setView = useIdeStore((s) => s.setView);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [noWebGl, setNoWebGl] = useState(false);

  const hasToken = Boolean(getAuthToken());
  const ideHref = hasToken ? '/ide' : '/login';

  const handleOpenIde = (e?: React.MouseEvent) => {
    if (e) e.preventDefault();
    setView(getAuthToken() ? 'ide' : 'login');
  };

  useEffect(() => {
    const prevTitle = document.title;
    document.title = 'POLYGLOT — One Workspace. Every Language.';

    const canvas = canvasRef.current;
    if (!canvas) return;

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const gl = canvas.getContext('webgl', { antialias: false, alpha: false });

    let disposed = false;
    let lost = false;
    let raf = 0;
    let prog: WebGLProgram | null = null;
    let buf: WebGLBuffer | null = null;
    const uniforms: Record<string, WebGLUniformLocation | null> = {};

    let width = window.innerWidth;
    let height = window.innerHeight;
    let dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    let mouseX = width * 0.5;
    let mouseY = height * 0.42;
    let time = 0;
    let last = 0;

    const fallback = () => {
      lost = true;
      setNoWebGl(true);
    };

    const initGl = () => {
      if (!gl) return fallback();
      prog = gl.createProgram();
      if (!prog) return fallback();
      for (const [type, src] of [
        [gl.VERTEX_SHADER, VS],
        [gl.FRAGMENT_SHADER, FS],
      ] as const) {
        const shader = gl.createShader(type);
        if (!shader) return fallback();
        gl.shaderSource(shader, src);
        gl.compileShader(shader);
        gl.attachShader(prog, shader);
        gl.deleteShader(shader);
      }
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return fallback();

      gl.useProgram(prog);
      buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

      uniforms.res = gl.getUniformLocation(prog, 'res');
      uniforms.mouse = gl.getUniformLocation(prog, 'mouse');
      uniforms.time = gl.getUniformLocation(prog, 'time');
    };

    const resize = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      dpr = Math.min(window.devicePixelRatio || 1, width < 768 ? 1.1 : 1.5);
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      if (gl && !lost) {
        gl.viewport(0, 0, canvas.width, canvas.height);
      }
    };

    const onPointerMove = (e: PointerEvent) => {
      mouseX = e.clientX;
      mouseY = e.clientY;
    };

    const renderFrame = (now: number) => {
      if (disposed) return;
      const dt = Math.min((now - (last || now)) / 1000, 0.05);
      last = now;
      if (!reducedMotion.matches) {
        time += dt;
      }
      if (gl && !lost && prog) {
        gl.uniform2f(uniforms.res, canvas.width, canvas.height);
        gl.uniform2f(uniforms.mouse, mouseX * dpr, mouseY * dpr);
        gl.uniform1f(uniforms.time, time);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
      if (!reducedMotion.matches && !lost) {
        raf = requestAnimationFrame(renderFrame);
      }
    };

    const onContextLost = (e: Event) => {
      e.preventDefault();
      cancelAnimationFrame(raf);
      fallback();
    };

    const onContextRestored = () => {
      if (disposed) return;
      lost = false;
      setNoWebGl(false);
      initGl();
      resize();
      raf = requestAnimationFrame(renderFrame);
    };

    initGl();
    resize();
    if (!lost) {
      raf = requestAnimationFrame(renderFrame);
    }

    window.addEventListener('resize', resize);
    window.addEventListener('pointermove', onPointerMove, { passive: true });
    canvas.addEventListener('webglcontextlost', onContextLost);
    canvas.addEventListener('webglcontextrestored', onContextRestored);

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
      window.removeEventListener('pointermove', onPointerMove);
      canvas.removeEventListener('webglcontextlost', onContextLost);
      canvas.removeEventListener('webglcontextrestored', onContextRestored);
      document.title = prevTitle;
      if (gl) {
        gl.disableVertexAttribArray(0);
        if (buf) gl.deleteBuffer(buf);
        if (prog) gl.deleteProgram(prog);
      }
    };
  }, []);

  return (
    <div className={`pg-nebula ${noWebGl ? 'is-nogl' : ''}`}>
      {!noWebGl && <canvas ref={canvasRef} className="pg-nebula-gl" aria-hidden="true" />}

      {/* First-fold vertical fluted architectural glass backdrop */}
      <div className="relative flex min-h-screen flex-col">
        <div className="pg-fluted-curtain" aria-hidden="true">
          {Array.from({ length: 9 }).map((_, idx) => (
            <div key={idx} className="pg-fluted-rib" />
          ))}
        </div>
        <div className="pg-nebula-glow" aria-hidden="true" />

        {/* Navigation Bar (matching Nebula top bar hierarchy) */}
        <header className="relative z-20 mx-auto w-full max-w-6xl px-5 pt-6 sm:px-8">
          <nav
            aria-label="Primary navigation"
            className="flex items-center justify-between gap-4 border-b border-white/[0.06] pb-4"
          >
            <a
              href="#home"
              className="flex items-center gap-2 text-[15px] font-medium tracking-[-0.01em] text-[#F5F5F7] transition-opacity hover:opacity-85"
            >
              <Terminal className="h-4 w-4 text-white/80" />
              <span>POLYGLOT</span>
            </a>

            <div className="hidden items-center gap-7 text-xs font-normal tracking-wide text-[#8B8F98] md:flex">
              <a href="#features" className="transition-colors hover:text-[#F5F5F7]">
                Features
              </a>
              <a href="#languages" className="transition-colors hover:text-[#F5F5F7]">
                Languages
              </a>
              <a href="#preview" className="transition-colors hover:text-[#F5F5F7]">
                Architecture
              </a>
              <a href="#workspace" className="transition-colors hover:text-[#F5F5F7]">
                Workspace
              </a>
              <a
                href={ideHref}
                onClick={handleOpenIde}
                className="transition-colors hover:text-[#F5F5F7]"
              >
                {hasToken ? 'IDE' : 'Sign In'}
              </a>
            </div>

            <a
              href={ideHref}
              onClick={handleOpenIde}
              className="pg-pill-btn px-4 py-2 text-[11px] font-medium uppercase tracking-[0.14em]"
            >
              <span>OPEN IDE</span>
            </a>
          </nav>

          {/* Compact responsive anchor bar for tablet/mobile widths */}
          <div className="mt-3 flex items-center justify-center gap-5 text-[11px] text-[#8B8F98] md:hidden">
            <a href="#features" className="hover:text-[#F5F5F7]">
              Features
            </a>
            <a href="#languages" className="hover:text-[#F5F5F7]">
              Languages
            </a>
            <a href="#preview" className="hover:text-[#F5F5F7]">
              Architecture
            </a>
            <a href="#workspace" className="hover:text-[#F5F5F7]">
              Workspace
            </a>
          </div>
        </header>

        {/* Centered Hero inside the fluted architectural glass curtain */}
        <section
          id="home"
          className="relative z-10 mx-auto flex w-full max-w-5xl flex-1 flex-col items-center justify-center px-5 py-16 text-center sm:px-8 sm:py-20"
        >
          <p className="mb-5 text-[11px] font-medium uppercase tracking-[0.22em] text-[#8B8F98]">
            POLYGLOT — One Workspace. Every Language.
          </p>

          <h1 className="max-w-3xl text-4xl font-normal leading-[1.12] tracking-[-0.03em] text-[#F5F5F7] sm:text-5xl lg:text-[62px]">
            Every Language. <span className="text-white/55">One</span>
            <br />
            Intelligent Workspace.
          </h1>

          <p className="mt-6 max-w-xl text-sm leading-relaxed text-[#8B8F98] sm:text-[15px]">
            Write, run, understand and debug code across multiple programming languages without
            constantly switching between development tools. POLYGLOT brings your essential
            programming workflow together in one workspace.
          </p>

          <div className="mt-9 flex flex-wrap items-center justify-center gap-3.5">
            <a
              href={ideHref}
              onClick={handleOpenIde}
              className="pg-pill-btn px-7 py-3 text-xs font-medium tracking-wide"
            >
              <span>Open IDE</span>
            </a>
            <a
              href="#features"
              className="pg-pill-secondary px-6 py-3 text-xs font-normal tracking-wide"
            >
              <span>Explore Features</span>
              <ArrowRight className="h-3.5 w-3.5 opacity-75" />
            </a>
          </div>

          <p className="mt-10 text-[11px] tracking-wide text-[#8B8F98]">
            Unified execution, AI debugging and visualization across 12 language specs
          </p>
          <a
            href="#preview"
            className="mt-2 inline-flex items-center gap-1.5 text-xs text-white/75 transition-colors hover:text-white"
          >
            <span>Inspect workspace capabilities</span>
            <ArrowRight className="h-3 w-3" />
          </a>
        </section>

        {/* Bottom hero capability strip (monochrome horizontal band matching reference bottom fold) */}
        <div className="relative z-10 mx-auto w-full max-w-6xl px-5 pb-12 sm:px-8">
          <div className="grid grid-cols-2 gap-4 border-t border-white/[0.08] pt-8 sm:grid-cols-3 lg:grid-cols-6">
            {HERO_PILLARS.map((item) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.label}
                  className="flex items-center justify-center gap-2 text-xs font-medium tracking-tight text-white/75"
                >
                  <Icon className="h-3.5 w-3.5 shrink-0 text-white/55" />
                  <span className="truncate">{item.label}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Monochrome Smoked Glass IDE Workspace Preview (#preview) */}
      <section id="preview" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div className="mb-10 flex flex-col justify-between gap-4 md:flex-row md:items-end">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.2em] text-[#8B8F98]">
              Workspace Architecture
            </p>
            <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[#F5F5F7] sm:text-3xl">
              Editor, sandbox, debugger and flowcharts in one frame.
            </h2>
          </div>
          <p className="max-w-md text-xs leading-relaxed text-[#8B8F98] sm:text-sm">
            From source authoring to runtime verification, every developer tool shares one coherent
            dark glass workspace.
          </p>
        </div>

        <div className="pg-smoke-panel overflow-hidden rounded-2xl">
          {/* Preview Chrome */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] bg-white/[0.02] px-4 py-3">
            <div className="flex items-center gap-3">
              <div className="flex items-center gap-1.5" aria-hidden="true">
                <span className="h-2 w-2 rounded-full bg-white/25" />
                <span className="h-2 w-2 rounded-full bg-white/25" />
                <span className="h-2 w-2 rounded-full bg-white/25" />
              </div>
              <span className="border-l border-white/[0.08] pl-3 text-xs font-medium tracking-wide text-white/85">
                POLYGLOT IDE
              </span>
              <span className="rounded-full border border-white/[0.12] bg-white/[0.04] px-2.5 py-0.5 text-[11px] text-white/70">
                Python 3 · Sandbox Ready
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <span className="rounded-full border border-white/[0.1] px-2.5 py-1 text-white/65">
                How I Read Your Code
              </span>
              <span className="pg-pill-btn px-3 py-1 text-[11px] font-medium">Run</span>
              <span className="rounded-full border border-white/[0.1] px-2.5 py-1 text-white/75">
                AI Debug
              </span>
              <span className="rounded-full border border-white/[0.1] px-2.5 py-1 text-white/75">
                AI Fix
              </span>
              <span className="hidden rounded-full border border-white/[0.1] px-2.5 py-1 text-white/75 sm:inline-block">
                Visual Flowchart
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12">
            {/* Explorer */}
            <aside
              aria-label="Project explorer preview"
              className="border-b border-white/[0.08] bg-black/30 p-4 lg:col-span-3 lg:border-b-0 lg:border-r"
            >
              <div className="mb-3 flex items-center justify-between text-[10px] font-medium uppercase tracking-[0.18em] text-[#8B8F98]">
                <span>Explorer</span>
                <span>5 files</span>
              </div>
              <div className="space-y-1 font-mono text-xs">
                {['main.py', 'analyzer.py', 'main.c', 'query.sql', 'main.ts'].map((file, i) => (
                  <div
                    key={file}
                    className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 ${
                      i === 0
                        ? 'border border-white/[0.14] bg-white/[0.06] text-[#F5F5F7]'
                        : 'text-[#8B8F98]'
                    }`}
                  >
                    <FileCode2 className="h-3.5 w-3.5 shrink-0 opacity-70" />
                    <span>{file}</span>
                  </div>
                ))}
              </div>
              <div className="mt-5 border-t border-white/[0.07] pt-3 text-[11px] text-[#8B8F98]">
                <div>Snapshots · Saved</div>
                <div className="mt-1">Profiler · Ready</div>
              </div>
            </aside>

            {/* Editor & Output */}
            <div className="flex flex-col lg:col-span-9">
              <div className="flex items-center justify-between border-b border-white/[0.08] px-4 py-2 font-mono text-[11px] text-[#8B8F98]">
                <span className="text-[#F5F5F7]">main.py</span>
                <span>Isolated Sandbox Execution</span>
              </div>

              <pre className="overflow-x-auto bg-black/45 p-5 font-mono text-xs leading-6 text-white/85 sm:text-[13px]">
                <code>
                  {`def calculate_average(numbers):
    if not numbers:
        return 0

    return sum(numbers) / len(numbers)

scores = [85, 90, 75]
print(calculate_average(scores))`}
                </code>
              </pre>

              <div className="border-t border-white/[0.08] bg-white/[0.015] px-5 py-3.5 font-mono text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[#8B8F98]">
                  <span>Console & Output · Diagnostics · AI Debug · Verification</span>
                  <span className="rounded-full border border-white/[0.14] px-2.5 py-0.5 text-[10px] text-white/80">
                    COMPLETED · EXIT 0
                  </span>
                </div>
                <div className="mt-2.5 rounded-lg border border-white/[0.07] bg-black/45 px-3 py-2 text-white/90">
                  83.33333333333333
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Capabilities Grid (#features) */}
      <section id="features" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div className="max-w-2xl">
          <p className="text-[11px] font-medium uppercase tracking-[0.2em] text-[#8B8F98]">
            Capabilities
          </p>
          <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[#F5F5F7] sm:text-3xl">
            Every core workflow, unified cleanly.
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-[#8B8F98]">
            Built around real execution, structural analysis and step-level inspection across the
            languages developers work in daily.
          </p>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {FEATURE_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <article
                key={item.code}
                className="pg-smoke-card flex flex-col justify-between rounded-2xl p-6"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] tracking-widest text-[#8B8F98]">
                      {item.code}
                    </span>
                    <span className="flex h-8 w-8 items-center justify-center rounded-full border border-white/[0.12] bg-white/[0.03] text-white/80">
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                  </div>
                  <h3 className="mt-5 text-base font-medium tracking-tight text-[#F5F5F7]">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-xs leading-relaxed text-[#8B8F98] sm:text-[13px]">
                    {item.description}
                  </p>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Supported Languages (#languages) */}
      <section id="languages" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div className="pg-smoke-panel rounded-2xl p-6 sm:p-10">
          <div className="flex flex-col justify-between gap-4 border-b border-white/[0.08] pb-6 md:flex-row md:items-end">
            <div>
              <p className="text-[11px] font-medium uppercase tracking-[0.2em] text-[#8B8F98]">
                12 Language Specs
              </p>
              <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[#F5F5F7] sm:text-3xl">
                Write across twelve languages in one workspace.
              </h2>
            </div>
            <p className="max-w-sm text-xs leading-relaxed text-[#8B8F98]">
              Consistent starter templates, compiler integration and diagnostics across every
              supported language spec.
            </p>
          </div>

          <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {SUPPORTED_LANGUAGES.map((lang) => (
              <div
                key={lang.name}
                className="rounded-xl border border-white/[0.08] bg-black/35 px-4 py-3 transition-colors hover:border-white/[0.2]"
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-[#F5F5F7]">{lang.name}</span>
                  <span className="font-mono text-[11px] text-[#8B8F98]">{lang.ext}</span>
                </div>
                <div className="mt-1 text-[11px] text-[#8B8F98]">{lang.runtime}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Project Workspace, Snapshots, Collaboration & CTA (#workspace) */}
      <section id="workspace" className="relative z-10 mx-auto max-w-6xl px-5 pb-24 pt-12 sm:px-8">
        <div className="pg-smoke-panel rounded-2xl p-6 sm:p-10">
          <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12">
            <div className="lg:col-span-6">
              <p className="text-[11px] font-medium uppercase tracking-[0.2em] text-[#8B8F98]">
                Project Workspace
              </p>
              <h2 className="mt-2 text-2xl font-normal tracking-[-0.02em] text-[#F5F5F7] sm:text-3xl">
                Built to manage real multi-file engineering work.
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-[#8B8F98]">
                Persist multi-file workspaces, restore snapshots, import or export ZIP archives, and
                collaborate cleanly inside your authenticated environment.
              </p>

              <div className="mt-7 flex flex-wrap items-center gap-3">
                <a
                  href={ideHref}
                  onClick={handleOpenIde}
                  className="pg-pill-btn px-7 py-3 text-xs font-medium tracking-wide"
                >
                  <span>Open IDE</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </a>
                <a
                  href="#home"
                  className="pg-pill-secondary px-5 py-3 text-xs font-normal tracking-wide"
                >
                  <span>Back to Top</span>
                </a>
              </div>
            </div>

            <div className="space-y-3 lg:col-span-6">
              {WORKSPACE_PILLARS.map((pillar) => {
                const Icon = pillar.icon;
                return (
                  <div
                    key={pillar.title}
                    className="pg-smoke-card flex items-start gap-3.5 rounded-xl p-4"
                  >
                    <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-white/[0.12] bg-white/[0.03] text-white/80">
                      <Icon className="h-3.5 w-3.5" />
                    </div>
                    <div>
                      <h3 className="text-sm font-medium text-[#F5F5F7]">{pillar.title}</h3>
                      <p className="mt-1 text-xs leading-relaxed text-[#8B8F98]">{pillar.detail}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* Minimal Monochrome Footer */}
      <footer className="relative z-10 border-t border-white/[0.07] px-5 py-7 sm:px-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 text-xs text-[#8B8F98] sm:flex-row">
          <div className="flex items-center gap-2 text-[#F5F5F7]">
            <Terminal className="h-3.5 w-3.5 text-white/75" />
            <span className="font-medium tracking-wide">POLYGLOT</span>
            <span className="text-[#8B8F98]">— One Workspace. Every Language.</span>
          </div>
          <div>Isolated sandbox execution · AI debugging · Visual flowcharts</div>
        </div>
      </footer>
    </div>
  );
};
