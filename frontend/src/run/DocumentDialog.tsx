import { useState } from "react";
import type { NewDocument } from "../api/types";
import { webAddress } from "../lib/webAddress";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import css from "./DocumentDialog.module.css";

const value = (form: FormData, name: string) => {
  const entry = form.get(name);
  return typeof entry === "string" ? entry.trim() : "";
};

export function DocumentDialog({
  onAdd,
  onClose,
}: {
  onAdd: (document: NewDocument) => void;
  onClose: () => void;
}) {
  const [problem, setProblem] = useState<string | null>(null);

  function add(form: FormData) {
    const url = webAddress(value(form, "url"));
    const published = new Date(value(form, "published"));
    if (url === null) {
      setProblem("The address has to start with https:// or http://.");
    } else if (published > new Date()) {
      setProblem("Agents must not see the future, so the date cannot lie ahead.");
    } else {
      onAdd({
        title: value(form, "title"),
        url,
        published_at: published.toISOString(),
        text: value(form, "text"),
      });
      onClose();
    }
  }

  return (
    <Dialog title="Add a document" onClose={onClose}>
      <form
        className={css.form}
        onSubmit={(event) => {
          event.preventDefault();
          add(new FormData(event.currentTarget));
        }}
      >
        <Field label="Title">
          {(field) => <input {...field} name="title" required maxLength={300} pattern=".*\S.*" />}
        </Field>
        <Field label="Address">
          {(field) => (
            <input {...field} name="url" type="url" required placeholder="https://" maxLength={2000} />
          )}
        </Field>
        <Field label="Published" hint="In your own time zone">
          {(field) => (
            <input {...field} name="published" type="datetime-local" required min="2000-01-01T00:00" />
          )}
        </Field>
        <Field label="Text" hint="Paste the text. The agents read it as it stands here.">
          {(field) => <textarea {...field} name="text" required maxLength={1_000_000} />}
        </Field>
        {problem && (
          <p role="alert" className={css.problem}>
            {problem}
          </p>
        )}
        <div>
          <Button look="main" type="submit">
            Add
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
