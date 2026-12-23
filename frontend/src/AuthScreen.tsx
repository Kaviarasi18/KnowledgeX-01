import { useState, type FormEvent } from 'react';
import { ArrowRight, BookOpen, Eye, EyeOff, FileText, LoaderCircle, LockKeyhole, LogIn, Mail, ShieldCheck, UserPlus } from 'lucide-react';
import { supabase } from './supabase';

export default function AuthScreen() {
  const [mode, setMode] = useState<'sign-in' | 'sign-up'>('sign-in');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!supabase) return;
    setBusy(true); setNotice(''); setError(false);
    try {
      if (mode === 'sign-in') {
        const { error: authError } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
        if (authError) throw authError;
      } else {
        const { data, error: authError } = await supabase.auth.signUp({ email: email.trim(), password });
        if (authError) throw authError;
        if (!data.session) setNotice('Account created. Check your email to confirm your address, then sign in.');
      }
    } catch (cause) {
      setError(true);
      setNotice(cause instanceof Error ? cause.message : 'Authentication failed. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return <main className="auth-screen">
    <section className="auth-layout">
      <aside className="auth-story">
        <div className="auth-brand"><span className="brandmark"><BookOpen size={19}/></span><b>Knowledge<span className="brand-x">X</span></b></div>
        <div className="auth-story-copy"><span className="auth-kicker">A quieter way to research</span><h1>Good questions<br/>deserve <em>good sources.</em></h1><p>Keep your reading, notes, and document grounded answers together in one private workspace.</p>
          <div className="auth-preview"><div className="auth-preview-icon"><FileText size={17}/></div><div><b>Your library, in context</b><small>Documents and chats stay with your account</small></div><span className="auth-preview-dot"/></div>
        </div>
        <div className="auth-story-foot"><ShieldCheck size={15}/> Private by design <span>·</span> Built for careful reading</div>
      </aside>
      <section className="auth-form-panel">
        <div className="auth-form-wrap">
          <div className="auth-mobile-brand"><span className="brandmark"><BookOpen size={19}/></span><b>Knowledge<span className="brand-x">X</span></b></div>
          <p className="auth-eyebrow">YOUR RESEARCH WORKSPACE</p>
          <h2>{mode === 'sign-in' ? 'Welcome back' : 'Start your workspace'}</h2>
          <p className="auth-subtitle">{mode === 'sign-in' ? 'Sign in to pick up where you left off.' : 'Create an account to save your documents and chat history.'}</p>
          <div className="auth-tabs" role="tablist" aria-label="Account access"><button type="button" role="tab" aria-selected={mode === 'sign-in'} className={mode === 'sign-in' ? 'selected' : ''} onClick={() => { setMode('sign-in'); setNotice(''); }}>Sign in</button><button type="button" role="tab" aria-selected={mode === 'sign-up'} className={mode === 'sign-up' ? 'selected' : ''} onClick={() => { setMode('sign-up'); setNotice(''); }}>Create account</button></div>
          <form onSubmit={submit}>
            <label className="auth-field"><span>Email address</span><div className="auth-input-wrap"><Mail size={17}/><input type="email" placeholder="you@example.com" autoComplete="email" value={email} onChange={event => setEmail(event.target.value)} required/></div></label>
            <label className="auth-field"><span>Password</span><div className="auth-input-wrap"><LockKeyhole size={17}/><input type={showPassword ? 'text' : 'password'} placeholder={mode === 'sign-up' ? 'At least 8 characters' : 'Enter your password'} autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'} minLength={8} value={password} onChange={event => setPassword(event.target.value)} required/><button className="password-toggle" type="button" aria-label={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword(value => !value)}>{showPassword ? <EyeOff size={16}/> : <Eye size={16}/>}</button></div></label>
            {notice && <div className={`notice ${error ? 'error' : 'success'}`} role={error ? 'alert' : 'status'}>{notice}</div>}
            <button className="button primary auth-submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={16}/> : mode === 'sign-in' ? <LogIn size={16}/> : <UserPlus size={16}/>} {busy ? 'Please wait…' : mode === 'sign-in' ? 'Sign in' : 'Create account'} <ArrowRight size={16}/></button>
          </form>
          <p className="auth-footnote"><ShieldCheck size={15}/> Your sign-in is secured by Supabase Auth.</p>
        </div>
        <div className="auth-form-bottom">KnowledgeX <span>·</span> Make your sources useful.</div>
      </section>
    </section>
  </main>;
}
