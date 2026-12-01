import { useSyncExternalStore } from "react";

const key = "local-agent-project";
const changed = "local-agent-project-changed";

function subscribe(notify: () => void) {
  window.addEventListener("storage", notify);
  window.addEventListener(changed, notify);
  return () => {
    window.removeEventListener("storage", notify);
    window.removeEventListener(changed, notify);
  };
}

export function useSelectedProject() {
  return useSyncExternalStore(subscribe, () => localStorage.getItem(key) || "");
}

export function selectProject(id: string) {
  if (id) localStorage.setItem(key, id);
  else localStorage.removeItem(key);
  window.dispatchEvent(new Event(changed));
}
