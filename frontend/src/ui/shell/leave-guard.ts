/**
 * Leave-guard predicate used by the Timeline Editor: a guard returns true when
 * leaving is safe. A dirty draft is unsafe, so the shell raises an in-app
 * confirmation dialog rather than a blocking window.confirm().
 */
export function isDirtyVeto(clean: boolean): boolean {
  return !clean;
}
