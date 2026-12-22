import { useState, type FormEvent } from 'react';
import { BookOpen, LoaderCircle, LogIn, UserPlus } from 'lucide-react';
import { supabase } from './supabase';

export default function AuthScreen() {
  const [mode, setMode] = useState<'sign-in' | 'sign-up'>('sign-in');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState(false);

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
    <section className="auth-card">
      <div className="auth-brand"><span className="brandmark"><BookOpen size={19}/></span><b>KnowledgeX</b></div>
      <p className="eyebrow">YOUR PRIVATE RESEARCH WORKSPACE</p>
      <h1>{mode === 'sign-in' ? 'Welcome back.' : 'Create your account.'}</h1>
      <p className="auth-subtitle">Your documents and conversations stay with your account.</p>
      <div className="auth-tabs"><button className={mode === 'sign-in' ? 'selected' : ''} onClick={() => { setMode('sign-in'); setNotice(''); }}>Sign in</button><button className={mode === 'sign-up' ? 'selected' : ''} onClick={() => { setMode('sign-up'); setNotice(''); }}>Sign up</button></div>
      <form onSubmit={submit}>
        <label className="auth-field">Email<input type="email" autoComplete="email" value={email} onChange={event => setEmail(event.target.value)} required/></label>
        <label className="auth-field">Password<input type="password" autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'} minLength={8} value={password} onChange={event => setPassword(event.target.value)} required/></label>
        {notice && <div className={`notice ${error ? 'error' : 'success'}`} role={error ? 'alert' : 'status'}>{notice}</div>}
        <button className="button primary auth-submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={16}/> : mode === 'sign-in' ? <LogIn size={16}/> : <UserPlus size={16}/>} {busy ? 'Please wait…' : mode === 'sign-in' ? 'Sign in' : 'Create account'}</button>
      </form>
      <p className="auth-footnote">Email and password are managed securely by Supabase Auth.</p>
    </section>
  </main>;
}
