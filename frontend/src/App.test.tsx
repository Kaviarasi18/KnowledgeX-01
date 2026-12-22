import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
const fakeDb = vi.hoisted(() => {
  const chain: Record<string, unknown> = {};
  chain.select = () => chain; chain.order = () => Promise.resolve({ data: [], error: null }); chain.eq = () => chain;
  chain.insert = () => chain; chain.update = () => chain; chain.single = () => Promise.resolve({ data: { id: 'chat-1', title: 'New chat', updated_at: new Date().toISOString() }, error: null });
  chain.then = (resolve: (value: unknown) => unknown) => Promise.resolve({ error: null }).then(resolve);
  return { from: () => chain, auth: { getSession: () => Promise.resolve({ data: { session: { user: { id: 'user-1', email: 'test@example.com' } } } }), onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => undefined } } }), signOut: () => Promise.resolve({ error: null }) } };
});
vi.mock('./supabase', () => ({ supabase: fakeDb, supabaseConfigured: true }));
import App from './App';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
beforeEach(() => { Element.prototype.scrollIntoView = vi.fn(); });
describe('KnowledgeX workspace', () => {
  it('shows truthful empty states and checks the configured API health endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: 'healthy' }) });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    expect(await screen.findByText('Your workspace is ready')).toBeTruthy();
    await waitFor(() => expect(fetchMock.mock.calls.some(([path]) => path === '/health')).toBe(true));
    fireEvent.click(await screen.findByRole('button', { name: /Research Assistant/ }));
    expect(screen.getByText(/The assistant searches the indexed library/)).toBeTruthy();
  });

  it('renders citations safely when response metadata is absent', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const payload = String(input) === '/health'
        ? { status: 'healthy' }
        : { question: 'What?', answer: 'A grounded answer.', sources: [{ filename: 'paper.pdf' }] };
      return Promise.resolve({ ok: true, json: async () => payload } as Response);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Research Assistant/ }));
    const input = screen.getByLabelText('Research question');
    fireEvent.change(input, { target: { value: 'What?' } });
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(await screen.findByText('A grounded answer.')).toBeTruthy();
    expect(await screen.findByText('Page unavailable · Chunk unavailable · Score unavailable')).toBeTruthy();
  });

  it('allows uploading a DOCX document through the document picker', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const response = String(input) === '/health'
        ? { status: 'healthy' }
        : { document: { document_id: 'docx-id', original_filename: 'notes.docx', file_size_bytes: 128, page_count: 1, total_extracted_character_count: 35, processing_status: 'completed' }, message: 'Document text extracted successfully.' };
      return Promise.resolve({ ok: true, json: async () => response } as Response);
    });
    vi.stubGlobal('fetch', fetchMock);
    const { container } = render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /My Documents/ }));
    const inputs = container.querySelectorAll('input[type="file"]');
    fireEvent.change(inputs[1], { target: { files: [new File(['notes'], 'notes.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })] } });
    expect(await screen.findByText('notes.docx')).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/documents/upload', expect.objectContaining({ method: 'POST' }));
  });

  it('announces failed research answers as visible alerts', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const response = String(input) === '/health'
        ? { ok: true, body: { status: 'healthy' } }
        : { ok: false, body: { detail: 'Gemini did not respond before the configured timeout.' } };
      return Promise.resolve({ ok: response.ok, json: async () => response.body } as Response);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Research Assistant/ }));
    fireEvent.change(screen.getByLabelText('Research question'), { target: { value: 'Explain this paper' } });
    fireEvent.keyDown(screen.getByLabelText('Research question'), { key: 'Enter' });
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('Gemini did not respond before the configured timeout.');
    expect(alert.className).toContain('error');
  });
});
