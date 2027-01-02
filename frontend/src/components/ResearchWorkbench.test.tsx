import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ResearchWorkbench from './ResearchWorkbench';

const api = vi.hoisted(() => ({ listIndexedDocuments: vi.fn(), compareDocuments: vi.fn(), generateInsights: vi.fn(), generateResearchReport: vi.fn() }));
vi.mock('../services/api', () => api);
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe('research workbench', () => {
  it('loads real indexed documents, submits a comparison, and renders returned citations', async () => {
    api.listIndexedDocuments.mockResolvedValue({ documents: [
      { document_id: 'doc-a', filename: 'Study A.pdf', indexed_chunk_count: 3 },
      { document_id: 'doc-b', filename: 'Study B.pdf', indexed_chunk_count: 2 },
    ] });
    api.compareDocuments.mockResolvedValue({
      summary: [{ statement: 'A supported comparison.', evidence_status: 'supported', source_ids: ['S1'] }],
      document_findings: [], similarities: [], differences: [], research_gaps: [],
      sources: [{ source_id: 'S1', document_id: 'doc-a', filename: 'Study A.pdf', page_number: 4, chunk_id: 'c1', chunk_index: 0, retrieval_score: 0.8, excerpt: 'Evidence passage.' }],
    });
    render(<ResearchWorkbench mode="compare"/>);
    expect(await screen.findByText('Study A.pdf')).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Study A\.pdf/));
    fireEvent.click(screen.getByLabelText(/Study B\.pdf/));
    fireEvent.click(screen.getByRole('button', { name: 'Compare documents' }));
    await waitFor(() => expect(api.compareDocuments).toHaveBeenCalledWith({ document_ids: ['doc-a', 'doc-b'], chunks_per_document: 3 }));
    expect(await screen.findByText('A supported comparison.')).toBeTruthy();
    expect(screen.getAllByText('Study A.pdf · p. 4').length).toBeGreaterThan(0);
  });

  it('shows document discovery errors and blocks generation', async () => {
    api.listIndexedDocuments.mockRejectedValue(new Error('Backend unavailable'));
    render(<ResearchWorkbench mode="insights"/>);
    expect((await screen.findByRole('alert')).textContent).toContain('Backend unavailable');
    expect((screen.getByRole('button', { name: 'Generate insights' }) as HTMLButtonElement).disabled).toBe(true);
    expect(api.generateInsights).not.toHaveBeenCalled();
  });
});
