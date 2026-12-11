import { useCallback, useEffect, useRef, useState } from "react";
import { api, Job } from "./api";

// -- hash routing -----------------------------------------------------------

export interface Route {
  view: string;
  param: string | null;
}

function parseHash(): Route {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [view, param] = raw.split("/");
  return { view: view || "overview", param: param ? decodeURIComponent(param) : null };
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(parseHash);
  useEffect(() => {
    const onChange = () => setRoute(parseHash());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export function navigate(path: string) {
  window.location.hash = path;
}

// -- data fetching -----------------------------------------------------------

export interface FetchState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

export function useFetch<T>(fn: () => Promise<T>, deps: unknown[] = []): FetchState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    fnRef
      .current()
      .then((d) => {
        if (alive) {
          setData(d);
          setLoading(false);
        }
      })
      .catch((e) => {
        if (alive) {
          setError(e instanceof Error ? e.message : String(e));
          setLoading(false);
        }
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, loading, error, reload };
}

// -- job polling -------------------------------------------------------------

const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);

/**
 * Poll the job list while any job is non-terminal (queued/running/cancelling).
 * Used by the Overview jobs panel and the cancel control so "cancelling" and
 * "cancelled" states appear without a manual refresh. Stops polling once every
 * job is terminal.
 */
export function useJobs(limit = 20, intervalMs = 1200) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    api
      .jobs(limit)
      .then((list) => {
        if (!alive) return;
        setJobs(list);
        setError(null);
        if (list.some((j) => !TERMINAL.has(j.status))) {
          timer = setTimeout(() => setTick((t) => t + 1), intervalMs);
        }
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [limit, intervalMs, tick]);

  return { jobs, error, reload: () => setTick((t) => t + 1) };
}

export function useJob(jobId: string | null, intervalMs = 700) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return;
    }
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;

    const poll = async () => {
      try {
        const j = await api.job(jobId, true);
        if (!alive) return;
        setJob(j);
        setError(null);
        if (!TERMINAL.has(j.status)) {
          timer = setTimeout(poll, intervalMs);
        }
      } catch (e) {
        if (alive) {
          setError(e instanceof Error ? e.message : String(e));
        }
      }
    };
    poll();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [jobId, intervalMs]);

  return { job, error };
}