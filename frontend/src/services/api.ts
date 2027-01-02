import { supabase } from '../supabase';

export type UploadResponse = { document: { document_id: string; original_filename: string; file_size_bytes: number; page_count: number; total_extracted_character_count: number; processing_status: string }; storage_path: string; message: string };
export type Stage = 'uploaded' | 'processed' | 'embedded' | 'indexed';
export type Document = { id: string; filename: string; bytes: number; pages: number; stage: Stage; storagePath?: string; busy?: boolean; error?: string };
export type AskSource = { document_id?: string; filename?: string; page_number?: number; chunk_id?: string; chunk_index?: number; retrieval_score?: number };
export type AskResponse = { question: string; answer: string; sources?: AskSource[] };
export type IndexedDocument = { document_id: string; filename: string; indexed_chunk_count: number };
export type ResearchStatement = { statement: string; evidence_status: 'supported' | 'insufficient'; source_ids: string[] };
export type ResearchCitation = { source_id: string; document_id: string; filename: string; page_number: number; chunk_id: string; chunk_index: number; retrieval_score: number; excerpt: string };
export type ResearchRequest = { document_ids: string[]; focus?: string; chunks_per_document?: number };
export type ComparisonResponse = { summary: ResearchStatement[]; document_findings: { document_id: string; filename: string; findings: ResearchStatement[] }[]; similarities: ResearchStatement[]; differences: ResearchStatement[]; research_gaps: ResearchStatement[]; sources: ResearchCitation[] };
export type InsightsResponse = { themes: ResearchStatement[]; key_findings: ResearchStatement[]; important_concepts: ResearchStatement[]; similarities: ResearchStatement[]; differences: ResearchStatement[]; research_gaps: ResearchStatement[]; sources: ResearchCitation[] };
export type ReportResponse = { title: string; executive_summary: ResearchStatement[]; main_findings: ResearchStatement[]; detailed_analysis: ResearchStatement[]; cross_document_comparisons: ResearchStatement[]; limitations: ResearchStatement[]; sources: ResearchCitation[] };
const configuredBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
export const apiBase = configuredBase || '(Vite proxy → http://127.0.0.1:8000)';
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(init?.headers);
    const { data } = await supabase?.auth.getSession() ?? { data: { session: null } };
    if (data.session?.access_token) headers.set('Authorization', `Bearer ${data.session.access_token}`);
    response = await fetch(`${configuredBase}${path}`, { ...init, headers });
  }
  catch { throw new Error('Could not reach the KnowledgeX API. Check that the backend is running and the API base URL is correct.'); }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try { const body = await response.json(); message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body); } catch { /* retain status message */ }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}
const post = (path: string, body?: unknown) => request<Record<string, unknown>>(path, body === undefined ? { method: 'POST' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
export async function upload(file: File, onProgress?: (percent: number) => void): Promise<UploadResponse> {
  const data = new FormData(); data.append('file', file);
  const { data: auth } = await supabase?.auth.getSession() ?? { data: { session: null } };
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${configuredBase}/api/v1/documents/upload`);
    if (auth.session?.access_token) xhr.setRequestHeader('Authorization', `Bearer ${auth.session.access_token}`);
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onerror = () => reject(new Error('Could not reach the KnowledgeX API. Check that the backend is running and the API base URL is correct.'));
    xhr.onload = () => {
      let body: Record<string, unknown>;
      try { body = JSON.parse(xhr.responseText) as Record<string, unknown>; }
      catch { reject(new Error(`Upload failed (${xhr.status}).`)); return; }
      if (xhr.status < 200 || xhr.status >= 300) {
        const detail = body.detail;
        reject(new Error(typeof detail === 'string' ? detail : JSON.stringify(detail ?? body)));
        return;
      }
      resolve(body as unknown as UploadResponse);
    };
    xhr.send(data);
  });
}
export const processDocument = (id: string, storagePath?: string) => post(`/api/v1/documents/${encodeURIComponent(id)}/process${storagePath ? `?storage_path=${encodeURIComponent(storagePath)}` : ''}`);
export const embedDocument = (id: string) => post(`/api/v1/documents/${encodeURIComponent(id)}/embed`);
export const indexDocument = (id: string) => post(`/api/v1/documents/${encodeURIComponent(id)}/index`);
export const ask = (question: string, document_id?: string) => request<AskResponse>('/api/v1/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question, ...(document_id ? { document_id } : {}) }) });
export const health = () => request<{ status: string }>('/health');
export const listIndexedDocuments = () => request<{ documents: IndexedDocument[] }>('/api/v1/documents/indexed');
export const compareDocuments = (body: ResearchRequest) => request<ComparisonResponse>('/api/v1/research/compare', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
export const generateInsights = (body: ResearchRequest) => request<InsightsResponse>('/api/v1/research/insights', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
export const generateResearchReport = (body: ResearchRequest & { title?: string }) => request<ReportResponse>('/api/v1/research/report', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
