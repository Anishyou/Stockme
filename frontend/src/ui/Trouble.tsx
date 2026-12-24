import { useState, type ReactNode } from "react";
import type { ApiError } from "../api/request";
import { sentence } from "../lib/words";
import { Button } from "./Button";
import css from "./Trouble.module.css";

/**
 * The one notice for what could not be loaded. The page also tries again by itself while the
 * server is away, but somebody who has just started it does not want to wait.
 */
export function Trouble({
  error,
  what,
  old = false,
  onRetry,
  children,
}: {
  error: ApiError;
  /** Which part of the page is missing, such as "The result". Empty if it is all of it. */
  what?: string;
  /** The page still shows what it loaded before. */
  old?: boolean;
  onRetry: () => void;
  /** What that means for this page */
  children?: ReactNode;
}) {
  // Every failed answer is a new error, so this ends by itself.
  const [tried, setTried] = useState<ApiError | null>(null);
  const trying = tried === error;
  return (
    <div role={old ? "status" : "alert"} className={css.trouble}>
      <p>
        {what && <>{what} could not be loaded. </>}
        <strong>{sentence(error.message)}</strong>
        {old && " What stands here may be out of date."}
        {children && <> {children}</>}
        {error.lost && " This page keeps trying."}
      </p>
      <Button
        idle={trying}
        onClick={() => {
          setTried(error);
          onRetry();
        }}
      >
        {trying ? "Trying" : "Try again"}
      </Button>
    </div>
  );
}
