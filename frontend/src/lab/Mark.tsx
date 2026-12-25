import css from "./Mark.module.css";

/** The first version is a full dot and the second an open one, so nobody needs the colour. */
export type Look = "first" | "second" | "other" | "fund";

export function Mark({ look }: { look: Look }) {
  return <span aria-hidden="true" className={`${css.mark ?? ""} ${css[look] ?? ""}`} />;
}
