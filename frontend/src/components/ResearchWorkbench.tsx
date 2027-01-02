import { useEffect, useState } from 'react';
import { ArrowDownToLine, Check, FileText, LoaderCircle, RefreshCw, Sparkles } from 'lucide-react';
import { compareDocuments, generateInsights, generateResearchReport, listIndexedDocuments, type ComparisonResponse, type IndexedDocument, type InsightsResponse, type ResearchCitation, type ResearchRequest, type ResearchStatement, type ReportResponse } from '../services/api';

export type ResearchMode = 'ask' | 'compare' | 'insights' | 'report';
type Output = ComparisonResponse | InsightsResponse | ReportResponse;
const modes: { id: ResearchMode; label: string }[] = [
  { id: 'ask', label: 'Ask' }, { id: 'compare', label: 'Compare documents' },
  { id: 'insights', label: 'Research insights' }, { id: 'report', label: 'Generate report' },
];
const messageOf = (error: unknown) => error instanceof Error ? error.message : 'Research request failed. Please try again.';

export function ResearchModeNav({ mode, onChange }: { mode: ResearchMode; onChange: (mode: ResearchMode) => void }) {
  return <div className="research-modebar" role="tablist" aria-label="Research tools">{modes.map(item => <button key={item.id} role="tab" aria-selected={mode === item.id} className={mode === item.id ? 'selected' : ''} onClick={() => onChange(item.id)}>{item.label}</button>)}</div>;
}

export default function ResearchWorkbench({ mode }: { mode: Exclude<ResearchMode, 'ask'> }) {
  const [documents, setDocuments] = useState<IndexedDocument[]>([]);
  const [loadingDocuments, setLoadingDocuments] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [focus, setFocus] = useState('');
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Output | null>(null);
  const minimum = mode === 'compare' ? 2 : 1;
  const refresh = async () => {
    setLoadingDocuments(true); setLoadError('');
    try { const response = await listIndexedDocuments(); setDocuments(response.documents); setSelected(current => current.filter(id => response.documents.some(doc => doc.document_id === id))); }
    catch (e) { setDocuments([]); setLoadError(messageOf(e)); }
    finally { setLoadingDocuments(false); }
  };
  useEffect(() => {
    let active = true;
    listIndexedDocuments().then(response => {
      if (active) setDocuments(response.documents);
    }).catch(error => {
      if (active) { setDocuments([]); setLoadError(messageOf(error)); }
    }).finally(() => { if (active) setLoadingDocuments(false); });
    return () => { active = false; };
  }, []);
  const toggle = (id: string) => {
    setError('');
    if (selected.includes(id)) setSelected(current => current.filter(value => value !== id));
    else if (selected.length >= 8) setError('Select no more than eight documents.');
    else setSelected(current => [...current, id]);
  };
  const run = async () => {
    if (busy || selected.length < minimum) return;
    setBusy(true); setError(''); setResult(null);
    const body: ResearchRequest = { document_ids: selected, ...(focus.trim() ? { focus: focus.trim() } : {}), chunks_per_document: 3 };
    try {
      if (mode === 'compare') setResult(await compareDocuments(body));
      else if (mode === 'insights') setResult(await generateInsights(body));
      else setResult(await generateResearchReport({ ...body, ...(title.trim() ? { title: title.trim() } : {}) }));
    } catch (e) { setError(messageOf(e)); }
    finally { setBusy(false); }
  };
  const heading = mode === 'compare' ? 'Compare indexed documents' : mode === 'insights' ? 'Research insights' : 'Structured research report';
  const action = mode === 'compare' ? 'Compare documents' : mode === 'insights' ? 'Generate insights' : 'Generate report';
  return <div className="research-workbench">
    <div className="workbench-heading"><div><div className="eyebrow">GROUNDED IN YOUR LIBRARY</div><h1>{heading}</h1><p className="subhead">Select indexed PDFs. Findings include references to retrieved pages.</p></div><div className="assistant-badge"><Sparkles size={16}/> Research tools</div></div>
    <div className="research-form-card">
      <div className="selection-heading"><div><h2>Indexed documents <span className="heading-count">{documents.length}</span></h2><p>Only documents present in the Qdrant index appear here.</p></div><button className="icon-button refresh-documents" onClick={() => void refresh()} disabled={loadingDocuments} aria-label="Refresh indexed documents">{loadingDocuments ? <LoaderCircle className="spin" size={16}/> : <RefreshCw size={16}/>}</button></div>
      {loadingDocuments ? <div className="research-state"><LoaderCircle className="spin" size={17}/> Loading indexed documents…</div> : loadError ? <div className="research-error" role="alert">{loadError}<button className="text-button" onClick={() => void refresh()}>Retry</button></div> : documents.length === 0 ? <div className="research-empty"><FileText size={18}/><span>No indexed documents are available. Upload and index PDFs before using research tools.</span></div> : <div className="research-document-grid">{documents.map(document => <label className={`research-document ${selected.includes(document.document_id) ? 'checked' : ''}`} key={document.document_id}><input type="checkbox" checked={selected.includes(document.document_id)} onChange={() => toggle(document.document_id)}/><span className="research-check">{selected.includes(document.document_id) && <Check size={13}/>}</span><span className="research-document-copy"><b title={document.filename}>{document.filename}</b><small>{document.indexed_chunk_count} indexed {document.indexed_chunk_count === 1 ? 'chunk' : 'chunks'}</small></span></label>)}</div>}
      <div className="selection-count">{selected.length} selected · {minimum} required · up to 8</div>
      {mode === 'report' && <label className="research-field"><span>Report title <small>Optional</small></span><input value={title} onChange={e => setTitle(e.target.value)} maxLength={200} placeholder="e.g. Research synthesis"/></label>}
      <label className="research-field"><span>{mode === 'compare' ? 'Comparison focus' : mode === 'insights' ? 'Research question or focus' : 'Report focus'} <small>Optional</small></span><textarea value={focus} onChange={e => setFocus(e.target.value)} maxLength={2000} rows={2} placeholder={mode === 'compare' ? 'What should the comparison focus on?' : 'Guide the analysis toward a question or topic…'}/></label>
      {error && <div className="research-error" role="alert">{error}</div>}
      <button className="button primary research-submit" disabled={loadingDocuments || Boolean(loadError) || documents.length === 0 || selected.length < minimum || busy} onClick={() => void run()}>{busy ? <LoaderCircle className="spin" size={16}/> : <Sparkles size={15}/>} {busy ? 'Researching…' : action}</button>
    </div>
    {result && <ResearchResult mode={mode} result={result}/>}
  </div>;
}

