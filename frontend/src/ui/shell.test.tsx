import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { ReactNode } from "react";
import { NavRail, Tabs, Accordion } from "./components/Navigation";
import { WorkspaceShell, useAppShell } from "./components/AppShell";
import { SegmentedControl } from "./components/AdvancedControls";
import { activeSectionLabel } from "./App";
import { SHORTCUT_REFERENCE, isTypingTarget } from "./shell/shortcuts";

const noop = () => undefined;

function rail(collapsed: boolean) {
  return renderToStaticMarkup(
    <NavRail
      sections={[{
        id: "create", label: "Create", items: [
          { id: "home", label: "Home", icon: <span />, shortcut: "Ctrl+1" },
          { id: "ai", label: "AI Video Studio", icon: <span />, shortcut: "Ctrl+3" },
        ]
      }]}
      selectedId="ai"
      onSelect={noop}
      collapsed={collapsed}
      onToggleCollapse={noop}
      brand={<span>OJU Video Forge</span>}
      brandCollapsed={<span>O</span>}
    />,
  );
}

describe("desktop nav rail", () => {
  it("marks the active workspace with aria-current and an accessible name", () => {
    const html = rail(false);
    expect(html).toContain('aria-current="page"');
    expect(html).toContain('aria-label="AI Video Studio"');
    expect(html).toContain("Home");
  });

  it("collapses to icons but keeps every item's accessible name", () => {
    const html = rail(true);
    expect(html).toContain("is-collapsed");
    // Labels disappear visually but the name remains for assistive tech.
    expect(html).not.toContain(">Home<");
    expect(html).toContain('aria-label="Home"');
    expect(html).toContain('aria-label="AI Video Studio"');
    expect(html).toContain('aria-label="Expand navigation"');
  });

  it("exposes a readable title for every workspace section", () => {
    expect(activeSectionLabel("ai")).toBe("AI Video Studio");
    expect(activeSectionLabel("timeline")).toBe("Timeline Editor");
    expect(activeSectionLabel("deliverables")).toBe("Finished Creations");
  });
});

describe("tabs and accordions", () => {
  it("renders WAI-ARIA tab roles with the selected tab focusable", () => {
    const html = renderToStaticMarkup(
      <Tabs label="Narration steps" items={[{ id: "script", label: "Script" }, { id: "voice", label: "Voice" }]}
        selectedId="script" onSelect={noop} />,
    );
    expect(html).toContain('role="tablist"');
    expect(html).toContain('role="tab"');
    expect(html).toContain('aria-selected="true"');
    expect(html).toContain('aria-controls="script-panel"');
    expect(html).toContain('tabindex="0"');
    expect(html).toContain('tabindex="-1"');
  });

  it("opens default-accordions and keeps closed bodies mounted but hidden", () => {
    const html = renderToStaticMarkup(<Accordion items={[
      { id: "open", title: "Output", content: <p>visible</p>, defaultOpen: true },
      { id: "closed", title: "Seed", content: <p>kept</p> },
    ]} />);
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain("visible");
    // The closed body stays in the DOM (so an unsaved form keeps its state) but
    // is hidden from assistive tech and layout.
    expect(html).toContain("kept");
    expect(html).toMatch(/id="closed-content"[^>]*hidden/);
  });
});

describe("segmented controls", () => {
  it("exposes the current choice as aria-pressed", () => {
    const html = renderToStaticMarkup(
      <SegmentedControl label="Aspect" value="16:9" onChange={noop}
        options={[{ value: "16:9", label: "16:9" }, { value: "8:9", label: "9:16" }]} />,
    );
    expect(html).toContain('aria-pressed="true"');
    expect(html).toContain('aria-pressed="false"');
  });
});

describe("workspace shell", () => {
  function Probe(): ReactNode {
    const { isNavCollapsed, isInspectorOpen } = useAppShell();
    return <span data-testid="probe">{`${isNavCollapsed}:${isInspectorOpen}`}</span>;
  }
  it("provides a context with persisted defaults and keeps the inspector closed until opened", () => {
    const html = renderToStaticMarkup(
      <WorkspaceShell inspector={<p>Inspector body</p>} inspectorLabel="Properties"><Probe /></WorkspaceShell>,
    );
    // Neither preference has been toggled yet, so both are off.
    expect(html).toContain("false:false");
    // A closed inspector is not mounted, so it never covers the workspace.
    expect(html).not.toContain("Inspector body");
  });

  it("renders the inspector only when asked to show it", () => {
    const html = renderToStaticMarkup(<WorkspaceShell inspector={null}><Probe /></WorkspaceShell>);
    expect(html).not.toContain("ovf-inspector");
  });
});

describe("keyboard shortcuts", () => {
  it("does not fire while an editing control has focus", () => {
    expect(isTypingTarget({ tagName: "INPUT" } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: "TEXTAREA" } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: "SELECT" } as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget({ tagName: "BUTTON" } as unknown as EventTarget)).toBe(false);
    expect(isTypingTarget(null)).toBe(false);
  });

  it("lists every navigation shortcut it implements", () => {
    const keys = SHORTCUT_REFERENCE.map((entry) => entry.keys);
    for (const expected of ["Ctrl+N", "Ctrl+O", "Ctrl+E", "Ctrl+K", "Ctrl+1", "Ctrl+5", "Ctrl+8", "F1"]) {
      expect(keys).toContain(expected);
    }
  });
});
