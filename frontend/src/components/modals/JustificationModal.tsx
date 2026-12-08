import { useState } from 'react';
import { AlertTriangle, Info, Upload } from 'lucide-react';
import { BaseModal } from './BaseModal';
import { Button } from '@/components/common/Button';
import { cn } from '@/utils/cn';
import type { JustificationModalProps, JustificationData } from '@/types/modal';

const MIN_REASON_LENGTH = 20;

/**
 * JustificationModal: Captures mandatory justification for maker-checker mutations.
 * Enforces minimum character length and optional document upload.
 * Used for all state-changing operations requiring approval.
 */
export function JustificationModal({
  isOpen,
  onClose,
  entityType,
  // entityId is part of the props contract but not shown: the action and entity type identify the change
  actionName,
  isLoading = false,
  onSubmit,
  children,
  canSubmit = true,
  allowDocument = true,
}: JustificationModalProps) {
  const [reason, setReason] = useState('');
  const [documentFile, setDocumentFile] = useState<File | null>(null);
  const [error, setError] = useState<string>('');

  const reasonLength = reason.trim().length;
  const isReasonValid = reasonLength >= MIN_REASON_LENGTH;
  const isFormValid = isReasonValid && canSubmit;

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      // Validate file size (max 10MB)
      if (file.size > 10 * 1024 * 1024) {
        setError('File size must be less than 10MB');
        return;
      }
      setDocumentFile(file);
      setError('');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (!isFormValid) {
      setError(`Reason must be at least ${MIN_REASON_LENGTH} characters`);
      return;
    }

    try {
      const data: JustificationData = {
        reason: reason.trim(),
        documentUrl: documentFile?.name, // In production, upload to S3/storage first
      };
      await onSubmit(data);
      // Reset form on success
      setReason('');
      setDocumentFile(null);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit');
    }
  };

  // Shown as invalid only once something has been typed, not on an untouched form
  const showInvalid = !isReasonValid && reasonLength > 0;

  const footer = (
    <div className="flex flex-wrap justify-end gap-2">
      <Button variant="secondary" onClick={onClose} disabled={isLoading}>
        Cancel
      </Button>
      <Button type="submit" form="justification-form" disabled={!isFormValid} loading={isLoading}>
        Submit for Approval
      </Button>
    </div>
  );

  return (
    <BaseModal
      isOpen={isOpen}
      onClose={onClose}
      title="Enter Justification"
      description={`Why are you ${actionName}?`}
      size="md"
      footer={footer}
    >
      <form id="justification-form" onSubmit={handleSubmit} className="space-y-4">
        {/* Action metadata (read-only) */}
        <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 rounded-md bg-surface-2 p-3 text-sm">
          <span className="text-muted">Action:</span>
          <span className="font-medium text-fg">{actionName}</span>
          <span className="text-muted">Entity Type:</span>
          <span className="font-medium text-fg">{entityType}</span>
        </div>

        {children}

        {/* Reason field */}
        <div className="space-y-2">
          <label htmlFor="reason" className="block text-sm font-medium text-fg">
            Justification
            <span className="ml-1 text-danger" aria-hidden="true">*</span>
          </label>
          <textarea
            id="reason"
            value={reason}
            onChange={(e) => {
              setReason(e.target.value);
              setError('');
            }}
            placeholder="Explain the reason for this change. Include relevant details, correspondence, or references..."
            rows={5}
            aria-required="true"
            aria-describedby="reason-count"
            className={cn(
              'w-full rounded-md border bg-surface px-3 py-2 text-sm text-fg placeholder:text-muted transition-colors',
              showInvalid ? 'border-danger' : 'border-line focus:border-primary',
            )}
            aria-invalid={showInvalid}
          />
          <div className="flex items-center justify-between text-xs">
            <span
              id="reason-count"
              className={cn('tabular-nums', isReasonValid ? 'text-success' : showInvalid ? 'text-danger' : 'text-muted')}
            >
              {reasonLength} / {MIN_REASON_LENGTH} characters
            </span>
            {isReasonValid && <span className="text-success">✓ Valid</span>}
          </div>
        </div>

        {/* Document upload field (optional) */}
        {allowDocument && <div className="space-y-2">
          <label htmlFor="document" className="block text-sm font-medium text-fg">
            Supporting Document (Optional)
          </label>
          <div className="relative">
            <input
              type="file"
              id="document"
              onChange={handleFileChange}
              disabled={isLoading}
              className="peer sr-only"
              accept=".pdf,.doc,.docx,.xls,.xlsx,.jpg,.png"
            />
            {/* The input is visually hidden, so the drop zone shows its keyboard focus */}
            <label
              htmlFor="document"
              className="flex cursor-pointer items-center justify-center gap-2 rounded-md border-2 border-dashed border-line px-4 py-3 transition-colors hover:border-primary hover:bg-surface-2 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus peer-disabled:cursor-not-allowed peer-disabled:opacity-60"
            >
              <Upload className="size-4 text-muted" aria-hidden="true" />
              <span className="text-sm text-fg">
                {documentFile ? `Selected: ${documentFile.name}` : 'Click to upload or drag and drop'}
              </span>
            </label>
          </div>
          <p className="text-xs text-muted">
            PDF, DOC, DOCX, XLS, XLSX, JPG, PNG up to 10MB
          </p>
        </div>}

        {/* Error message */}
        {error && (
          <div role="alert" className="flex items-start gap-2 rounded-md bg-danger-soft p-3 text-sm text-danger">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {/* Info message */}
        <div className="flex items-start gap-2 rounded-md bg-primary-soft p-3 text-sm text-fg">
          <Info className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
          <div>
            <p className="font-medium">Note:</p>
            <p className="mt-1">This action will be logged and require approval from an authorized checker. All details will be recorded in the audit trail.</p>
          </div>
        </div>
      </form>
    </BaseModal>
  );
}