function ResearchResult({ mode, result }: { mode: Exclude<ResearchMode, 'ask'>; result: Output }) {
  const sourceMap = new Map(result.sources.map(source => [source.source_id, source]));
  const downloadReport = () => {
    const report = result as ReportResponse;
    const sections: [string, ResearchStatement[]][] = [
      ['Executive summary', report.executive_summary], ['Main findings', report.main_findings],
      ['Detailed analysis', report.detailed_analysis], ['Cross-document comparisons', report.cross_document_comparisons],
      ['Limitations and missing evidence', report.limitations],
    ];
    const lines: { text: string; kind: 'title' | 'heading' | 'body' | 'small' }[] = [{ text: report.title, kind: 'title' }];
    for (const [heading, statements] of sections) {
      lines.push({ text: heading, kind: 'heading' });
      if (!statements.length) lines.push({ text: 'No findings.', kind: 'body' });
      for (const statement of statements) {
        lines.push({ text: `${statement.evidence_status === 'supported' ? 'Supported' : 'Insufficient evidence'}: ${statement.statement}`, kind: 'body' });
        if (statement.source_ids.length) lines.push({ text: `Sources: ${statement.source_ids.map(id => { const source = sourceMap.get(id); return source ? `${source.filename}, page ${source.page_number}` : id; }).join('; ')}`, kind: 'small' });
      }
    }
    lines.push({ text: 'Retrieved source passages', kind: 'heading' });
    for (const source of report.sources) {
      lines.push({ text: `${source.filename}, page ${source.page_number} (${source.source_id})`, kind: 'small' });
      lines.push({ text: source.excerpt, kind: 'body' });
    }
    const wrap = (text: string, limit: number) => {
      const words = text.replace(/\s+/g, ' ').trim().split(' ');
      const result: string[] = []; let line = '';
      for (const word of words) {
        if (line && `${line} ${word}`.length > limit) { result.push(line); line = word; }
        else line += `${line ? ' ' : ''}${word}`;
      }
      if (line) result.push(line);
      return result.length ? result : [''];
    };
    const pages: typeof lines[] = [[]]; let y = 748;
    for (const item of lines) {
      const size = item.kind === 'title' ? 20 : item.kind === 'heading' ? 14 : item.kind === 'small' ? 9 : 11;
      const leading = size + (item.kind === 'heading' ? 9 : 6);
      const maxChars = Math.floor(88 * 11 / size);
      const wrapped = wrap(item.text, maxChars);
      if (item.kind === 'heading' && y < 80) { pages.push([]); y = 748; }
      for (const text of wrapped) {
        if (y < 55) { pages.push([]); y = 748; }
        pages[pages.length - 1].push({ ...item, text }); y -= leading;
      }
      y -= item.kind === 'heading' ? 5 : 2;
    }
    const pdfEscape = (text: string) => text.normalize('NFKD').replace(/[^\x20-\x7e]/g, '?').replace(/([\\()])/g, '\\$1');
    const objects: string[] = ['', '', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>'];
    const pageRefs: number[] = [];
    pages.forEach((page, index) => {
      const pageId = 5 + index * 2; const contentId = pageId + 1; pageRefs.push(pageId);
      let cursorY = 748;
      const commands = page.map(item => {
        const size = item.kind === 'title' ? 20 : item.kind === 'heading' ? 14 : item.kind === 'small' ? 9 : 11;
        const leading = size + (item.kind === 'heading' ? 9 : 6);
        const font = item.kind === 'title' || item.kind === 'heading' ? 'F2' : 'F1';
        const color = item.kind === 'title' || item.kind === 'heading' ? '0.16 0.10 0.42' : '0.12 0.12 0.20';
        const command = `BT /${font} ${size} Tf ${color} rg 48 ${cursorY} Td (${pdfEscape(item.text)}) Tj ET`;
        cursorY -= leading + (item.kind === 'heading' ? 5 : 2);
        return command;
      }).join('\n');
      objects[pageId] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${contentId} 0 R >>`;
      objects[contentId] = `<< /Length ${commands.length} >>\nstream\n${commands}\nendstream`;
    });
    objects[0] = '<< /Type /Catalog /Pages 2 0 R >>';
    objects[1] = `<< /Type /Pages /Kids [${pageRefs.map(id => `${id} 0 R`).join(' ')}] /Count ${pageRefs.length} >>`;
    let pdf = '%PDF-1.4\n'; const offsets = [0];
    objects.forEach((object, index) => { offsets.push(pdf.length); pdf += `${index + 1} 0 obj\n${object}\nendobj\n`; });
    const xrefOffset = pdf.length;
    pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.slice(1).map(offset => `${String(offset).padStart(10, '0')} 00000 n \n`).join('')}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`;
    const blob = new Blob([new TextEncoder().encode(pdf)], { type: 'application/pdf' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const safeTitle = report.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'research-report';
    link.href = url; link.download = `${safeTitle}.pdf`; document.body.append(link); link.click(); link.remove(); URL.revokeObjectURL(url);
  };
  return <div className="research-result" aria-live="polite">
    <div className="result-title"><div><div className="eyebrow">RESEARCH OUTPUT</div><h2>{mode === 'report' ? (result as ReportResponse).title : mode === 'compare' ? 'Document comparison' : 'Research insights'}</h2></div><div className="result-actions">{mode === 'report' && <button className="button secondary download-report" onClick={downloadReport}><ArrowDownToLine size={15}/> Download report</button>}<span>{result.sources.length} cited passages</span></div></div>
    {mode === 'compare' && <>
      <StatementSection title="Summary" statements={(result as ComparisonResponse).summary} sources={sourceMap}/>
      {(result as ComparisonResponse).document_findings.map(document => <StatementSection key={document.document_id} title={document.filename} statements={document.findings} sources={sourceMap}/>)}
      <StatementSection title="Similarities" statements={(result as ComparisonResponse).similarities} sources={sourceMap}/><StatementSection title="Differences" statements={(result as ComparisonResponse).differences} sources={sourceMap}/><StatementSection title="Potential research gaps" statements={(result as ComparisonResponse).research_gaps} sources={sourceMap}/>
    </>}
    {mode === 'insights' && <>
      <StatementSection title="Main themes" statements={(result as InsightsResponse).themes} sources={sourceMap}/><StatementSection title="Key findings" statements={(result as InsightsResponse).key_findings} sources={sourceMap}/><StatementSection title="Important concepts" statements={(result as InsightsResponse).important_concepts} sources={sourceMap}/><StatementSection title="Similarities" statements={(result as InsightsResponse).similarities} sources={sourceMap}/><StatementSection title="Differences" statements={(result as InsightsResponse).differences} sources={sourceMap}/><StatementSection title="Potential research gaps" statements={(result as InsightsResponse).research_gaps} sources={sourceMap}/>
    </>}
    {mode === 'report' && <>
      <StatementSection title="Executive summary" statements={(result as ReportResponse).executive_summary} sources={sourceMap}/><StatementSection title="Main findings" statements={(result as ReportResponse).main_findings} sources={sourceMap}/><StatementSection title="Detailed analysis" statements={(result as ReportResponse).detailed_analysis} sources={sourceMap}/><StatementSection title="Cross-document comparisons" statements={(result as ReportResponse).cross_document_comparisons} sources={sourceMap}/><StatementSection title="Limitations and missing evidence" statements={(result as ReportResponse).limitations} sources={sourceMap}/>
    </>}
    <StatementSection title="Retrieved source passages" statements={result.sources.map(source => ({ statement: source.excerpt, evidence_status: 'supported', source_ids: [source.source_id] }))} sources={sourceMap}/>
  </div>;
}

function StatementSection({ title, statements, sources }: { title: string; statements: ResearchStatement[]; sources: Map<string, ResearchCitation> }) {
  if (!statements.length) return null;
  return <section className="result-section"><h3>{title}</h3><div className="statement-list">{statements.map((item, index) => <article className="statement" key={`${title}-${index}`}><span className={`evidence-tag ${item.evidence_status}`}>{item.evidence_status === 'supported' ? 'Supported' : 'Insufficient evidence'}</span><p>{item.statement}</p>{item.source_ids.length > 0 && <div className="statement-citations">{item.source_ids.map(id => { const source = sources.get(id); return source ? <span className="citation-chip" key={id}>{source.filename} · p. {source.page_number}</span> : null; })}</div>}</article>)}</div></section>;
}
