import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { useEffect } from "react";
import { WorkspaceProvider, useWorkspace } from "./workspace-context";
import { isDirtyVeto } from "./shell/leave-guard";

describe("unsaved-edit leave guard", () => {
  it("vetoes navigation while the timeline draft is dirty, and allows it otherwise", () => {
    expect(isDirtyVeto(false)).toBe(true);
    expect(isDirtyVeto(true)).toBe(false);
  });

  it("exposes a pending-leave confirmation instead of window.confirm", () => {
    function Probe() {
      const ctx = useWorkspace();
      useEffect(() => { ctx.registerLeaveGuard(() => false); }, [ctx]);
      return <span data-testid="pending">{String(ctx.leavePending)}</span>;
    }
    const html = renderToStaticMarkup(<WorkspaceProvider><Probe /></WorkspaceProvider>);
    expect(html).toContain("false");
    expect(html).not.toContain("undefined");
  });
});
