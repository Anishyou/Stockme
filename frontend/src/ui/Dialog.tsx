import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { Button } from "./Button";
import css from "./Dialog.module.css";

/** The browser's own dialog: it keeps the focus inside and closes with Escape. */
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();

  // Closed before it is taken off the page, so that the focus returns to where it was.
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    dialog?.querySelector("input")?.focus(); // Otherwise the close button has it.
    return () => dialog?.close();
  }, []);

  return (
    <dialog ref={ref} className={css.dialog} aria-labelledby={heading} onCancel={onClose}>
      <div className={css.top}>
        <h2 id={heading}>{title}</h2>
        <Button look="round" aria-label="Close" onClick={onClose}>
          ×
        </Button>
      </div>
      {children}
    </dialog>
  );
}
