import type { Question } from "../api/types";
import css from "./QuestionSwitch.module.css";

/** The judges answer two questions. This turns the flow from one to the other. */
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
    <div role="group" aria-label="Question" className={css.switch}>
      {questions.map((question) => (
        <button
          key={question}
          type="button"
          aria-pressed={question === current}
          onClick={() => {
            onChange(question);
          }}
        >
          {question === "eps_beat" ? "Beats the estimate" : `Beats the ${index}`}
        </button>
      ))}
    </div>
  );
}
