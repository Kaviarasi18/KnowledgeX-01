import { useEffect, useRef, useState } from 'react';
import { ArrowDownToLine, ArrowRight, BookOpen, Bot, Check, CheckCircle2, ChevronRight, CircleHelp, FileText, Files, Folder, LayoutDashboard, Lightbulb, LoaderCircle, LogOut, Menu, MessageSquareText, Quote, Scale, Search, Send, Sparkles, UploadCloud, X } from 'lucide-react';
import { ask, embedDocument, health, indexDocument, processDocument, upload, type AskResponse, type Document, type Stage } from './services/api';
import { supabase, supabaseConfigured } from './supabase';
import type { Session } from '@supabase/supabase-js';
import AuthScreen from './AuthScreen';
import ResearchWorkbench, { ResearchModeNav, type ResearchMode } from './components/ResearchWorkbench';

type Page = 'Dashboard' | 'My Documents' | 'Research Assistant';
type Message = { role: 'user' | 'assistant'; text: string; sources?: AskResponse['sources']; error?: boolean };
type Conversation = { id: string; title: string; updated_at: string };
const nav: { label: Page; icon: typeof LayoutDashboard }[] = [{ label: 'Dashboard', icon: LayoutDashboard }, { label: 'My Documents', icon: Files }, { label: 'Research Assistant', icon: MessageSquareText }];
const stages: Stage[] = ['uploaded', 'processed', 'embedded', 'indexed'];
const stageLabel: Record<Stage, string> = { uploaded: 'Uploaded', processed: 'Processed', embedded: 'Embedded', indexed: 'Indexed' };
const formatSize = (n: number) => n < 1024 * 1024 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
const errorText = (e: unknown) => e instanceof Error ? e.message : 'Something went wrong. Please try again.';
const citationPage = (value?: number) => typeof value === 'number' && Number.isFinite(value) ? `Page ${value}` : 'Page unavailable';
const citationChunk = (value?: number) => typeof value === 'number' && Number.isFinite(value) ? `Chunk ${value + 1}` : 'Chunk unavailable';
const citationScore = (value?: number) => typeof value === 'number' && Number.isFinite(value) ? `Score ${value.toFixed(3)}` : 'Score unavailable';

export default function App() {
  const [session, setSession] = useState<Session | null | undefined>(supabaseConfigured ? undefined : null);
  useEffect(() => {
    if (!supabase) return;
    let active = true;
    void supabase.auth.getSession().then(({ data }) => { if (active) setSession(data.session); });
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, nextSession) => setSession(nextSession));
    return () => { active = false; subscription.unsubscribe(); };
  }, []);
  if (!supabaseConfigured) return <main className="auth-screen"><section className="auth-card"><div className="auth-brand"><span className="brandmark"><BookOpen size={19}/></span><b>KnowledgeX</b></div><h1>Connect your workspace.</h1><p className="auth-subtitle">Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY in frontend/.env.local, then restart Vite.</p></section></main>;
  if (session === undefined) return <main className="auth-screen"><div className="auth-loading"><LoaderCircle className="spin"/> Restoring your session…</div></main>;
  if (!session) return <AuthScreen/>;
  return <Workspace key={session.user.id} session={session}/>;
}

