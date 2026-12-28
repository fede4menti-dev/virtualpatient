import { useEffect, useState } from "react";

import {
  checkHealth,
  HEALTH_INTERVAL_MS,
  onApiTrouble,
  type ApiHealth,
} from "../sim/health";

/**
 * The API's state as it is now: re-read on an interval, when the tab comes back, and as soon
 * as a request fails (docs/FAULT_LIST.md F-110).
 */
export function useApiHealth(): ApiHealth {
  const [api, setApi] = useState<ApiHealth>("checking");

  useEffect(() => {
    let live = true;
    const abort = new AbortController();
    const run = () => {
      void checkHealth(abort.signal).then((s) => live && setApi(s));
    };
    run();
    const timer = setInterval(run, HEALTH_INTERVAL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") run();
    };
    document.addEventListener("visibilitychange", onVisible);
    const off = onApiTrouble(run);
    return () => {
      live = false;
      abort.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      off();
    };
  }, []);

  return api;
}
