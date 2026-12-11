import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideApiConfiguration } from '../api';
import type { ContractSummary } from '../api';
import { ContractUpload, MAX_UPLOAD_BYTES, uploadProblem } from './contract-upload';

const CREATED: ContractSummary = {
  id: 'c-1',
  filename: 'msa.pdf',
  doc_type: null,
  status: 'uploaded',
  error: null,
  size_bytes: 8,
  uploaded_by: 'analyst',
  created_at: '2026-12-13T10:00:00Z',
  updated_at: '2026-12-13T10:00:00Z',
};

function pdf(name = 'msa.pdf', bytes = 8): File {
  return new File([new Uint8Array(bytes)], name, { type: 'application/pdf' });
}

describe('ContractUpload', () => {
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideApiConfiguration('http://api.test'),
      ],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  function create() {
    const fixture = TestBed.createComponent(ContractUpload);
    const emitted: ContractSummary[] = [];
    fixture.componentInstance.uploaded.subscribe((c) => emitted.push(c));
    fixture.detectChanges();
    return { fixture, component: fixture.componentInstance, emitted };
  }

  it('posts a picked file as multipart and emits the created contract', async () => {
    const { fixture, component, emitted } = create();
    const input = fixture.nativeElement.querySelector('input[type=file]') as HTMLInputElement;
    Object.defineProperty(input, 'files', { value: [pdf()] });
    input.dispatchEvent(new Event('change'));

    const req = http.expectOne({ method: 'POST', url: 'http://api.test/contracts' });
    const body = req.request.body as FormData;
    expect(body).toBeInstanceOf(FormData);
    expect((body.get('file') as File).name).toBe('msa.pdf');
    expect(component.busy()).toBe(true);
    req.flush(CREATED, { status: 201, statusText: 'Created' });
    await fixture.whenStable();

    expect(emitted).toEqual([CREATED]);
    expect(component.busy()).toBe(false);
  });

  it('uploads a dropped file', async () => {
    const { fixture, component, emitted } = create();
    const drop = {
      preventDefault: () => undefined,
      dataTransfer: { files: [pdf('sow.pdf')] },
    } as unknown as DragEvent;
    component.onDrop(drop);
    const req = http.expectOne('http://api.test/contracts');
    expect(((req.request.body as FormData).get('file') as File).name).toBe('sow.pdf');
    req.flush({ ...CREATED, filename: 'sow.pdf' });
    await fixture.whenStable();
    expect(emitted[0].filename).toBe('sow.pdf');
  });

  it('rejects other file types without a request', async () => {
    const { fixture, component } = create();
    await component.upload(new File(['x'], 'notes.txt', { type: 'text/plain' }));
    fixture.detectChanges();
    http.expectNone('http://api.test/contracts');
    expect(fixture.nativeElement.querySelector('[role=alert]')?.textContent).toContain(
      'PDF or DOCX',
    );
  });

  it('checks the 4 MB limit', () => {
    expect(uploadProblem(pdf('big.pdf', MAX_UPLOAD_BYTES + 1))).toContain('4 MB');
    expect(uploadProblem(pdf('ok.PDF'))).toBeNull();
    expect(uploadProblem(new File(['x'], 'a.docx'))).toBeNull();
  });

  it('shows the API error detail when the upload is refused', async () => {
    const { fixture, component } = create();
    const pending = component.upload(pdf('fake.pdf'));
    http
      .expectOne('http://api.test/contracts')
      .flush(
        { detail: 'File is not a valid .pdf document' },
        { status: 415, statusText: 'Unsupported' },
      );
    await pending;
    fixture.detectChanges();
    expect(component.error()).toBe('File is not a valid .pdf document');
  });
});
