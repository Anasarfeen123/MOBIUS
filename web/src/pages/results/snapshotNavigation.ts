export function readSnapshotIds(state: unknown): string[] {
  if (typeof state !== "object" || state == null || !("snapshotRunIds" in state) || !Array.isArray(state.snapshotRunIds)) return [];
  return state.snapshotRunIds.filter((id): id is string => typeof id === "string" && /^[a-zA-Z0-9_-]{1,128}$/.test(id)).slice(0, 2);
}
