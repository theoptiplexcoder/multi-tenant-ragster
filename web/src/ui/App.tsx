import React, { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowUp, BookOpen, Building2, Check, ChevronDown, ChevronRight, FileText, Folder,
  KeyRound, LoaderCircle, LogOut, Mail, MessageSquareText, PanelLeftClose, Plus,
  RotateCcw, Settings2, ShieldCheck, Sparkles, Trash2, Upload, Users, X,
} from 'lucide-react'
import type { ChatResult, Department, Document, Member, Principal } from '../api'
import { api, pdfUrl } from '../api'
import { supabase, supabaseConfigured } from '../supabase'

const PdfViewer = lazy(() => import('./PdfViewer'))

type Notice = { kind: 'error' | 'success'; text: string }
type UploadItem = {
  id: string
  file: File
  departmentId: string
  departmentName: string
  status: 'queued' | 'uploading' | 'complete' | 'failed'
  error?: string
}

export default function App() {
  const [principal, setPrincipal] = useState<Principal | null>(null)
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState<Notice | null>(null)
  const path = window.location.pathname

  useEffect(() => {
    if (['/login', '/onboard', '/forgot-password', '/set-password'].includes(path)) {
      setLoading(false)
      return
    }
    api<Principal>('/auth/me').then((user) => {
      setPrincipal(user)
      if (path === '/admin' && user.role !== 'admin') window.location.assign('/app')
    }).catch(() => window.location.assign('/login?next=' + encodeURIComponent(path)))
      .finally(() => setLoading(false))
  }, [path])

  async function logout() {
    await api('/auth/logout', { method: 'POST' }).catch(() => undefined)
    await supabase?.auth.signOut().catch(() => undefined)
    window.location.assign('/login')
  }

  if (loading) return <div className="loading-screen"><LoaderCircle className="spin" /> Checking your workspace</div>
  if (path === '/login') return <AuthPage mode="login" />
  if (path === '/onboard') return <AuthPage mode="onboard" />
  if (path === '/forgot-password') return <AuthPage mode="forgot" />
  if (path === '/set-password') return <AuthPage mode="set-password" />
  if (!principal) return null

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="/app"><span className="brand-mark"><BookOpen size={18} /></span><span>ragster</span></a>
      <div className="tenant-label"><Building2 size={15} /> Workspace <span className="tenant-dot" /></div>
      <div className="top-actions">
        {principal.role === 'admin' && <a className={path === '/admin' ? 'top-link active' : 'top-link'} href="/admin"><Settings2 size={15} /> Manage</a>}
        {path === '/admin' && <a className="top-link" href="/app"><MessageSquareText size={15} /> Workspace</a>}
        <a className="icon-link" href="/forgot-password" title="Change password"><KeyRound size={17} /></a>
        <span className="user-avatar">{principal.username.slice(0, 1).toUpperCase()}</span>
        <button className="icon-link" onClick={logout} title="Sign out"><LogOut size={17} /></button>
      </div>
    </header>
    {notice && <div className={`global-notice ${notice.kind}`} role="status">{notice.text}<button onClick={() => setNotice(null)}><X size={14} /></button></div>}
    {path === '/admin' && principal.role === 'admin'
      ? <AdminConsole onNotice={setNotice} />
      : <Workspace principal={principal} onNotice={setNotice} />}
  </div>
}

