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

/** The limits of the API. A field that cuts off a long paste would do so without a word. */
const LONGEST_TITLE = 300;
const LONGEST_TEXT = 1_000_000;

/** As the API counts: a character outside the basic plane is one, not two. */
const length = (text: string) => text.length - (text.match(/[\ud800-\udbff]/g)?.length ?? 0);

const number = new Intl.NumberFormat("en");
const tooMuch = (text: string, most: number) =>
  `It has ${number.format(length(text))} characters, and ${number.format(most)} are possible.`;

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
    const title = value(form, "title");
    const text = value(form, "text");
    if (url === null) {
      setProblem("The address has to start with https:// or http://.");
    } else if (published > new Date()) {
      setProblem("Agents must not see the future, so the date cannot lie ahead.");
    } else if (length(title) > LONGEST_TITLE) {
      setProblem(`This title is too long. ${tooMuch(title, LONGEST_TITLE)}`);
    } else if (length(text) > LONGEST_TEXT) {
      setProblem(`This text is too long for one document. ${tooMuch(text, LONGEST_TEXT)}`);
    } else {
      onAdd({
        title,
        url,
        published_at: published.toISOString(),
        text,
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
          {(field) => <input {...field} name="title" required pattern=".*\S.*" />}
        </Field>
        <Field label="Address">
          {(field) => (
            <input {...field} name="url" type="url" required placeholder="https://" />
          )}
        </Field>
        <Field label="Published" hint="In your own time zone">
          {(field) => (
            <input {...field} name="published" type="datetime-local" required min="2000-01-01T00:00" />
          )}
        </Field>
        <Field label="Text" hint="Paste the text. The agents read it as it stands here.">
          {(field) => <textarea {...field} name="text" required />}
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
