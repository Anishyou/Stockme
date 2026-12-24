import css from "./InvestPage.module.css";

/** Beside every group of figures, so that none of them can be taken for a real one */
export function SampleTag() {
  return <span className={css.tag}>Sample, play money</span>;
}
