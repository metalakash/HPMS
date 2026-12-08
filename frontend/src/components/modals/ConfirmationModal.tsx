import { BaseModal } from './BaseModal';
import { Button } from '@/components/common/Button';
import type { ConfirmationModalProps } from '@/types/modal';

/**
 * ConfirmationModal: For confirming destructive or important actions.
 * Displays a message and requires explicit user confirmation.
 */
export function ConfirmationModal({
  isOpen,
  onClose,
  title,
  message,
  confirmText = 'Confirm',
  cancelText = 'Cancel',
  isDangerous = false,
  isLoading = false,
  onConfirm,
}: ConfirmationModalProps) {
  const handleConfirm = async () => {
    try {
      await onConfirm();
      onClose();
    } catch (error) {
      // Error handling is up to the caller
      console.error('Confirmation action failed:', error);
    }
  };

  // The shared Button carries the theme's foreground for each fill, so the label keeps its contrast in dark mode
  const footer = (
    <div className="flex flex-wrap justify-end gap-2">
      <Button variant="secondary" onClick={onClose} disabled={isLoading}>
        {cancelText}
      </Button>
      <Button variant={isDangerous ? 'danger' : 'primary'} onClick={() => void handleConfirm()} loading={isLoading}>
        {confirmText}
      </Button>
    </div>
  );

  return (
    <BaseModal
      isOpen={isOpen}
      onClose={onClose}
      title={title}
      size="sm"
      footer={footer}
    >
      <p className="text-sm leading-relaxed">{message}</p>
    </BaseModal>
  );
}
