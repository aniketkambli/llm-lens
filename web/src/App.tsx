import { STATIC } from './lib/api'
import { Navigate, NavLink, Route, Routes, useNavigate, useParams } from 'react-router'
import { Empty, Loading } from './components/ui'
import { api } from './lib/api'
import { useFetch } from './lib/useFetch'
import Compare from './pages/Compare'
import Evals from './pages/Evals'
import Overview from './pages/Overview'
import Prompts from './pages/Prompts'
import RunDetail from './pages/RunDetail'
import TraceDetail from './pages/TraceDetail'
import Traces from './pages/Traces'

function Home() {
  const { data, loading } = useFetch(api.projects, [])
  if (loading) return <Loading />
  if (!data?.length)
    return (
      <div className="mx-auto max-w-xl p-10">
        <Empty>No traces yet. Point an app at this server with the llmlens SDK and they will show up here.</Empty>
      </div>
    )
  return <Navigate to={`/p/${data[0].project}`} replace />
}

function Shell() {
  const { project = '' } = useParams()
  const navigate = useNavigate()
  const { data: projects } = useFetch(api.projects, [])
  const link = ({ isActive }: { isActive: boolean }) =>
    `rounded-md px-2.5 py-1.5 text-[13px] ${isActive ? 'bg-panel-2 text-ink' : 'text-muted hover:text-ink'}`
  return (
    <div className="min-h-full">
      <header className="sticky top-0 z-20 border-b border-line bg-bg/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2.5 sm:px-5">
          <a href="/" className="flex shrink-0 items-center gap-2 whitespace-nowrap font-semibold tracking-tight">
            <img src="/favicon.svg" alt="" className="size-6" />
            llm-lens
          </a>
          <select
            aria-label="Project"
            value={project}
            onChange={(e) => navigate(`/p/${e.target.value}`)}
            className="rounded-md border border-line bg-panel px-2 py-1 font-mono text-[12.5px] text-ink"
          >
            {(projects ?? [{ project }]).map((p) => (
              <option key={p.project}>{p.project}</option>
            ))}
          </select>
          <nav className="flex gap-1">
            <NavLink end to={`/p/${project}`} className={link}>Overview</NavLink>
            <NavLink to={`/p/${project}/traces`} className={link}>Traces</NavLink>
            <NavLink to={`/p/${project}/prompts`} className={link}>Prompts</NavLink>
            <NavLink to={`/p/${project}/evals`} className={link}>Evals</NavLink>
          </nav>
          {STATIC && <span className="ml-auto hidden text-[12.5px] text-faint md:block">Read-only snapshot, 18 Dec 2026</span>}
          <a href="https://github.com/aniketkambli/llm-lens" className={`${STATIC ? "md:ml-4" : ""} ml-auto hidden text-[12.5px] text-faint hover:text-ink sm:block`}>GitHub</a>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-5 py-6">
        <Routes>
          <Route index element={<Overview project={project} />} />
          <Route path="traces" element={<Traces project={project} />} />
          <Route path="traces/:id" element={<TraceDetail />} />
          <Route path="prompts" element={<Prompts project={project} />} />
          <Route path="evals" element={<Evals project={project} />} />
          <Route path="evals/compare" element={<Compare />} />
          <Route path="evals/:id" element={<RunDetail />} />
        </Routes>
      </main>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/p/:project/*" element={<Shell />} />
    </Routes>
  )
}