function Workspace({ session }: { session: Session }) {
  const [page, setPage] = useState<Page>('Dashboard');
  const [docs, setDocs] = useState<Document[]>([]);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notice, setNotice] = useState('');
  const [noticeType, setNoticeType] = useState<'success' | 'error'>('success');
  const [uploadProgress, setUploadProgress] = useState<{ filename: string; percent: number; phase: 'uploading' | 'saving' } | null>(null);
  const [apiState, setApiState] = useState<'checking' | 'connected' | 'offline'>('checking');
  const [messages, setMessages] = useState<Message[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversation, setActiveConversation] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState('');
  const [question, setQuestion] = useState('');
  const [filter, setFilter] = useState('');
  const [chatBusy, setChatBusy] = useState(false);
  const [researchMode, setResearchMode] = useState<ResearchMode>('ask');
  const fileInput = useRef<HTMLInputElement>(null);
  const chatEnd = useRef<HTMLDivElement>(null);
  const runningDocs = useRef(new Set<string>());
  useEffect(() => { void health().then(() => setApiState('connected')).catch(() => setApiState('offline')); }, []);
  useEffect(() => {
    let active = true;
    void supabase?.from('documents').select('id, filename, file_size_bytes, page_count, stage, storage_path').order('updated_at', { ascending: false }).then(({ data, error }) => {
      if (!active) return;
      if (error) { setNotice(`Could not load your saved documents: ${error.message}`); setNoticeType('error'); return; }
      setDocs((data ?? []).map(row => ({ id: row.id, filename: row.filename, bytes: row.file_size_bytes, pages: row.page_count, stage: row.stage as Stage, storagePath: row.storage_path })));
    });
    return () => { active = false; };
  }, [session.user.id]);
  useEffect(() => {
    let active = true;
    void supabase!.from('conversations').select('id,title,updated_at').order('updated_at', { ascending: false }).then(({ data, error }) => {
      if (!active) return;
      if (error) { setHistoryError(`Chat history could not load: ${error.message}`); return; }
      setConversations((data ?? []) as Conversation[]);
      if (data?.length) setActiveConversation(data[0].id);
    });
    return () => { active = false; };
  }, [session.user.id]);
  useEffect(() => {
    if (!activeConversation) return;
    let active = true;
    void supabase!.from('chat_messages').select('role,content,citations').eq('conversation_id', activeConversation).order('created_at').then(({ data, error }) => {
      if (!active) return;
      if (error) { setHistoryError(`Messages could not load: ${error.message}`); return; }
      setMessages((data ?? []).map(row => ({ role: row.role as Message['role'], text: row.content, sources: row.citations as AskResponse['sources'] })));
    });
    return () => { active = false; };
  }, [activeConversation]);
  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, chatBusy]);
  const updateDoc = (id: string, patch: Partial<Document>) => setDocs(d => d.map(x => x.id === id ? { ...x, ...patch } : x));
  const addFiles = async (files: FileList | File[]) => {
    for (const file of Array.from(files)) {
      if (!/\.(pdf|docx|txt|md)$/i.test(file.name)) { setNotice(`${file.name}: choose a PDF, DOCX, TXT, or Markdown file.`); setNoticeType('error'); continue; }
      setNotice('');
      setUploadProgress({ filename: file.name, percent: 0, phase: 'uploading' });
      try {
        const result = await upload(file, percent => setUploadProgress({ filename: file.name, percent, phase: 'uploading' }));
        setUploadProgress({ filename: file.name, percent: 100, phase: 'saving' });
        if (!supabase) throw new Error('Supabase is not configured.');
        const row = { id: result.document.document_id, user_id: session.user.id, filename: result.document.original_filename, content_type: file.type || 'application/octet-stream', file_size_bytes: result.document.file_size_bytes, page_count: result.document.page_count, extracted_character_count: result.document.total_extracted_character_count, stage: 'uploaded', storage_path: result.storage_path };
        const { error } = await supabase!.from('documents').insert(row);
        if (error) throw error;
        setDocs(d => [ { id: row.id, filename: row.filename, bytes: row.file_size_bytes, pages: row.page_count, stage: 'uploaded', storagePath: result.storage_path }, ...d ]);
        setNotice(result.message); setNoticeType('success');
      } catch (e) { setNotice(`${file.name}: ${errorText(e)}`); setNoticeType('error'); }
      finally { setUploadProgress(null); }
    }
  };
  const runNext = async (doc: Document) => {
    if (doc.busy || runningDocs.current.has(doc.id) || doc.stage === 'indexed') return;
    const current = doc.stage; const next: Stage = current === 'uploaded' ? 'processed' : current === 'processed' ? 'embedded' : 'indexed';
    runningDocs.current.add(doc.id);
    updateDoc(doc.id, { busy: true, error: undefined });
    try {
      if (current === 'uploaded') await processDocument(doc.id, doc.storagePath);
      else if (current === 'processed') await embedDocument(doc.id);
      else if (current === 'embedded') await indexDocument(doc.id);
      const { error } = await supabase!.from('documents').update({ stage: next, updated_at: new Date().toISOString() }).eq('id', doc.id).eq('user_id', session.user.id);
      if (error) throw error;
      updateDoc(doc.id, { stage: next, busy: false });
    } catch (e) { updateDoc(doc.id, { busy: false, error: errorText(e) }); }
    finally { runningDocs.current.delete(doc.id); }
  };
  const sendQuestion = async () => {
    const q = question.trim(); if (!q || chatBusy) return;
    setQuestion(''); setChatBusy(true);
    try {
      let conversationId = activeConversation;
      const title = q.length > 64 ? `${q.slice(0, 61)}…` : q;
      if (!conversationId) {
        const { data, error } = await supabase!.from('conversations').insert({ user_id: session.user.id, title }).select('id,title,updated_at').single();
        if (error) throw error;
        conversationId = data.id; setActiveConversation(data.id); setConversations(list => [data as Conversation, ...list]);
      }
      const { error: userSaveError } = await supabase!.from('chat_messages').insert({ conversation_id: conversationId, user_id: session.user.id, role: 'user', content: q });
      if (userSaveError) throw userSaveError;
      setMessages(m => [...m, { role: 'user', text: q }]);
      const result = await ask(q, filter || undefined);
      const { error: assistantSaveError } = await supabase!.from('chat_messages').insert({ conversation_id: conversationId, user_id: session.user.id, role: 'assistant', content: result.answer, citations: result.sources ?? [] });
      if (assistantSaveError) throw assistantSaveError;
      await supabase!.from('conversations').update({ title, updated_at: new Date().toISOString() }).eq('id', conversationId);
      setConversations(list => list.map(c => c.id === conversationId ? { ...c, title, updated_at: new Date().toISOString() } : c).sort((a, b) => b.updated_at.localeCompare(a.updated_at)));
      setMessages(m => [...m, { role: 'assistant', text: result.answer, sources: result.sources }]);
    }
    catch (e) { const failure = { role: 'assistant' as const, text: `I couldn’t complete that request: ${errorText(e)}`, error: true }; setMessages(m => [...m, failure]); }
    finally { setChatBusy(false); }
  };
  const newChat = async () => {
    const { data, error } = await supabase!.from('conversations').insert({ user_id: session.user.id, title: 'New chat' }).select('id,title,updated_at').single();
    if (error) { setHistoryError(`Could not start a chat: ${error.message}`); return; }
    setConversations(list => [data as Conversation, ...list]); setMessages([]); setActiveConversation(data.id); setPage('Research Assistant'); setResearchMode('ask');
  };
  const go = (target: Page) => { setPage(target); setMobileOpen(false); setNotice(''); };
  const uploadButton = <button className="button primary" onClick={() => fileInput.current?.click()}><UploadCloud size={17} /> Upload document</button>;
  const uploadProgressView = uploadProgress && <div className="upload-progress" role="status" aria-live="polite"><div className="upload-progress-copy"><span>{uploadProgress.phase === 'uploading' ? 'Uploading' : 'Saving'} <b>{uploadProgress.filename}</b></span><span>{uploadProgress.phase === 'uploading' ? `${uploadProgress.percent}%` : 'Finishing…'}</span></div><div className="upload-track"><div className={`upload-fill ${uploadProgress.phase}`} style={{ width: `${uploadProgress.phase === 'saving' ? 100 : uploadProgress.percent}%` }}/></div><small>{uploadProgress.phase === 'uploading' ? 'Please keep this page open while your file uploads.' : 'Upload complete. Saving it to your document list…'}</small></div>;
  return <div className="shell">
    <aside className={`sidebar ${mobileOpen ? 'open' : ''}`}>
      <div className="brand"><div className="brandmark"><BookOpen size={19} /></div><span>Knowledge<span className="brand-x">X</span></span><button className="icon-button mobile-close" onClick={() => setMobileOpen(false)} aria-label="Close navigation"><X size={18}/></button></div>
      <div className="workspace-label">WORKSPACE</div>
      <nav>{nav.map(item => <button key={item.label} className={`nav-item ${page === item.label ? 'active' : ''}`} onClick={() => go(item.label)}><item.icon size={18}/><span>{item.label}</span>{item.label === 'My Documents' && docs.length > 0 && <span className="nav-count">{docs.length}</span>}</button>)}</nav>
      <div className="chat-history"><div className="chat-history-heading"><span>CHATS</span><button className="icon-button" aria-label="New chat" title="New chat" onClick={() => void newChat()}><span>+</span></button></div>{historyError && <small className="history-error">{historyError}</small>}{conversations.map(chat => <button key={chat.id} className={`history-item ${activeConversation === chat.id ? 'active' : ''}`} title={chat.title} onClick={() => { setMessages([]); setActiveConversation(chat.id); setPage('Research Assistant'); setResearchMode('ask'); }}>{chat.title}</button>)}</div>
      <div className="sidebar-bottom"><div className="api-pill"><span className={`status-dot ${apiState}`}/><span>API {apiState === 'checking' ? 'checking' : apiState}</span></div><div className="profile"><div className="avatar">{(session.user.email ?? 'U').slice(0, 1).toUpperCase()}</div><div><b>{session.user.email ?? 'Research workspace'}</b><small>Private workspace</small></div><button className="icon-button sign-out-button" title="Sign out" aria-label="Sign out" onClick={() => void supabase?.auth.signOut()}><LogOut size={16}/></button></div></div>
    </aside>
    {mobileOpen && <button className="scrim" onClick={() => setMobileOpen(false)} aria-label="Close menu"/>}
    <main className="main"><header className="topbar"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={20}/></button><div className="breadcrumbs"><span>Workspace</span><ChevronRight size={14}/><b>{page}</b></div><div className="top-actions"><span className="top-status"><span className={`status-dot ${apiState}`}/>{apiState === 'connected' ? 'Connected' : apiState === 'offline' ? 'API offline' : 'Checking'}</span><button className="icon-button" aria-label="Help"><CircleHelp size={18}/></button></div></header>
        <input ref={fileInput} type="file" accept=".pdf,.docx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown" multiple hidden onChange={e => { if (e.target.files) void addFiles(e.target.files); e.target.value = ''; }}/><section className="content">
        {page === 'Dashboard' && <div className="dashboard-layout"><div className="dashboard-primary"><section className="dashboard-hero"><div className="hero-copy"><span className="hero-tag">Your research companion <Sparkles size={14}/></span><h1>Good to see you{session.user.email ? `, ${session.user.email.split('@')[0]}` : ''}! <span>👋</span></h1><p>Upload your documents, ask questions and discover insights with KnowledgeX.</p>{uploadButton}</div><div className="hero-art" aria-hidden="true"><div className="hero-paper paper-back"/><div className="hero-paper paper-front"><i/><i/><i/></div><div className="hero-lens"><Search size={33}/></div><Sparkles className="hero-spark" size={26}/></div></section>
          {uploadProgressView}{notice && <div className={`notice ${noticeType}`} role={noticeType === 'error' ? 'alert' : 'status'}>{notice}</div>}
          <div className="metric-grid dashboard-metrics"><button className="metric-card" onClick={() => go('My Documents')}><div className="metric-icon blue"><Files size={18}/></div><span className="metric-label">My Documents</span><strong>{docs.length}</strong><small>Files uploaded <ArrowRight size={14}/></small></button><button className="metric-card" onClick={() => go('Research Assistant')}><div className="metric-icon green"><MessageSquareText size={18}/></div><span className="metric-label">Chat Sessions</span><strong>{conversations.length}</strong><small>Conversations <ArrowRight size={14}/></small></button><button className="metric-card" onClick={() => go('Research Assistant')}><div className="metric-icon orange"><Lightbulb size={18}/></div><span className="metric-label">Research Insights</span><strong>—</strong><small>Explore findings <ArrowRight size={14}/></small></button><button className="metric-card" onClick={() => go('Research Assistant')}><div className="metric-icon blue"><Scale size={18}/></div><span className="metric-label">Comparisons</span><strong>—</strong><small>Compare documents <ArrowRight size={14}/></small></button></div>
          <div className="section-heading dashboard-section-heading"><div><h2><Folder size={19}/> Recent Documents</h2></div><button className="text-button" onClick={() => go('My Documents')}>View all <ArrowRight size={15}/></button></div>{docs.length ? <DocumentList docs={docs.slice(0, 4)} runNext={runNext} /> : <div className="empty-card dashboard-empty"><div className="empty-icon"><Files size={22}/></div><h3>Your workspace is ready</h3><p>Upload a document to start asking questions and discovering insights.</p>{uploadButton}</div>}
          <div className="section-heading dashboard-section-heading feature-heading"><div><h2><Sparkles size={18}/> Explore KnowledgeX Features</h2></div></div><div className="feature-grid"><button onClick={() => {go('Research Assistant');setResearchMode('compare')}}><Scale/><b>Multi-Document Comparison</b><span>Compare insights across multiple files</span><ArrowRight/></button><button onClick={() => go('Research Assistant')}><Lightbulb/><b>Research Insights</b><span>Discover key themes and findings</span><ArrowRight/></button><button onClick={() => {go('Research Assistant');setResearchMode('report')}}><FileText/><b>Research Reports</b><span>Generate structured reports</span><ArrowRight/></button><button onClick={() => go('Research Assistant')}><Quote/><b>Source Citations</b><span>Trace answers to original sources</span><ArrowRight/></button></div></div>
          <aside className="dashboard-assistant"><div className="assistant-panel-head"><div><MessageSquareText/><b>Research Assistant</b></div><button className="button secondary" onClick={() => void newChat()}><Sparkles size={15}/> New Chat</button></div><div className="assistant-welcome"><div className="assistant-robot"><Bot size={70}/><span>✦</span></div><div className="assistant-greeting"><b>Hello, {session.user.email?.split('@')[0] ?? 'there'}! 👋</b><p>Ask me anything about your uploaded documents. I can help you:</p>{['Answer questions','Compare multiple documents','Generate research insights','Create detailed reports'].map(x=><span key={x}><CheckCircle2 size={16}/>{x}</span>)}</div></div><div className="suggestion-area"><b>Try asking:</b>{['What are the key findings?','Compare my documents','Summarize key findings','Generate a research report'].map(q=><button key={q} onClick={() => {setQuestion(q);go('Research Assistant');setResearchMode('ask')}}>{q}<ChevronRight size={15}/></button>)}</div><button className="assistant-ask" onClick={() => go('Research Assistant')}>Ask a question about your documents…<Send size={17}/></button><button className="assistant-filter" onClick={() => go('Research Assistant')}><Files size={16}/> Add document filter <ChevronRight size={14}/></button></aside></div>}
        {page === 'My Documents' && <><div className="page-title-row"><div><div className="eyebrow">KNOWLEDGE LIBRARY</div><h1>My Documents</h1><p className="subhead">Upload PDF, Word, TXT, and Markdown files for research.</p></div>{uploadButton}</div><DropZone onFiles={addFiles}/>{uploadProgressView}{notice && <div className={`notice ${noticeType}`} role={noticeType === 'error' ? 'alert' : 'status'}>{notice}</div>}<div className="section-heading document-heading"><div><h2>Session documents <span className="heading-count">{docs.length}</span></h2><p>Uploaded files in this browser session.</p></div></div>{docs.length ? <DocumentList docs={docs} runNext={runNext}/> : <div className="empty-card compact"><div className="empty-icon"><FileText size={21}/></div><h3>No documents uploaded yet</h3><p>Drop a PDF, DOCX, TXT, or Markdown file above or use Upload document to browse.</p></div>}</>}
        {page === 'Research Assistant' && <div className="research-page"><ResearchModeNav mode={researchMode} onChange={setResearchMode}/>{researchMode === 'ask' && <div className="chat-layout"><div className="chat-title"><div><div className="eyebrow">EVIDENCE-BASED ANSWERS</div><h1>Research Assistant</h1><p className="subhead">Ask questions across your indexed documents.</p></div><div className="assistant-badge"><Sparkles size={16}/> Gemini</div></div><div className="chat-panel">{messages.length === 0 ? <div className="chat-empty"><div className="chat-orb"><MessageSquareText size={25}/></div><h2>What are you researching?</h2><p>Ask a question and KnowledgeX will find relevant passages in your indexed PDFs.</p>{docs.filter(d => d.stage === 'indexed').length === 0 && <div className="chat-hint"><BookOpen size={17}/><span>The assistant searches the indexed library. Upload and index a PDF if the library has no supporting passages.</span><button onClick={() => go('My Documents')}>Go to documents <ArrowRight size={14}/></button></div>}</div> : <div className="messages">{messages.map((m, i) => <div key={i} role={m.error ? 'alert' : undefined} className={`message ${m.role} ${m.error ? 'error' : ''}`}><div className="message-avatar">{m.role === 'user' ? 'You' : <Sparkles size={15}/>}</div><div className="message-body"><div className="message-role">{m.role === 'user' ? 'You' : 'KnowledgeX'}</div><p>{m.text}</p>{m.sources?.length ? <div className="sources"><div className="sources-title">Sources · {m.sources.length}</div>{m.sources.map((s, j) => <div className="source-card" key={`${s.chunk_id ?? s.document_id ?? 'source'}-${j}`}><FileText size={16}/><div><b>{s.filename || 'Filename unavailable'}</b><small>{citationPage(s.page_number)} · {citationChunk(s.chunk_index)} · {citationScore(s.retrieval_score)}</small><small className="source-id">Document {s.document_id || 'ID unavailable'}</small></div></div>)}</div> : null}</div></div>)}{chatBusy && <div className="typing"><span/><span/><span/> Searching your documents…</div>}<div ref={chatEnd}/></div>}
            <div className="composer-tools"><label htmlFor="doc-filter">Search scope</label><select id="doc-filter" value={filter} onChange={e => setFilter(e.target.value)}><option value="">All indexed documents</option>{docs.filter(d => d.stage === 'indexed').map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}</select></div><div className="composer"><textarea aria-label="Research question" placeholder="Ask a question about your documents…" value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void sendQuestion(); } }} rows={2}/><button className="send-button" aria-label="Send question" disabled={!question.trim() || chatBusy} onClick={() => void sendQuestion()}>{chatBusy ? <LoaderCircle className="spin" size={18}/> : <Send size={17}/>}</button></div><div className="composer-foot">Answers are grounded in indexed document excerpts. <span>Enter to send · Shift + Enter for a new line</span></div></div></div>}{researchMode !== 'ask' && <ResearchWorkbench mode={researchMode}/>}</div>}
      </section>
    </main>
  </div>;
}

