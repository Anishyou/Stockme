import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { Button } from "./Button";
import css from "./Dialog.module.css";

/** The browser's own dialog: it keeps the focus inside and closes with Escape. */
export function Dialog({
  title,
  busy = false,
  onClose,
  children,
}: {
  title: string;
  /** Something is being saved. It stays open, so that nobody misses how that ends. */
  busy?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();

  // Closed before it is taken off the page, so that the focus returns to where it was.
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    dialog?.querySelector<HTMLElement>("input, select, textarea")?.focus(); // Otherwise the close button has it.
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      className={css.dialog}
      aria-labelledby={heading}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
      // On a second Escape, browsers close it without asking.
      onClose={() => {
        if (ref.current?.open) return;
        if (busy) ref.current?.showModal();
        else onClose();
      }}
    >
      <div className={css.top}>
        <h2 id={heading}>{title}</h2>
        <Button look="round" aria-label="Close" idle={busy} onClick={onClose}>
          ×
        </Button>
      </div>
      {children}
    </dialog>
  );
}