function AuthPage({ mode }: { mode: 'login' | 'onboard' | 'forgot' | 'set-password' }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function submit(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError(''); setMessage('')
    try {
      if (mode === 'login') {
        const form = new URLSearchParams({ username: email, password })
        const response = await fetch('/api/v1/auth/session', { method: 'POST', body: form, credentials: 'include' })
        if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail || 'Email or password was not accepted')
        const next = new URLSearchParams(location.search).get('next')
        location.assign(next?.startsWith('/') ? next : '/app')
      } else if (mode === 'onboard') {
        await api('/auth/signup', { method: 'POST', body: JSON.stringify({ email, password, enterprise_name: name }) })
        setMessage('Check your inbox to confirm your email. Your tenant admin workspace will be ready after confirmation.')
      } else if (mode === 'forgot') {
        if (!supabase) throw new Error('Password email is not configured. Add the Supabase URL and anon key to web/.env.')
        const { error: authError } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: `${location.origin}/set-password` })
        if (authError) throw authError
        setMessage('If that email belongs to an account, a password reset link is on its way.')
      } else {
        if (!supabase) throw new Error('Password setup is not configured. Add the Supabase URL and anon key to web/.env.')
        const { error: authError } = await supabase.auth.updateUser({ password })
        if (authError) throw authError
        setMessage('Password saved. You can now sign in to your workspace.')
        window.setTimeout(() => location.assign('/login'), 1200)
      }
    } catch (caught) { setError(caught instanceof Error ? caught.message : 'The request could not be completed') }
    finally { setBusy(false) }
  }

  const titles = {
    login: ['Welcome back', 'Sign in to your document workspace.'],
    onboard: ['Set up a tenant', 'Create the workspace for your organization.'],
    forgot: ['Reset your password', 'We’ll email a secure link to set a new password.'],
    'set-password': ['Choose a password', 'Set the password you’ll use to sign in.'],
  } as const
  return <main className="auth-layout">
    <aside className="auth-aside">
      <a href="/login" className="brand inverse"><span className="brand-mark"><BookOpen size={18} /></span><span>ragster</span></a>
      <div className="aside-copy"><p className="aside-kicker">Documents, in context</p><h1>Your knowledge<br />has a workspace.</h1><p>Bring every department’s documents into one place, then ask the questions that move work forward.</p></div>
      <div className="aside-foot"><span><ShieldCheck size={15} /> Tenant-scoped access</span><span>01 / 03</span></div>
    </aside>
    <section className="auth-panel">
      <div className="auth-card">
        <div className="auth-icon">{mode === 'login' ? <BookOpen /> : mode === 'onboard' ? <Building2 /> : mode === 'forgot' ? <Mail /> : <KeyRound />}</div>
        <h2>{titles[mode][0]}</h2><p className="auth-subtitle">{titles[mode][1]}</p>
        {mode === 'set-password' && !supabaseConfigured && <p className="inline-warning">Configure the public Supabase URL and anon key to accept invitation links.</p>}
        <form onSubmit={submit} className="form-stack">
          {(mode === 'login' || mode === 'onboard' || mode === 'forgot') && <label>Email address<input type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required placeholder="you@company.com" /></label>}
          {mode === 'onboard' && <label>Organization name<input value={name} onChange={e => setName(e.target.value)} required minLength={2} placeholder="Northstar Research" /></label>}
          {(mode === 'login' || mode === 'onboard' || mode === 'set-password') && <label>{mode === 'set-password' ? 'New password' : 'Password'}<input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={e => setPassword(e.target.value)} required minLength={8} placeholder="At least 8 characters" /></label>}
          {error && <p className="form-error" role="alert">{error}</p>}
          {message && <p className="form-success" role="status"><Check size={15} />{message}</p>}
          <button className="button primary full" disabled={busy}>{busy ? <LoaderCircle className="spin" size={16} /> : null}{mode === 'login' ? 'Sign in' : mode === 'onboard' ? 'Create tenant workspace' : mode === 'forgot' ? 'Email reset link' : 'Save password'}</button>
        </form>
        <div className="auth-links">
          {mode === 'login' && <><a href="/forgot-password">Forgot password?</a><span>Tenant admin? <a href="/onboard">Create a workspace</a></span></>}
          {mode === 'onboard' && <span>Already have a workspace? <a href="/login">Sign in</a></span>}
          {mode === 'forgot' && <a href="/login">Back to sign in</a>}
          {mode === 'set-password' && <a href="/login">Return to sign in</a>}
        </div>
        {(mode === 'forgot' || mode === 'set-password') && !supabaseConfigured && <p className="config-hint">Set <code>VITE_SUPABASE_URL</code> and <code>VITE_SUPABASE_ANON_KEY</code> in <code>web/.env</code>.</p>}
      </div>
      <div className="auth-bottom">Private by department <span>·</span> Answers grounded in your documents</div>
    </section>
  </main>
}

