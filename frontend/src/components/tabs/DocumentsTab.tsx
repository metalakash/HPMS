import { type ReactNode, useState } from 'react';
import { X } from 'lucide-react';
import { Badge, type BadgeTone } from '@/components/common/Badge';
import { Button } from '@/components/common/Button';
import { Card, CardHeader } from '@/components/common/Card';
import { DataTable, type Column } from '@/components/common/DataTable';
import { Input, Select } from '@/components/common/Field';
import { Skeleton } from '@/components/common/Skeleton';
import { EmptyState } from '@/components/common/States';
import { BaseModal } from '@/components/modals/BaseModal';
import { getErrorMessage } from '@/services/api';
import {
  type ChecklistItem,
  type ChecklistState,
  documentChecklist,
  documentsApi,
  type DocumentVersion,
  EXPIRING_WITHIN_DAYS,
  expiryState,
  fileProblem,
  formatBytes,
  localToday,
  type ProjectDocument,
  useDocumentMutation,
  useDocumentPreview,
  useDocumentRules,
  useDocuments,
  useDocumentVersions,
} from '@/services/documents';
import { useAuthStore } from '@/store/useAuthStore';
import { cn } from '@/utils/cn';
import { formatDate, humanize } from '@/utils/format';
import { TabState } from './TabState';

const TYPE_LABELS: Record<string, string> = { ppa: 'PPA' };
const typeLabel = (classification: string) => TYPE_LABELS[classification] ?? humanize(classification);

const STATE: Record<ChecklistState, { label: string; tone: BadgeTone }> = {
  on_file: { label: 'On file', tone: 'success' },
  expiring: { label: 'Expiring soon', tone: 'warning' },
  expired: { label: 'Expired', tone: 'danger' },
  missing: { label: 'Missing', tone: 'neutral' },
};

function FormError({ error }: { error: unknown }) {
  return error ? <p role="alert" className="mt-3 text-sm text-danger">{getErrorMessage(error)}</p> : null;
}

function FileField({ id, onChange, problem }: { id: string; onChange: (file: File | null) => void; problem: string | null }) {
  return (
    <div className="sm:col-span-2">
      <label htmlFor={id} className="mb-1 block text-sm font-medium">File</label>
      <input
        id={id}
        type="file"
        className="block w-full text-sm file:mr-3 file:rounded-md file:border file:border-line file:bg-surface file:px-3 file:py-1.5"
        onChange={(event) => onChange(event.target.files?.[0] ?? null)}
      />
      {problem && <p className="mt-1 text-sm text-danger">{problem}</p>}
    </div>
  );
}

function FileDocumentModal({ projectId, classification, onClose }: { projectId: string; classification?: string; onClose: () => void }) {
  const rules = useDocumentRules(projectId);
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({
    title: classification ? typeLabel(classification) : '',
    classification: classification ?? 'sanction_letter',
    document_date: '', expiry_date: '', source_reference: '', upload_comment: '',
  });
  const set = (key: keyof typeof form, value: string) => setForm((current) => ({ ...current, [key]: value }));
  const save = useDocumentMutation(projectId, () => documentsApi.file(projectId, { ...form, title: form.title.trim(), file: file! }));
  const problem = fileProblem(file, rules.data);
  const valid = file && !problem && form.title.trim();
  return (
    <BaseModal
      isOpen
      onClose={onClose}
      title="File a document"
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button disabled={!valid} loading={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onClose })}>
            File document
          </Button>
        </div>
      }
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <FileField id="document-file" onChange={setFile} problem={problem} />
        <Input label="Title" className="sm:col-span-2" value={form.title} onChange={(e) => set('title', e.target.value)} />
        <Select
          label="Type"
          value={form.classification}
          onChange={(e) => set('classification', e.target.value)}
          options={(rules.data?.classifications ?? [form.classification]).map((c) => ({ value: c, label: typeLabel(c) }))}
        />
        <Input label="Document date" type="date" value={form.document_date} onChange={(e) => set('document_date', e.target.value)} />
        <Input label="Expires on (if it does)" type="date" value={form.expiry_date} onChange={(e) => set('expiry_date', e.target.value)} />
        <Input label="Reference" placeholder="Letter number or meeting" value={form.source_reference} onChange={(e) => set('source_reference', e.target.value)} />
        <Input label="Note for the audit log" className="sm:col-span-2" value={form.upload_comment} onChange={(e) => set('upload_comment', e.target.value)} />
      </div>
      {rules.data && (
        <p className="mt-3 text-xs text-muted">
          PDF, image, Word or Excel, up to {rules.data.max_mb} MB. Files are stored encrypted and every version is kept.
        </p>
      )}
      <FormError error={save.error} />
    </BaseModal>
  );
}

