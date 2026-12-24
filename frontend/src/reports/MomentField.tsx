import { showMoment } from "../lib/dates";
import { isWhole, momentAt, momentsAt, wallTime, zonesToChoose } from "../lib/zones";
import { Field } from "../ui/Field";
import css from "./Form.module.css";

/** A date and time together with the place whose clocks show it */
export interface Moment {
  wall: string;
  zone: string;
}

const ZONES = zonesToChoose();
export const OWN_ZONE = ZONES[0]?.id ?? "UTC";

export const momentFrom = (moment: string | null, zone = OWN_ZONE): Moment => ({
  wall: moment === null ? "" : wallTime(new Date(moment), zone),
  zone,
});

/** Null while there is none, or if the clocks of that place leave this time out. */
export const instant = ({ wall, zone }: Moment) => momentAt(wall, zone);

interface Props {
  /** What the field began with, if it was a time already */
  before: string | null;
  value: Moment;
  onChange: (moment: Moment) => void;
  hint: string;
}

/** The report time. Berlin and New York are a click away, because companies report there. */
export function MomentField({ before, value, onChange, hint }: Props) {
  // A time that nobody has changed stays the same moment, also in a night with two of it.
  const untouched = before !== null && value.wall === momentFrom(before, value.zone).wall;
  const at = untouched ? new Date(before) : instant(value);
  const own =
    at && value.zone !== OWN_ZONE ? `In your own time: ${showMoment(at.toISOString())}` : null;
  const twice = !untouched && momentsAt(value.wall, value.zone).length > 1;
  const about =
    isWhole(value.wall) && !at
      ? "The clocks go forward that night, so this time does not exist there."
      : twice
        ? `The clocks go back that night and show this time twice. The first one is meant.${own ? ` ${own}` : ""}`
        : (own ?? hint);
  return (
    <div className={css.pair}>
      <Field label="Report time" hint={about}>
        {(field) => (
          <input
            {...field}
            type="datetime-local"
            required
            min="2000-01-01T00:00"
            max="2100-12-30T00:00"
            value={value.wall}
            onChange={(event) => {
              onChange({ ...value, wall: event.target.value });
            }}
          />
        )}
      </Field>
      <Field label="Time in">
        {(field) => (
          <select
            {...field}
            value={value.zone}
            onChange={(event) => {
              const zone = event.target.value;
              // One that was typed stays as it was typed, and now belongs to the other place.
              onChange(untouched ? momentFrom(before, zone) : { ...value, zone });
            }}
          >
            {ZONES.map((zone) => (
              <option key={zone.id} value={zone.id}>
                {zone.label}
              </option>
            ))}
          </select>
        )}
      </Field>
    </div>
  );
}
