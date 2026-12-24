import type { Horizon, LevelKind, SubjectKind } from "../api/types";
import { QuestionSwitch } from "../run/QuestionSwitch";
import { Switch } from "../ui/Switch";
import type { Place } from "./address";
import css from "./TopicChoice.module.css";

const KINDS: { value: SubjectKind; name: string }[] = [
  { value: "price", name: "Share price" },
  { value: "earnings", name: "Earnings" },
];

const AHEAD: { value: Horizon; name: string }[] = [
  { value: "week", name: "A week ahead" },
  { value: "month", name: "A month" },
  { value: "quarter", name: "Three months" },
];

const LEVELS: { value: LevelKind; name: string }[] = [
  { value: "last_close", name: "Goes up" },
  { value: "chosen", name: "Above a chosen price" },
];

/**
 * What the scores are about. Share prices take two more choices, because a week and a month, or
 * going up and beating any price, are not equally hard and never put together.
 */
export function TopicChoice({
  place,
  onChoose,
}: {
  place: Place;
  onChoose: (change: Partial<Place>) => void;
}) {
  const isPrice = place.question === "closes_above";
  return (
    <div className={css.choice}>
      <Switch
        label="What was forecast"
        options={KINDS}
        current={isPrice ? "price" : "earnings"}
        onChange={(kind) => {
          if (isPrice === (kind === "price")) return;
          // Versions that forecast reports need not have forecast prices, and the other way round.
          const question = isPrice ? "eps_beat" : "closes_above";
          onChoose({ question, first: null, second: null, models: [] });
        }}
      />
      {!isPrice && (
        <QuestionSwitch
          questions={["eps_beat", "beats_index"]}
          current={place.question}
          index="index"
          onChange={(question) => {
            onChoose({ question });
          }}
        />
      )}
      {isPrice && (
        <>
          <Switch
            label="How far ahead"
            options={AHEAD}
            current={place.horizon}
            onChange={(horizon) => {
              onChoose({ horizon });
            }}
          />
          <Switch
            label="Price to beat"
            options={LEVELS}
            current={place.level}
            onChange={(level) => {
              onChoose({ level });
            }}
          />
        </>
      )}
    </div>
  );
}
