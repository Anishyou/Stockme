import type { Question } from "../api/types";
import { Switch } from "../ui/Switch";

const nameOf = (question: Question, index: string) =>
  question === "eps_beat"
    ? "Beats the estimate"
    : question === "beats_index"
      ? `Beats the ${index}`
      : "Closes above a price";

/** The judges can answer several questions. This turns the page from one to the other. */
export function QuestionSwitch({
  questions,
  current,
  index,
  onChange,
}: {
  questions: Question[];
  current: Question;
  index: string;
  onChange: (question: Question) => void;
}) {
  return (
    <Switch
      label="Question"
      options={questions.map((question) => ({ value: question, name: nameOf(question, index) }))}
      current={current}
      onChange={onChange}
    />
  );
}
