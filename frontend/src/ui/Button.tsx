import type { ComponentProps } from "react";
import css from "./Button.module.css";

type Look = "main" | "outline" | "quiet" | "round";

export function Button({
  look = "outline",
  className = "",
  type = "button",
  ...rest
}: ComponentProps<"button"> & { look?: Look }) {
  return <button type={type} className={`${css[look] ?? ""} ${className}`} {...rest} />;
}