function DropZone({ onFiles }: { onFiles: (f: FileList | File[]) => void }) {
  const [drag, setDrag] = useState(false); const picker = useRef<HTMLInputElement>(null);
  return <><div className={`drop-zone ${drag ? 'dragging' : ''}`} onDragOver={e => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={e => { e.preventDefault(); setDrag(false); void onFiles(e.dataTransfer.files); }}><div className="drop-icon"><UploadCloud size={23}/></div><h3>Drop documents here</h3><p>or <button className="inline-link" onClick={() => picker.current?.click()}>browse files</button> from your device</p><span>PDF, DOCX, TXT, or Markdown · Up to 20 MB per file</span></div><input ref={picker} type="file" accept=".pdf,.docx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown" multiple hidden onChange={e => { if (e.target.files) void onFiles(e.target.files); e.target.value = ''; }}/></>;
}
function DocumentList({ docs, runNext }: { docs: Document[]; runNext: (d: Document) => void }) {
  return <div className="doc-list">{docs.map(d => <article className="doc-row" key={d.id}><div className="pdf-icon"><FileText size={19}/></div><div className="doc-info"><b title={d.filename}>{d.filename}</b><span>{formatSize(d.bytes)} <i/> {d.pages} {d.pages === 1 ? 'page' : 'pages'}</span><code>{d.id}</code>{d.error && <small className="doc-error" role="alert">{d.error}</small>}</div><div className="pipeline">{stages.map((s, i) => <div className={`pipeline-step ${stages.indexOf(d.stage) >= i ? 'done' : ''}`} key={s}><span>{stages.indexOf(d.stage) > i ? <Check size={11}/> : i + 1}</span><small>{stageLabel[s]}</small>{i < stages.length - 1 && <i/>}</div>)}</div>{d.stage !== 'indexed' ? <button className="button secondary process-btn" disabled={d.busy} onClick={() => runNext(d)}>{d.busy ? <LoaderCircle className="spin" size={15}/> : d.stage === 'uploaded' ? <ArrowDownToLine size={15}/> : <ChevronRight size={15}/>} {d.busy ? 'Working…' : d.stage === 'uploaded' ? 'Process' : d.stage === 'processed' ? 'Generate embeddings' : 'Index document'}</button> : <span className="ready-pill"><Check size={14}/> Ready</span>}</article>)}</div>;
}
