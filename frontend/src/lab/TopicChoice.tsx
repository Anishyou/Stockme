import type { Horizon, LevelKind } from "../api/types";
import { QuestionSwitch } from "../run/QuestionSwitch";
import { Switch } from "../ui/Switch";
import type { Place } from "./address";
import css from "./TopicChoice.module.css";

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
      <QuestionSwitch
        questions={["eps_beat", "beats_index", "closes_above"]}
        current={place.question}
        index="index"
        onChange={(question) => {
          const stays = isPrice === (question === "closes_above");
          // Versions that forecast reports need not have forecast prices, and the other way round.
          onChoose(stays ? { question } : { question, first: null, second: null, models: [] });
        }}
      />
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
