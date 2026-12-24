import { useState, type ComponentProps } from "react";

interface Props extends Omit<ComponentProps<"input">, "type" | "value" | "onChange"> {
  value: number;
  onCommit: (value: number) => void;
}

/**
 * A number that counts only when it is finished, on Enter or on leaving the field. If every
 * key counted, typing 12 over a 5 would ask for 512 agents on the way.
 */
export function NumberInput({ value, onCommit, ...rest }: Props) {
  /** Null while nobody is typing */
  const [typed, setTyped] = useState<string | null>(null);

  function commit() {
    setTyped(null);
    if (typed !== null && /^\d+$/.test(typed) && Number(typed) !== value) onCommit(Number(typed));
  }

  return (
    <input
      {...rest}
      type="number"
      inputMode="numeric"
      value={typed ?? value}
      onChange={(event) => {
        setTyped(event.target.value);
      }}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") commit();
        if (event.key === "Escape") setTyped(null);
      }}
    />
  );
}