function AdminConsole({ onNotice }: { onNotice: (notice: Notice) => void }) {
  const [departments, setDepartments] = useState<Department[]>([])
  const [members, setMembers] = useState<Member[]>([])
  const [loading, setLoading] = useState(true)
  const [departmentName, setDepartmentName] = useState('')
  const [email, setEmail] = useState('')
  const [selectedGrants, setSelectedGrants] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const [tab, setTab] = useState<'people' | 'departments'>('people')

  async function refresh() {
    setLoading(true)
    try { const [d, m] = await Promise.all([api<Department[]>('/enterprise/departments'), api<Member[]>('/enterprise/members')]); setDepartments(d); setMembers(m) }
    catch (e) { onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'Could not load tenant settings' }) }
    finally { setLoading(false) }
  }
  useEffect(() => { void refresh() }, [])

  async function addDepartment(event: React.FormEvent) {
    event.preventDefault(); setSaving(true)
    const slug = departmentName.toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 63)
    try {
      await api('/enterprise/departments', { method: 'POST', body: JSON.stringify({ name: departmentName.trim(), slug }) })
      setDepartmentName(''); onNotice({ kind: 'success', text: 'Department added' }); await refresh()
    } catch (e) { onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'Could not add department' }) }
    finally { setSaving(false) }
  }
  async function invite(event: React.FormEvent) {
    event.preventDefault(); setSaving(true)
    try {
      await api('/enterprise/members', { method: 'POST', body: JSON.stringify({ email, department_ids: selectedGrants }) })
      setEmail(''); setSelectedGrants([]); onNotice({ kind: 'success', text: 'Invitation sent. The user can set a password from the email link.' }); await refresh()
    } catch (e) { onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'Invitation could not be sent' }) }
    finally { setSaving(false) }
  }
  async function saveGrants(member: Member, next: string[]) {
    try {
      await api(`/enterprise/members/${member.user_id}/departments`, { method: 'PUT', body: JSON.stringify({ department_ids: next }) })
      setMembers(current => current.map(m => m.user_id === member.user_id ? { ...m, department_ids: next } : m))
      onNotice({ kind: 'success', text: `Department access updated for ${member.email}` })
    } catch (e) { onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'Could not update access' }) }
  }

  return <main className="admin-layout">
    <div className="page-heading"><div><p className="eyebrow">Tenant administration</p><h1>Workspace settings</h1><p>Invite people and decide which departments they can search.</p></div><div className="tenant-chip"><ShieldCheck size={16} /> Tenant admin</div></div>
    <nav className="settings-tabs"><button className={tab === 'people' ? 'selected' : ''} onClick={() => setTab('people')}><Users size={16} /> People <span>{members.length}</span></button><button className={tab === 'departments' ? 'selected' : ''} onClick={() => setTab('departments')}><Folder size={16} /> Departments <span>{departments.length}</span></button></nav>
    {loading ? <div className="skeleton-row"><LoaderCircle className="spin" /> Loading tenant data</div> : tab === 'people' ? <div className="admin-grid">
      <section className="settings-panel"><div className="panel-title"><div><h2>Invite a user</h2><p>We’ll send an email with a secure password setup link.</p></div><span className="panel-icon"><Mail size={17} /></span></div>
        <form onSubmit={invite} className="form-stack"><label>Work email<input type="email" value={email} onChange={e => setEmail(e.target.value)} required placeholder="colleague@company.com" /></label>
          <fieldset className="grant-list"><legend>Department access</legend>{departments.length ? departments.map(d => <label key={d.id} className="check-row"><input type="checkbox" checked={selectedGrants.includes(d.id)} onChange={e => setSelectedGrants(v => e.target.checked ? [...v, d.id] : v.filter(id => id !== d.id))} />{d.name}</label>) : <p className="muted">Add a department first to grant access.</p>}</fieldset>
          <button className="button primary" disabled={saving || !departments.length}><Mail size={15} /> Send invitation</button></form>
      </section>
      <section className="settings-panel members-panel"><div className="panel-title"><div><h2>People in this tenant</h2><p>Access belongs to this workspace only.</p></div><span className="count-pill">{members.length} total</span></div>
        {members.length ? <div className="member-list">{members.map(member => <MemberRow key={member.user_id} member={member} departments={departments} onSave={saveGrants} />)}</div> : <EmptyState icon={<Users />} title="No people yet" copy="Invite a teammate to give them access to this workspace." />}
      </section>
    </div> : <section className="settings-panel department-panel"><div className="panel-title"><div><h2>Departments</h2><p>Documents and access are organized by department.</p></div></div>
      <form className="inline-form" onSubmit={addDepartment}><input value={departmentName} onChange={e => setDepartmentName(e.target.value)} placeholder="New department name" required /><button className="button primary" disabled={saving}><Plus size={15} /> Add department</button></form>
      <div className="department-list">{departments.map(d => <div className="department-row" key={d.id}><span className="folder-badge"><Folder size={17} /></span><span><strong>{d.name}</strong><small>{d.slug}</small></span><span className="department-member-count">{members.filter(m => m.department_ids.includes(d.id)).length} members</span></div>)}</div>
    </section>}
  </main>
}

