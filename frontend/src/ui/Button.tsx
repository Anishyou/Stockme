import type { ComponentProps } from "react";
import css from "./Button.module.css";

type Look = "main" | "outline" | "quiet" | "round";

interface Props extends ComponentProps<"button"> {
  look?: Look;
  /**
   * It does nothing for now. Unlike a disabled button it keeps the keyboard focus, so it is
   * for buttons that can become useless under the finger.
   */
  idle?: boolean;
}

export function Button({
  look = "outline",
  idle,
  className = "",
  type = "button",
  onClick,
  ...rest
}: Props) {
  return (
    <button
      type={type}
      className={`${css[look] ?? ""} ${className}`}
      aria-disabled={idle}
      onClick={idle ? undefined : onClick}
      {...rest}
    />
  );
}