function UploadVersionModal({ projectId, doc, onClose }: { projectId: string; doc: ProjectDocument; onClose: () => void }) {
  const rules = useDocumentRules(projectId);
  const [file, setFile] = useState<File | null>(null);
  const [comment, setComment] = useState('');
  const upload = useDocumentMutation(projectId, () => documentsApi.addVersion(projectId, doc.id, file!, comment.trim()));
  const problem = fileProblem(file, rules.data);
  return (
    <BaseModal
      isOpen
      onClose={onClose}
      title={`New version of ${doc.title}`}
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!file || Boolean(problem) || !comment.trim()}
            loading={upload.isPending}
            onClick={() => upload.mutate(undefined, { onSuccess: onClose })}
          >
            Upload version
          </Button>
        </div>
      }
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <FileField id="version-file" onChange={setFile} problem={problem} />
        <Input label="What changed" className="sm:col-span-2" value={comment} onChange={(e) => setComment(e.target.value)} />
      </div>
      <p className="mt-3 text-xs text-muted">The earlier versions are kept and stay downloadable.</p>
      <FormError error={upload.error} />
    </BaseModal>
  );
}

function ArchiveModal({ projectId, doc, onClose }: { projectId: string; doc: ProjectDocument; onClose: () => void }) {
  const [reason, setReason] = useState('');
  const archive = useDocumentMutation(projectId, () => documentsApi.archive(projectId, doc.id, reason.trim()));
  return (
    <BaseModal
      isOpen
      onClose={onClose}
      title={`Archive ${doc.title}?`}
      footer={
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant="danger" disabled={!reason.trim()} loading={archive.isPending} onClick={() => archive.mutate(undefined, { onSuccess: onClose })}>
            Archive
          </Button>
        </div>
      }
    >
      <p className="mb-3 text-sm">Archived documents are hidden from the list but never deleted; every version stays downloadable.</p>
      <Input label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
      <FormError error={archive.error} />
    </BaseModal>
  );
}

// ---- What the project should have on file