function MemberRow({ member, departments, onSave }: { member: Member; departments: Department[]; onSave: (member: Member, grants: string[]) => void }) {
  const [open, setOpen] = useState(false)
  const [pending, setPending] = useState(member.department_ids)
  const changed = pending.slice().sort().join() !== member.department_ids.slice().sort().join()
  return <div className="member-row"><div className="member-avatar">{member.email[0].toUpperCase()}</div><div className="member-info"><strong>{member.email}</strong><small>{member.role === 'admin' ? 'Tenant admin' : 'Member'} · {member.department_ids.length} departments</small></div><button className="button subtle small" onClick={() => setOpen(v => !v)}>{open ? 'Close' : 'Edit access'}<ChevronDown size={14} /></button>
    {open && <div className="member-access">{departments.map(d => <label key={d.id} className="check-row"><input type="checkbox" checked={pending.includes(d.id)} onChange={e => setPending(v => e.target.checked ? [...v, d.id] : v.filter(x => x !== d.id))} />{d.name}</label>)}<button className="button primary small" disabled={!changed} onClick={() => { onSave(member, pending); setOpen(false) }}>Save access</button></div>}
  </div>
}

function Workspace({ principal, onNotice }: { principal: Principal; onNotice: (notice: Notice) => void }) {
  const [departments, setDepartments] = useState<Department[]>([])
  const [documents, setDocuments] = useState<Document[]>([])
  const [selected, setSelected] = useState<Document | null>(null)
  const [pdf, setPdf] = useState<string | null>(null)
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Array<{ question: string; result: ChatResult }>>([])
  const [busy, setBusy] = useState(false)
  const [expanded, setExpanded] = useState<string[]>([])
  const [uploadQueue, setUploadQueue] = useState<UploadItem[]>([])
  const processingUpload = useRef(false)
  const [sizes, setSizes] = useState([22, 44, 34])
  const canManage = principal.role === 'admin'
  const visibleDocuments = useMemo(() => documents.filter(d => principal.department_ids.includes(d.department_id)), [documents, principal.department_ids])

  async function load() {
    try {
      const [d, docs] = await Promise.all([api<Department[]>('/enterprise/departments'), api<Document[]>('/documents')])
      setDepartments(d); setDocuments(docs); setExpanded(d.map(dep => dep.id))
    } catch (e) { onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'Could not load documents' }) }
  }
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!canManage || processingUpload.current) return
    const next = uploadQueue.find(item => item.status === 'queued')
    if (!next) return
    processingUpload.current = true
    setUploadQueue(items => items.map(item => item.id === next.id ? { ...item, status: 'uploading', error: undefined } : item))
    void (async () => {
      try {
        const form = new FormData()
        form.set('department_id', next.departmentId)
        form.set('file', next.file)
        const created = await api<Document>('/documents/upload', { method: 'POST', body: form })
        setDocuments(items => items.some(item => item.id === created.id) ? items : [...items, created])
        setUploadQueue(items => items.map(item => item.id === next.id ? { ...item, status: 'complete' } : item))
      } catch (error) {
        setUploadQueue(items => items.map(item => item.id === next.id ? {
          ...item, status: 'failed', error: error instanceof Error ? error.message : 'Upload failed',
        } : item))
      } finally {
        processingUpload.current = false
      }
    })()
  }, [uploadQueue, canManage])
  useEffect(() => {
    let alive = true
    if (!selected) { setPdf(null); return }
    pdfUrl(selected.id).then(url => { if (alive) setPdf(url); else URL.revokeObjectURL(url) }).catch(e => onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'Could not open document' }))
    return () => { alive = false; setPdf(url => { if (url) URL.revokeObjectURL(url); return null }) }
  }, [selected?.id])

  function resize(index: number, event: React.PointerEvent) {
    const startX = event.clientX, initial = [...sizes], parent = (event.currentTarget.parentElement?.parentElement as HTMLElement)?.getBoundingClientRect()
    if (!parent) return
    event.currentTarget.setPointerCapture(event.pointerId)
    const move = (e: PointerEvent) => {
      const delta = (e.clientX - startX) / parent.width * 100
      const next = [...initial]
      next[index] = Math.min(42, Math.max(index === 0 ? 14 : 24, initial[index] + delta))
      next[index + 1] = Math.min(58, Math.max(index + 1 === 1 ? 28 : 22, initial[index + 1] - delta))
      if (next.reduce((a, b) => a + b, 0) < 100) setSizes(next)
    }
    const stop = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop) }
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', stop)
  }

  async function ask(event: React.FormEvent) {
    event.preventDefault(); const query = question.trim(); if (!query) return
    setBusy(true)
    const context = turns.slice(-4).flatMap(turn => [`User asked: ${turn.question}`, `Document answer: ${turn.result.answer}`])
    try { const result = await api<ChatResult>('/chat', { method: 'POST', body: JSON.stringify({ query, conversation_context: context }) }); setTurns(current => [...current, { question: query, result }]); setQuestion('') }
    catch (e) { onNotice({ kind: 'error', text: e instanceof Error ? e.message : 'The answer could not be generated' }) }
    finally { setBusy(false) }
  }
  function queueFiles(department: Department, files: FileList | null) {
    if (!files?.length) return
    const added = Array.from(files).map(file => ({
      id: crypto.randomUUID(), file, departmentId: department.id,
      departmentName: department.name, status: 'queued' as const,
    }))
    setUploadQueue(items => [...items, ...added])
  }
  function clearFinishedUploads() {
    setUploadQueue(items => items.filter(item => item.status === 'queued' || item.status === 'uploading' || item.status === 'failed'))
  }
  async function deleteDocument(document: Document) {
    const confirmed = window.confirm(`Delete “${document.title}” from ${departments.find(dept => dept.id === document.department_id)?.name || 'this department'}? It will also be removed from document search.`)
    if (!confirmed) return
    try {
      await api(`/documents/${encodeURIComponent(document.id)}`, { method: 'DELETE' })
      setDocuments(items => items.filter(item => item.id !== document.id))
      if (selected?.id === document.id) setSelected(null)
      onNotice({ kind: 'success', text: `${document.title} was deleted and removed from search.` })
    } catch (error) {
      onNotice({ kind: 'error', text: error instanceof Error ? error.message : 'Document deletion failed' })
      await load()
    }
  }
  const grouped = departments.map(dept => ({ department: dept, documents: visibleDocuments.filter(d => d.department_id === dept.id) }))

  return <main className="workspace-shell" style={{ '--left-width': `${sizes[0]}%`, '--middle-width': `${sizes[1]}%`, '--right-width': `${sizes[2]}%` } as React.CSSProperties}>
    <div className="workspace-title"><div><span className="workspace-glyph"><Sparkles size={15} /></span><div><h1>Document workspace</h1><p>Ask across the departments you can access.</p></div></div><div className="workspace-meta"><span className="secure-indicator"><span />Private to your tenant</span><span className="role-badge">{canManage ? 'Admin' : 'Member'}</span></div></div>
    <div className="workspace-panels">
      <aside className="pane file-pane" style={{ flexBasis: 'var(--left-width)' }}>
        <PaneHeading icon={<PanelLeftClose size={15} />} title="Library" detail={`${visibleDocuments.length} documents`} />
        <div className="file-search"><FileText size={15} /><span>Browse department files</span></div>
        <div className="file-tree">{grouped.map(({ department, documents: deptDocs }) => <section className="tree-group" key={department.id}>
          <div className="tree-department"><button className="tree-toggle" aria-label={`${expanded.includes(department.id) ? 'Collapse' : 'Expand'} ${department.name}`} aria-expanded={expanded.includes(department.id)} onClick={() => setExpanded(v => v.includes(department.id) ? v.filter(id => id !== department.id) : [...v, department.id])}>{expanded.includes(department.id) ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<Folder size={16} /></button><span>{department.name}</span><small>{deptDocs.length}</small>{canManage && <label className="department-upload" title={`Queue PDFs for ${department.name}`} aria-label={`Queue PDFs for ${department.name}`}><Upload size={14} /><input type="file" multiple accept="application/pdf,.pdf" onChange={e => { queueFiles(department, e.currentTarget.files); e.currentTarget.value = '' }} /></label>}</div>
          {expanded.includes(department.id) && <div className="tree-children">{deptDocs.map(doc => <div className="tree-document-row" key={doc.id}><button className={`tree-document ${selected?.id === doc.id ? 'current' : ''}`} onClick={() => setSelected(doc)}><FileText size={15} /><span>{doc.title}</span></button>{canManage && <button className="tree-delete" title={`Delete ${doc.title} and remove it from search`} aria-label={`Delete ${doc.title} and remove it from search`} onClick={() => void deleteDocument(doc)}><Trash2 size={14} /></button>}</div>)}{!deptDocs.length && <p className="empty-tree">No documents yet</p>}</div>}
        </section>)}{!departments.length && <EmptyState icon={<Folder />} title="No departments" copy={canManage ? 'Add a department in Manage to start your library.' : 'Ask your tenant admin for department access.'} />}</div>
        {uploadQueue.length > 0 && <section className="upload-queue" aria-label="Bulk upload queue"><div className="queue-heading"><strong>Upload queue <span>{uploadQueue.filter(item => item.status === 'queued' || item.status === 'uploading').length}</span></strong><button onClick={clearFinishedUploads}>Clear finished</button></div><div className="queue-items">{uploadQueue.map(item => <div className="queue-item" key={item.id}><span className={`queue-state ${item.status}`}>{item.status === 'complete' ? <Check size={12} /> : item.status === 'failed' ? <X size={12} /> : item.status === 'uploading' ? <LoaderCircle size={12} className="spin" /> : <span />}</span><span className="queue-file"><strong title={item.file.name}>{item.file.name}</strong><small>{item.departmentName} · {item.status === 'failed' ? item.error : item.status}</small></span>{item.status === 'failed' && <button className="queue-retry" title="Retry upload" aria-label={`Retry ${item.file.name}`} onClick={() => setUploadQueue(items => items.map(row => row.id === item.id ? { ...row, status: 'queued', error: undefined } : row))}><RotateCcw size={13} /></button>}</div>)}</div></section>}
        <div className="file-pane-foot"><span className="secure-mini"><ShieldCheck size={13} />Access filtered by department</span></div>
      </aside>
      <div className="splitter" role="separator" aria-label="Resize library and chat panels" onPointerDown={e => resize(0, e)} />
      <section className="pane chat-pane" style={{ flexBasis: 'var(--middle-width)' }}>
        <PaneHeading icon={<MessageSquareText size={15} />} title="Ask your documents" detail="Answers include citations" />
        <div className="chat-stream">
          {!turns.length && <div className="chat-welcome"><div className="welcome-symbol"><Sparkles size={20} /></div><h2>What do you need to know?</h2><p>Ask a question about the documents in your departments. Ragster will find relevant passages and cite the source.</p><div className="prompt-chips"><button onClick={() => setQuestion('What are the main topics in these documents?')}>Find the main topics</button><button onClick={() => setQuestion('Compare the key requirements across these documents.')}>Compare requirements</button></div></div>}
          {turns.map(({ question: asked, result }, turnIndex) => <div className="chat-turn" key={`${turnIndex}-${asked}`}>
            <div className="user-question"><span className="question-avatar">{principal.username[0].toUpperCase()}</span><span>{asked}</span></div>
            <div className="answer-block"><div className="answer-label"><span className="answer-mark"><Sparkles size={13} /></span>Document answer</div><div className="answer-copy">{result.answer}</div>{result.sources?.length > 0 && <div className="citations"><span>Sources</span>{result.sources.map((source, i) => <button key={i} onClick={() => { const doc = documents.find(d => d.title === source.document_title); if (doc) setSelected(doc) }}><FileText size={13} />{source.document_title || `Source ${i + 1}`}<small>p. {source.page_number || '—'}</small></button>)}</div>}</div>
          </div>)}
          {busy && <div className="thinking"><span className="thinking-dot" /><span>Searching your documents</span></div>}
        </div>
        <form className="composer" onSubmit={ask}><textarea value={question} onChange={e => setQuestion(e.target.value)} placeholder="Ask a question about your documents…" rows={2} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void ask(e as unknown as React.FormEvent) } }} /><div className="composer-foot"><span>Answers are based only on documents you can access</span><button aria-label="Send question" disabled={busy || !question.trim()}><ArrowUp size={17} /></button></div></form>
      </section>
      <div className="splitter" role="separator" aria-label="Resize chat and PDF panels" onPointerDown={e => resize(1, e)} />
      <section className="pane viewer-pane" style={{ flexBasis: 'var(--right-width)' }}>
        <PaneHeading icon={<FileText size={15} />} title="Document viewer" detail={selected ? selected.title : 'Select a PDF from the library'} action={selected ? <span className="pdf-page-count">{selected.page_count} pages</span> : undefined} />
        {selected && pdf ? <Suspense fallback={<div className="viewer-empty"><LoaderCircle className="spin" />Opening PDF viewer</div>}><PdfViewer file={pdf} /></Suspense> : <div className="viewer-empty"><div className="pdf-icon"><FileText size={24} /></div><h2>{selected ? 'Loading PDF…' : 'Your source, in view'}</h2><p>Select a file in the library to read it here while you chat.</p></div>}
      </section>
    </div>
    <footer className="workspace-footer"><span><span className="footer-pulse" />Ready</span><span>Ragster answers from authorized documents</span></footer>
  </main>
}

function PaneHeading({ icon, title, detail, action }: { icon: React.ReactNode; title: string; detail?: string; action?: React.ReactNode }) {
  return <div className="pane-heading"><span className="pane-heading-icon">{icon}</span><div className="pane-heading-text"><strong>{title}</strong>{detail && <small>{detail}</small>}</div>{action}</div>
}

function EmptyState({ icon, title, copy }: { icon: React.ReactNode; title: string; copy: string }) {
  return <div className="empty-state"><span>{icon}</span><strong>{title}</strong><p>{copy}</p></div>
}

