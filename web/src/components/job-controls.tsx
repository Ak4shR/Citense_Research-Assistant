import { Button } from "./ui";

type Controls = {
  running: boolean;
  resumable: boolean;
  paused: boolean;
  pause(): void;
  resume(): void;
  cancel(): void;
};

export function JobControls({ job }: { job: Controls }) {
  if (!job.running) return null;
  return (
    <div className="my-3 flex flex-wrap items-center gap-2">
      {job.resumable && (
        <Button variant="secondary" size="sm" onClick={job.paused ? job.resume : job.pause}>
          {job.paused ? "Resume" : "Pause"}
        </Button>
      )}
      <Button variant="ghost" size="sm" onClick={job.cancel}>
        Stop waiting
      </Button>
      {job.paused && (
        <p role="status" className="w-full text-sm text-ink-2">
          No new steps will start here. A step already running may finish.
        </p>
      )}
    </div>
  );
}