function DocumentChecklist({
  items, stage, onOpen, onFile,
}: {
  items: ChecklistItem[];
  stage: string;
  onOpen: (doc: ProjectDocument) => void;
  onFile: ((classification: string) => void) | null;
}) {
  const ready = items.filter((i) => i.state === 'on_file').length;
  const needsWork = items.length - ready;
  return (
    <Card aria-labelledby="document-checklist-title">
      <CardHeader
        title={<span id="document-checklist-title">Required documents</span>}
        description={`What a lender expects on file for a project in ${humanize(stage).toLowerCase()}; expiring means within ${EXPIRING_WITHIN_DAYS} days`}
        actions={
          <span className="text-sm tabular-nums">
            <strong>{ready}</strong> of {items.length} in order
            {needsWork > 0 && <span className="text-muted"> · {needsWork} need attention</span>}
          </span>
        }
      />
      <div className="h-1.5 w-full bg-surface-2" aria-hidden>
        <div className="h-full bg-success transition-all" style={{ width: `${items.length ? (ready / items.length) * 100 : 0}%` }} />
      </div>
      <ul className="grid grid-cols-1 sm:grid-cols-2" aria-label="Required documents">
        {items.map((item) => {
          const { label, tone } = STATE[item.state];
          return (
            <li key={item.classification} className="flex items-center justify-between gap-3 border-t border-line px-4 py-2.5 sm:odd:border-r">
              <div className="min-w-0">
                <p className="text-sm font-medium">{typeLabel(item.classification)}</p>
                <p className="truncate text-xs text-muted">
                  {item.document
                    ? item.document.expiry_date
                      ? `${item.document.title} · expires ${formatDate(item.document.expiry_date)}`
                      : item.document.title
                    : 'Nothing filed'}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Badge tone={tone}>{label}</Badge>
                {item.document ? (
                  <Button variant="ghost" size="sm" aria-label={`Open ${typeLabel(item.classification)}`} onClick={() => onOpen(item.document!)}>
                    Open
                  </Button>
                ) : (
                  onFile && (
                    <Button variant="ghost" size="sm" aria-label={`File ${typeLabel(item.classification)}`} onClick={() => onFile(item.classification)}>
                      File
                    </Button>
                  )
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// ---- The open document: preview, facts and versions

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-2xs font-semibold uppercase tracking-wider text-muted">{label}</dt>
      <dd className="truncate text-sm">{children}</dd>
    </div>
  );
}

function Preview({ projectId, doc, version, onDownload }: {
  projectId: string; doc: ProjectDocument; version: DocumentVersion; onDownload: () => void;
}) {
  const preview = useDocumentPreview(projectId, doc.id, version);
  const frame = 'h-[70vh] min-h-[420px] w-full rounded-md border border-line bg-surface-2';
  if (!preview.kind) {
    return (
      <div className={cn(frame, 'flex items-center justify-center')}>
        <EmptyState
          title="No preview for this file type"
          description={`${version.file_name} is a Word or Excel file. Download it to open it.`}
          action={<Button variant="secondary" size="sm" onClick={onDownload}>Download v{version.version_number}</Button>}
        />
      </div>
    );
  }
  if (preview.error) {
    return (
      <div className={cn(frame, 'flex items-center justify-center')}>
        <EmptyState
          title="This file could not be shown"
          description={getErrorMessage(preview.error)}
          action={<Button variant="secondary" size="sm" onClick={() => void preview.refetch()}>Try again</Button>}
        />
      </div>
    );
  }
  if (!preview.url) return <Skeleton className={frame} />;
  return preview.kind === 'pdf' ? (
    <iframe title={`Preview of ${version.file_name}`} src={`${preview.url}#view=FitH`} className={frame} />
  ) : (
    <div className={cn(frame, 'overflow-auto p-2')}>
      <img src={preview.url} alt={`${doc.title}, version ${version.version_number}`} className="mx-auto max-w-full" />
    </div>
  );
}

function DocumentViewer({ projectId, doc, today, canFile, onClose }: {
  projectId: string; doc: ProjectDocument; today: string; canFile: boolean; onClose: () => void;
}) {
  const versions = useDocumentVersions(projectId, doc.id);
  const list = versions.data ?? [];
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [downloadError, setDownloadError] = useState<unknown>(null);
  const shown = list.find((v) => v.id === selectedId) ?? list.find((v) => v.is_current) ?? doc.current_version;
  const download = (v: DocumentVersion) => {
    setDownloadError(null);
    documentsApi.download(projectId, doc.id, v).catch(setDownloadError);
  };
  const expiry = doc.expiry_date ? expiryState(doc.expiry_date, today) : null;

  return (
    <Card aria-label={`Viewer: ${doc.title}`} className="min-w-0">
      <CardHeader
        title={doc.title}
        description={`${typeLabel(doc.classification)} · ${doc.document_code}`}
        actions={
          <>
            {canFile && doc.status !== 'archived' && (
              <Button variant="secondary" size="sm" onClick={() => setUploading(true)}>New version</Button>
            )}
            <Button variant="ghost" size="sm" aria-label="Close viewer" onClick={onClose}><X /></Button>
          </>
        }
      />
      <dl className="grid grid-cols-2 gap-3 border-b border-line px-4 py-3 sm:grid-cols-4">
        <Fact label="Dated">{formatDate(doc.document_date)}</Fact>
        <Fact label="Expires">
          {formatDate(doc.expiry_date)}{' '}
          {expiry && expiry !== 'on_file' && <Badge tone={STATE[expiry].tone}>{STATE[expiry].label}</Badge>}
        </Fact>
        <Fact label="Reference">{doc.source_reference ?? '—'}</Fact>
        <Fact label="Filed by">{doc.created_by ?? '—'}</Fact>
      </dl>
      <div className="grid gap-4 p-4 2xl:grid-cols-[minmax(0,1fr)_16rem]">
        {shown ? (
          <Preview projectId={projectId} doc={doc} version={shown} onDownload={() => download(shown)} />
        ) : (
          <EmptyState title="No file on this document" />
        )}
        <section aria-labelledby="versions-title">
          <h3 id="versions-title" className="mb-2 text-2xs font-semibold uppercase tracking-wider text-muted">Versions</h3>
          <ol className="relative space-y-1 border-l border-line pl-3" aria-label="Versions">
            {list.map((v) => {
              const active = v.id === shown?.id;
              return (
                <li key={v.id} className={cn('rounded-md p-2', active && 'bg-surface-2')}>
                  <button
                    type="button"
                    aria-pressed={active}
                    className="block w-full text-left"
                    onClick={() => setSelectedId(v.id)}
                  >
                    <span className="flex items-center gap-2 font-medium">
                      Version {v.version_number} {v.is_current && <Badge tone="success">Current</Badge>}
                    </span>
                    <span className="block truncate text-xs text-muted">
                      {v.file_name} · {formatBytes(v.file_size_bytes)}
                    </span>
                    <span className="block text-xs text-muted">{v.uploaded_by ?? 'unknown'} · {formatDate(v.uploaded_at)}</span>
                    {v.upload_comment && <span className="block text-xs">{v.upload_comment}</span>}
                  </button>
                  <Button variant="ghost" size="sm" className="mt-1" onClick={() => download(v)}>
                    Download v{v.version_number}
                  </Button>
                </li>
              );
            })}
          </ol>
          <FormError error={downloadError} />
        </section>
      </div>
      {uploading && <UploadVersionModal projectId={projectId} doc={doc} onClose={() => setUploading(false)} />}
    </Card>
  );
}

// ---- The tab

export function DocumentsTab({ projectId, stage }: { projectId: string; stage?: string | null }) {
  const [showArchived, setShowArchived] = useState(false);
  const query = useDocuments(projectId, showArchived);
  const roles = useAuthStore((s) => s.user?.roles) ?? [];
  const canFile = roles.includes('admin') || roles.includes('maker');
  const [filing, setFiling] = useState<{ classification?: string } | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [archiving, setArchiving] = useState<ProjectDocument | null>(null);
  const [today] = useState(localToday);

  const columns = (compact: boolean): Column<ProjectDocument>[] => [
    {
      key: 'title',
      header: 'Document',
      render: (d) => (
        <button
          type="button"
          aria-pressed={d.id === openId}
          className={cn('text-left font-medium text-primary hover:underline', d.id === openId && 'underline')}
          onClick={() => setOpenId(d.id === openId ? null : d.id)}
        >
          {d.title}
          <span className="block text-xs font-normal text-muted">{d.current_version?.file_name}</span>
        </button>
      ),
    },
    { key: 'type', header: 'Type', render: (d) => typeLabel(d.classification) },
    ...(compact
      ? []
      : [
          { key: 'date', header: 'Dated', hideOnMobile: true, render: (d: ProjectDocument) => formatDate(d.document_date) },
          {
            key: 'expires',
            header: 'Expires',
            hideOnMobile: true,
            render: (d: ProjectDocument) => {
              if (!d.expiry_date) return '—';
              const state = expiryState(d.expiry_date, today);
              return (
                <span className="inline-flex items-center gap-1.5">
                  {formatDate(d.expiry_date)}
                  {state !== 'on_file' && <Badge tone={STATE[state].tone}>{STATE[state].label}</Badge>}
                </span>
              );
            },
          },
        ]),
    { key: 'version', header: 'Version', align: 'right', render: (d) => d.version_count },
    ...(compact
      ? []
      : [{
          key: 'size',
          header: 'Size',
          align: 'right' as const,
          hideOnMobile: true,
          render: (d: ProjectDocument) => (d.current_version ? formatBytes(d.current_version.file_size_bytes) : '—'),
        }]),
    {
      key: 'status',
      header: '',
      align: 'right',
      render: (d) =>
        d.status === 'archived' ? (
          <Badge tone="neutral">Archived</Badge>
        ) : canFile ? (
          <Button variant="ghost" size="sm" onClick={() => setArchiving(d)}>Archive</Button>
        ) : null,
    },
  ];

  return (
    <TabState query={query}>
      {(documents) => {
        const open = documents.find((d) => d.id === openId) ?? null;
        const checklist = documentChecklist(documents, stage, today);
        return (
          <div className="space-y-4">
            {checklist.length > 0 && stage && (
              <DocumentChecklist
                items={checklist}
                stage={stage}
                onOpen={(d) => setOpenId(d.id)}
                onFile={canFile ? (classification) => setFiling({ classification }) : null}
              />
            )}
            <div className={cn('grid grid-cols-1 items-start gap-4', open && 'xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]')}>
              <Card className="min-w-0">
                <CardHeader
                  title="Documents"
                  description="Sanction letters, PPAs, licences and studies, with every version kept"
                  actions={
                    <div className="flex items-center gap-3">
                      <label className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
                        Show archived
                      </label>
                      {canFile && <Button variant="secondary" size="sm" onClick={() => setFiling({})}>File a document</Button>}
                    </div>
                  }
                />
                <DataTable
                  caption="Documents"
                  columns={columns(Boolean(open))}
                  rows={documents}
                  rowKey={(d) => d.id}
                  empty={<EmptyState title="No documents filed" />}
                />
              </Card>
              {open && (
                // Keyed by version count: a new document, or a new version of this one, shows its current version
                <DocumentViewer
                  key={`${open.id}-${open.version_count}`}
                  projectId={projectId}
                  doc={open}
                  today={today}
                  canFile={canFile}
                  onClose={() => setOpenId(null)}
                />
              )}
            </div>
            {filing && <FileDocumentModal projectId={projectId} classification={filing.classification} onClose={() => setFiling(null)} />}
            {archiving && <ArchiveModal projectId={projectId} doc={archiving} onClose={() => setArchiving(null)} />}
          </div>
        );
      }}
    </TabState>
  );
}
