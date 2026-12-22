import { useEffect, useRef } from "react";
import { AppState } from "react-native";

/** Runs `callback` each time the app comes back to the foreground, e.g. from the browser. */
export function useAppActive(callback: () => void) {
  const latest = useRef(callback);
  useEffect(() => {
    latest.current = callback;
  });

  useEffect(() => {
    let previous = AppState.currentState;
    const subscription = AppState.addEventListener("change", (next) => {
      if (next === "active" && previous !== "active") latest.current();
      previous = next;
    });
    return () => subscription.remove();
  }, []);
}
